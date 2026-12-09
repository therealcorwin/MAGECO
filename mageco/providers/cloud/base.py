"""Classe de base CloudBackupProvider et session HTTPS sécurisée anti-downgrade."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from collections.abc import Callable
from urllib.parse import urljoin, urlparse

import requests

from mageco.utils.security import (
    is_private_or_loopback_host,
    is_safe_https_url,
    restrict_path_permissions,
)

from .models import (
    DEFAULT_HTTP_TIMEOUT,
    MAX_CLOUD_DOWNLOAD_BYTES,
    CloudDestinationConfig,
    RemoteBackupEntry,
)


class HTTPSOnlyRedirectSession(requests.Session):
    """Session requests bloquant tout downgrade HTTPS -> HTTP et toute redirection SSRF vers un hôte privé."""

    def get_redirect_target(self, resp: requests.Response) -> str | None:
        target = super().get_redirect_target(resp)
        if not target:
            return None
        resolved = urljoin(resp.url, target)
        orig_host = urlparse(resp.url).hostname
        allow_priv = is_private_or_loopback_host(orig_host)
        if not is_safe_https_url(resolved, allow_private_hosts=allow_priv):
            raise ValueError(
                "Redirection HTTP refusée par sécurité (downgrade non-HTTPS ou cible privée interdite)."
            )
        return target


class CloudBackupProvider(ABC):
    """Interface abstraite commune à tous les clients de serveurs Cloud distants."""

    def __init__(
        self,
        config: CloudDestinationConfig,
        *,
        timeout: float = DEFAULT_HTTP_TIMEOUT,
        on_token_refreshed: Callable[[str, str], None] | None = None,
    ):
        self.config = config
        self.timeout = timeout
        self._on_token_refreshed = on_token_refreshed
        self._session: requests.Session = HTTPSOnlyRedirectSession()

    def _try_refresh_token(self) -> bool:
        """Tente un renouvellement OAuth2 automatique si un `refresh_token` est configuré."""
        from .oauth import refresh_oauth_access_token

        if not self.config.refresh_token or not self.config.client_id:
            return False
        if self.config.provider_id not in ("google_drive", "onedrive", "dropbox"):
            return False
        new_access, new_refresh = refresh_oauth_access_token(
            self.config, session=self._session, timeout=self.timeout
        )
        self.config.secret = new_access
        self.config.refresh_token = new_refresh
        if self._on_token_refreshed:
            self._on_token_refreshed(new_access, new_refresh)
        return True

    def _request_with_oauth_retry(
        self, request_fn: Callable[[], requests.Response]
    ) -> requests.Response:
        resp = request_fn()
        if resp.status_code == 401 and self._try_refresh_token():
            resp = request_fn()
        return resp

    @staticmethod
    def _stream_response_to_file(
        resp: requests.Response,
        dest_path: Path,
        *,
        max_bytes: int = MAX_CLOUD_DOWNLOAD_BYTES,
    ) -> Path:
        """Écrit une réponse HTTP en streaming avec plafond strict de taille et permissions restreintes."""
        resp.raise_for_status()
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        try:
            with dest_path.open("wb") as out:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError(
                            f"Téléchargement Cloud interrompu : taille supérieure à la limite ({max_bytes // (1024 * 1024)} Mo)."
                        )
                    out.write(chunk)
        except Exception:
            dest_path.unlink(missing_ok=True)
            raise
        restrict_path_permissions(dest_path, is_dir=False)
        return dest_path

    @abstractmethod
    def test_connection(self) -> tuple[bool, str]:
        """Vérifie la connexion au serveur distant et retourne `(ok, message)`."""

    @abstractmethod
    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        """Envoie `local_file` vers le serveur Cloud distant."""

    @abstractmethod
    def list_backups(self) -> list[RemoteBackupEntry]:
        """Liste les sauvegardes MAGECO présentes sur le serveur distant."""

    @abstractmethod
    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        """Télécharge une sauvegarde distante vers `dest_path`."""

    @abstractmethod
    def delete(self, remote_id_or_name: str) -> bool:
        """Supprime une sauvegarde distante."""

    def prune_old_backups(self, keep_last: int) -> int:
        if keep_last <= 0:
            return 0
        entries = self.list_backups()
        if len(entries) <= keep_last:
            return 0
        removed = 0
        for old in entries[keep_last:]:
            try:
                if self.delete(old.remote_id):
                    removed += 1
            except Exception:
                continue
        return removed
