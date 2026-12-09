"""Clients HTTPS WebDAV et Object Storage compatible Amazon S3 (AWS SigV4)."""
from __future__ import annotations

from datetime import datetime, UTC
import hashlib
import hmac
from pathlib import Path
from urllib.parse import quote, unquote, urlparse
import xml.etree.ElementTree as ET

from mageco.utils.security import is_safe_https_url, validate_xml_no_dtd

from .base import CloudBackupProvider
from .models import (
    RemoteBackupEntry,
    default_pcloud_endpoint,
    is_backup_filename,
    sanitize_remote_filename,
    sanitize_remote_folder,
)


class WebDAVCloudProvider(CloudBackupProvider):
    """Client HTTPS WebDAV distant (pCloud WebDAV, Infomaniak kDrive, Nextcloud, OwnCloud, NAS Synology)."""

    def _base_url(self) -> str:
        url = (self.config.endpoint_url or "").strip().rstrip("/")
        if not url and self.config.provider_id == "pcloud":
            url = default_pcloud_endpoint("webdav", self.config.region)
        if not is_safe_https_url(url):
            raise ValueError(
                "L'URL du serveur WebDAV doit être une adresse HTTPS valide sans identifiants intégrés."
            )
        return url

    def _auth(self) -> tuple[str, str]:
        user = (self.config.username or "").strip()
        pwd = self.config.secret or ""
        if not user or not pwd:
            raise ValueError("Identifiant et mot de passe WebDAV requis.")
        return (user, pwd)

    def _folder_url(self) -> str:
        sub = quote(sanitize_remote_folder(self.config.remote_folder), safe="/")
        return f"{self._base_url()}/{sub}"

    def _ensure_folder(self) -> None:
        base = self._base_url()
        parts = sanitize_remote_folder(self.config.remote_folder).split("/")
        current = base
        for part in parts:
            current = f"{current}/{quote(part, safe='')}"
            resp = self._session.request("MKCOL", current, auth=self._auth(), timeout=self.timeout)
            if resp.status_code not in (200, 201, 204, 301, 405):
                resp.raise_for_status()

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self._session.request(
                "PROPFIND",
                self._base_url() + "/",
                auth=self._auth(),
                headers={"Depth": "0"},
                timeout=self.timeout,
            )
            if resp.status_code in (200, 207):
                host = urlparse(self._base_url()).hostname or self._base_url()
                return True, f"Connexion WebDAV HTTPS validée ({host})."
            return False, f"Réponse serveur WebDAV inattendue (HTTP {resp.status_code})."
        except Exception as exc:
            return False, f"Échec de connexion WebDAV : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        self._ensure_folder()
        url = f"{self._folder_url()}/{quote(fname, safe='')}"
        with local_file.open("rb") as fh:
            resp = self._session.put(
                url,
                auth=self._auth(),
                headers={"Content-Type": "application/octet-stream"},
                data=fh,
                timeout=max(self.timeout, 120.0),
            )
        resp.raise_for_status()
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=fname,
            name=fname,
            size_bytes=local_file.stat().st_size,
            modified_at=datetime.now(tz=UTC).isoformat(),
            path_display=f"/{sanitize_remote_folder(self.config.remote_folder)}/{fname}",
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        resp = self._session.request(
            "PROPFIND",
            self._folder_url() + "/",
            auth=self._auth(),
            headers={"Depth": "1"},
            timeout=self.timeout,
        )
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        entries: list[RemoteBackupEntry] = []
        validate_xml_no_dtd(resp.content, context="WebDAV")
        root = ET.fromstring(resp.content)  # noqa: S314  # nosec B314
        for response_el in root.findall(".//{DAV:}response"):
            href_el = response_el.find("{DAV:}href")
            if href_el is None or not href_el.text:
                continue
            href_path = unquote(urlparse(href_el.text).path).rstrip("/")
            name = Path(href_path).name
            if not is_backup_filename(name):
                continue
            size_el = response_el.find(".//{DAV:}getcontentlength")
            mod_el = response_el.find(".//{DAV:}getlastmodified")
            size_txt = size_el.text if size_el is not None else None
            size = int(size_txt) if size_txt and size_txt.isdigit() else 0
            modified = (mod_el.text or "").strip() if mod_el is not None else ""
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=name,
                    name=name,
                    size_bytes=size,
                    modified_at=modified,
                    path_display=f"/{sanitize_remote_folder(self.config.remote_folder)}/{name}",
                )
            )
        entries.sort(key=lambda e: e.name, reverse=True)
        return entries

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        fname = sanitize_remote_filename(remote_id_or_name)
        url = f"{self._folder_url()}/{quote(fname, safe='')}"
        with self._session.get(
            url, auth=self._auth(), stream=True, timeout=max(self.timeout, 120.0)
        ) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        fname = sanitize_remote_filename(remote_id_or_name)
        url = f"{self._folder_url()}/{quote(fname, safe='')}"
        resp = self._session.delete(url, auth=self._auth(), timeout=self.timeout)
        resp.raise_for_status()
        return True


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3CompatibleProvider(CloudBackupProvider):
    """
    Client S3 HTTPS distant avec signature AWS SigV4 (zéro dépendance externe).
    Compatible AWS S3, OVH Object Storage, Scaleway, Backblaze B2, Cloudflare R2, Wasabi, MinIO.
    """

    def _endpoint(self) -> str:
        url = (self.config.endpoint_url or "").strip().rstrip("/")
        if not is_safe_https_url(url):
            raise ValueError("L'endpoint S3 doit être une URL HTTPS valide (ex. https://s3.eu-west-3.amazonaws.com).")
        return url

    def _bucket(self) -> str:
        bucket = (self.config.bucket or "").strip().strip("/")
        if not bucket or "/" in bucket or " " in bucket:
            raise ValueError("Nom de bucket S3 invalide ou manquant.")
        return bucket

    def _region(self) -> str:
        return (self.config.region or "eu-west-3").strip() or "us-east-1"

    def _credentials(self) -> tuple[str, str]:
        access_key = (self.config.username or "").strip()
        secret_key = (self.config.secret or "").strip()
        if not access_key or not secret_key:
            raise ValueError("Access Key ID et Secret Access Key S3 requis.")
        return access_key, secret_key

    def _prefix(self) -> str:
        return sanitize_remote_folder(self.config.remote_folder) + "/"

    def _sign_request(
        self,
        method: str,
        canonical_uri: str,
        *,
        query_params: dict[str, str] | None = None,
        payload_sha256: str,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[str, dict[str, str]]:
        endpoint = self._endpoint()
        parsed = urlparse(endpoint)
        host = parsed.netloc
        access_key, secret_key = self._credentials()
        region = self._region()
        service = "s3"

        now = datetime.now(tz=UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")

        base_path = parsed.path.rstrip("/")
        full_uri = f"{base_path}{canonical_uri}"
        encoded_uri = quote(full_uri, safe="/-_.~")

        sorted_params = sorted((query_params or {}).items())
        canonical_qs = "&".join(
            f"{quote(str(k), safe='-_.~')}={quote(str(v), safe='-_.~')}"
            for k, v in sorted_params
        )

        headers_to_sign: dict[str, str] = {
            "host": host,
            "x-amz-content-sha256": payload_sha256,
            "x-amz-date": amz_date,
        }
        if extra_headers:
            for k, v in extra_headers.items():
                headers_to_sign[k.lower()] = v.strip()

        sorted_hdr_keys = sorted(headers_to_sign.keys())
        canonical_headers = "".join(f"{k}:{headers_to_sign[k]}\n" for k in sorted_hdr_keys)
        signed_headers = ";".join(sorted_hdr_keys)

        canonical_request = "\n".join(
            [method, encoded_uri, canonical_qs, canonical_headers, signed_headers, payload_sha256]
        )
        credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        k_date = _hmac_sha256(f"AWS4{secret_key}".encode(), date_stamp)
        k_region = _hmac_sha256(k_date, region)
        k_service = _hmac_sha256(k_region, service)
        k_signing = _hmac_sha256(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        auth_header = (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        final_headers = {
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_sha256,
            "Authorization": auth_header,
        }
        if extra_headers:
            final_headers.update(extra_headers)

        url = f"{parsed.scheme}://{host}{encoded_uri}"
        if canonical_qs:
            url = f"{url}?{canonical_qs}"
        return url, final_headers

    def test_connection(self) -> tuple[bool, str]:
        try:
            empty_hash = hashlib.sha256(b"").hexdigest()
            bucket = self._bucket()
            url, headers = self._sign_request(
                "GET",
                f"/{bucket}",
                query_params={"list-type": "2", "max-keys": "1", "prefix": self._prefix()},
                payload_sha256=empty_hash,
            )
            resp = self._session.get(url, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
            host = urlparse(self._endpoint()).hostname or self._endpoint()
            return True, f"Connecté au bucket S3 « {bucket} » sur {host} ({self._region()})."
        except Exception as exc:
            return False, f"Échec de connexion S3 : {exc}"

    def upload(self, local_file: Path, remote_name: str | None = None) -> RemoteBackupEntry:
        fname = sanitize_remote_filename(remote_name or local_file.name)
        key = f"{self._prefix()}{fname}"
        data = local_file.read_bytes()
        payload_hash = hashlib.sha256(data).hexdigest()
        bucket = self._bucket()
        url, headers = self._sign_request(
            "PUT",
            f"/{bucket}/{key}",
            payload_sha256=payload_hash,
            extra_headers={"Content-Type": "application/octet-stream"},
        )
        resp = self._session.put(
            url, headers=headers, data=data, timeout=max(self.timeout, 120.0)
        )
        resp.raise_for_status()
        return RemoteBackupEntry(
            provider_id=self.config.provider_id,
            remote_id=key,
            name=fname,
            size_bytes=len(data),
            modified_at=datetime.now(tz=UTC).isoformat(),
            path_display=f"s3://{bucket}/{key}",
        )

    def list_backups(self) -> list[RemoteBackupEntry]:
        empty_hash = hashlib.sha256(b"").hexdigest()
        bucket = self._bucket()
        url, headers = self._sign_request(
            "GET",
            f"/{bucket}",
            query_params={"list-type": "2", "prefix": self._prefix()},
            payload_sha256=empty_hash,
        )
        resp = self._session.get(url, headers=headers, timeout=self.timeout)
        resp.raise_for_status()
        entries: list[RemoteBackupEntry] = []
        validate_xml_no_dtd(resp.content, context="S3")
        root = ET.fromstring(resp.content)  # noqa: S314  # nosec B314
        ns = ""
        if root.tag.startswith("{"):
            ns = root.tag.split("}")[0] + "}"
        for item in root.findall(f".//{ns}Contents"):
            key_el = item.find(f"{ns}Key")
            if key_el is None or not key_el.text:
                continue
            key = key_el.text.strip()
            name = Path(key).name
            if not is_backup_filename(name):
                continue
            size_el = item.find(f"{ns}Size")
            mod_el = item.find(f"{ns}LastModified")
            size_txt = size_el.text if size_el is not None else None
            entries.append(
                RemoteBackupEntry(
                    provider_id=self.config.provider_id,
                    remote_id=key,
                    name=name,
                    size_bytes=int(size_txt) if size_txt and size_txt.isdigit() else 0,
                    modified_at=(mod_el.text or "").strip() if mod_el is not None else "",
                    path_display=f"s3://{bucket}/{key}",
                )
            )
        entries.sort(key=lambda e: (e.modified_at, e.name), reverse=True)
        return entries

    def _resolve_object_key(self, remote_id_or_name: str) -> str:
        """Confine toute clé objet S3 au préfixe du dossier de sauvegarde configuré."""
        prefix = self._prefix()
        if "/" in remote_id_or_name:
            cleaned = remote_id_or_name.replace("\\", "/").lstrip("/")
            parts = [p for p in cleaned.split("/") if p]
            if ".." in parts or not cleaned.startswith(prefix):
                raise ValueError("Clé S3 hors du préfixe de sauvegarde autorisé.")
            return cleaned
        return f"{prefix}{sanitize_remote_filename(remote_id_or_name)}"

    def download(self, remote_id_or_name: str, dest_path: Path) -> Path:
        key = self._resolve_object_key(remote_id_or_name)
        empty_hash = hashlib.sha256(b"").hexdigest()
        bucket = self._bucket()
        url, headers = self._sign_request("GET", f"/{bucket}/{key}", payload_sha256=empty_hash)
        with self._session.get(
            url, headers=headers, stream=True, timeout=max(self.timeout, 120.0)
        ) as r:
            return self._stream_response_to_file(r, dest_path)

    def delete(self, remote_id_or_name: str) -> bool:
        key = self._resolve_object_key(remote_id_or_name)
        empty_hash = hashlib.sha256(b"").hexdigest()
        bucket = self._bucket()
        url, headers = self._sign_request("DELETE", f"/{bucket}/{key}", payload_sha256=empty_hash)
        resp = self._session.delete(url, headers=headers, timeout=self.timeout)
        resp.raise_for_status()
        return True
