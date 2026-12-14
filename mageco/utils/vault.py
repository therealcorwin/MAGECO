"""Coffre-fort cryptographique local MAGECO (Argon2id / PBKDF2-HMAC-SHA256 + AES-256-GCM + Clé de secours)."""
from __future__ import annotations

import base64
import binascii
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from collections.abc import Iterator

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ENC_PREFIX = "enc:v1:"
MIN_MASTER_PASSWORD_LENGTH = 12
DEFAULT_PBKDF2_ITERATIONS = 600_000

KDF_PBKDF2 = "pbkdf2"
KDF_ARGON2ID = "argon2id"

DEFAULT_ARGON2_ITERATIONS = 3
DEFAULT_ARGON2_MEMORY_KIB = 65_536  # 64 MiB (recommandation OWASP desktop)
DEFAULT_ARGON2_LANES = 4

# Bornes anti-DoS / OOM sur les paramètres KDF lus depuis une base ou une sauvegarde
MAX_ARGON2_ITERATIONS = 20
MAX_ARGON2_MEMORY_KIB = 524_288  # 512 MiB max
MAX_ARGON2_LANES = 16
MAX_PBKDF2_ITERATIONS = 5_000_000
MIN_SALT_LEN = 16
MAX_SALT_LEN = 64

_CLOUD_CONFIGS_SETTING_KEY = "backup_cloud_configs"
_CLOUD_SECRET_FIELDS = ("client_secret", "secret", "refresh_token")

VAULT_SALT_KEY = "vault_salt"
VAULT_ITERATIONS_KEY = "vault_iterations"
VAULT_KDF_KEY = "vault_kdf"
VAULT_KDF_PARAMS_KEY = "vault_kdf_params"
VAULT_VERIFIER_KEY = "vault_verifier"
VAULT_WRAPPED_DEK_PWD_KEY = "vault_wrapped_dek_pwd"  # noqa: S105  # nosec B105

VAULT_RECOVERY_SALT_KEY = "vault_recovery_salt"
VAULT_RECOVERY_ITERATIONS_KEY = "vault_recovery_iterations"
VAULT_RECOVERY_KDF_KEY = "vault_recovery_kdf"
VAULT_RECOVERY_KDF_PARAMS_KEY = "vault_recovery_kdf_params"
VAULT_WRAPPED_DEK_RECOVERY_KEY = "vault_wrapped_dek_recovery"

VAULT_FAILED_ATTEMPTS_KEY = "vault_failed_attempts"
VAULT_LOCKED_UNTIL_KEY = "vault_locked_until"

# Barème du délai progressif (en secondes) selon le nombre d'échecs consécutifs :
# 1er et 2e échecs : 0s (tolérance faute de frappe)
# 3e : 5s | 4e : 15s | 5e : 30s | 6e : 60s | 7e : 120s | 8e et + : 300s (5 min max)
BACKOFF_SCHEDULE_SECONDS: tuple[int, ...] = (0, 0, 5, 15, 30, 60, 120, 300)
MAX_BACKOFF_SECONDS = BACKOFF_SCHEDULE_SECONDS[-1]


def _now() -> float:
    """Horodatage UTC courant (isolé pour faciliter les tests unitaires)."""
    return time.time()


def compute_backoff_seconds(failed_attempts: int) -> int:
    """Calcule la durée de temporisation progressive (en secondes) pour un nombre d'échecs donné."""
    if failed_attempts <= 0:
        return 0
    idx = min(failed_attempts - 1, len(BACKOFF_SCHEDULE_SECONDS) - 1)
    return BACKOFF_SCHEDULE_SECONDS[idx]


def format_backoff_duration(seconds: float) -> str:
    """Formate une durée restante de verrouillage de façon lisible en français (ex: '15 s', '1 min 30 s')."""
    secs = max(1, math.ceil(seconds))
    if secs < 60:
        return f"{secs} s"
    mins, rem = divmod(secs, 60)
    if rem == 0:
        return f"{mins} min"
    return f"{mins} min {rem:02d} s"


class VaultLockoutError(PermissionError):
    """Levée lorsqu'une tentative de déverrouillage survient pendant un délai progressif actif."""

    def __init__(self, remaining_seconds: float, failed_attempts: int = 0):
        self.remaining_seconds = max(0.0, float(remaining_seconds))
        self.failed_attempts = int(failed_attempts)
        super().__init__(
            f"Trop de tentatives infructueuses. Patientez {format_backoff_duration(self.remaining_seconds)}."
        )

ENCRYPTED_EB_KEY_SETTING = "enable_banking_key_encrypted"
ENCRYPTED_KEY_PLACEHOLDER = "[Clé RSA chiffrée dans le coffre MAGECO]"
_LEGACY_EB_KEY_PATH_SETTING = "enable_banking_key_path"

_AAD = b"mageco-vault-v1"
_AAD_DEK_PWD = b"mageco-dek-pwd-v1"
_AAD_DEK_REC = b"mageco-dek-rec-v1"
_VERIFIER_PLAINTEXT = "mageco-vault-v1-ok"
_NONCE_LEN = 12
_GCM_TAG_LEN = 16

# Alphabet sans ambiguïté visuelle (sans 0, O, 1, I) : 32 symboles = 5 bits/caractère
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_RECOVERY_GROUPS = 6
_RECOVERY_GROUP_LEN = 4  # 24 caractères = 120 bits d'entropie


def is_encrypted_value(value: str | None) -> bool:
    """Indique si une chaîne porte le préfixe d'enveloppe chiffrée AES-256-GCM MAGECO."""
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def generate_recovery_key() -> str:
    """Génère un code de secours lisible de 120 bits d'entropie (ex: K7MP-4X9Q-...)."""
    groups = [
        "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(_RECOVERY_GROUP_LEN))
        for _ in range(_RECOVERY_GROUPS)
    ]
    return "-".join(groups)


def normalize_recovery_key(raw_code: str) -> str:
    """Normalise un code de secours saisi par l'utilisateur (ignore tirets, espaces et casse)."""
    cleaned = "".join(ch for ch in (raw_code or "").upper() if ch.isalnum())
    return cleaned


_SEQUENCES = (
    "abcdefghijklmnopqrstuvwxyz",
    "0123456789",
    "azertyuiopqsdfghjklmwxcvbn",
    "qwertyuiopasdfghjklzxcvbnm",
)
_WEAK_PATTERNS = (
    "password",
    "motdepasse",
    "azerty",
    "qwerty",
    "admin",
    "mageco",
    "welcome",
    "soleil",
    "bonjour",
    "123456",
)


@dataclass(frozen=True)
class PasswordStrengthResult:
    """Résultat détaillé de l'évaluation d'entropie et de conformité d'un mot de passe."""

    score: int  # 0 (vide) à 4 (très fort)
    percent: int  # 0 à 100 pour la barre visuelle
    entropy_bits: float  # Entropie effective estimée en bits
    label: str  # Libellé humain ("Faible", "Moyen", "Fort", "Très fort")
    color: str  # Code couleur hexadécimal de la jauge
    has_min_length: bool
    has_letter: bool
    has_digit: bool
    has_special: bool
    meets_policy: bool
    warnings: tuple[str, ...] = ()


def _is_special_char(ch: str) -> bool:
    return not ch.isalnum() and not ch.isspace()


def _count_sequence_chars(pwd_lower: str) -> int:
    """Compte les caractères impliqués dans des suites logiques/clavier de longueur >= 3."""
    if len(pwd_lower) < 3:
        return 0
    flagged = [False] * len(pwd_lower)
    for seq in _SEQUENCES:
        rev_seq = seq[::-1]
        for idx in range(len(pwd_lower) - 2):
            tri = pwd_lower[idx : idx + 3]
            if tri in seq or tri in rev_seq:
                flagged[idx] = flagged[idx + 1] = flagged[idx + 2] = True
    return sum(1 for f in flagged if f)


def evaluate_password_strength(password: str) -> PasswordStrengthResult:
    """
    Calcule la robustesse d'un mot de passe selon les standards cryptographiques (ANSSI / NIST + pénalités structurelles) :
    1. Taille de l'alphabet actif R (minuscules=26, majuscules=26, chiffres=10, spéciaux=32, étendus=32).
    2. Entropie brute E_brute = L_eff * log2(R), où L_eff pénalise les répétitions et les suites clavier/alphabétiques.
    3. Pondération par diversité empirique de Shannon et malus sur mots triviaux / motifs d'années.
    4. Vérification stricte de la politique : >= 12 caractères, >= 1 lettre, >= 1 chiffre, >= 1 caractère spécial.
    """
    pwd = password or ""
    length = len(pwd)

    has_min_length = length >= MIN_MASTER_PASSWORD_LENGTH
    has_lower = any(ch.islower() for ch in pwd)
    has_upper = any(ch.isupper() for ch in pwd)
    has_letter = any(ch.isalpha() for ch in pwd)
    has_digit = any(ch.isdigit() for ch in pwd)
    has_special = any(_is_special_char(ch) for ch in pwd)
    has_other = any(ch.isspace() or ord(ch) > 127 for ch in pwd)
    meets_policy = has_min_length and has_letter and has_digit and has_special

    if length == 0:
        return PasswordStrengthResult(
            score=0,
            percent=0,
            entropy_bits=0.0,
            label="En attente",
            color="#475569",
            has_min_length=False,
            has_letter=False,
            has_digit=False,
            has_special=False,
            meets_policy=False,
        )

    # 1. Taille d'alphabet R
    pool_size = 0
    if has_lower:
        pool_size += 26
    elif has_letter and not has_upper:
        pool_size += 26
    if has_upper:
        pool_size += 26
    if has_digit:
        pool_size += 10
    if has_special:
        pool_size += 32
    if has_other:
        pool_size += 32
    pool_size = max(pool_size, 10)

    # 2. Longueur effective (pénalité sur répétitions consécutives et suites logiques)
    warnings: list[str] = []
    repeat_penalty = 0.0
    for i in range(1, length):
        if pwd[i] == pwd[i - 1]:
            repeat_penalty += 0.75
    if repeat_penalty >= 1.5:
        warnings.append("Évitez les répétitions de caractères identiques.")

    pwd_lower = pwd.lower()
    seq_chars = _count_sequence_chars(pwd_lower)
    seq_penalty = seq_chars * 0.55
    if seq_chars >= 3:
        warnings.append("Suite logique ou clavier détectée (ex: 123, abc, azerty).")

    eff_length = max(1.0, length - repeat_penalty - seq_penalty)
    raw_entropy = eff_length * math.log2(pool_size)

    # 3. Facteur de diversité de Shannon (détecte ex: "ababababab1!")
    counts = Counter(pwd)
    shannon_per_char = -sum((c / length) * math.log2(c / length) for c in counts.values())
    max_shannon = math.log2(length) if length > 1 else 1.0
    diversity_ratio = (shannon_per_char / max_shannon) if max_shannon > 0 else 1.0
    # Si diversité anormalement basse (< 0.72), réduction proportionnelle
    diversity_factor = min(1.0, 0.35 + 0.65 * diversity_ratio) if diversity_ratio < 0.75 else 1.0

    entropy = raw_entropy * diversity_factor

    # 4. Malus sur mots courants et années (19xx / 20xx)
    for weak in _WEAK_PATTERNS:
        if weak in pwd_lower:
            entropy -= 16.0
            warnings.append(f"Mot courant prévisible détecté (« {weak} »).")
            break

    if re.search(r"(19|20)\d{2}", pwd):
        entropy -= 6.0

    entropy = round(max(0.0, entropy), 1)

    # 5. Classification (seuils alignés sur les recommandations ANSSI : ~70 bits = Fort, >= 85 bits = Très fort)
    if not meets_policy or entropy < 52.0:
        score = 1
        label = "Faible (critères incomplets)" if not meets_policy else "Faible"
        color = "#EF4444"
        pct = min(32, max(10, int(entropy * 0.6)))
    elif entropy < 70.0:
        score = 2
        label = "Moyen"
        color = "#F59E0B"
        pct = 35 + int(((entropy - 52.0) / 18.0) * 25)
    elif entropy < 88.0:
        score = 3
        label = "Fort"
        color = "#38BDF8"
        pct = 62 + int(((entropy - 70.0) / 18.0) * 23)
    else:
        score = 4
        label = "Très fort"
        color = "#10B981"
        pct = min(100, 86 + int(((entropy - 88.0) / 24.0) * 14))

    return PasswordStrengthResult(
        score=score,
        percent=max(0, min(100, pct)),
        entropy_bits=entropy,
        label=label,
        color=color,
        has_min_length=has_min_length,
        has_letter=has_letter,
        has_digit=has_digit,
        has_special=has_special,
        meets_policy=meets_policy,
        warnings=tuple(warnings),
    )


def validate_master_password(password: str, field_label: str = "Le mot de passe maître") -> None:
    """Vérifie la politique obligatoire : >= 12 caractères, >= 1 lettre, >= 1 chiffre, >= 1 caractère spécial."""
    res = evaluate_password_strength(password)
    missing: list[str] = []
    if not res.has_min_length:
        missing.append(f"au moins {MIN_MASTER_PASSWORD_LENGTH} caractères")
    if not res.has_letter:
        missing.append("au moins 1 lettre")
    if not res.has_digit:
        missing.append("au moins 1 chiffre")
    if not res.has_special:
        missing.append("au moins 1 caractère spécial (!@#$%...)")
    if missing:
        raise ValueError(f"{field_label} doit comporter " + ", ".join(missing) + ".")


def _zero_bytearray(buf: bytearray | None) -> None:
    """Écrase les octets sensibles en place en mémoire vive."""
    if buf is not None:
        for idx in range(len(buf)):
            buf[idx] = 0


def _format_argon2_params(iterations: int, memory_kib: int, lanes: int) -> str:
    return f"t={iterations},m={memory_kib},p={lanes}"


def validate_argon2_params(
    iterations: int, memory_kib: int, lanes: int, salt_len: int | None = None
) -> tuple[int, int, int]:
    """Valide les bornes inférieures et supérieures des paramètres Argon2id (anti-DoS / OOM)."""
    if not (1 <= iterations <= MAX_ARGON2_ITERATIONS):
        raise ValueError(
            f"Paramètre Argon2id 't' hors limites autorisées (1..{MAX_ARGON2_ITERATIONS})."
        )
    if not (8_192 <= memory_kib <= MAX_ARGON2_MEMORY_KIB):
        raise ValueError(
            f"Paramètre Argon2id 'm' hors limites autorisées (8192..{MAX_ARGON2_MEMORY_KIB} KiB)."
        )
    if not (1 <= lanes <= MAX_ARGON2_LANES):
        raise ValueError(
            f"Paramètre Argon2id 'p' hors limites autorisées (1..{MAX_ARGON2_LANES})."
        )
    if salt_len is not None and not (MIN_SALT_LEN <= salt_len <= MAX_SALT_LEN):
        raise ValueError("Taille de sel cryptographique invalide.")
    return iterations, memory_kib, lanes


def _parse_argon2_params(params_str: str | None) -> tuple[int, int, int]:
    """Parse une chaîne `t=3,m=65536,p=4` pour Argon2id."""
    if not params_str:
        return (
            DEFAULT_ARGON2_ITERATIONS,
            DEFAULT_ARGON2_MEMORY_KIB,
            DEFAULT_ARGON2_LANES,
        )
    parts: dict[str, int] = {}
    for token in params_str.split(","):
        if "=" not in token:
            continue
        k, v = token.split("=", 1)
        parts[k.strip().lower()] = int(v.strip())
    iters = parts.get("t", DEFAULT_ARGON2_ITERATIONS)
    mem = parts.get("m", DEFAULT_ARGON2_MEMORY_KIB)
    lanes = parts.get("p", DEFAULT_ARGON2_LANES)
    return validate_argon2_params(iters, mem, lanes)


def _derive_key_argon2id(
    secret_text: str,
    salt: bytes,
    *,
    iterations: int = DEFAULT_ARGON2_ITERATIONS,
    memory_kib: int = DEFAULT_ARGON2_MEMORY_KIB,
    lanes: int = DEFAULT_ARGON2_LANES,
) -> bytearray:
    """Dérive une clé 256 bits via Argon2id (résistant aux attaques GPU/ASIC)."""
    validate_argon2_params(iterations, memory_kib, lanes, salt_len=len(salt))
    kdf = Argon2id(
        salt=salt,
        length=32,
        iterations=iterations,
        lanes=lanes,
        memory_cost=memory_kib,
    )
    raw = kdf.derive(secret_text.encode("utf-8"))
    return bytearray(raw)


def _derive_key(secret_text: str, salt: bytes, iterations: int) -> bytearray:
    """Dérive une clé 256 bits via PBKDF2-HMAC-SHA256."""
    if not (1_000 <= iterations <= MAX_PBKDF2_ITERATIONS):
        raise ValueError(
            f"Le nombre d'itérations PBKDF2 doit être compris entre 1 000 et {MAX_PBKDF2_ITERATIONS}."
        )
    if not (MIN_SALT_LEN <= len(salt) <= MAX_SALT_LEN):
        raise ValueError("Taille de sel PBKDF2 invalide.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    raw = kdf.derive(secret_text.encode("utf-8"))
    return bytearray(raw)


def _derive_key_with_spec(
    secret_text: str,
    salt: bytes,
    kdf_name: str,
    *,
    iterations: int | None = None,
    params_str: str | None = None,
) -> bytearray:
    """Dérive une KEK 256 bits selon l'algorithme persisté (`argon2id` ou `pbkdf2`)."""
    algo = (kdf_name or KDF_PBKDF2).strip().lower()
    if algo == KDF_ARGON2ID:
        t, m, p = _parse_argon2_params(params_str)
        return _derive_key_argon2id(secret_text, salt, iterations=t, memory_kib=m, lanes=p)
    if algo == KDF_PBKDF2:
        iters = iterations if iterations is not None else DEFAULT_PBKDF2_ITERATIONS
        return _derive_key(secret_text, salt, iters)
    raise ValueError(f"Algorithme KDF non pris en charge : {algo}")


def _resolve_target_kdf(iterations: int | None) -> tuple[str, str, str]:
    """
    Détermine l'algorithme cible à écrire en base :
    - `iterations is None` (défaut) -> Argon2id (t=3, m=65536 KiB, p=4)
    - `iterations` entier explicite -> PBKDF2-HMAC-SHA256 (rétrocompatibilité / tests rapides)
    Retourne `(kdf_name, iterations_str, params_str)`.
    """
    if iterations is None:
        return (
            KDF_ARGON2ID,
            str(DEFAULT_ARGON2_ITERATIONS),
            _format_argon2_params(
                DEFAULT_ARGON2_ITERATIONS,
                DEFAULT_ARGON2_MEMORY_KIB,
                DEFAULT_ARGON2_LANES,
            ),
        )
    return (KDF_PBKDF2, str(int(iterations)), "")


def _encrypt_with_key(
    key: bytes | bytearray, plaintext: str, aad: bytes = _AAD
) -> str:
    """Chiffre un texte UTF-8 avec AES-256-GCM et un nonce aléatoire de 96 bits."""
    if aad == _AAD and is_encrypted_value(plaintext):
        return plaintext
    nonce = os.urandom(_NONCE_LEN)
    aesgcm = AESGCM(bytes(key))
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad)
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{ENC_PREFIX}{encoded}"


def _decrypt_with_key(
    key: bytes | bytearray,
    token: str,
    aad: bytes = _AAD,
    *,
    require_encrypted: bool = False,
) -> str:
    """Déchiffre un jeton `enc:v1:...` et vérifie son intégrité GCM."""
    if aad == _AAD and not is_encrypted_value(token):
        if require_encrypted:
            raise ValueError("Secret non chiffré refusé en mode strict (préfixe 'enc:v1:' requis).")
        return token
    if not is_encrypted_value(token):
        raise ValueError("Format de secret chiffré invalide.")
    b64_payload = token[len(ENC_PREFIX):]
    try:
        raw = base64.urlsafe_b64decode(b64_payload.encode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Format de secret chiffré invalide.") from exc

    if len(raw) < _NONCE_LEN + _GCM_TAG_LEN:
        raise ValueError("Données chiffrées tronquées ou corrompues.")

    nonce = raw[:_NONCE_LEN]
    ciphertext = raw[_NONCE_LEN:]
    aesgcm = AESGCM(bytes(key))
    try:
        plaintext_bytes = aesgcm.decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise ValueError(
            "Échec d'authentification AES-256-GCM : clé invalide ou données altérées."
        ) from exc

    return plaintext_bytes.decode("utf-8")


def _wrap_dek(kek: bytes | bytearray, dek: bytes | bytearray, aad: bytes) -> str:
    dek_b64 = base64.urlsafe_b64encode(bytes(dek)).decode("ascii")
    return _encrypt_with_key(kek, dek_b64, aad=aad)


def _unwrap_dek(kek: bytes | bytearray, wrapped_token: str, aad: bytes) -> bytearray:
    dek_b64 = _decrypt_with_key(kek, wrapped_token, aad=aad)
    raw_dek = base64.urlsafe_b64decode(dek_b64.encode("ascii"))
    if len(raw_dek) != 32:
        raise ValueError("Clé maîtresse interne invalide.")
    return bytearray(raw_dek)


def _get_setting(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    val = row[0]
    return str(val) if val is not None else None


def _upsert_setting_no_commit(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """INSERT INTO app_settings (key, value, updated_at)
           VALUES (?, ?, datetime('now'))
           ON CONFLICT(key) DO UPDATE SET
               value = excluded.value,
               updated_at = datetime('now')""",
        (key, value),
    )


@contextmanager
def _savepoint(conn: sqlite3.Connection, name: str, *, commit: bool = True) -> Iterator[None]:
    """Exécute un bloc dans un SAVEPOINT SQLite atomique avec rollback garanti en cas d'erreur."""
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
        conn.execute(f"RELEASE SAVEPOINT {name}")
        if commit:
            conn.commit()
    except Exception:
        conn.execute(f"ROLLBACK TO SAVEPOINT {name}")
        conn.execute(f"RELEASE SAVEPOINT {name}")
        raise


def _persist_password_envelope_no_commit(
    conn: sqlite3.Connection,
    salt: bytes,
    iter_str: str,
    kdf_name: str,
    kdf_params: str,
    verifier: str,
    wrapped_pwd: str,
    *,
    reset_backoff: bool = False,
) -> None:
    """Persiste les métadonnées KDF et l'enveloppe DEK du mot de passe maître sans commit."""
    _upsert_setting_no_commit(
        conn, VAULT_SALT_KEY, base64.urlsafe_b64encode(salt).decode("ascii")
    )
    _upsert_setting_no_commit(conn, VAULT_ITERATIONS_KEY, iter_str)
    _upsert_setting_no_commit(conn, VAULT_KDF_KEY, kdf_name)
    _upsert_setting_no_commit(conn, VAULT_KDF_PARAMS_KEY, kdf_params)
    _upsert_setting_no_commit(conn, VAULT_VERIFIER_KEY, verifier)
    _upsert_setting_no_commit(conn, VAULT_WRAPPED_DEK_PWD_KEY, wrapped_pwd)
    if reset_backoff:
        _upsert_setting_no_commit(conn, VAULT_FAILED_ATTEMPTS_KEY, "0")
        _upsert_setting_no_commit(conn, VAULT_LOCKED_UNTIL_KEY, "0")


class VaultManager:
    """
    Gestionnaire du coffre-fort local MAGECO (Option B + Code de secours par Key Wrapping).
    - Une clé interne aléatoire 256 bits (`DEK`) chiffre les secrets dans `mageco.db`.
    - Cette `DEK` est protégée par deux enveloppes indépendantes `AES-256-GCM` :
      1) Enveloppe Mot de passe maître (`PBKDF2-HMAC-SHA256`) pour l'ouverture quotidienne.
      2) Enveloppe Code de secours (`PBKDF2-HMAC-SHA256`) permettant de réinitialiser un mot de passe
         oublié sans perdre ni la clé `.pem` ni les connexions bancaires.
    - En mémoire vive, seule la `DEK` est conservée dans un `bytearray` écrasé à la fermeture.
    """

    _lock = threading.RLock()
    _key_buf: bytearray | None = None

    @classmethod
    def get_kdf_algorithm(cls, conn: sqlite3.Connection) -> str:
        """Retourne l'algorithme KDF actif du mot de passe maître (`argon2id` ou `pbkdf2`)."""
        try:
            kdf = (_get_setting(conn, VAULT_KDF_KEY) or KDF_PBKDF2).strip().lower()
            return kdf if kdf in (KDF_ARGON2ID, KDF_PBKDF2) else KDF_PBKDF2
        except sqlite3.OperationalError:
            return KDF_PBKDF2

    @classmethod
    def get_kdf_label(cls, conn: sqlite3.Connection) -> str:
        """Retourne un libellé lisible de l'algorithme KDF actif."""
        return "Argon2id" if cls.get_kdf_algorithm(conn) == KDF_ARGON2ID else "PBKDF2-HMAC-SHA256"

    @classmethod
    def is_initialized(cls, conn: sqlite3.Connection) -> bool:
        """Vérifie si un mot de passe maître a déjà été configuré dans `mageco.db`."""
        try:
            salt = _get_setting(conn, VAULT_SALT_KEY)
            verifier = _get_setting(conn, VAULT_VERIFIER_KEY)
            return bool(salt and verifier)
        except sqlite3.OperationalError:
            return False

    @classmethod
    def has_recovery_key(cls, conn: sqlite3.Connection) -> bool:
        """Indique si une enveloppe de récupération par code de secours est configurée."""
        try:
            rec_salt = _get_setting(conn, VAULT_RECOVERY_SALT_KEY)
            rec_wrap = _get_setting(conn, VAULT_WRAPPED_DEK_RECOVERY_KEY)
            return bool(rec_salt and rec_wrap)
        except sqlite3.OperationalError:
            return False

    @classmethod
    def is_unlocked(cls) -> bool:
        """Indique si la clé de chiffrement est actuellement disponible en RAM."""
        with cls._lock:
            return cls._key_buf is not None and len(cls._key_buf) == 32

    @classmethod
    def lock(cls) -> None:
        """Écrase la clé AES-256 en mémoire vive et verrouille le coffre."""
        with cls._lock:
            _zero_bytearray(cls._key_buf)
            cls._key_buf = None

    @classmethod
    def encrypt_text(cls, plaintext: str) -> str:
        """Chiffre `plaintext` avec la clé en mémoire. Lève `PermissionError` si verrouillé."""
        if is_encrypted_value(plaintext):
            return plaintext
        with cls._lock:
            if cls._key_buf is None:
                raise PermissionError(
                    "Le coffre-fort MAGECO est verrouillé. Veuillez saisir votre mot de passe maître."
                )
            return _encrypt_with_key(cls._key_buf, plaintext)

    @classmethod
    def decrypt_text(cls, ciphertext: str, *, require_encrypted: bool = False) -> str:
        """Déchiffre `ciphertext` avec la clé en mémoire. Lève `PermissionError` si verrouillé."""
        if not is_encrypted_value(ciphertext):
            if require_encrypted:
                raise ValueError(
                    "Secret non chiffré refusé en mode strict (préfixe 'enc:v1:' requis)."
                )
            return ciphertext
        with cls._lock:
            if cls._key_buf is None:
                raise PermissionError(
                    "Le coffre-fort MAGECO est verrouillé. Veuillez saisir votre mot de passe maître."
                )
            return _decrypt_with_key(
                cls._key_buf, ciphertext, require_encrypted=require_encrypted
            )

    @classmethod
    def initialize_vault(
        cls,
        conn: sqlite3.Connection,
        password: str,
        iterations: int | None = None,
    ) -> str:
        """
        Initialise le coffre-fort (Argon2id par défaut, ou PBKDF2 si `iterations` est fourni),
        migre les secrets existants en clair vers AES-256-GCM, déverrouille la session en RAM
        et retourne le **Code de secours** unique à conserver.
        """
        validate_master_password(password, "Le mot de passe maître")
        if cls.is_initialized(conn):
            raise RuntimeError(
                "Un mot de passe maître est déjà configuré sur cette base. Utilisez la fonction de modification."
            )

        kdf_name, iter_str, kdf_params = _resolve_target_kdf(iterations)
        dek = bytearray(os.urandom(32))
        dek_to_wipe: bytearray | None = dek
        pwd_salt = os.urandom(16)
        rec_salt = os.urandom(16)
        recovery_code = generate_recovery_key()
        norm_rec = normalize_recovery_key(recovery_code)

        kek_pwd = _derive_key_with_spec(
            password, pwd_salt, kdf_name, iterations=iterations, params_str=kdf_params
        )
        kek_rec = _derive_key_with_spec(
            norm_rec, rec_salt, kdf_name, iterations=iterations, params_str=kdf_params
        )
        try:
            verifier = _encrypt_with_key(kek_pwd, _VERIFIER_PLAINTEXT)
            wrapped_pwd = _wrap_dek(kek_pwd, dek, _AAD_DEK_PWD)
            wrapped_rec = _wrap_dek(kek_rec, dek, _AAD_DEK_REC)

            with _savepoint(conn, "vault_init"):
                _persist_password_envelope_no_commit(
                    conn,
                    pwd_salt,
                    iter_str,
                    kdf_name,
                    kdf_params,
                    verifier,
                    wrapped_pwd,
                    reset_backoff=True,
                )
                _upsert_setting_no_commit(
                    conn, VAULT_RECOVERY_SALT_KEY, base64.urlsafe_b64encode(rec_salt).decode("ascii")
                )
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_ITERATIONS_KEY, iter_str)
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_KDF_KEY, kdf_name)
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_KDF_PARAMS_KEY, kdf_params)
                _upsert_setting_no_commit(conn, VAULT_WRAPPED_DEK_RECOVERY_KEY, wrapped_rec)
                cls._migrate_plaintext_secrets_no_commit(conn, dek)

            with cls._lock:
                _zero_bytearray(cls._key_buf)
                cls._key_buf = dek
                dek_to_wipe = None
            return recovery_code
        finally:
            _zero_bytearray(dek_to_wipe)
            _zero_bytearray(kek_pwd)
            _zero_bytearray(kek_rec)

    @classmethod
    def _unlock_dek_with_password(
        cls, conn: sqlite3.Connection, password: str
    ) -> bytearray | None:
        """Vérifie `password` et retourne une copie `bytearray` de la `DEK` (ou `None` si invalide)."""
        if not password or not cls.is_initialized(conn):
            return None

        salt_b64 = _get_setting(conn, VAULT_SALT_KEY)
        iter_str = _get_setting(conn, VAULT_ITERATIONS_KEY)
        kdf_name = (_get_setting(conn, VAULT_KDF_KEY) or KDF_PBKDF2).strip().lower()
        kdf_params = _get_setting(conn, VAULT_KDF_PARAMS_KEY)
        verifier = _get_setting(conn, VAULT_VERIFIER_KEY)
        wrapped_pwd = _get_setting(conn, VAULT_WRAPPED_DEK_PWD_KEY)
        if not salt_b64 or not verifier:
            return None

        try:
            salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
            iterations = int(iter_str) if iter_str else DEFAULT_PBKDF2_ITERATIONS
            kek_pwd = _derive_key_with_spec(
                password, salt, kdf_name, iterations=iterations, params_str=kdf_params
            )
        except (ValueError, binascii.Error):
            return None

        try:
            check = _decrypt_with_key(kek_pwd, verifier)
            if check != _VERIFIER_PLAINTEXT:
                return None

            if wrapped_pwd:
                return _unwrap_dek(kek_pwd, wrapped_pwd, _AAD_DEK_PWD)

            # Rétrocompatibilité transparente : ancienne base sans enveloppe DEK
            dek = bytearray(kek_pwd)
            try:
                with _savepoint(conn, "vault_upgrade_dek"):
                    _upsert_setting_no_commit(
                        conn, VAULT_WRAPPED_DEK_PWD_KEY, _wrap_dek(kek_pwd, dek, _AAD_DEK_PWD)
                    )
            except Exception:
                pass
            return dek
        except ValueError:
            return None
        finally:
            _zero_bytearray(kek_pwd)

    @classmethod
    def get_backoff_state(cls, conn: sqlite3.Connection) -> tuple[int, float]:
        """
        Retourne `(failed_attempts, remaining_seconds)` persistés en base SQLite.
        Si l'horloge système recule brutalement, `remaining_seconds` est borné à `MAX_BACKOFF_SECONDS`.
        """
        raw_attempts = _get_setting(conn, VAULT_FAILED_ATTEMPTS_KEY)
        raw_until = _get_setting(conn, VAULT_LOCKED_UNTIL_KEY)
        try:
            attempts = max(0, int(raw_attempts)) if raw_attempts else 0
        except ValueError:
            attempts = 0
        try:
            locked_until = float(raw_until) if raw_until else 0.0
        except ValueError:
            locked_until = 0.0

        remaining = max(0.0, locked_until - _now())
        if remaining > MAX_BACKOFF_SECONDS:
            remaining = float(MAX_BACKOFF_SECONDS)
        return attempts, remaining

    @classmethod
    def record_failed_attempt(cls, conn: sqlite3.Connection) -> tuple[int, int]:
        """Incrémente le compteur d'échecs, calcule et persiste le délai progressif correspondant."""
        attempts, _ = cls.get_backoff_state(conn)
        new_attempts = attempts + 1
        delay = compute_backoff_seconds(new_attempts)
        locked_until = (_now() + delay) if delay > 0 else 0.0

        with _savepoint(conn, "vault_record_fail"):
            _upsert_setting_no_commit(conn, VAULT_FAILED_ATTEMPTS_KEY, str(new_attempts))
            _upsert_setting_no_commit(conn, VAULT_LOCKED_UNTIL_KEY, f"{locked_until:.3f}")
        return new_attempts, delay

    @classmethod
    def _upgrade_password_kdf_to_argon2id_no_commit(
        cls, conn: sqlite3.Connection, password: str, dek: bytearray
    ) -> bool:
        """Migre silencieusement l'enveloppe mot de passe PBKDF2 vers Argon2id sans changer la DEK."""
        if cls.get_kdf_algorithm(conn) == KDF_ARGON2ID:
            return False

        kdf_name, iter_str, kdf_params = _resolve_target_kdf(None)
        new_salt = os.urandom(16)
        new_kek = _derive_key_with_spec(
            password, new_salt, kdf_name, params_str=kdf_params
        )
        try:
            new_verifier = _encrypt_with_key(new_kek, _VERIFIER_PLAINTEXT)
            new_wrapped = _wrap_dek(new_kek, dek, _AAD_DEK_PWD)
            _persist_password_envelope_no_commit(
                conn, new_salt, iter_str, kdf_name, kdf_params, new_verifier, new_wrapped
            )
            return True
        finally:
            _zero_bytearray(new_kek)

    @classmethod
    def unlock(
        cls,
        conn: sqlite3.Connection,
        password: str,
        *,
        respect_backoff: bool = True,
        upgrade_kdf: bool = True,
    ) -> bool:
        """
        Tente de déverrouiller le coffre avec `password`.
        Applique un délai progressif persisté en base après échecs consécutifs (`VaultLockoutError`).
        Si la base utilise encore PBKDF2 et `upgrade_kdf=True`, migre automatiquement l'enveloppe vers Argon2id.
        Retourne `True` et charge la `DEK` en RAM si le mot de passe est exact, `False` sinon.
        """
        if respect_backoff and cls.is_initialized(conn):
            attempts, remaining = cls.get_backoff_state(conn)
            if remaining > 0.0:
                raise VaultLockoutError(remaining, attempts)

        dek = cls._unlock_dek_with_password(conn, password)
        if dek is None:
            if respect_backoff and cls.is_initialized(conn):
                cls.record_failed_attempt(conn)
            return False

        try:
            try:
                with _savepoint(conn, "vault_unlock_migrate"):
                    cls._migrate_plaintext_secrets_no_commit(conn, dek)
                    if upgrade_kdf:
                        cls._upgrade_password_kdf_to_argon2id_no_commit(conn, password, dek)
                    _upsert_setting_no_commit(conn, VAULT_FAILED_ATTEMPTS_KEY, "0")
                    _upsert_setting_no_commit(conn, VAULT_LOCKED_UNTIL_KEY, "0")
            except Exception:
                pass

            with cls._lock:
                _zero_bytearray(cls._key_buf)
                cls._key_buf = dek
                dek = None
            return True
        finally:
            _zero_bytearray(dek)

    @classmethod
    def recover_with_recovery_key(
        cls,
        conn: sqlite3.Connection,
        recovery_key: str,
        new_password: str,
        iterations: int | None = None,
        *,
        respect_backoff: bool = True,
    ) -> None:
        """
        Réinitialise un mot de passe maître oublié à l'aide du **Code de secours**.
        Déchiffre l'enveloppe de secours de la `DEK`, ré-enveloppe la `DEK` sous `new_password`
        sans perdre aucun secret (`.pem` et sessions bancaires préservés), et déverrouille la RAM.
        """
        if respect_backoff and cls.is_initialized(conn):
            attempts, remaining = cls.get_backoff_state(conn)
            if remaining > 0.0:
                raise VaultLockoutError(remaining, attempts)

        validate_master_password(new_password, "Le nouveau mot de passe maître")
        norm_rec = normalize_recovery_key(recovery_key)
        if len(norm_rec) < 16:
            if respect_backoff and cls.is_initialized(conn):
                cls.record_failed_attempt(conn)
            raise ValueError("Code de secours invalide ou incomplet.")
        if not cls.has_recovery_key(conn):
            raise RuntimeError("Aucun code de secours n'est enregistré pour cette base.")

        rec_salt_b64 = _get_setting(conn, VAULT_RECOVERY_SALT_KEY)
        rec_iter_str = _get_setting(conn, VAULT_RECOVERY_ITERATIONS_KEY)
        rec_kdf = (_get_setting(conn, VAULT_RECOVERY_KDF_KEY) or KDF_PBKDF2).strip().lower()
        rec_kdf_params = _get_setting(conn, VAULT_RECOVERY_KDF_PARAMS_KEY)
        wrapped_rec = _get_setting(conn, VAULT_WRAPPED_DEK_RECOVERY_KEY)
        if not rec_salt_b64 or not wrapped_rec:
            raise RuntimeError("Métadonnées de récupération incomplètes.")

        try:
            rec_salt = base64.urlsafe_b64decode(rec_salt_b64.encode("ascii"))
            rec_iterations = int(rec_iter_str) if rec_iter_str else DEFAULT_PBKDF2_ITERATIONS
            kek_rec = _derive_key_with_spec(
                norm_rec,
                rec_salt,
                rec_kdf,
                iterations=rec_iterations,
                params_str=rec_kdf_params,
            )
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Métadonnées de récupération corrompues.") from exc

        dek: bytearray | None = None
        new_kek_pwd: bytearray | None = None
        try:
            try:
                dek = _unwrap_dek(kek_rec, wrapped_rec, _AAD_DEK_REC)
            except ValueError as exc:
                if respect_backoff and cls.is_initialized(conn):
                    cls.record_failed_attempt(conn)
                raise ValueError("Code de secours incorrect.") from exc

            kdf_name, iter_str, kdf_params = _resolve_target_kdf(iterations)
            new_pwd_salt = os.urandom(16)
            new_kek_pwd = _derive_key_with_spec(
                new_password,
                new_pwd_salt,
                kdf_name,
                iterations=iterations,
                params_str=kdf_params,
            )
            new_verifier = _encrypt_with_key(new_kek_pwd, _VERIFIER_PLAINTEXT)
            new_wrapped_pwd = _wrap_dek(new_kek_pwd, dek, _AAD_DEK_PWD)

            with _savepoint(conn, "vault_recover_pwd"):
                _persist_password_envelope_no_commit(
                    conn,
                    new_pwd_salt,
                    iter_str,
                    kdf_name,
                    kdf_params,
                    new_verifier,
                    new_wrapped_pwd,
                    reset_backoff=True,
                )

            with cls._lock:
                _zero_bytearray(cls._key_buf)
                cls._key_buf = dek
                dek = None
        finally:
            _zero_bytearray(kek_rec)
            _zero_bytearray(new_kek_pwd)
            _zero_bytearray(dek)

    @classmethod
    def regenerate_recovery_key(
        cls,
        conn: sqlite3.Connection,
        current_password: str,
        iterations: int | None = None,
        *,
        respect_backoff: bool = True,
    ) -> str:
        """
        Vérifie le mot de passe maître actuel (avec backoff anti-bruteforce), génère un nouveau Code de secours
        et invalide immédiatement le précédent.
        """
        if respect_backoff and cls.is_initialized(conn):
            attempts, remaining = cls.get_backoff_state(conn)
            if remaining > 0.0:
                raise VaultLockoutError(remaining, attempts)

        dek = cls._unlock_dek_with_password(conn, current_password)
        if dek is None:
            if respect_backoff and cls.is_initialized(conn):
                cls.record_failed_attempt(conn)
            raise ValueError("Le mot de passe maître actuel est incorrect.")

        kdf_name, iter_str, kdf_params = _resolve_target_kdf(iterations)
        rec_salt = os.urandom(16)
        new_code = generate_recovery_key()
        norm_rec = normalize_recovery_key(new_code)
        kek_rec = _derive_key_with_spec(
            norm_rec, rec_salt, kdf_name, iterations=iterations, params_str=kdf_params
        )
        try:
            wrapped_rec = _wrap_dek(kek_rec, dek, _AAD_DEK_REC)
            with _savepoint(conn, "vault_regen_rec"):
                _upsert_setting_no_commit(
                    conn, VAULT_RECOVERY_SALT_KEY, base64.urlsafe_b64encode(rec_salt).decode("ascii")
                )
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_ITERATIONS_KEY, iter_str)
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_KDF_KEY, kdf_name)
                _upsert_setting_no_commit(conn, VAULT_RECOVERY_KDF_PARAMS_KEY, kdf_params)
                _upsert_setting_no_commit(conn, VAULT_WRAPPED_DEK_RECOVERY_KEY, wrapped_rec)
                _upsert_setting_no_commit(conn, VAULT_FAILED_ATTEMPTS_KEY, "0")
                _upsert_setting_no_commit(conn, VAULT_LOCKED_UNTIL_KEY, "0")
            return new_code
        finally:
            _zero_bytearray(dek)
            _zero_bytearray(kek_rec)

    @classmethod
    def change_master_password(
        cls,
        conn: sqlite3.Connection,
        current_password: str,
        new_password: str,
        iterations: int | None = None,
        *,
        respect_backoff: bool = True,
    ) -> None:
        """
        Vérifie l'ancien mot de passe maître (avec backoff anti-bruteforce) et ré-enveloppe atomiquement
        la `DEK` sous `new_password` (Argon2id par défaut), tout en préservant l'enveloppe du code de secours.
        """
        validate_master_password(new_password, "Le nouveau mot de passe maître")
        if not cls.is_initialized(conn):
            raise RuntimeError("Aucun mot de passe maître n'est configuré sur cette base.")

        if respect_backoff:
            attempts, remaining = cls.get_backoff_state(conn)
            if remaining > 0.0:
                raise VaultLockoutError(remaining, attempts)

        dek = cls._unlock_dek_with_password(conn, current_password)
        if dek is None:
            if respect_backoff:
                cls.record_failed_attempt(conn)
            raise ValueError("Le mot de passe maître actuel est incorrect.")

        kdf_name, iter_str, kdf_params = _resolve_target_kdf(iterations)
        new_pwd_salt = os.urandom(16)
        new_kek_pwd: bytearray | None = None
        try:
            new_kek_pwd = _derive_key_with_spec(
                new_password,
                new_pwd_salt,
                kdf_name,
                iterations=iterations,
                params_str=kdf_params,
            )
            new_verifier = _encrypt_with_key(new_kek_pwd, _VERIFIER_PLAINTEXT)
            new_wrapped_pwd = _wrap_dek(new_kek_pwd, dek, _AAD_DEK_PWD)

            with _savepoint(conn, "vault_rotate"):
                _persist_password_envelope_no_commit(
                    conn,
                    new_pwd_salt,
                    iter_str,
                    kdf_name,
                    kdf_params,
                    new_verifier,
                    new_wrapped_pwd,
                    reset_backoff=True,
                )

            with cls._lock:
                _zero_bytearray(cls._key_buf)
                cls._key_buf = dek
                dek = None
        finally:
            _zero_bytearray(dek)
            _zero_bytearray(new_kek_pwd)

    @classmethod
    def _migrate_plaintext_secrets_no_commit(
        cls, conn: sqlite3.Connection, key: bytes | bytearray
    ) -> bool:
        """Chiffre les éventuels secrets historiques en clair présents dans la base (RSA, banques, Cloud)."""
        changed = False

        # 1. Clé privée RSA Enable Banking dans app_settings
        existing_enc = _get_setting(conn, ENCRYPTED_EB_KEY_SETTING)
        raw_path = (_get_setting(conn, _LEGACY_EB_KEY_PATH_SETTING) or "").strip()
        if not existing_enc and raw_path and raw_path != ENCRYPTED_KEY_PLACEHOLDER:
            pem_content: str | None = None
            if "PRIVATE KEY" in raw_path or "\n" in raw_path:
                if "PRIVATE KEY" in raw_path:
                    pem_content = raw_path
            else:
                candidate_file = Path(raw_path)
                try:
                    if candidate_file.is_file():
                        pem_content = candidate_file.read_text(encoding="utf-8").strip()
                except OSError:
                    pem_content = None

            if pem_content:
                _upsert_setting_no_commit(
                    conn, ENCRYPTED_EB_KEY_SETTING, _encrypt_with_key(key, pem_content)
                )
                _upsert_setting_no_commit(
                    conn, _LEGACY_EB_KEY_PATH_SETTING, ENCRYPTED_KEY_PLACEHOLDER
                )
                changed = True

        # 2. Sessions et métadonnées bancaires dans bank_connections
        has_bank_table = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='bank_connections'"
            ).fetchone()
            is not None
        )
        if has_bank_table:
            rows = conn.execute(
                "SELECT id, session_id, accounts_metadata FROM bank_connections"
            ).fetchall()
            for r in rows:
                row_id = int(r[0])
                raw_sid = str(r[1] or "")
                raw_meta = str(r[2]) if r[2] is not None else None

                need_sid = bool(raw_sid) and not is_encrypted_value(raw_sid)
                need_meta = raw_meta is not None and not is_encrypted_value(raw_meta)
                if need_sid or need_meta:
                    enc_sid = _encrypt_with_key(key, raw_sid) if need_sid else raw_sid
                    enc_meta = (
                        _encrypt_with_key(key, raw_meta)
                        if (need_meta and raw_meta is not None)
                        else raw_meta
                    )
                    conn.execute(
                        "UPDATE bank_connections SET session_id = ?, accounts_metadata = ? WHERE id = ?",
                        (enc_sid, enc_meta, row_id),
                    )
                    changed = True

        # 3. Identifiants / jetons des sauvegardes Cloud distantes (app_settings['backup_cloud_configs'])
        raw_clouds = _get_setting(conn, _CLOUD_CONFIGS_SETTING_KEY)
        if raw_clouds:
            try:
                parsed_clouds = json.loads(raw_clouds)
            except (ValueError, TypeError):
                parsed_clouds = None
            if isinstance(parsed_clouds, dict):
                clouds_changed = False
                for cfg_dict in parsed_clouds.values():
                    if not isinstance(cfg_dict, dict):
                        continue
                    for field_name in _CLOUD_SECRET_FIELDS:
                        raw_val = cfg_dict.get(field_name)
                        if isinstance(raw_val, str) and raw_val and not is_encrypted_value(raw_val):
                            cfg_dict[field_name] = _encrypt_with_key(key, raw_val)
                            clouds_changed = True
                if clouds_changed:
                    _upsert_setting_no_commit(
                        conn,
                        _CLOUD_CONFIGS_SETTING_KEY,
                        json.dumps(parsed_clouds, ensure_ascii=False),
                    )
                    changed = True

        return changed
