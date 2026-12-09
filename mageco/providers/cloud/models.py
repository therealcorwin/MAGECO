"""Modèles, catalogue et fonctions de normalisation pour les fournisseurs Cloud distants."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_CLOUD_SUBFOLDER = "MAGECO_Backups"
DEFAULT_OAUTH_REDIRECT_URL = "http://127.0.0.1:8765/callback"
DEFAULT_HTTP_TIMEOUT = 30.0
MAX_CLOUD_DOWNLOAD_BYTES = 256 * 1024 * 1024  # 256 Mo max par téléchargement Cloud

BACKUP_FILE_EXTENSIONS = (".mageco.bak", ".db.zst", ".db.gz", ".db")


@dataclass(frozen=True)
class CloudProviderSpec:
    """Métadonnées d'un serveur Cloud distant pris en charge par MAGECO."""

    id: str
    name: str
    icon: str
    description: str
    protocols: tuple[str, ...]  # ex: ("api", "webdav") ou ("api",) ou ("webdav",) ou ("s3",)
    default_protocol: str
    supports_oauth2: bool = False
    supports_region: bool = False
    default_region: str = "eu"
    default_endpoint: str = ""
    api_help: str = ""


CLOUD_PROVIDERS_CATALOG: tuple[CloudProviderSpec, ...] = (
    CloudProviderSpec(
        id="pcloud",
        name="pCloud",
        icon="🅿️",
        description="Serveur distant pCloud (Europe ou États-Unis) via API REST OAuth2 ou WebDAV HTTPS.",
        protocols=("api", "webdav"),
        default_protocol="api",
        supports_oauth2=True,
        supports_region=True,
        default_region="eu",
        default_endpoint="https://eapi.pcloud.com",
        api_help=(
            "Mode API : utilisez le bouton « Connecter via navigateur (OAuth2) » avec vos identifiants d'app pCloud "
            "ou collez un Access Token. Mode WebDAV : saisissez directement votre e-mail et mot de passe pCloud "
            "(ewebdav.pcloud.com pour l'Europe, webdav.pcloud.com pour les US)."
        ),
    ),
    CloudProviderSpec(
        id="google_drive",
        name="Google Drive",
        icon="🟢",
        description="Serveur distant Google Drive via API REST v3 (OAuth2 avec renouvellement automatique).",
        protocols=("api",),
        default_protocol="api",
        supports_oauth2=True,
        default_endpoint="https://www.googleapis.com/drive/v3",
        api_help=(
            "Configurez votre Client ID / Client Secret Google Cloud (scope drive.file) puis cliquez sur "
            "« Connecter via navigateur », ou saisissez directement un Access Token OAuth2."
        ),
    ),
    CloudProviderSpec(
        id="onedrive",
        name="Microsoft OneDrive",
        icon="☁️",
        description="Serveur distant Microsoft OneDrive via Microsoft Graph API v1.0 (OAuth2 PKCE).",
        protocols=("api",),
        default_protocol="api",
        supports_oauth2=True,
        default_endpoint="https://graph.microsoft.com/v1.0",
        api_help=(
            "Configurez votre Application (Client) ID Azure / Entra ID (scope Files.ReadWrite offline_access) "
            "puis cliquez sur « Connecter via navigateur », ou collez un Access Token."
        ),
    ),
    CloudProviderSpec(
        id="dropbox",
        name="Dropbox",
        icon="📦",
        description="Serveur distant Dropbox via API v2 HTTPS (OAuth2 PKCE avec Refresh Token).",
        protocols=("api",),
        default_protocol="api",
        supports_oauth2=True,
        default_endpoint="https://api.dropboxapi.com/2",
        api_help=(
            "Saisissez votre App Key (Client ID) Dropbox (permissions files.content.write / files.content.read) "
            "puis cliquez sur « Connecter via navigateur », ou saisissez un Access Token."
        ),
    ),
    CloudProviderSpec(
        id="kdrive",
        name="Infomaniak kDrive",
        icon="🇨🇭",
        description="Serveur distant suisse Infomaniak kDrive via protocole WebDAV HTTPS.",
        protocols=("webdav",),
        default_protocol="webdav",
        supports_oauth2=False,
        default_endpoint="https://connect.drive.infomaniak.com",
        api_help=(
            "Renseignez l'URL WebDAV de votre kDrive (ex. https://123456.connect.kdrive.infomaniak.com), "
            "votre adresse e-mail Infomaniak et un mot de passe d'application dédié."
        ),
    ),
    CloudProviderSpec(
        id="nextcloud_webdav",
        name="Nextcloud / OwnCloud / WebDAV",
        icon="🌐",
        description="Serveur distant auto-hébergé ou NAS (Nextcloud, OwnCloud, Synology, Cozy Cloud, Koofr).",
        protocols=("webdav",),
        default_protocol="webdav",
        supports_oauth2=False,
        default_endpoint="https://cloud.exemple.fr/remote.php/dav/files/utilisateur",
        api_help=(
            "Indiquez l'URL racine WebDAV en HTTPS, votre nom d'utilisateur et un mot de passe d'application."
        ),
    ),
    CloudProviderSpec(
        id="s3",
        name="Stockage S3 (AWS, OVH, Scaleway, Backblaze B2, R2)",
        icon="🪣",
        description="Serveur distant Object Storage compatible Amazon S3 (signature HTTPS AWS SigV4).",
        protocols=("s3",),
        default_protocol="s3",
        supports_oauth2=False,
        supports_region=True,
        default_region="eu-west-3",
        default_endpoint="https://s3.eu-west-3.amazonaws.com",
        api_help=(
            "Indiquez l'endpoint HTTPS (ex. https://s3.fr-par.scw.cloud, https://s3.gra.io.cloud.ovh.net, "
            "https://<id>.r2.cloudflarestorage.com), la région, le nom du bucket, votre Access Key ID et Secret Access Key."
        ),
    ),
)

CLOUD_PROVIDERS_BY_ID: dict[str, CloudProviderSpec] = {
    spec.id: spec for spec in CLOUD_PROVIDERS_CATALOG
}


@dataclass
class CloudDestinationConfig:
    """Configuration complète de connexion à un serveur Cloud distant."""

    provider_id: str
    enabled: bool = False
    protocol: str = "api"  # "api" | "webdav" | "s3"
    region: str = "eu"  # pCloud: "eu"|"us" ; S3: "eu-west-3", "fr-par", "auto", etc.
    endpoint_url: str = ""  # URL HTTPS du serveur distant (WebDAV, S3, ou custom API)
    bucket: str = ""  # Nom du bucket S3
    remote_folder: str = DEFAULT_CLOUD_SUBFOLDER
    username: str = ""  # Identifiant WebDAV ou Access Key ID S3
    client_id: str = ""  # OAuth2 Client ID / App Key
    client_secret: str = ""  # OAuth2 Client Secret (chiffré en BDD)
    secret: str = ""  # Access Token / Mot de passe WebDAV / Secret Access Key S3 (chiffré en BDD)
    refresh_token: str = ""  # OAuth2 Refresh Token (chiffré en BDD)
    redirect_url: str = DEFAULT_OAUTH_REDIRECT_URL


@dataclass
class RemoteBackupEntry:
    """Entrée représentant un fichier de sauvegarde hébergé sur un serveur Cloud distant."""

    provider_id: str
    remote_id: str
    name: str
    size_bytes: int = 0
    modified_at: str = ""
    path_display: str = ""


def is_backup_filename(name: str) -> bool:
    lower = (name or "").lower()
    return any(lower.endswith(ext) for ext in BACKUP_FILE_EXTENSIONS)


def sanitize_remote_filename(filename: str) -> str:
    """Garantit un nom de fichier plat sans traversée de répertoire."""
    clean = Path(filename or "").name.strip()
    if not clean or clean in (".", "..") or "/" in clean or "\\" in clean:
        raise ValueError(f"Nom de fichier de sauvegarde invalide : '{filename}'.")
    return clean


def sanitize_remote_folder(folder: str) -> str:
    """Normalise un chemin de sous-dossier distant (sans '..' ni antislash)."""
    raw = (folder or DEFAULT_CLOUD_SUBFOLDER).strip().replace("\\", "/")
    parts = [p.strip() for p in raw.split("/") if p.strip() and p.strip() not in (".", "..")]
    return "/".join(parts) if parts else DEFAULT_CLOUD_SUBFOLDER


def default_pcloud_endpoint(protocol: str, region: str) -> str:
    """Retourne l'URL serveur officielle pCloud selon le protocole (`api` / `webdav`) et la région (`eu` / `us`)."""
    reg = (region or "eu").strip().lower()
    if (protocol or "api").strip().lower() == "webdav":
        return "https://ewebdav.pcloud.com" if reg == "eu" else "https://webdav.pcloud.com"
    return "https://eapi.pcloud.com" if reg == "eu" else "https://api.pcloud.com"
