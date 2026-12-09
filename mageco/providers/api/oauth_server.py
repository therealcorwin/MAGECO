"""Serveur HTTP/HTTPS local temporaire pour capturer le code d'autorisation OAuth / Open Banking."""
from __future__ import annotations

import datetime
import hmac
import ipaddress
import logging
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from mageco.utils.paths import ensure_secure_dir, get_ssl_dir
from mageco.utils.security import is_loopback_host, restrict_path_permissions

logger = logging.getLogger(__name__)

HTML_SUCCESS_PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>MAGECO — Autorisation bancaire réussie</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #0F172A;
            color: #E2E8F0;
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100vh;
            margin: 0;
        }
        .card {
            background-color: #1E293B;
            border: 1px solid #334155;
            border-radius: 16px;
            padding: 40px;
            max-width: 480px;
            text-align: center;
            box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.5);
        }
        .icon {
            font-size: 54px;
            margin-bottom: 16px;
        }
        h1 {
            color: #38BDF8;
            font-size: 24px;
            margin: 0 0 12px 0;
            font-weight: 700;
        }
        p {
            font-size: 15px;
            line-height: 1.6;
            color: #94A3B8;
            margin: 0 0 24px 0;
        }
        .badge {
            display: inline-block;
            background: rgba(16, 185, 129, 0.15);
            color: #34D399;
            border: 1px solid #10B981;
            padding: 6px 14px;
            border-radius: 9999px;
            font-size: 13px;
            font-weight: 600;
            margin-bottom: 20px;
        }
    </style>
</head>
<body>
    <div class="card">
        <div class="icon">🏦</div>
        <div class="badge">✓ Autorisation reçue</div>
        <h1>Connexion bancaire validée</h1>
        <p>MAGECO a bien réceptionné votre autorisation bancaire sécurisée.<br><br>Vous pouvez fermer cet onglet et revenir dans l'application pour finaliser la synchronisation.</p>
    </div>
</body>
</html>
"""

HTML_ERROR_PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>MAGECO — Erreur d'autorisation</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #0F172A;
            color: #E2E8F0;
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100vh;
            margin: 0;
        }
        .card {
            background-color: #1E293B;
            border: 1px solid #334155;
            border-radius: 16px;
            padding: 40px;
            max-width: 480px;
            text-align: center;
            box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.5);
        }
        .icon {
            font-size: 54px;
            margin-bottom: 16px;
        }
        h1 {
            color: #F87171;
            font-size: 24px;
            margin: 0 0 12px 0;
            font-weight: 700;
        }
        p {
            font-size: 15px;
            line-height: 1.6;
            color: #94A3B8;
            margin: 0 0 24px 0;
        }
    </style>
</head>
<body>
    <div class="card">
        <div class="icon">⚠️</div>
        <h1>Erreur d'autorisation</h1>
        <p>L'autorisation bancaire a été annulée ou a rencontré un problème.<br><br>Veuillez fermer cet onglet et réessayer depuis MAGECO.</p>
    </div>
</body>
</html>
"""


def ensure_self_signed_cert(cert_dir: Path | None = None) -> tuple[Path, Path]:
    """
    Génère ou charge un certificat TLS auto-signé valide pour localhost et 127.0.0.1.

    Returns:
        tuple[Path, Path]: (cert_path, key_path)
    """
    directory = ensure_secure_dir(cert_dir or get_ssl_dir())

    cert_path = directory / "localhost.crt"
    key_path = directory / "localhost.key"

    # Vérifier si un certificat existant est toujours valide
    if cert_path.is_file() and key_path.is_file():
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            now = datetime.datetime.now(datetime.timezone.utc)
            if cert.not_valid_after_utc > now + datetime.timedelta(days=1):
                return cert_path, key_path
        except Exception as e:
            logger.debug(f"Recréation du certificat TLS suite à erreur : {e}")

    # Générer une clé RSA 2048-bit
    key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    now = datetime.datetime.now(datetime.timezone.utc)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MAGECO"),
    ])

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365 * 2))  # Valide 2 ans
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
            ]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    key_bytes = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)

    tmp_key = key_path.with_suffix(".key.tmp")
    tmp_key.write_bytes(key_bytes)
    restrict_path_permissions(tmp_key, is_dir=False)
    tmp_key.replace(key_path)
    restrict_path_permissions(key_path, is_dir=False)
    cert_path.write_bytes(cert_bytes)

    return cert_path, key_path


def extract_oauth_params(url_or_text: str) -> dict[str, str | None]:
    """
    Extrait les paramètres OAuth (code, state, error, error_description)
    depuis une URL complète, une query string, ou un code brut copié/collé.
    """
    text = (url_or_text or "").strip()
    result: dict[str, str | None] = {
        "code": None,
        "state": None,
        "error": None,
        "error_description": None,
    }
    if not text:
        return result

    # Si le texte contient des marqueurs d'URL ou query string
    if (
        "?" in text
        or "&" in text
        or text.startswith("http://")
        or text.startswith("https://")
        or text.startswith("/")
        or "code=" in text
        or "error=" in text
    ):
        try:
            if text.startswith("http://") or text.startswith("https://"):
                dummy_url = text
            elif text.startswith("/"):
                dummy_url = "http://dummy" + text
            else:
                dummy_url = "http://dummy/?" + text.lstrip("?")
            parsed = urlparse(dummy_url)
            params = parse_qs(parsed.query)

            if "code" in params and params["code"]:
                result["code"] = params["code"][0].strip()
            if "state" in params and params["state"]:
                result["state"] = params["state"][0].strip()
            if "error" in params and params["error"]:
                result["error"] = params["error"][0].strip()
            if "error_description" in params and params["error_description"]:
                result["error_description"] = params["error_description"][0].strip()

            if result["code"] or result["error"]:
                return result
        except Exception as exc:
            logger.debug(f"Erreur d'analyse URL OAuth : {exc}")

    # Fallback : texte direct ne contenant pas d'espace ni d'URL ni de chemin
    if not result["code"] and not result["error"]:
        if " " not in text and not text.startswith("http") and not text.startswith("/"):
            result["code"] = text

    return result


class _CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Silence standard HTTP server access logs
        return

    def do_GET(self):
        server: OAuthCallbackServer = self.server  # type: ignore
        req_path = urlparse(self.path).path or "/"

        # Ignorer les requêtes parasites du navigateur (ex: /favicon.ico) sans interrompre l'attente OAuth
        if server.expected_path and req_path.rstrip("/") != server.expected_path.rstrip("/"):
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b"Not Found")
            return

        params = extract_oauth_params(self.path)
        code = params.get("code")
        state = params.get("state")
        error = params.get("error")
        error_desc = params.get("error_description")

        if server.expected_state is not None and not hmac.compare_digest(
            state or "", server.expected_state
        ):
            server.auth_code = None
            server.auth_state = state
            server.auth_error = "Échec de vérification de sécurité OAuth (paramètre state invalide)."
            body = HTML_ERROR_PAGE.encode("utf-8")
            status = 400
        elif code:
            server.auth_code = code
            server.auth_state = state
            body = HTML_SUCCESS_PAGE.encode("utf-8")
            status = 200
        else:
            server.auth_error = error_desc or error or "Autorisation refusée ou code manquant"
            server.auth_state = state
            body = HTML_ERROR_PAGE.encode("utf-8")
            status = 400

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

        server.event.set()


class OAuthCallbackServer(HTTPServer):
    """Serveur HTTP/HTTPS éphémère loopback pour intercepter la redirection OAuth."""

    def __init__(
        self,
        redirect_url: str = "http://localhost:8080/callback",
        cert_path: Path | str | None = None,
        key_path: Path | str | None = None,
        expected_state: str | None = None,
    ):
        parsed = urlparse(redirect_url)
        raw_host = parsed.hostname or "127.0.0.1"
        if not is_loopback_host(raw_host):
            raise ValueError(
                f"Sécurité : l'URL de redirection OAuth doit écouter sur localhost / 127.0.0.1 (reçu : '{raw_host}')."
            )
        host = "::1" if raw_host.strip("[]") == "::1" else "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 8080)
        self.is_https = parsed.scheme.lower() == "https"
        self.expected_path = parsed.path or "/callback"
        self.expected_state = expected_state

        super().__init__((host, port), _CallbackHandler)

        if self.is_https:
            self._setup_ssl(cert_path=cert_path, key_path=key_path)

        self.event = threading.Event()
        self.auth_code: str | None = None
        self.auth_state: str | None = None
        self.auth_error: str | None = None
        self._thread: threading.Thread | None = None

    def _setup_ssl(
        self,
        cert_path: Path | str | None = None,
        key_path: Path | str | None = None,
    ) -> None:
        """Configure le contexte SSL/TLS sur la socket du serveur."""
        if not cert_path or not key_path:
            c_path, k_path = ensure_self_signed_cert()
        else:
            c_path, k_path = Path(cert_path), Path(key_path)

        ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ssl_ctx.load_cert_chain(certfile=str(c_path), keyfile=str(k_path))
        self.socket = ssl_ctx.wrap_socket(self.socket, server_side=True)
        logger.info(f"Serveur OAuth démarré en HTTPS sécurisé (certificat: {c_path})")

    def start_listening(self) -> None:
        """Démarre l'écoute dans un thread d'arrière-plan."""
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()

    def wait_for_callback(self, timeout: float = 120.0) -> tuple[str | None, str | None, str | None]:
        """
        Attend la réception de la redirection.

        Returns:
            (code, state, error)
        """
        is_set = self.event.wait(timeout=timeout)
        self.stop()
        if not is_set:
            return None, None, "Délai d'attente d'autorisation dépassé (timeout)."
        return self.auth_code, self.auth_state, self.auth_error

    def stop(self) -> None:
        """Arrête le serveur HTTP et libère le port."""
        try:
            self.shutdown()
            self.server_close()
        except Exception as e:
            logger.debug(f"Erreur lors de la fermeture du serveur OAuth: {e}")

