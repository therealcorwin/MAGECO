"""Clients REST OAuth2 distants pour pCloud, Dropbox, Google Drive et Microsoft OneDrive."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import requests

from mageco.utils.security import is_safe_https_url

from .base import CloudBackupProvider
from .models import (
    RemoteBackupEntry,
    default_pcloud_endpoint,
    is_backup_filename,
    sanitize_remote_filename,
    sanitize_remote_folder,
)


class PCloudAPIProvider(CloudBackupProvider):
    """Client REST direct pour les serveurs pCloud (Europe eapi.pcloud.com et US api.pcloud.com)."""

    @property
    def base_url(self) -> str:
        custom = (self.config.endpoint_url or "").strip().rstrip("/")
        if custom and "webdav" not in custom.lower():
            if not is_safe_https_url(custom):
                raise ValueError("L'endpoint serveur pCloud doit être une URL HTTPS valide.")
            return custom
        return default_pcloud_endpoint("api", self.config.region)

    def _headers(self) -> dict[str, str]:
        token = (self.config.secret or "").strip()
        if not token:
            raise ValueError("Jeton d'accès pCloud manquant. Connectez-vous via OAuth2 ou saisissez un Access Token.")
        return {"Authorization": f"Bearer {token}"}

    def _remote_path(self) -> str:
        return "/" + sanitize_remote_folder(self.config.remote_folder)

    def _check_pcloud_json(self, resp: requests.Response) -> dict[str, Any]:
        resp.raise_for_status()
        data = resp.json()
        code = int(data.get("result", 0))
        if code != 0:
            raise RuntimeError(f"Erreur serveur pCloud ({code}) : {data.get('error', 'Erreur inconnue')}")
        return data

    def _ensure_folder(self) -> int:
        resp = self._session.get(
            f"{self.base_url}/createfolderifnotexists",
            headers=self._headers(),
            params={"path": self._remote_path()},
            timeout=self.timeout,
        )
        data = self._check_pcloud_json(resp)
        return int(data["metadata"]["folderid"])

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self._session.get(
                f"{self.base_url}/userinfo",
                headers=self._headers(),
                timeout=self.timeout,
            )
            data = self._check_pcloud_json(resp)
            email = data.get("email", "compte pCloud")
            quota = int(data.get("quota", 0))
            used = int(data.get("usedquota", 0))
            free_gb = max(0.0, (quota - used) / (1024**3)) if quota > 0 else 0.0
            host = urlparse(self.base_url).hostname or self.base_url
            return True, f"Connecté à {host} : {email} ({free_gb:.1f} Go libres)"
        except Exception as exc:
            return False, f"Échec de connexion pCloud : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        folder_id = self._ensure_folder()
        with local_file.open("rb") as fh:
            resp = self._session.post(
                f"{self.base_url}/uploadfile",
                headers=self._headers(),
                params={"folderid": folder_id, "filename": fname, "nopartial": 1},
                files={"file": (fname, fh, "application/octet-stream")},
                timeout=max(self.timeout, 120.0),
            )
        data = self._check_pcloud_json(resp)
        meta = (data.get("metadata") or [{}])[0]
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=str(meta.get("fileid", "")),
            name=str(meta.get("name", fname)),
            size_bytes=int(meta.get("size", local_file.stat().st_size)),
            modified_at=str(meta.get("modified", "")),
            path_display=f"{self._remote_path()}/{fname}",
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        folder_id = self._ensure_folder()
        resp = self._session.get(
            f"{self.base_url}/listfolder",
            headers=self._headers(),
            params={"folderid": folder_id},
            timeout=self.timeout,
        )
        data = self._check_pcloud_json(resp)
        contents = data.get("metadata", {}).get("contents", []) or []
        entries: list[RemoteBackupEntry] = []
        for item in contents:
            if item.get("isfolder"):
                continue
            name = str(item.get("name", ""))
            if not is_backup_filename(name):
                continue
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=str(item.get("fileid", "")),
                    name=name,
                    size_bytes=int(item.get("size", 0)),
                    modified_at=str(item.get("modified", "")),
                    path_display=f"{self._remote_path()}/{name}",
                )
            )
        entries.sort(key=lambda e: (e.modified_at, e.name), reverse=True)
        return entries

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        params = (
            {"fileid": int(remote_id_or_name)}
            if str(remote_id_or_name).isdigit()
            else {"path": f"{self._remote_path()}/{sanitize_remote_filename(remote_id_or_name)}"}
        )
        resp = self._session.get(
            f"{self.base_url}/getfilelink",
            headers=self._headers(),
            params=params,
            timeout=self.timeout,
        )
        data = self._check_pcloud_json(resp)
        hosts = data.get("hosts") or []
        file_path = data.get("path") or ""
        if not hosts or not file_path:
            raise RuntimeError("Lien de téléchargement pCloud introuvable.")
        dl_url = f"https://{hosts[0]}{file_path}"
        if not is_safe_https_url(dl_url, allow_private_hosts=False):
            raise RuntimeError("URL de téléchargement pCloud non sécurisée.")
        with self._session.get(dl_url, stream=True, timeout=max(self.timeout, 120.0)) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        params = (
            {"fileid": int(remote_id_or_name)}
            if str(remote_id_or_name).isdigit()
            else {"path": f"{self._remote_path()}/{sanitize_remote_filename(remote_id_or_name)}"}
        )
        resp = self._session.get(
            f"{self.base_url}/deletefile",
            headers=self._headers(),
            params=params,
            timeout=self.timeout,
        )
        self._check_pcloud_json(resp)
        return True


class DropboxAPIProvider(CloudBackupProvider):
    """Client REST distant Dropbox API v2 avec support Refresh Token OAuth2."""

    API_BASE = "https://api.dropboxapi.com/2"
    CONTENT_BASE = "https://content.dropboxapi.com/2"

    def _headers(self) -> dict[str, str]:
        token = (self.config.secret or "").strip()
        if not token:
            raise ValueError("Jeton d'accès Dropbox manquant.")
        return {"Authorization": f"Bearer {token}"}

    def _remote_path(self, filename: str | None = None) -> str:
        folder = "/" + sanitize_remote_folder(self.config.remote_folder)
        if filename:
            return f"{folder}/{sanitize_remote_filename(filename)}"
        return folder

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self._request_with_oauth_retry(
                lambda: self._session.post(
                    f"{self.API_BASE}/users/get_current_account",
                    headers=self._headers(),
                    timeout=self.timeout,
                )
            )
            resp.raise_for_status()
            email = resp.json().get("email", "compte Dropbox")
            return True, f"Connecté au serveur Dropbox : {email}"
        except Exception as exc:
            return False, f"Échec de connexion Dropbox : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        remote_path = self._remote_path(fname)

        def _do():
            with local_file.open("rb") as fh:
                return self._session.post(
                    f"{self.CONTENT_BASE}/files/upload",
                    headers={
                        **self._headers(),
                        "Dropbox-API-Arg": json.dumps(
                            {"path": remote_path, "mode": "overwrite", "mute": True}
                        ),
                        "Content-Type": "application/octet-stream",
                    },
                    data=fh,
                    timeout=max(self.timeout, 120.0),
                )

        resp = self._request_with_oauth_retry(_do)
        resp.raise_for_status()
        meta = resp.json()
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=str(meta.get("path_lower", remote_path)),
            name=str(meta.get("name", fname)),
            size_bytes=int(meta.get("size", local_file.stat().st_size)),
            modified_at=str(meta.get("server_modified", "")),
            path_display=str(meta.get("path_display", remote_path)),
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        resp = self._request_with_oauth_retry(
            lambda: self._session.post(
                f"{self.API_BASE}/files/list_folder",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"path": self._remote_path()},
                timeout=self.timeout,
            )
        )
        if resp.status_code == 409:
            return []
        resp.raise_for_status()
        entries: list[RemoteBackupEntry] = []
        for item in resp.json().get("entries", []):
            if item.get(".tag") != "file":
                continue
            name = str(item.get("name", ""))
            if not is_backup_filename(name):
                continue
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=str(item.get("path_lower", "")),
                    name=name,
                    size_bytes=int(item.get("size", 0)),
                    modified_at=str(item.get("server_modified", "")),
                    path_display=str(item.get("path_display", name)),
                )
            )
        entries.sort(key=lambda e: (e.modified_at, e.name), reverse=True)
        return entries

    def _resolve_remote_path(self, remote_id_or_name: str) -> str:
        """Confine tout identifiant/chemin distant Dropbox au dossier de sauvegarde configuré."""
        folder = self._remote_path()
        if remote_id_or_name.startswith("/"):
            normalized = "/" + "/".join(
                p for p in remote_id_or_name.replace("\\", "/").split("/") if p and p != "."
            )
            if ".." in normalized.split("/") or not normalized.lower().startswith(folder.lower() + "/"):
                raise ValueError("Chemin Dropbox hors du dossier de sauvegarde autorisé.")
            return normalized
        return self._remote_path(remote_id_or_name)

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        path_arg = self._resolve_remote_path(remote_id_or_name)
        with self._request_with_oauth_retry(
            lambda: self._session.post(
                f"{self.CONTENT_BASE}/files/download",
                headers={**self._headers(), "Dropbox-API-Arg": json.dumps({"path": path_arg})},
                stream=True,
                timeout=max(self.timeout, 120.0),
            )
        ) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        path_arg = self._resolve_remote_path(remote_id_or_name)
        resp = self._request_with_oauth_retry(
            lambda: self._session.post(
                f"{self.API_BASE}/files/delete_v2",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"path": path_arg},
                timeout=self.timeout,
            )
        )
        resp.raise_for_status()
        return True


class GoogleDriveAPIProvider(CloudBackupProvider):
    """Client REST distant Google Drive API v3 avec support Refresh Token OAuth2."""

    API_BASE = "https://www.googleapis.com/drive/v3"
    UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"

    def _headers(self) -> dict[str, str]:
        token = (self.config.secret or "").strip()
        if not token:
            raise ValueError("Jeton d'accès Google Drive manquant.")
        return {"Authorization": f"Bearer {token}"}

    def _folder_name(self) -> str:
        return Path(sanitize_remote_folder(self.config.remote_folder)).name

    def _ensure_folder(self) -> str:
        folder_name = self._folder_name().replace("'", "\\'")
        q = (
            f"name = '{folder_name}' and "
            "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        )
        resp = self._request_with_oauth_retry(
            lambda: self._session.get(
                f"{self.API_BASE}/files",
                headers=self._headers(),
                params={"q": q, "fields": "files(id,name)", "pageSize": 1},
                timeout=self.timeout,
            )
        )
        resp.raise_for_status()
        files = resp.json().get("files", [])
        if files:
            return str(files[0]["id"])

        create_resp = self._request_with_oauth_retry(
            lambda: self._session.post(
                f"{self.API_BASE}/files",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={
                    "name": self._folder_name(),
                    "mimeType": "application/vnd.google-apps.folder",
                },
                timeout=self.timeout,
            )
        )
        create_resp.raise_for_status()
        return str(create_resp.json()["id"])

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self._request_with_oauth_retry(
                lambda: self._session.get(
                    f"{self.API_BASE}/about",
                    headers=self._headers(),
                    params={"fields": "user(emailAddress,displayName)"},
                    timeout=self.timeout,
                )
            )
            resp.raise_for_status()
            user = resp.json().get("user", {})
            email = user.get("emailAddress") or user.get("displayName") or "compte Google"
            return True, f"Connecté au serveur Google Drive : {email}"
        except Exception as exc:
            return False, f"Échec de connexion Google Drive : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        folder_id = self._ensure_folder()
        metadata = {"name": fname, "parents": [folder_id]}

        def _do():
            with local_file.open("rb") as fh:
                return self._session.post(
                    f"{self.UPLOAD_BASE}/files",
                    headers=self._headers(),
                    params={"uploadType": "multipart", "fields": "id,name,size,modifiedTime"},
                    files={
                        "metadata": ("metadata", json.dumps(metadata), "application/json; charset=UTF-8"),
                        "file": (fname, fh, "application/octet-stream"),
                    },
                    timeout=max(self.timeout, 120.0),
                )

        resp = self._request_with_oauth_retry(_do)
        resp.raise_for_status()
        meta = resp.json()
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=str(meta.get("id", "")),
            name=str(meta.get("name", fname)),
            size_bytes=int(meta.get("size") or local_file.stat().st_size),
            modified_at=str(meta.get("modifiedTime", "")),
            path_display=f"/{self._folder_name()}/{fname}",
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        folder_id = self._ensure_folder()
        q = f"'{folder_id}' in parents and trashed = false"
        resp = self._request_with_oauth_retry(
            lambda: self._session.get(
                f"{self.API_BASE}/files",
                headers=self._headers(),
                params={
                    "q": q,
                    "fields": "files(id,name,size,modifiedTime)",
                    "orderBy": "modifiedTime desc",
                    "pageSize": 100,
                },
                timeout=self.timeout,
            )
        )
        resp.raise_for_status()
        entries: list[RemoteBackupEntry] = []
        for item in resp.json().get("files", []):
            name = str(item.get("name", ""))
            if not is_backup_filename(name):
                continue
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=str(item.get("id", "")),
                    name=name,
                    size_bytes=int(item.get("size") or 0),
                    modified_at=str(item.get("modifiedTime", "")),
                    path_display=f"/{self._folder_name()}/{name}",
                )
            )
        return entries

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        safe_id = quote(str(remote_id_or_name).strip(), safe="")
        with self._request_with_oauth_retry(
            lambda: self._session.get(
                f"{self.API_BASE}/files/{safe_id}",
                headers=self._headers(),
                params={"alt": "media"},
                stream=True,
                timeout=max(self.timeout, 120.0),
            )
        ) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        safe_id = quote(str(remote_id_or_name).strip(), safe="")
        resp = self._request_with_oauth_retry(
            lambda: self._session.delete(
                f"{self.API_BASE}/files/{safe_id}",
                headers=self._headers(),
                timeout=self.timeout,
            )
        )
        resp.raise_for_status()
        return True


class OneDriveAPIProvider(CloudBackupProvider):
    """Client REST distant Microsoft OneDrive via Microsoft Graph API v1.0."""

    GRAPH_BASE = "https://graph.microsoft.com/v1.0"

    def _headers(self) -> dict[str, str]:
        token = (self.config.secret or "").strip()
        if not token:
            raise ValueError("Jeton d'accès Microsoft OneDrive manquant.")
        return {"Authorization": f"Bearer {token}"}

    def _folder_rel(self) -> str:
        return quote(sanitize_remote_folder(self.config.remote_folder), safe="/")

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self._request_with_oauth_retry(
                lambda: self._session.get(
                    f"{self.GRAPH_BASE}/me/drive",
                    headers=self._headers(),
                    timeout=self.timeout,
                )
            )
            resp.raise_for_status()
            owner = resp.json().get("owner", {}).get("user", {}).get("displayName", "compte OneDrive")
            return True, f"Connecté au serveur OneDrive : {owner}"
        except Exception as exc:
            return False, f"Échec de connexion OneDrive : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        rel_path = f"{self._folder_rel()}/{quote(fname, safe='')}"
        url = f"{self.GRAPH_BASE}/me/drive/root:/{rel_path}:/content"

        def _do():
            with local_file.open("rb") as fh:
                return self._session.put(
                    url,
                    headers={**self._headers(), "Content-Type": "application/octet-stream"},
                    data=fh,
                    timeout=max(self.timeout, 120.0),
                )

        resp = self._request_with_oauth_retry(_do)
        resp.raise_for_status()
        meta = resp.json()
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=str(meta.get("id", "")),
            name=str(meta.get("name", fname)),
            size_bytes=int(meta.get("size", local_file.stat().st_size)),
            modified_at=str(meta.get("lastModifiedDateTime", "")),
            path_display=f"/{sanitize_remote_folder(self.config.remote_folder)}/{fname}",
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        url = f"{self.GRAPH_BASE}/me/drive/root:/{self._folder_rel()}:/children"
        resp = self._request_with_oauth_retry(
            lambda: self._session.get(url, headers=self._headers(), timeout=self.timeout)
        )
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        entries: list[RemoteBackupEntry] = []
        for item in resp.json().get("value", []):
            if "folder" in item:
                continue
            name = str(item.get("name", ""))
            if not is_backup_filename(name):
                continue
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=str(item.get("id", "")),
                    name=name,
                    size_bytes=int(item.get("size", 0)),
                    modified_at=str(item.get("lastModifiedDateTime", "")),
                    path_display=f"/{sanitize_remote_folder(self.config.remote_folder)}/{name}",
                )
            )
        entries.sort(key=lambda e: (e.modified_at, e.name), reverse=True)
        return entries

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        safe_id = quote(str(remote_id_or_name).strip(), safe="")
        url = f"{self.GRAPH_BASE}/me/drive/items/{safe_id}/content"
        with self._request_with_oauth_retry(
            lambda: self._session.get(
                url, headers=self._headers(), stream=True, timeout=max(self.timeout, 120.0)
            )
        ) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        safe_id = quote(str(remote_id_or_name).strip(), safe="")
        resp = self._request_with_oauth_retry(
            lambda: self._session.delete(
                f"{self.GRAPH_BASE}/me/drive/items/{safe_id}",
                headers=self._headers(),
                timeout=self.timeout,
            )
        )
        resp.raise_for_status()
        return True
