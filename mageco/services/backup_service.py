"""Service de sauvegarde et restauration de la base SQLite MAGECO (Local + Clouds)."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, UTC
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import struct
import tempfile
from typing import Any
from collections.abc import Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.providers.cloud import (
    CLOUD_PROVIDERS_BY_ID,
    CLOUD_PROVIDERS_CATALOG,
    DEFAULT_CLOUD_SUBFOLDER,
    DEFAULT_OAUTH_REDIRECT_URL,
    CloudDestinationConfig,
    build_cloud_provider,
    is_backup_filename,
)
from mageco.utils.paths import ensure_secure_dir, get_backups_dir
from mageco.utils.security import restrict_path_permissions
from mageco.utils.vault import (
    DEFAULT_ARGON2_ITERATIONS,
    DEFAULT_ARGON2_LANES,
    DEFAULT_ARGON2_MEMORY_KIB,
    VAULT_SALT_KEY,
    VAULT_WRAPPED_DEK_PWD_KEY,
    VaultManager,
    is_encrypted_value,
    validate_argon2_params,
    validate_master_password,
)

try:
    from compression import zstd as _zstd  # Python 3.14+ stdlib
except ImportError:  # pragma: no cover
    _zstd = None

ZSTD_AVAILABLE: bool = _zstd is not None

BACKUP_MAGIC = b"MGBK1"
SQLITE_MAGIC = b"SQLite format 3\x00"
_REQUIRED_MAGECO_TABLES = frozenset({"accounts", "transactions", "app_settings"})

MAX_BACKUP_FILE_BYTES = 256 * 1024 * 1024  # 256 Mo max pour un fichier de sauvegarde
MAX_BACKUP_DECOMPRESSED_BYTES = 512 * 1024 * 1024  # 512 Mo max après décompression (anti-bombe)

SETTING_BACKUP_LOCAL_DIR = "backup_local_dir"
SETTING_BACKUP_COMPRESSION = "backup_compression"
SETTING_BACKUP_RETENTION = "backup_retention_count"
SETTING_BACKUP_ENCRYPT = "backup_encrypt_enabled"
SETTING_BACKUP_LAST_AT = "backup_last_at"
SETTING_BACKUP_CLOUDS = "backup_cloud_configs"

DEFAULT_RETENTION_COUNT = 10
DEFAULT_COMPRESSION = "zstd" if ZSTD_AVAILABLE else "gzip"


@dataclass
class BackupInfo:
    """Métadonnées d'un fichier de sauvegarde local."""

    filename: str
    path: Path
    size_bytes: int
    created_at: str
    compression: str  # "zstd" | "gzip" | "none"
    encrypted: bool
    sha256: str = ""


@dataclass
class BackupSettings:
    """Paramètres globaux de sauvegarde locale et Cloud."""

    local_dir: str = ""
    compression: str = DEFAULT_COMPRESSION
    retention_count: int = DEFAULT_RETENTION_COUNT
    encrypt_enabled: bool = False
    last_backup_at: str = ""
    clouds: dict[str, CloudDestinationConfig] = field(default_factory=dict)


@dataclass
class BackupSyncResult:
    """Résultat d'une opération complète de sauvegarde locale + synchronisation Cloud."""

    local_backup: BackupInfo
    cloud_results: dict[str, tuple[bool, str]] = field(default_factory=dict)
    pruned_local: int = 0


def format_file_size(size_bytes: int) -> str:
    """Formate une taille en octets de façon lisible (o, Ko, Mo, Go)."""
    val = float(max(0, size_bytes))
    for unit in ("o", "Ko", "Mo", "Go"):
        if val < 1024.0 or unit == "Go":
            if unit == "o":
                return f"{int(val)} o"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{size_bytes} o"


def _compress_bytes(raw: bytes, method: str) -> tuple[bytes, str]:
    algo = (method or DEFAULT_COMPRESSION).strip().lower()
    if algo == "zstd":
        if _zstd is not None:
            return _zstd.compress(raw), "zstd"
        return gzip.compress(raw, compresslevel=6), "gzip"
    if algo == "gzip":
        return gzip.compress(raw, compresslevel=6), "gzip"
    if algo == "none":
        return raw, "none"
    raise ValueError(f"Algorithme de compression inconnu : '{method}'.")


def _decompress_bytes(
    payload: bytes,
    method: str,
    *,
    max_bytes: int = MAX_BACKUP_DECOMPRESSED_BYTES,
) -> bytes:
    algo = (method or "none").strip().lower()
    if algo == "zstd":
        if _zstd is None:
            raise RuntimeError(
                "Décompression Zstandard (.zst) indisponible sur cette version de Python (Python 3.14+ requis)."
            )
        decompressor = _zstd.ZstdDecompressor()
        out = decompressor.decompress(payload, max_length=max_bytes + 1)
        if len(out) > max_bytes or not decompressor.eof:
            raise ValueError(
                "Sauvegarde refusée : taille décompressée supérieure à la limite autorisée (protection anti-bombe)."
            )
        return out
    if algo == "gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as gz:
            out = gz.read(max_bytes + 1)
        if len(out) > max_bytes:
            raise ValueError(
                "Sauvegarde refusée : taille décompressée supérieure à la limite autorisée (protection anti-bombe)."
            )
        return out
    if algo == "none":
        if len(payload) > max_bytes:
            raise ValueError(
                "Sauvegarde refusée : taille supérieure à la limite autorisée."
            )
        return payload
    raise ValueError(f"Format de compression inconnu : '{method}'.")


def _encrypt_backup_payload(
    payload: bytes,
    password: str,
    *,
    compression: str,
    raw_sha256: str,
    argon2_iterations: int = DEFAULT_ARGON2_ITERATIONS,
    argon2_memory_kib: int = DEFAULT_ARGON2_MEMORY_KIB,
    argon2_lanes: int = DEFAULT_ARGON2_LANES,
) -> bytes:
    """Enveloppe chiffrée autonome `MGBK1` (Argon2id + AES-256-GCM avec en-tête authentifié AAD)."""
    validate_master_password(password, "Le mot de passe de chiffrement de sauvegarde")
    validate_argon2_params(int(argon2_iterations), int(argon2_memory_kib), int(argon2_lanes))

    salt = os.urandom(16)
    nonce = os.urandom(12)
    header_obj = {
        "v": 1,
        "kdf": "argon2id",
        "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
        "t": int(argon2_iterations),
        "m": int(argon2_memory_kib),
        "p": int(argon2_lanes),
        "compression": compression,
        "sha256": raw_sha256,
    }
    header_bytes = json.dumps(header_obj, separators=(",", ":"), sort_keys=True).encode("utf-8")

    kdf = Argon2id(
        salt=salt,
        length=32,
        iterations=int(argon2_iterations),
        lanes=int(argon2_lanes),
        memory_cost=int(argon2_memory_kib),
    )
    key = bytearray(kdf.derive(password.encode("utf-8")))
    try:
        ciphertext = AESGCM(bytes(key)).encrypt(nonce, payload, header_bytes)
    finally:
        for i in range(len(key)):
            key[i] = 0

    return BACKUP_MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes + nonce + ciphertext


def inspect_backup_file(path: Path) -> dict[str, Any]:
    """Inspecte un fichier de sauvegarde (chiffré ou non) sans modifier ni déchiffrer son contenu."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Fichier de sauvegarde introuvable : {p}")
    st = p.stat()
    with p.open("rb") as fh:
        magic = fh.read(16)
        if magic.startswith(BACKUP_MAGIC):
            fh.seek(len(BACKUP_MAGIC))
            raw_len = fh.read(4)
            if len(raw_len) < 4:
                raise ValueError("En-tête de sauvegarde chiffrée corrompu.")
            hdr_len = struct.unpack(">I", raw_len)[0]
            if hdr_len <= 0 or hdr_len > 65536:
                raise ValueError("Taille d'en-tête de sauvegarde invalide.")
            hdr = json.loads(fh.read(hdr_len).decode("utf-8"))
            return {
                "filename": p.name,
                "size_bytes": st.st_size,
                "encrypted": True,
                "compression": hdr.get("compression", "none"),
                "kdf": hdr.get("kdf", "argon2id"),
                "sha256": hdr.get("sha256", ""),
            }

    lower = p.name.lower()
    if lower.endswith(".zst") or magic.startswith(b"\x28\xb5\x2f\xfd"):
        comp = "zstd"
    elif lower.endswith(".gz") or magic.startswith(b"\x1f\x8b"):
        comp = "gzip"
    else:
        comp = "none"
    return {
        "filename": p.name,
        "size_bytes": st.st_size,
        "encrypted": False,
        "compression": comp,
        "kdf": None,
        "sha256": "",
    }


def _decrypt_backup_bytes(blob: bytes, password: str) -> tuple[bytes, str, str]:
    """Déchiffre un conteneur `MGBK1` et retourne `(payload_compressé, compression, expected_sha256)`."""
    if not blob.startswith(BACKUP_MAGIC):
        raise ValueError("Format de sauvegarde chiffrée non reconnu.")
    if not password:
        raise ValueError("Cette sauvegarde est chiffrée : un mot de passe est requis.")

    offset = len(BACKUP_MAGIC)
    if len(blob) < offset + 4:
        raise ValueError("Fichier de sauvegarde chiffrée tronqué.")
    hdr_len = struct.unpack(">I", blob[offset : offset + 4])[0]
    offset += 4
    if hdr_len <= 0 or hdr_len > 65536 or len(blob) < offset + hdr_len + 12 + 16:
        raise ValueError("En-tête de sauvegarde chiffrée invalide ou tronqué.")

    header_bytes = blob[offset : offset + hdr_len]
    offset += hdr_len
    nonce = blob[offset : offset + 12]
    ciphertext = blob[offset + 12 :]

    hdr = json.loads(header_bytes.decode("utf-8"))
    salt = base64.urlsafe_b64decode(hdr["salt"].encode("ascii"))
    t = int(hdr.get("t", DEFAULT_ARGON2_ITERATIONS))
    m = int(hdr.get("m", DEFAULT_ARGON2_MEMORY_KIB))
    p = int(hdr.get("p", DEFAULT_ARGON2_LANES))
    validate_argon2_params(t, m, p, salt_len=len(salt))

    kdf = Argon2id(salt=salt, length=32, iterations=t, lanes=p, memory_cost=m)
    key = bytearray(kdf.derive(password.encode("utf-8")))
    try:
        payload = AESGCM(bytes(key)).decrypt(nonce, ciphertext, header_bytes)
    except InvalidTag as exc:
        raise ValueError(
            "Échec de déchiffrement : mot de passe incorrect ou fichier de sauvegarde altéré."
        ) from exc
    finally:
        for i in range(len(key)):
            key[i] = 0

    return payload, str(hdr.get("compression", "none")), str(hdr.get("sha256", ""))


class BackupService:
    """Service orchestrant les sauvegardes locales, le chiffrement E2E et la synchronisation Cloud."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.settings_repo = SettingsRepository(conn)

    # ------------------------------------------------------------------
    # Configuration & persistance sécurisée
    # ------------------------------------------------------------------

    def get_local_backup_dir(self) -> Path:
        raw = (self.settings_repo.get(SETTING_BACKUP_LOCAL_DIR) or "").strip()
        return Path(raw) if raw else get_backups_dir()

    def _decrypt_cloud_secret(self, stored: str) -> str:
        if not stored:
            return ""
        if is_encrypted_value(stored):
            if VaultManager.is_unlocked():
                return VaultManager.decrypt_text(stored)
            return ""
        return stored

    def _encrypt_cloud_secret(self, raw_secret: str) -> str:
        secret = raw_secret or ""
        if not secret:
            return ""
        if is_encrypted_value(secret):
            return secret
        if VaultManager.is_unlocked():
            return VaultManager.encrypt_text(secret)
        if VaultManager.is_initialized(self.conn):
            raise PermissionError(
                "Le coffre-fort MAGECO doit être déverrouillé pour enregistrer des identifiants Cloud."
            )
        return secret

    def get_settings(self) -> BackupSettings:
        local_dir = (self.settings_repo.get(SETTING_BACKUP_LOCAL_DIR) or "").strip()
        compression = (self.settings_repo.get(SETTING_BACKUP_COMPRESSION) or DEFAULT_COMPRESSION).strip().lower()
        if compression not in ("zstd", "gzip", "none"):
            compression = DEFAULT_COMPRESSION
        if compression == "zstd" and not ZSTD_AVAILABLE:
            compression = "gzip"

        raw_ret = self.settings_repo.get(SETTING_BACKUP_RETENTION)
        try:
            retention = max(1, min(200, int(raw_ret))) if raw_ret else DEFAULT_RETENTION_COUNT
        except ValueError:
            retention = DEFAULT_RETENTION_COUNT

        encrypt_enabled = (self.settings_repo.get(SETTING_BACKUP_ENCRYPT) or "0") == "1"
        last_at = (self.settings_repo.get(SETTING_BACKUP_LAST_AT) or "").strip()

        clouds: dict[str, CloudDestinationConfig] = {}
        raw_clouds = self.settings_repo.get(SETTING_BACKUP_CLOUDS)
        if raw_clouds:
            try:
                parsed = json.loads(raw_clouds)
                if isinstance(parsed, dict):
                    for pid, item in parsed.items():
                        if pid not in CLOUD_PROVIDERS_BY_ID or not isinstance(item, dict):
                            continue
                        spec = CLOUD_PROVIDERS_BY_ID[pid]
                        proto = str(item.get("protocol") or spec.default_protocol).strip().lower()
                        if proto not in spec.protocols:
                            proto = spec.default_protocol
                        clouds[pid] = CloudDestinationConfig(
                            provider_id=pid,
                            enabled=bool(item.get("enabled", False)),
                            protocol=proto,
                            region=str(item.get("region", spec.default_region)),
                            endpoint_url=str(item.get("endpoint_url", spec.default_endpoint)),
                            bucket=str(item.get("bucket", "")),
                            remote_folder=str(item.get("remote_folder", DEFAULT_CLOUD_SUBFOLDER)),
                            username=str(item.get("username", "")),
                            client_id=str(item.get("client_id", "")),
                            client_secret=self._decrypt_cloud_secret(str(item.get("client_secret", ""))),
                            secret=self._decrypt_cloud_secret(str(item.get("secret", ""))),
                            refresh_token=self._decrypt_cloud_secret(str(item.get("refresh_token", ""))),
                            redirect_url=str(item.get("redirect_url", DEFAULT_OAUTH_REDIRECT_URL)),
                        )
            except Exception:
                clouds = {}

        # Compléter le catalogue avec des configurations distantes par défaut non activées
        for spec in CLOUD_PROVIDERS_CATALOG:
            if spec.id not in clouds:
                clouds[spec.id] = CloudDestinationConfig(
                    provider_id=spec.id,
                    enabled=False,
                    protocol=spec.default_protocol,
                    region=spec.default_region,
                    endpoint_url=spec.default_endpoint,
                    remote_folder=DEFAULT_CLOUD_SUBFOLDER,
                    redirect_url=DEFAULT_OAUTH_REDIRECT_URL,
                )

        return BackupSettings(
            local_dir=local_dir,
            compression=compression,
            retention_count=retention,
            encrypt_enabled=encrypt_enabled,
            last_backup_at=last_at,
            clouds=clouds,
        )

    def save_settings(self, settings: BackupSettings) -> None:
        comp = settings.compression.strip().lower()
        if comp not in ("zstd", "gzip", "none"):
            raise ValueError(f"Compression invalide : '{settings.compression}'.")
        retention = max(1, min(200, int(settings.retention_count)))

        self.settings_repo.set(SETTING_BACKUP_LOCAL_DIR, settings.local_dir.strip())
        self.settings_repo.set(SETTING_BACKUP_COMPRESSION, comp)
        self.settings_repo.set(SETTING_BACKUP_RETENTION, str(retention))
        self.settings_repo.set(SETTING_BACKUP_ENCRYPT, "1" if settings.encrypt_enabled else "0")

        serialized_clouds: dict[str, dict[str, Any]] = {}
        for pid, cfg in settings.clouds.items():
            if pid not in CLOUD_PROVIDERS_BY_ID:
                continue
            spec = CLOUD_PROVIDERS_BY_ID[pid]
            proto = (cfg.protocol or spec.default_protocol).strip().lower()
            if proto not in spec.protocols:
                proto = spec.default_protocol
            serialized_clouds[pid] = {
                "enabled": bool(cfg.enabled),
                "protocol": proto,
                "region": (cfg.region or spec.default_region).strip(),
                "endpoint_url": (cfg.endpoint_url or "").strip(),
                "bucket": (cfg.bucket or "").strip(),
                "remote_folder": (cfg.remote_folder or DEFAULT_CLOUD_SUBFOLDER).strip(),
                "username": (cfg.username or "").strip(),
                "client_id": (cfg.client_id or "").strip(),
                "client_secret": self._encrypt_cloud_secret(cfg.client_secret),
                "secret": self._encrypt_cloud_secret(cfg.secret),
                "refresh_token": self._encrypt_cloud_secret(cfg.refresh_token),
                "redirect_url": (cfg.redirect_url or DEFAULT_OAUTH_REDIRECT_URL).strip(),
            }
        self.settings_repo.set(
            SETTING_BACKUP_CLOUDS, json.dumps(serialized_clouds, ensure_ascii=False)
        )

    def save_cloud_config(self, config: CloudDestinationConfig) -> None:
        settings = self.get_settings()
        settings.clouds[config.provider_id] = config
        self.save_settings(settings)

    def _make_provider(self, config: CloudDestinationConfig):
        """Construit le client Cloud distant avec persistance automatique des jetons OAuth2 renouvelés."""
        def _persist_refreshed(new_access: str, new_refresh: str) -> None:
            try:
                config.secret = new_access
                config.refresh_token = new_refresh
                self.save_cloud_config(config)
            except Exception:
                pass

        return build_cloud_provider(config, on_token_refreshed=_persist_refreshed)

    # ------------------------------------------------------------------
    # Sauvegarde locale (SQLite Online Backup API + zstd/gzip + AES-GCM)
    # ------------------------------------------------------------------

    def _snapshot_sqlite_bytes(self) -> bytes:
        """Crée un instantané SQLite atomique (compatible WAL et ':memory:') et vérifie son intégrité."""
        with tempfile.TemporaryDirectory(prefix="mageco_snap_") as tmp_dir:
            restrict_path_permissions(Path(tmp_dir), is_dir=True)
            snap_path = Path(tmp_dir) / "snapshot.db"
            dest_conn = sqlite3.connect(str(snap_path))
            try:
                self.conn.backup(dest_conn)
                check_row = dest_conn.execute("PRAGMA integrity_check").fetchone()
                if not check_row or str(check_row[0]).lower() != "ok":
                    raise RuntimeError(
                        f"Contrôle d'intégrité SQLite échoué sur le cliché : {check_row}"
                    )
            finally:
                dest_conn.close()
            return snap_path.read_bytes()

    def create_local_backup(
        self,
        target_dir: Path | str | None = None,
        *,
        compression: str | None = None,
        encrypt_password: str | None = None,
        prefix: str = "mageco_backup",
        apply_retention: bool = True,
        argon2_iterations: int = DEFAULT_ARGON2_ITERATIONS,
        argon2_memory_kib: int = DEFAULT_ARGON2_MEMORY_KIB,
        argon2_lanes: int = DEFAULT_ARGON2_LANES,
    ) -> BackupInfo:
        """Crée une sauvegarde locale atomique, vérifiée, compressée et optionnellement chiffrée."""
        settings = self.get_settings()
        out_dir = Path(target_dir) if target_dir else self.get_local_backup_dir()
        ensure_secure_dir(out_dir)

        raw_db = self._snapshot_sqlite_bytes()
        raw_sha256 = hashlib.sha256(raw_db).hexdigest()

        comp_algo = (compression or settings.compression or DEFAULT_COMPRESSION).strip().lower()
        payload, actual_comp = _compress_bytes(raw_db, comp_algo)

        now = datetime.now(tz=UTC)
        stamp = now.strftime("%Y%m%d_%H%M%S")
        encrypted = bool(encrypt_password)

        if encrypted:
            final_bytes = _encrypt_backup_payload(
                payload,
                encrypt_password or "",
                compression=actual_comp,
                raw_sha256=raw_sha256,
                argon2_iterations=argon2_iterations,
                argon2_memory_kib=argon2_memory_kib,
                argon2_lanes=argon2_lanes,
            )
            ext = ".mageco.bak"
        else:
            final_bytes = payload
            ext = ".db.zst" if actual_comp == "zstd" else (".db.gz" if actual_comp == "gzip" else ".db")

        filename = f"{prefix}_{stamp}{ext}"
        dest_path = out_dir / filename
        counter = 1
        while dest_path.exists():
            filename = f"{prefix}_{stamp}_{counter}{ext}"
            dest_path = out_dir / filename
            counter += 1

        tmp_path = out_dir / f".{filename}.tmp"
        tmp_path.write_bytes(final_bytes)
        tmp_path.replace(dest_path)
        restrict_path_permissions(dest_path, is_dir=False)

        if prefix == "mageco_backup":
            self.settings_repo.set(SETTING_BACKUP_LAST_AT, now.isoformat())
            if apply_retention:
                self.prune_local_backups(out_dir, keep_last=settings.retention_count)

        return BackupInfo(
            filename=filename,
            path=dest_path,
            size_bytes=dest_path.stat().st_size,
            created_at=now.isoformat(),
            compression=actual_comp,
            encrypted=encrypted,
            sha256=raw_sha256,
        )

    def list_local_backups(self, directory: Path | str | None = None) -> list[BackupInfo]:
        """Liste les sauvegardes locales triées de la plus récente à la plus ancienne."""
        target = Path(directory) if directory else self.get_local_backup_dir()
        if not target.is_dir():
            return []

        items: list[BackupInfo] = []
        for f in target.iterdir():
            if not f.is_file() or f.name.startswith(".") or not is_backup_filename(f.name):
                continue
            try:
                meta = inspect_backup_file(f)
                st = f.stat()
                items.append(
                    BackupInfo(
                        filename=f.name,
                        path=f,
                        size_bytes=st.st_size,
                        created_at=datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
                        compression=meta["compression"],
                        encrypted=bool(meta["encrypted"]),
                        sha256=meta.get("sha256", ""),
                    )
                )
            except Exception:
                continue

        items.sort(key=lambda b: (b.created_at, b.filename), reverse=True)
        return items

    def prune_local_backups(
        self, directory: Path | str | None = None, *, keep_last: int = DEFAULT_RETENTION_COUNT
    ) -> int:
        """Supprime les anciennes sauvegardes régulières (`mageco_backup_*`) au-delà de `keep_last`."""
        if keep_last <= 0:
            return 0
        backups = [
            b for b in self.list_local_backups(directory) if b.filename.startswith("mageco_backup_")
        ]
        if len(backups) <= keep_last:
            return 0
        removed = 0
        for old in backups[keep_last:]:
            try:
                old.path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                continue
        return removed

    def delete_local_backup(self, backup_path: Path | str) -> bool:
        p = Path(backup_path)
        if p.is_file():
            p.unlink()
            return True
        return False

    # ------------------------------------------------------------------
    # Synchronisation & opérations Cloud
    # ------------------------------------------------------------------

    def create_backup_and_sync_clouds(
        self,
        *,
        cloud_ids: list[str] | None = None,
        encrypt_password: str | None = None,
        compression: str | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> BackupSyncResult:
        """Crée une sauvegarde locale puis l'envoie vers tous les serveurs Cloud distants actifs."""
        settings = self.get_settings()
        if on_progress:
            on_progress("Création de l'instantané SQLite local...")

        local_info = self.create_local_backup(
            compression=compression or settings.compression,
            encrypt_password=encrypt_password,
            apply_retention=False,
        )
        pruned = self.prune_local_backups(keep_last=settings.retention_count)

        if cloud_ids is None:
            target_configs = [cfg for cfg in settings.clouds.values() if cfg.enabled]
        else:
            target_configs = [
                settings.clouds[cid] for cid in cloud_ids if cid in settings.clouds
            ]

        cloud_results: dict[str, tuple[bool, str]] = {}
        for cfg in target_configs:
            spec = CLOUD_PROVIDERS_BY_ID[cfg.provider_id]
            if on_progress:
                on_progress(f"Envoi vers le serveur {spec.name}...")
            try:
                provider = self._make_provider(cfg)
                entry = provider.upload(local_info.path, remote_name=local_info.filename)
                provider.prune_old_backups(settings.retention_count)
                cloud_results[cfg.provider_id] = (
                    True,
                    f"Envoyé ({entry.path_display or entry.name})",
                )
            except Exception as exc:
                cloud_results[cfg.provider_id] = (False, str(exc))

        return BackupSyncResult(
            local_backup=local_info,
            cloud_results=cloud_results,
            pruned_local=pruned,
        )

    def restore_from_cloud(
        self,
        provider_id: str,
        remote_id_or_name: str,
        *,
        password: str | None = None,
        create_safety_backup: bool = True,
    ) -> Path | None:
        """Télécharge une sauvegarde depuis un serveur Cloud distant et la restaure en sécurité dans `self.conn`."""
        settings = self.get_settings()
        cfg = settings.clouds.get(provider_id)
        if cfg is None:
            raise ValueError(f"Serveur Cloud inconnu : '{provider_id}'.")
        provider = self._make_provider(cfg)
        with tempfile.TemporaryDirectory(prefix="mageco_cloud_dl_") as tmp_dir:
            tmp_file = Path(tmp_dir) / Path(remote_id_or_name).name
            if not is_backup_filename(tmp_file.name):
                tmp_file = Path(tmp_dir) / "downloaded_backup.mageco.bak"
            downloaded = provider.download(remote_id_or_name, tmp_file)
            return self.restore_backup(
                downloaded,
                password=password,
                create_safety_backup=create_safety_backup,
            )

    # ------------------------------------------------------------------
    # Restauration sécurisée avec vérification d'intégrité & sauvegarde préventive
    # ------------------------------------------------------------------

    def restore_backup(
        self,
        backup_path: Path | str,
        *,
        password: str | None = None,
        create_safety_backup: bool = True,
    ) -> Path | None:
        """
        Restaure une sauvegarde (`.db`, `.db.zst`, `.db.gz` ou `.mageco.bak` chiffrée) dans `self.conn`.
        1. Déchiffre (si `MGBK1`) et vérifie le SHA-256.
        2. Décompresse et valide l'en-tête SQLite, `PRAGMA integrity_check` et les tables MAGECO.
        3. Crée une sauvegarde préventive (`mageco_pre_restore_*`) avant écrasement.
        4. Restaure atomiquement via `sqlite3.Connection.backup()`.
        Retourne le chemin de la sauvegarde préventive (ou `None` si désactivée).
        """
        src_path = Path(backup_path)
        if not src_path.is_file():
            raise FileNotFoundError(f"Fichier de sauvegarde introuvable : {src_path}")

        file_size = src_path.stat().st_size
        if file_size > MAX_BACKUP_FILE_BYTES:
            raise ValueError(
                f"Fichier de sauvegarde trop volumineux ({file_size / (1024 * 1024):.1f} Mo > "
                f"{MAX_BACKUP_FILE_BYTES // (1024 * 1024)} Mo max)."
            )

        blob = src_path.read_bytes()
        meta = inspect_backup_file(src_path)

        if meta["encrypted"]:
            payload, comp_algo, expected_sha256 = _decrypt_backup_bytes(blob, password or "")
            raw_db = _decompress_bytes(payload, comp_algo)
            if expected_sha256 and hashlib.sha256(raw_db).hexdigest() != expected_sha256:
                raise ValueError("Contrôle d'intégrité SHA-256 échoué après déchiffrement.")
        else:
            raw_db = _decompress_bytes(blob, meta["compression"])

        if not raw_db.startswith(SQLITE_MAGIC):
            raise ValueError("Le fichier sélectionné n'est pas une base SQLite MAGECO valide.")

        def _vault_fingerprint(c: sqlite3.Connection) -> tuple[str | None, str | None]:
            try:
                r1 = c.execute("SELECT value FROM app_settings WHERE key = ?", (VAULT_SALT_KEY,)).fetchone()
                r2 = c.execute("SELECT value FROM app_settings WHERE key = ?", (VAULT_WRAPPED_DEK_PWD_KEY,)).fetchone()
                return (str(r1[0]) if r1 else None, str(r2[0]) if r2 else None)
            except sqlite3.OperationalError:
                return (None, None)

        vault_fp_before = _vault_fingerprint(self.conn)

        with tempfile.TemporaryDirectory(prefix="mageco_restore_") as tmp_dir:
            restrict_path_permissions(Path(tmp_dir), is_dir=True)
            validated_db = Path(tmp_dir) / "restore_candidate.db"
            validated_db.write_bytes(raw_db)

            src_conn = sqlite3.connect(str(validated_db))
            try:
                chk = src_conn.execute("PRAGMA integrity_check").fetchone()
                if not chk or str(chk[0]).lower() != "ok":
                    raise ValueError(f"Base de données de sauvegarde corrompue : {chk}")

                tables = {
                    str(r[0])
                    for r in src_conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                missing = _REQUIRED_MAGECO_TABLES - tables
                if missing:
                    raise ValueError(
                        f"Base SQLite non reconnue comme base MAGECO (tables manquantes : {', '.join(sorted(missing))})."
                    )

                safety_path: Path | None = None
                if create_safety_backup:
                    safety = self.create_local_backup(
                        prefix="mageco_pre_restore", apply_retention=False
                    )
                    safety_path = safety.path

                src_conn.backup(self.conn)
                self.conn.commit()
            finally:
                src_conn.close()

        # Si la base restaurée possède un coffre-fort différent, verrouiller la DEK en RAM
        vault_fp_after = _vault_fingerprint(self.conn)
        if vault_fp_after != vault_fp_before and VaultManager.is_unlocked():
            VaultManager.lock()

        return safety_path
