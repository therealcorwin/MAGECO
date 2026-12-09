"""Helpers OAuth2 (PKCE S256, échange de code et rafraîchissement de jeton) pour les Clouds distants."""
from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import requests

from .base import HTTPSOnlyRedirectSession
from .models import (
    DEFAULT_HTTP_TIMEOUT,
    DEFAULT_OAUTH_REDIRECT_URL,
    CloudDestinationConfig,
    default_pcloud_endpoint,
)


def generate_pkce_pair() -> tuple[str, str]:
    """Génère une paire `(code_verifier, code_challenge)` PKCE S256 (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_oauth_authorization_url(
    config: CloudDestinationConfig,
    *,
    state: str,
    code_challenge: str | None = None,
) -> str:
    """Construit l'URL d'autorisation OAuth2 dans le navigateur pour le Cloud distant."""
    cid = (config.client_id or "").strip()
    if not cid:
        raise ValueError("Le Client ID / App Key OAuth2 est requis pour la connexion via navigateur.")
    redirect_uri = (config.redirect_url or DEFAULT_OAUTH_REDIRECT_URL).strip()

    if config.provider_id == "pcloud":
        params = {
            "client_id": cid,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"https://my.pcloud.com/oauth2/authorize?{urlencode(params)}"

    if config.provider_id == "google_drive":
        params = {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/drive.file",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        if code_challenge:
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    if config.provider_id == "onedrive":
        params = {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "Files.ReadWrite offline_access User.Read",
            "state": state,
        }
        if code_challenge:
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return f"https://login.microsoftonline.com/common/oauth2/v2.0/authorize?{urlencode(params)}"

    if config.provider_id == "dropbox":
        params = {
            "client_id": cid,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "token_access_type": "offline",
            "state": state,
        }
        if code_challenge:
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return f"https://www.dropbox.com/oauth2/authorize?{urlencode(params)}"

    raise ValueError(f"OAuth2 navigateur non disponible pour '{config.provider_id}'.")


def exchange_oauth_code(
    config: CloudDestinationConfig,
    code: str,
    *,
    code_verifier: str | None = None,
    session: requests.Session | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> dict[str, str]:
    """Échange le code OAuth2 contre `(access_token, refresh_token)` auprès du serveur distant."""
    http = session or HTTPSOnlyRedirectSession()
    cid = (config.client_id or "").strip()
    csec = (config.client_secret or "").strip()
    redirect_uri = (config.redirect_url or DEFAULT_OAUTH_REDIRECT_URL).strip()
    if not cid or not code:
        raise ValueError("Client ID et code d'autorisation requis.")

    if config.provider_id == "pcloud":
        if not csec:
            raise ValueError("Le Client Secret pCloud est requis pour l'échange du code OAuth2.")
        base = default_pcloud_endpoint("api", config.region)
        resp = http.post(
            f"{base}/oauth2_token",
            data={"client_id": cid, "client_secret": csec, "code": code},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if int(data.get("result", 0)) != 0 or not data.get("access_token"):
            raise RuntimeError(f"Échec OAuth2 pCloud : {data.get('error', data)}")
        return {"access_token": str(data["access_token"]), "refresh_token": ""}

    token_specs = {
        "google_drive": ("https://oauth2.googleapis.com/token", None),
        "onedrive": (
            "https://login.microsoftonline.com/common/oauth2/v2.0/token",
            "Files.ReadWrite offline_access User.Read",
        ),
        "dropbox": ("https://api.dropboxapi.com/oauth2/token", None),
    }
    spec = token_specs.get(config.provider_id)
    if spec is None:
        raise ValueError(f"OAuth2 non pris en charge pour '{config.provider_id}'.")

    token_url, scope = spec
    payload: dict[str, str] = {
        "code": code,
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    if scope:
        payload["scope"] = scope
    if csec:
        payload["client_secret"] = csec
    if code_verifier:
        payload["code_verifier"] = code_verifier

    resp = http.post(token_url, data=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return {
        "access_token": str(data["access_token"]),
        "refresh_token": str(data.get("refresh_token", "")),
    }


def refresh_oauth_access_token(
    config: CloudDestinationConfig,
    *,
    session: requests.Session | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> tuple[str, str]:
    """Renouvelle un `access_token` expiré à l'aide du `refresh_token` OAuth2."""
    rtok = (config.refresh_token or "").strip()
    cid = (config.client_id or "").strip()
    csec = (config.client_secret or "").strip()
    if not rtok or not cid:
        raise ValueError("Refresh Token et Client ID requis pour renouveler la session OAuth2.")

    http = session or HTTPSOnlyRedirectSession()
    payload: dict[str, str] = {
        "grant_type": "refresh_token",
        "refresh_token": rtok,
        "client_id": cid,
    }
    if csec:
        payload["client_secret"] = csec

    if config.provider_id == "google_drive":
        token_url = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105
    elif config.provider_id == "onedrive":
        token_url = "https://login.microsoftonline.com/common/oauth2/v2.0/token"  # noqa: S105  # nosec B105
        payload["scope"] = "Files.ReadWrite offline_access User.Read"
    elif config.provider_id == "dropbox":
        token_url = "https://api.dropboxapi.com/oauth2/token"  # noqa: S105  # nosec B105
    else:
        raise ValueError(f"Renouvellement OAuth2 non pris en charge pour '{config.provider_id}'.")

    resp = http.post(token_url, data=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    new_access = str(data["access_token"])
    new_refresh = str(data.get("refresh_token") or rtok)
    return new_access, new_refresh
