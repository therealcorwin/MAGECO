"""Workers Qt (QThread) pour les sauvegardes locales, OAuth2 et synchronisations Cloud."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from PySide6.QtCore import QThread, Signal

from mageco.db.database import Database, get_connection_db_file
from mageco.providers.api.oauth_server import OAuthCallbackServer
from mageco.providers.cloud import (
    CloudDestinationConfig,
    build_cloud_provider,
    exchange_oauth_code,
)
from mageco.services.backup_service import BackupService


class CloudTestWorker(QThread):
    """Teste la connexion HTTPS à un serveur Cloud distant en arrière-plan."""

    finished_test = Signal(bool, str)
    tokens_refreshed = Signal(str, str, str)  # provider_id, access_token, refresh_token

    def __init__(self, config: CloudDestinationConfig, parent=None):
        super().__init__(parent)
        self.config = config

    def run(self):
        try:
            provider = build_cloud_provider(
                self.config,
                on_token_refreshed=lambda a, r: self.tokens_refreshed.emit(
                    self.config.provider_id, a, r
                ),
            )
            ok, msg = provider.test_connection()
            self.finished_test.emit(ok, msg)
        except Exception as exc:
            self.finished_test.emit(False, str(exc))


class CloudOAuthWorker(QThread):
    """Attend le retour OAuth2 du navigateur et échange le code contre un jeton distant."""

    oauth_finished = Signal(str, str)  # access_token, refresh_token
    oauth_failed = Signal(str)

    def __init__(
        self,
        config: CloudDestinationConfig,
        server: OAuthCallbackServer,
        *,
        code_verifier: str | None = None,
        timeout: float = 180.0,
        parent=None,
    ):
        super().__init__(parent)
        self.config = config
        self.server = server
        self.code_verifier = code_verifier
        self.timeout = timeout

    def run(self):
        try:
            code, _state, err = self.server.wait_for_callback(timeout=self.timeout)
            if err or not code:
                self.oauth_failed.emit(err or "Autorisation OAuth2 annulée ou expirée.")
                return
            tokens = exchange_oauth_code(
                self.config, code, code_verifier=self.code_verifier
            )
            self.oauth_finished.emit(
                tokens.get("access_token", ""),
                tokens.get("refresh_token", ""),
            )
        except Exception as exc:
            self.oauth_failed.emit(str(exc))

    def stop(self):
        self.server.stop()


class BackupSyncWorker(QThread):
    """Exécute la sauvegarde locale + envoi HTTPS vers les serveurs Cloud actifs."""

    progress_changed = Signal(str)
    sync_finished = Signal(object)  # BackupSyncResult
    sync_failed = Signal(str)

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        encrypt_password: str | None = None,
        cloud_ids: list[str] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.encrypt_password = encrypt_password
        self.cloud_ids = cloud_ids

    def run(self):
        worker_db: Database | None = None
        try:
            db_file = get_connection_db_file(self.conn)
            if db_file:
                worker_db = Database(db_file)
                service = BackupService(worker_db.connect())
            else:
                service = BackupService(self.conn)

            result = service.create_backup_and_sync_clouds(
                cloud_ids=self.cloud_ids,
                encrypt_password=self.encrypt_password,
                on_progress=self.progress_changed.emit,
            )
            self.sync_finished.emit(result)
        except Exception as exc:
            self.sync_failed.emit(str(exc))
        finally:
            if worker_db is not None:
                worker_db.close()


class CloudListWorker(QThread):
    """Liste les sauvegardes distantes d'un serveur Cloud en arrière-plan."""

    list_finished = Signal(list)
    list_failed = Signal(str)
    tokens_refreshed = Signal(str, str, str)  # provider_id, access_token, refresh_token

    def __init__(self, config: CloudDestinationConfig, parent=None):
        super().__init__(parent)
        self.config = config

    def run(self):
        try:
            provider = build_cloud_provider(
                self.config,
                on_token_refreshed=lambda a, r: self.tokens_refreshed.emit(
                    self.config.provider_id, a, r
                ),
            )
            entries = provider.list_backups()
            self.list_finished.emit(entries)
        except Exception as exc:
            self.list_failed.emit(str(exc))


class CloudDownloadWorker(QThread):
    """Télécharge une sauvegarde depuis un serveur Cloud distant vers un dossier temporaire."""

    download_finished = Signal(str)
    download_failed = Signal(str)
    tokens_refreshed = Signal(str, str, str)  # provider_id, access_token, refresh_token

    def __init__(
        self,
        config: CloudDestinationConfig,
        remote_id: str,
        filename: str,
        dest_dir: Path,
        parent=None,
    ):
        super().__init__(parent)
        self.config = config
        self.remote_id = remote_id
        self.filename = filename
        self.dest_dir = dest_dir

    def run(self):
        try:
            provider = build_cloud_provider(
                self.config,
                on_token_refreshed=lambda a, r: self.tokens_refreshed.emit(
                    self.config.provider_id, a, r
                ),
            )
            safe_name = Path(self.filename or "backup.mageco.bak").name
            dest = self.dest_dir / safe_name
            downloaded = provider.download(self.remote_id, dest)
            self.download_finished.emit(str(downloaded))
        except Exception as exc:
            self.download_failed.emit(str(exc))
