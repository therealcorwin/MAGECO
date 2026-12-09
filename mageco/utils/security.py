"""Utilitaires de sécurité applicative (validation d'URI, anti-injection CSV, permissions, ReDoS, XML)."""
from __future__ import annotations

import getpass
import ipaddress
import logging
import math
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

MAX_IMPORT_FILE_BYTES = 50 * 1024 * 1024  # 50 Mo
MAX_REGEX_PATTERN_LENGTH = 200

_CSV_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
# Détecte les quantificateurs imbriqués simples de ReDoS : (a+)+, (.*)*, ([a-z]+){2,}, etc.
_REDOS_NESTED_QUANTIFIER_RE = re.compile(
    r"\([^()]*[\+\*\?\}][^()]*\)[\+\*\{]"
)


def is_private_or_loopback_host(host: str | None) -> bool:
    """Retourne True si l'hôte est une adresse loopback, privée, link-local ou réservée."""
    if not host:
        return True
    normalized = host.strip().lower().strip("[]")
    if normalized in ("localhost", "localhost.localdomain") or normalized.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(normalized)
        return (
            addr.is_loopback
            or addr.is_private
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
            or addr.is_unspecified
        )
    except ValueError:
        return False


def is_safe_https_url(url: str | None, *, allow_private_hosts: bool = True) -> bool:
    """Vérifie qu'une URL externe utilise strictement le schéma HTTPS et possède un hôte valide."""
    if not url or not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned or any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        return False
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        return False
    if not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    if not allow_private_hosts and is_private_or_loopback_host(parsed.hostname):
        return False
    return True


def is_loopback_host(host: str | None) -> bool:
    """Vérifie qu'un hôte d'écoute OAuth correspond exclusivement à l'interface loopback locale."""
    if not host:
        return True
    normalized = host.strip().lower().strip("[]")
    return normalized in ("localhost", "127.0.0.1", "::1")


def sanitize_csv_cell(value: Any) -> Any:
    """
    Neutralise l'injection de formules tableur (Excel / Calc — CWE-1236) sur les cellules textuelles.
    Préfixe d'une apostrophe toute chaîne débutant par '=', '+', '-', '@', '\\t' ou '\\r'.
    """
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" ")
    if stripped.startswith(_CSV_DANGEROUS_PREFIXES) or text.startswith(("\t", "\r")):
        return f"'{text}"
    return text


def validate_finite_amount(value: float, max_abs: float = 1_000_000_000.0) -> float:
    """Vérifie qu'un montant financier est un flottant fini (ni NaN, ni Inf) et borné."""
    amt = float(value)
    if not math.isfinite(amt):
        raise ValueError("Montant invalide (NaN ou Inf interdit).")
    if abs(amt) > max_abs:
        raise ValueError(f"Montant hors limites autorisées (±{max_abs:,.0f}).")
    return amt


def _is_ambiguous_branch_in_repeat(branches: list[Any]) -> bool:
    """Détecte une alternation ambiguë dans un quantificateur ((a|a)+, (a|aa)+, (\\w|\\d)+)."""
    if len(branches) < 2:
        return False
    if any(len(b) == 0 for b in branches):
        return True
    branch_reprs = [repr(list(b)) for b in branches]
    if len(set(branch_reprs)) < len(branch_reprs):
        return True
    if any(str(b[0][0]) in ("ANY", "CATEGORY", "IN") for b in branches):
        return True
    first_lits = [b[0][1] for b in branches if str(b[0][0]) == "LITERAL"]
    return len(set(first_lits)) < len(first_lits)


def _has_dangerous_regex_ast(parsed_nodes: Any, in_repeat: bool = False) -> bool:
    """Inspecte l'AST interne de `re._parser` pour détecter les constructions ReDoS à toute profondeur."""
    for op, av in parsed_nodes:
        op_name = str(op)
        if op_name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            _min_c, max_c, subpattern = av
            is_multi = max_c > 1
            if (in_repeat and is_multi) or _has_dangerous_regex_ast(subpattern, in_repeat=in_repeat or is_multi):
                return True
        elif op_name == "SUBPATTERN":
            if _has_dangerous_regex_ast(av[3], in_repeat=in_repeat):
                return True
        elif op_name == "BRANCH":
            branches = av[1]
            if in_repeat and _is_ambiguous_branch_in_repeat(branches):
                return True
            if any(_has_dangerous_regex_ast(b, in_repeat=in_repeat) for b in branches):
                return True
        elif op_name in ("ASSERT", "ASSERT_NOT"):
            if _has_dangerous_regex_ast(av[1], in_repeat=in_repeat):
                return True
        elif op_name == "GROUPREF" and in_repeat:
            return True
    return False


def validate_regex_pattern(pattern: str) -> None:
    """Valide la longueur, la syntaxe et l'absence de constructions ReDoS dangereuses (à toute profondeur)."""
    if len(pattern) > MAX_REGEX_PATTERN_LENGTH:
        raise ValueError(
            f"Expression régulière trop longue ({len(pattern)} caractères, max {MAX_REGEX_PATTERN_LENGTH})."
        )
    if _REDOS_NESTED_QUANTIFIER_RE.search(pattern):
        raise ValueError(
            "Expression régulière refusée : quantificateurs imbriqués susceptibles de provoquer un gel (ReDoS)."
        )
    try:
        parser_mod = getattr(re, "_parser", None)
        if parser_mod is not None:
            parsed = parser_mod.parse(pattern)
            if _has_dangerous_regex_ast(parsed):
                raise ValueError(
                    "Expression régulière refusée : structure à retour arrière exponentiel (ReDoS)."
                )
    except ValueError:
        raise
    except re.error:
        # Laisser re.compile lever l'erreur de syntaxe standard ci-dessous
        pass
    re.compile(pattern)


def validate_xml_no_dtd(raw_bytes: bytes, *, context: str = "XML") -> None:
    """Rejette toute déclaration DTD ou entité XML (`<!DOCTYPE`, `<!ENTITY`), y compris encodée en UTF-16."""
    if not raw_bytes:
        return
    upper_ascii = raw_bytes.upper()
    # Retirer les octets nuls pour couvrir aussi UTF-16LE / UTF-16BE
    compact = upper_ascii.replace(b"\x00", b"")
    if b"<!ENTITY" in compact or b"<!DOCTYPE" in compact:
        raise ValueError(
            f"Contenu {context} refusé : déclarations DTD / entités XML interdites."
        )


def check_import_file_size(file_path: Path, max_bytes: int = MAX_IMPORT_FILE_BYTES) -> None:
    """Vérifie que le fichier à importer ne dépasse pas la taille maximale autorisée."""
    if file_path.is_file():
        size = file_path.stat().st_size
        if size > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise ValueError(
                f"Le fichier '{file_path.name}' est trop volumineux ({size / (1024 * 1024):.1f} Mo > {max_mb} Mo max)."
            )


def restrict_path_permissions(path: Path, is_dir: bool = False) -> None:
    """Restreint en best-effort les droits d'accès d'un fichier ou dossier au seul utilisateur courant."""
    try:
        if not path.exists():
            return
        if sys.platform != "win32":
            os.chmod(path, 0o700 if is_dir else 0o600)
        else:
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            username = getpass.getuser()
            if username:
                domain = os.environ.get("USERDOMAIN", "").strip()
                principal = f"{domain}\\{username}" if domain else username
                grant_perm = f"{principal}:(OI)(CI)F" if is_dir else f"{principal}:F"
                sys_root = os.environ.get("SystemRoot", r"C:\Windows")
                icacls_exe = Path(sys_root) / "System32" / "icacls.exe"
                exe = str(icacls_exe) if icacls_exe.is_file() else "icacls"
                res = subprocess.run(  # noqa: S603  # nosec B603
                    [exe, str(path), "/inheritance:r", "/grant:r", grant_perm],
                    capture_output=True,
                    timeout=3,
                    check=False,
                )
                if res.returncode != 0:
                    logger.debug("icacls a échoué sur %s (code=%s)", path, res.returncode)
    except Exception as exc:
        logger.debug("Impossible de restreindre les permissions sur %s : %s", path, exc)
