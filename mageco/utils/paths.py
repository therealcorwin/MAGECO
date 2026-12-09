"""Gestion centralisée des répertoires de données locales à la racine du projet MAGECO."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from mageco.utils.security import restrict_path_permissions


def get_project_root() -> Path:
    """
    Retourne la racine du projet MAGECO :
    - En développement / Poetry : racine du dépôt (`d:/Dev/Python/MAGECO`).
    - En exécutable compilé (PyInstaller) : dossier contenant `MAGECO.exe` (mode portable).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def get_data_dir() -> Path:
    """Retourne le répertoire racine des données locales (`<projet>/data/` ou `MAGECO_DATA_DIR`)."""
    env_override = os.environ.get("MAGECO_DATA_DIR", "").strip()
    if env_override:
        return Path(env_override).resolve()
    return get_project_root() / "data"


def get_db_dir() -> Path:
    """Dossier contenant la base SQLite et le coffre AES-256-GCM (`<projet>/data/db/`)."""
    return get_data_dir() / "db"


def get_default_db_path() -> Path:
    """Chemin par défaut du fichier SQLite (`<projet>/data/db/mageco.db`)."""
    return get_db_dir() / "mageco.db"


def get_icons_dir() -> Path:
    """Dossier contenant les icônes personnalisées importées (`<projet>/data/icons/`)."""
    return get_data_dir() / "icons"


def get_ssl_dir() -> Path:
    """Dossier contenant les certificats TLS loopback OAuth (`<projet>/data/ssl/`)."""
    return get_data_dir() / "ssl"


def get_backups_dir() -> Path:
    """Dossier destiné aux sauvegardes locales de la base (`<projet>/data/backups/`)."""
    return get_data_dir() / "backups"


def ensure_secure_dir(directory: Path) -> Path:
    """Crée le dossier (et son parent `data/`) en appliquant des permissions ACL restreintes."""
    data_root = get_data_dir()
    if not data_root.exists():
        data_root.mkdir(parents=True, exist_ok=True)
        restrict_path_permissions(data_root, is_dir=True)

    is_new = not directory.exists()
    directory.mkdir(parents=True, exist_ok=True)
    if is_new:
        restrict_path_permissions(directory, is_dir=True)
    return directory


PROJECT_ROOT: Path = get_project_root()
DATA_DIR: Path = PROJECT_ROOT / "data"
DEFAULT_DB_DIR: Path = DATA_DIR / "db"
DEFAULT_DB_PATH: Path = DEFAULT_DB_DIR / "mageco.db"
DEFAULT_ICONS_DIR: Path = DATA_DIR / "icons"
DEFAULT_SSL_DIR: Path = DATA_DIR / "ssl"
DEFAULT_BACKUPS_DIR: Path = DATA_DIR / "backups"
