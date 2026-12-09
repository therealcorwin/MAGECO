"""Façade et fabrique des fournisseurs de sauvegarde Cloud 100 % distants pour MAGECO."""
from __future__ import annotations

from collections.abc import Callable

from .base import CloudBackupProvider, HTTPSOnlyRedirectSession
from .models import (
    BACKUP_FILE_EXTENSIONS,
    CLOUD_PROVIDERS_BY_ID,
    CLOUD_PROVIDERS_CATALOG,
    DEFAULT_CLOUD_SUBFOLDER,
    DEFAULT_HTTP_TIMEOUT,
    DEFAULT_OAUTH_REDIRECT_URL,
    MAX_CLOUD_DOWNLOAD_BYTES,
    CloudDestinationConfig,
    CloudProviderSpec,
    RemoteBackupEntry,
    default_pcloud_endpoint,
    is_backup_filename,
    sanitize_remote_filename,
    sanitize_remote_folder,
)
from .oauth import (
    build_oauth_authorization_url,
    exchange_oauth_code,
    generate_pkce_pair,
    refresh_oauth_access_token,
)
from .rest_providers import (
    DropboxAPIProvider,
    GoogleDriveAPIProvider,
    OneDriveAPIProvider,
    PCloudAPIProvider,
)
from .webdav_s3 import S3CompatibleProvider, WebDAVCloudProvider

_API_PROVIDER_MAP: dict[str, type[CloudBackupProvider]] = {
    "pcloud": PCloudAPIProvider,
    "dropbox": DropboxAPIProvider,
    "google_drive": GoogleDriveAPIProvider,
    "onedrive": OneDriveAPIProvider,
}


def build_cloud_provider(
    config: CloudDestinationConfig,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    on_token_refreshed: Callable[[str, str], None] | None = None,
) -> CloudBackupProvider:
    """Instancie le client serveur distant approprié pour une configuration Cloud."""
    spec = CLOUD_PROVIDERS_BY_ID.get(config.provider_id)
    if spec is None:
        raise ValueError(f"Serveur Cloud inconnu : '{config.provider_id}'.")

    proto = (config.protocol or spec.default_protocol).strip().lower()
    if proto not in spec.protocols:
        proto = spec.default_protocol

    if proto == "webdav":
        return WebDAVCloudProvider(config, timeout=timeout, on_token_refreshed=on_token_refreshed)
    if proto == "s3":
        return S3CompatibleProvider(config, timeout=timeout, on_token_refreshed=on_token_refreshed)

    api_cls = _API_PROVIDER_MAP.get(config.provider_id)
    if api_cls is not None:
        return api_cls(config, timeout=timeout, on_token_refreshed=on_token_refreshed)

    raise ValueError(f"Protocole distant '{proto}' non pris en charge pour '{config.provider_id}'.")


__all__ = [
    "BACKUP_FILE_EXTENSIONS",
    "CLOUD_PROVIDERS_BY_ID",
    "CLOUD_PROVIDERS_CATALOG",
    "DEFAULT_CLOUD_SUBFOLDER",
    "DEFAULT_HTTP_TIMEOUT",
    "DEFAULT_OAUTH_REDIRECT_URL",
    "MAX_CLOUD_DOWNLOAD_BYTES",
    "CloudBackupProvider",
    "CloudDestinationConfig",
    "CloudProviderSpec",
    "DropboxAPIProvider",
    "GoogleDriveAPIProvider",
    "HTTPSOnlyRedirectSession",
    "OneDriveAPIProvider",
    "PCloudAPIProvider",
    "RemoteBackupEntry",
    "S3CompatibleProvider",
    "WebDAVCloudProvider",
    "build_cloud_provider",
    "build_oauth_authorization_url",
    "default_pcloud_endpoint",
    "exchange_oauth_code",
    "generate_pkce_pair",
    "is_backup_filename",
    "refresh_oauth_access_token",
    "sanitize_remote_filename",
    "sanitize_remote_folder",
]
