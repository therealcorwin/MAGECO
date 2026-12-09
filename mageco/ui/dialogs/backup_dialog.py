"""Dialogue de gestion des sauvegardes locales (application) et des serveurs Cloud distants."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import secrets
import sqlite3
import tempfile

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.providers.api.oauth_server import OAuthCallbackServer
from mageco.providers.cloud import (
    CLOUD_PROVIDERS_BY_ID,
    CLOUD_PROVIDERS_CATALOG,
    DEFAULT_CLOUD_SUBFOLDER,
    DEFAULT_OAUTH_REDIRECT_URL,
    CloudDestinationConfig,
    RemoteBackupEntry,
    build_oauth_authorization_url,
    default_pcloud_endpoint,
    generate_pkce_pair,
)
from mageco.services.backup_service import (
    ZSTD_AVAILABLE,
    BackupService,
    BackupSyncResult,
    format_file_size,
    inspect_backup_file,
)
from mageco.ui.dialogs.backup_workers import (
    BackupSyncWorker,
    CloudDownloadWorker,
    CloudListWorker,
    CloudOAuthWorker,
    CloudTestWorker,
)
from mageco.utils.vault import VaultManager


def _format_iso_short(iso_str: str) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%d/%m/%Y %H:%M")
    except Exception:
        return iso_str[:19]


class BackupCloudDialog(QDialog):
    """Fenêtre de gestion des sauvegardes locales (application) et des serveurs Cloud distants."""

    backup_restored = Signal()
    settings_saved = Signal()

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.service = BackupService(conn)
        self._settings = self.service.get_settings()
        self._current_provider_id: str = CLOUD_PROVIDERS_CATALOG[0].id
        self._remote_entries: list[RemoteBackupEntry] = []
        self._active_worker: QThread | None = None
        self._oauth_worker: CloudOAuthWorker | None = None
        self._dl_tempdir: tempfile.TemporaryDirectory | None = None

        self.setWindowTitle("Sauvegarde Locale & Serveurs Cloud distants — MAGECO")
        self.setMinimumSize(900, 650)
        self.resize(980, 700)

        self._init_ui()
        self._load_local_tab()
        self._populate_cloud_list()
        self._select_cloud_row(0)

    # ------------------------------------------------------------------
    # Construction de l'interface
    # ------------------------------------------------------------------

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = QLabel("💾 Sauvegardes Locales & Serveurs Cloud distants")
        header.setStyleSheet("font-size: 20px; font-weight: 700; color: #38BDF8;")
        root.addWidget(header)

        subtitle = QLabel(
            "Sauvegardez votre base SQLite en local pour l'application (Zstandard .db.zst + chiffrement E2E Argon2id/AES-256-GCM) "
            "et paramétrez vos connexions HTTPS vers vos serveurs Cloud distants : pCloud (API EU/US ou WebDAV), "
            "Google Drive, OneDrive, Dropbox, Infomaniak kDrive, Nextcloud/WebDAV et S3 (AWS, OVH, Scaleway, Backblaze B2, R2)."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #94A3B8; font-size: 12px;")
        root.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_local_tab(), "💾 Sauvegarde Locale (Application)")
        self.tabs.addTab(self._build_clouds_tab(), "☁️ Serveurs Cloud distants (7)")
        self.tabs.addTab(self._build_restore_cloud_tab(), "♻️ Restaurer depuis un Cloud distant")
        root.addWidget(self.tabs, stretch=1)

        footer = QHBoxLayout()
        self.lbl_global_status = QLabel("")
        self.lbl_global_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        footer.addWidget(self.lbl_global_status, stretch=1)

        btn_close = QPushButton("Fermer")
        btn_close.setProperty("class", "Secondary")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _build_local_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        opt_card = QFrame()
        opt_card.setProperty("class", "Card")
        opt_form = QFormLayout(opt_card)
        opt_form.setSpacing(10)

        dir_row = QHBoxLayout()
        self.input_local_dir = QLineEdit()
        self.input_local_dir.setPlaceholderText(str(self.service.get_local_backup_dir()))
        btn_browse_local = QPushButton("Parcourir...")
        btn_browse_local.setProperty("class", "Secondary")
        btn_browse_local.clicked.connect(self._browse_local_dir)
        btn_open_local = QPushButton("📂 Ouvrir")
        btn_open_local.setProperty("class", "Secondary")
        btn_open_local.clicked.connect(self._open_local_dir)
        dir_row.addWidget(self.input_local_dir, stretch=1)
        dir_row.addWidget(btn_browse_local)
        dir_row.addWidget(btn_open_local)
        opt_form.addRow("Dossier local :", dir_row)

        comp_ret_row = QHBoxLayout()
        self.combo_compression = QComboBox()
        if ZSTD_AVAILABLE:
            self.combo_compression.addItem("Zstandard (.db.zst) — Rapide & compact", "zstd")
        self.combo_compression.addItem("Gzip (.db.gz) — Universel", "gzip")
        self.combo_compression.addItem("Aucune (.db) — SQLite brut", "none")

        self.spin_retention = QSpinBox()
        self.spin_retention.setRange(1, 200)
        self.spin_retention.setSuffix(" sauvegardes conservées")

        comp_ret_row.addWidget(self.combo_compression, stretch=1)
        comp_ret_row.addWidget(QLabel("Rétention :"))
        comp_ret_row.addWidget(self.spin_retention)
        opt_form.addRow("Format & Rotation :", comp_ret_row)

        enc_row = QHBoxLayout()
        self.chk_encrypt = QCheckBox(
            "Chiffrer les sauvegardes (Argon2id + AES-256-GCM — fortement recommandé pour le Cloud)"
        )
        self.chk_encrypt.toggled.connect(self._on_encrypt_toggled)
        enc_row.addWidget(self.chk_encrypt)
        opt_form.addRow("Sécurité E2E :", enc_row)

        self.input_encrypt_pwd = QLineEdit()
        self.input_encrypt_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_encrypt_pwd.setPlaceholderText(
            "Mot de passe de chiffrement (min. 8 car., requis pour restaurer sur un autre PC)"
        )
        opt_form.addRow("Mot de passe :", self.input_encrypt_pwd)

        btn_row = QHBoxLayout()
        self.btn_save_local_opts = QPushButton("💾 Enregistrer les options")
        self.btn_save_local_opts.setProperty("class", "Secondary")
        self.btn_save_local_opts.clicked.connect(self._save_local_options)

        self.btn_backup_local_now = QPushButton("⚡ Sauvegarder en local maintenant")
        self.btn_backup_local_now.clicked.connect(self._run_local_backup_now)

        self.btn_backup_all_now = QPushButton("☁️ Sauvegarder Local + Serveurs Cloud actifs")
        self.btn_backup_all_now.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: 700; padding: 7px 14px; border-radius: 6px;"
        )
        self.btn_backup_all_now.clicked.connect(self._run_full_backup_and_sync)

        btn_row.addWidget(self.btn_save_local_opts)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_backup_local_now)
        btn_row.addWidget(self.btn_backup_all_now)
        opt_form.addRow(btn_row)

        layout.addWidget(opt_card)

        list_hdr = QHBoxLayout()
        list_hdr.addWidget(QLabel("<b>Sauvegardes locales disponibles</b>"))
        list_hdr.addStretch()

        self.btn_restore_external = QPushButton("📂 Restaurer un fichier...")
        self.btn_restore_external.setProperty("class", "Secondary")
        self.btn_restore_external.clicked.connect(self._restore_external_file)

        self.btn_restore_selected = QPushButton("♻️ Restaurer la sélection")
        self.btn_restore_selected.setProperty("class", "Secondary")
        self.btn_restore_selected.clicked.connect(self._restore_selected_local)

        self.btn_delete_selected = QPushButton("🗑️ Supprimer")
        self.btn_delete_selected.setProperty("class", "Danger")
        self.btn_delete_selected.clicked.connect(self._delete_selected_local)

        list_hdr.addWidget(self.btn_restore_external)
        list_hdr.addWidget(self.btn_restore_selected)
        list_hdr.addWidget(self.btn_delete_selected)
        layout.addLayout(list_hdr)

        self.table_local_backups = QTableWidget()
        self.table_local_backups.setColumnCount(4)
        self.table_local_backups.setHorizontalHeaderLabels(["Date", "Fichier", "Taille", "Format"])
        hdr = self.table_local_backups.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_local_backups.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_local_backups.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table_local_backups.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_local_backups.verticalHeader().setVisible(False)
        layout.addWidget(self.table_local_backups, stretch=1)

        return tab

    def _build_clouds_tab(self) -> QWidget:
        tab = QWidget()
        split = QHBoxLayout(tab)
        split.setContentsMargins(12, 12, 12, 12)
        split.setSpacing(14)

        # Liste gauche des 7 serveurs Cloud distants
        left_box = QVBoxLayout()
        left_box.addWidget(QLabel("<b>Serveurs Cloud distants</b>"))

        self.cloud_list = QListWidget()
        self.cloud_list.setMinimumWidth(275)
        self.cloud_list.setMaximumWidth(310)
        self.cloud_list.currentRowChanged.connect(self._on_cloud_selected)
        left_box.addWidget(self.cloud_list, stretch=1)

        self.btn_sync_clouds_tab = QPushButton("☁️ Envoyer vers les serveurs actifs")
        self.btn_sync_clouds_tab.setStyleSheet(
            "background-color: #10B981; color: white; font-weight: 700; padding: 8px 12px; border-radius: 6px;"
        )
        self.btn_sync_clouds_tab.clicked.connect(self._run_full_backup_and_sync)
        left_box.addWidget(self.btn_sync_clouds_tab)

        split.addLayout(left_box)

        # Panneau droit scrollable de paramétrage du serveur distant
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        right_card = QFrame()
        right_card.setProperty("class", "Card")
        right_layout = QVBoxLayout(right_card)
        right_layout.setSpacing(10)

        self.lbl_cloud_title = QLabel("")
        self.lbl_cloud_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFFFFF;")
        right_layout.addWidget(self.lbl_cloud_title)

        self.lbl_cloud_desc = QLabel("")
        self.lbl_cloud_desc.setWordWrap(True)
        self.lbl_cloud_desc.setStyleSheet("color: #94A3B8; font-size: 12px;")
        right_layout.addWidget(self.lbl_cloud_desc)

        self.chk_cloud_enabled = QCheckBox("Activer ce serveur Cloud lors des sauvegardes")
        self.chk_cloud_enabled.setStyleSheet("font-weight: 600; color: #10B981;")
        right_layout.addWidget(self.chk_cloud_enabled)

        form = QFormLayout()
        form.setSpacing(9)

        # Protocole distant (ex. pCloud: API REST vs WebDAV HTTPS)
        self.lbl_protocol = QLabel("Protocole distant :")
        self.combo_cloud_protocol = QComboBox()
        self.combo_cloud_protocol.currentIndexChanged.connect(self._on_protocol_changed)
        form.addRow(self.lbl_protocol, self.combo_cloud_protocol)

        # Région pCloud (Europe / US)
        self.lbl_pcloud_region = QLabel("Serveur / Région pCloud :")
        self.combo_pcloud_region = QComboBox()
        self.combo_pcloud_region.addItem("🇪🇺 Europe (eapi.pcloud.com / ewebdav.pcloud.com)", "eu")
        self.combo_pcloud_region.addItem("🇺🇸 États-Unis (api.pcloud.com / webdav.pcloud.com)", "us")
        self.combo_pcloud_region.currentIndexChanged.connect(self._on_pcloud_region_changed)
        form.addRow(self.lbl_pcloud_region, self.combo_pcloud_region)

        # URL Serveur HTTPS (pCloud, WebDAV, kDrive, Nextcloud, S3)
        self.lbl_endpoint = QLabel("URL du serveur (HTTPS) :")
        self.input_cloud_endpoint = QLineEdit()
        self.input_cloud_endpoint.setPlaceholderText("https://...")
        form.addRow(self.lbl_endpoint, self.input_cloud_endpoint)

        # Région S3 & Bucket S3
        self.lbl_s3_region = QLabel("Région S3 :")
        self.input_s3_region = QLineEdit()
        self.input_s3_region.setPlaceholderText("eu-west-3, fr-par, gra, auto...")
        form.addRow(self.lbl_s3_region, self.input_s3_region)

        self.lbl_s3_bucket = QLabel("Bucket S3 :")
        self.input_s3_bucket = QLineEdit()
        self.input_s3_bucket.setPlaceholderText("ex. mageco-backups")
        form.addRow(self.lbl_s3_bucket, self.input_s3_bucket)

        # Utilisateur WebDAV / Access Key ID S3
        self.lbl_username = QLabel("Utilisateur :")
        self.input_cloud_username = QLineEdit()
        form.addRow(self.lbl_username, self.input_cloud_username)

        # Paramètres OAuth2 (pCloud API, Google Drive, OneDrive, Dropbox)
        self.lbl_client_id = QLabel("Client ID / App Key :")
        self.input_cloud_client_id = QLineEdit()
        self.input_cloud_client_id.setPlaceholderText("Identifiant d'application OAuth2 (pour connexion navigateur)")
        form.addRow(self.lbl_client_id, self.input_cloud_client_id)

        self.lbl_client_secret = QLabel("Client Secret :")
        self.input_cloud_client_secret = QLineEdit()
        self.input_cloud_client_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_cloud_client_secret.setPlaceholderText("Optionnel en PKCE (requis pour pCloud API / Google Web)")
        form.addRow(self.lbl_client_secret, self.input_cloud_client_secret)

        self.lbl_redirect_url = QLabel("Redirect URI OAuth2 :")
        oauth_row_widget = QWidget()
        oauth_row = QHBoxLayout(oauth_row_widget)
        oauth_row.setContentsMargins(0, 0, 0, 0)
        self.input_cloud_redirect = QLineEdit()
        self.input_cloud_redirect.setPlaceholderText(DEFAULT_OAUTH_REDIRECT_URL)
        self.btn_oauth_connect = QPushButton("🔗 Connecter via navigateur")
        self.btn_oauth_connect.clicked.connect(self._start_oauth_login)
        oauth_row.addWidget(self.input_cloud_redirect, stretch=1)
        oauth_row.addWidget(self.btn_oauth_connect)
        self.oauth_row_widget = oauth_row_widget
        form.addRow(self.lbl_redirect_url, self.oauth_row_widget)

        # Secret principal : Access Token / Mot de passe WebDAV / Secret Access Key S3
        self.lbl_secret = QLabel("Jeton / Mot de passe :")
        secret_row_widget = QWidget()
        sec_lay = QHBoxLayout(secret_row_widget)
        sec_lay.setContentsMargins(0, 0, 0, 0)
        self.input_cloud_secret = QLineEdit()
        self.input_cloud_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_cloud_secret.setPlaceholderText("Chiffré dans le coffre-fort MAGECO (AES-256-GCM)")
        self.btn_toggle_secret = QPushButton("👁️")
        self.btn_toggle_secret.setFixedWidth(36)
        self.btn_toggle_secret.setProperty("class", "Secondary")
        self.btn_toggle_secret.clicked.connect(self._toggle_secret_visibility)
        sec_lay.addWidget(self.input_cloud_secret, stretch=1)
        sec_lay.addWidget(self.btn_toggle_secret)
        self.secret_row_widget = secret_row_widget
        form.addRow(self.lbl_secret, self.secret_row_widget)

        # Refresh token (OAuth2 auto-renewal)
        self.lbl_refresh_token = QLabel("Refresh Token :")
        self.input_cloud_refresh_token = QLineEdit()
        self.input_cloud_refresh_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_cloud_refresh_token.setPlaceholderText(
            "Renseigné automatiquement après connexion OAuth2 (renouvellement auto)"
        )
        form.addRow(self.lbl_refresh_token, self.input_cloud_refresh_token)

        # Sous-dossier / préfixe sur le serveur distant
        self.input_remote_folder = QLineEdit()
        self.input_remote_folder.setPlaceholderText(DEFAULT_CLOUD_SUBFOLDER)
        form.addRow("Dossier distant :", self.input_remote_folder)

        right_layout.addLayout(form)

        self.lbl_cloud_help = QLabel("")
        self.lbl_cloud_help.setWordWrap(True)
        self.lbl_cloud_help.setStyleSheet("color: #64748B; font-size: 11px;")
        right_layout.addWidget(self.lbl_cloud_help)

        self.lbl_cloud_test_status = QLabel("")
        self.lbl_cloud_test_status.setWordWrap(True)
        self.lbl_cloud_test_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        right_layout.addWidget(self.lbl_cloud_test_status)

        right_layout.addStretch()

        actions = QHBoxLayout()
        self.btn_test_cloud = QPushButton("🔍 Tester la connexion au serveur")
        self.btn_test_cloud.setProperty("class", "Secondary")
        self.btn_test_cloud.clicked.connect(self._test_current_cloud)

        self.btn_save_cloud = QPushButton("💾 Enregistrer ce serveur")
        self.btn_save_cloud.clicked.connect(self._save_current_cloud)

        actions.addWidget(self.btn_test_cloud)
        actions.addStretch()
        actions.addWidget(self.btn_save_cloud)
        right_layout.addLayout(actions)

        scroll.setWidget(right_card)
        split.addWidget(scroll, stretch=1)
        return tab

    def _build_restore_cloud_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(QLabel("Serveur Cloud distant :"))
        self.combo_restore_cloud = QComboBox()
        for spec in CLOUD_PROVIDERS_CATALOG:
            self.combo_restore_cloud.addItem(f"{spec.icon} {spec.name}", spec.id)
        top.addWidget(self.combo_restore_cloud, stretch=1)

        self.btn_list_remote = QPushButton("🔄 Lister les sauvegardes sur le serveur")
        self.btn_list_remote.clicked.connect(self._load_remote_backups)
        top.addWidget(self.btn_list_remote)
        layout.addLayout(top)

        self.table_remote_backups = QTableWidget()
        self.table_remote_backups.setColumnCount(4)
        self.table_remote_backups.setHorizontalHeaderLabels(["Fichier", "Taille", "Date", "Emplacement distant"])
        rhdr = self.table_remote_backups.horizontalHeader()
        rhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        rhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table_remote_backups.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_remote_backups.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table_remote_backups.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_remote_backups.verticalHeader().setVisible(False)
        layout.addWidget(self.table_remote_backups, stretch=1)

        bottom = QHBoxLayout()
        self.lbl_remote_status = QLabel("Sélectionnez un serveur Cloud configuré puis cliquez sur « Lister ».")
        self.lbl_remote_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        bottom.addWidget(self.lbl_remote_status, stretch=1)

        self.btn_restore_remote = QPushButton("⬇️ Télécharger et restaurer la sélection")
        self.btn_restore_remote.clicked.connect(self._restore_selected_remote)
        bottom.addWidget(self.btn_restore_remote)
        layout.addLayout(bottom)

        return tab

    # ------------------------------------------------------------------
    # Logique Onglet 1 : Sauvegarde locale (application)
    # ------------------------------------------------------------------

    def _load_local_tab(self):
        self._settings = self.service.get_settings()
        self.input_local_dir.setText(self._settings.local_dir)
        idx = self.combo_compression.findData(self._settings.compression)
        if idx >= 0:
            self.combo_compression.setCurrentIndex(idx)
        self.spin_retention.setValue(self._settings.retention_count)
        self.chk_encrypt.setChecked(self._settings.encrypt_enabled)
        self._on_encrypt_toggled(self._settings.encrypt_enabled)
        self._refresh_local_backups_table()

    def _on_encrypt_toggled(self, checked: bool):
        self.input_encrypt_pwd.setEnabled(checked)

    def _browse_local_dir(self):
        chosen = QFileDialog.getExistingDirectory(
            self, "Choisir le dossier de sauvegardes locales", str(self.service.get_local_backup_dir())
        )
        if chosen:
            self.input_local_dir.setText(chosen)

    def _open_local_dir(self):
        target = Path(self.input_local_dir.text().strip() or self.service.get_local_backup_dir())
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _save_local_options(self) -> bool:
        self._settings = self.service.get_settings()
        self._settings.local_dir = self.input_local_dir.text().strip()
        self._settings.compression = self.combo_compression.currentData() or "zstd"
        self._settings.retention_count = self.spin_retention.value()
        self._settings.encrypt_enabled = self.chk_encrypt.isChecked()
        try:
            self.service.save_settings(self._settings)
        except Exception as exc:
            QMessageBox.warning(self, "Erreur", str(exc))
            return False
        self.lbl_global_status.setText("✅ Options de sauvegarde enregistrées.")
        self._refresh_local_backups_table()
        self.settings_saved.emit()
        return True

    def _resolve_encrypt_password(self) -> tuple[bool, str | None]:
        if not self.chk_encrypt.isChecked():
            return True, None
        pwd = self.input_encrypt_pwd.text()
        if not pwd:
            pwd, accepted = QInputDialog.getText(
                self,
                "Mot de passe de chiffrement",
                "Entrez le mot de passe pour chiffrer cette sauvegarde (min. 8 caractères) :",
                QLineEdit.EchoMode.Password,
            )
            if not accepted:
                return False, None
        if len(pwd) < 8:
            QMessageBox.warning(
                self,
                "Mot de passe trop court",
                "Le mot de passe de chiffrement de sauvegarde doit contenir au moins 8 caractères.",
            )
            return False, None
        return True, pwd

    def _run_local_backup_now(self):
        if not self._save_local_options():
            return
        ok, pwd = self._resolve_encrypt_password()
        if not ok:
            return
        try:
            info = self.service.create_local_backup(encrypt_password=pwd)
            self._refresh_local_backups_table()
            self.settings_saved.emit()
            enc_txt = " (chiffrée AES-256-GCM)" if info.encrypted else ""
            self.lbl_global_status.setText(
                f"✅ Sauvegarde locale créée : {info.filename} ({format_file_size(info.size_bytes)}){enc_txt}"
            )
            QMessageBox.information(
                self,
                "Sauvegarde locale réussie",
                f"Sauvegarde créée avec succès :\n\n• Fichier : {info.path}\n• Taille : {format_file_size(info.size_bytes)}\n• Compression : {info.compression}{enc_txt}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Erreur de sauvegarde", str(exc))

    def _refresh_local_backups_table(self):
        backups = self.service.list_local_backups()
        self.table_local_backups.setRowCount(len(backups))
        for row, b in enumerate(backups):
            fmt_label = f"🔒 Chiffrée ({b.compression})" if b.encrypted else f"📦 {b.compression}"
            date_item = QTableWidgetItem(_format_iso_short(b.created_at))
            file_item = QTableWidgetItem(b.filename)
            file_item.setData(Qt.ItemDataRole.UserRole, str(b.path))
            size_item = QTableWidgetItem(format_file_size(b.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            fmt_item = QTableWidgetItem(fmt_label)

            self.table_local_backups.setItem(row, 0, date_item)
            self.table_local_backups.setItem(row, 1, file_item)
            self.table_local_backups.setItem(row, 2, size_item)
            self.table_local_backups.setItem(row, 3, fmt_item)

    def _restore_file_with_prompts(self, path: Path):
        try:
            meta = inspect_backup_file(path)
        except Exception as exc:
            QMessageBox.warning(self, "Fichier invalide", str(exc))
            return

        reply = QMessageBox.question(
            self,
            "Confirmer la restauration",
            f"Restaurer la base MAGECO depuis :\n{path.name} ({format_file_size(meta['size_bytes'])}) ?\n\n"
            "Une sauvegarde préventive automatique de la base actuelle sera créée avant le remplacement.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        password: str | None = None
        if meta["encrypted"]:
            pwd, accepted = QInputDialog.getText(
                self,
                "Sauvegarde chiffrée",
                "Saisissez le mot de passe de déchiffrement de cette sauvegarde :",
                QLineEdit.EchoMode.Password,
            )
            if not accepted or not pwd:
                return
            password = pwd

        try:
            safety = self.service.restore_backup(path, password=password, create_safety_backup=True)
            self._refresh_local_backups_table()
            self.backup_restored.emit()
            safety_msg = f"\nSauvegarde préventive : {safety.name}" if safety else ""
            vault_notice = ""
            if VaultManager.is_initialized(self.conn) and not VaultManager.is_unlocked():
                vault_notice = (
                    "\n\n🔐 Le coffre-fort a été verrouillé car la sauvegarde restaurée utilise "
                    "une clé différente. Redémarrez MAGECO ou déverrouillez-le dans les Paramètres."
                )
            QMessageBox.information(
                self,
                "Restauration réussie",
                f"✅ La base de données a été restaurée depuis {path.name}.{safety_msg}{vault_notice}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Échec de restauration", str(exc))

    def _restore_selected_local(self):
        row = self.table_local_backups.currentRow()
        if row < 0:
            QMessageBox.information(self, "Sélection", "Sélectionnez une sauvegarde locale dans la liste.")
            return
        item = self.table_local_backups.item(row, 1)
        if item:
            self._restore_file_with_prompts(Path(item.data(Qt.ItemDataRole.UserRole)))

    def _restore_external_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir un fichier de sauvegarde MAGECO",
            str(self.service.get_local_backup_dir()),
            "Sauvegardes MAGECO (*.mageco.bak *.db.zst *.db.gz *.db);;Tous les fichiers (*.*)",
        )
        if file_path:
            self._restore_file_with_prompts(Path(file_path))

    def _delete_selected_local(self):
        row = self.table_local_backups.currentRow()
        if row < 0:
            return
        item = self.table_local_backups.item(row, 1)
        if not item:
            return
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        reply = QMessageBox.question(
            self,
            "Supprimer la sauvegarde",
            f"Supprimer définitivement le fichier local « {path.name} » ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.service.delete_local_backup(path)
            self._refresh_local_backups_table()
            self.settings_saved.emit()

    # ------------------------------------------------------------------
    # Logique Onglet 2 : Serveurs Cloud distants
    # ------------------------------------------------------------------

    @staticmethod
    def _is_cloud_configured(cfg: CloudDestinationConfig | None) -> bool:
        if cfg is None:
            return False
        return bool((cfg.secret or "").strip() or (cfg.refresh_token or "").strip())

    def _populate_cloud_list(self):
        self._settings = self.service.get_settings()
        current_row = max(0, self.cloud_list.currentRow())
        self.cloud_list.blockSignals(True)
        self.cloud_list.clear()
        for spec in CLOUD_PROVIDERS_CATALOG:
            cfg = self._settings.clouds.get(spec.id)
            if cfg and cfg.enabled:
                badge = "● Actif"
            elif self._is_cloud_configured(cfg):
                badge = "⚙️ Configuré"
            else:
                badge = ""
            label = f"{spec.icon}  {spec.name}"
            if badge:
                label += f"   [{badge}]"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, spec.id)
            self.cloud_list.addItem(item)
        self.cloud_list.blockSignals(False)
        if 0 <= current_row < self.cloud_list.count():
            self.cloud_list.setCurrentRow(current_row)

    def _select_cloud_row(self, row: int):
        if 0 <= row < self.cloud_list.count():
            self.cloud_list.setCurrentRow(row)
            self._on_cloud_selected(row)

    def _on_cloud_selected(self, row: int):
        item = self.cloud_list.item(row)
        if item is None:
            return
        pid = str(item.data(Qt.ItemDataRole.UserRole))
        self._current_provider_id = pid
        spec = CLOUD_PROVIDERS_BY_ID[pid]
        cfg = self._settings.clouds.get(pid) or CloudDestinationConfig(
            provider_id=pid,
            protocol=spec.default_protocol,
            region=spec.default_region,
            endpoint_url=spec.default_endpoint,
        )

        self.lbl_cloud_title.setText(f"{spec.icon}  {spec.name}")
        self.lbl_cloud_desc.setText(spec.description)
        self.lbl_cloud_help.setText(f"ℹ️ {spec.api_help}")
        self.lbl_cloud_test_status.setText("")

        self.chk_cloud_enabled.setChecked(cfg.enabled)

        self.combo_cloud_protocol.blockSignals(True)
        self.combo_cloud_protocol.clear()
        proto_labels = {
            "api": f"🌐 API REST HTTPS ({spec.name})",
            "webdav": "🔐 Serveur WebDAV HTTPS",
            "s3": "🪣 API S3 HTTPS (Signature AWS SigV4)",
        }
        for proto in spec.protocols:
            self.combo_cloud_protocol.addItem(proto_labels.get(proto, proto.upper()), proto)
        p_idx = self.combo_cloud_protocol.findData(cfg.protocol)
        self.combo_cloud_protocol.setCurrentIndex(p_idx if p_idx >= 0 else 0)
        self.combo_cloud_protocol.blockSignals(False)

        if pid == "pcloud":
            self.combo_pcloud_region.blockSignals(True)
            r_idx = self.combo_pcloud_region.findData((cfg.region or "eu").lower())
            self.combo_pcloud_region.setCurrentIndex(r_idx if r_idx >= 0 else 0)
            self.combo_pcloud_region.blockSignals(False)
            ep = cfg.endpoint_url or default_pcloud_endpoint(cfg.protocol, cfg.region)
            self.input_cloud_endpoint.setText(ep)
        else:
            self.input_cloud_endpoint.setText(cfg.endpoint_url or spec.default_endpoint)

        self.input_s3_region.setText(cfg.region or spec.default_region)
        self.input_s3_bucket.setText(cfg.bucket or "")
        self.input_cloud_username.setText(cfg.username or "")
        self.input_cloud_client_id.setText(cfg.client_id or "")
        self.input_cloud_client_secret.setText(cfg.client_secret or "")
        self.input_cloud_redirect.setText(cfg.redirect_url or DEFAULT_OAUTH_REDIRECT_URL)
        self.input_cloud_secret.setText(cfg.secret or "")
        self.input_cloud_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_cloud_refresh_token.setText(cfg.refresh_token or "")
        self.input_remote_folder.setText(cfg.remote_folder or DEFAULT_CLOUD_SUBFOLDER)

        self._update_cloud_fields_visibility()

    def _on_protocol_changed(self):
        if self._current_provider_id == "pcloud":
            proto = self.combo_cloud_protocol.currentData() or "api"
            reg = self.combo_pcloud_region.currentData() or "eu"
            self.input_cloud_endpoint.setText(default_pcloud_endpoint(proto, reg))
        self._update_cloud_fields_visibility()

    def _on_pcloud_region_changed(self):
        if self._current_provider_id == "pcloud":
            proto = self.combo_cloud_protocol.currentData() or "api"
            reg = self.combo_pcloud_region.currentData() or "eu"
            self.input_cloud_endpoint.setText(default_pcloud_endpoint(proto, reg))

    def _update_cloud_fields_visibility(self):
        spec = CLOUD_PROVIDERS_BY_ID[self._current_provider_id]
        proto = self.combo_cloud_protocol.currentData() or spec.default_protocol
        is_pcloud = self._current_provider_id == "pcloud"
        is_webdav = proto == "webdav"
        is_s3 = proto == "s3"
        is_oauth_api = proto == "api" and spec.supports_oauth2
        supports_refresh = is_oauth_api and self._current_provider_id in (
            "google_drive",
            "onedrive",
            "dropbox",
        )

        # Protocole : utile dès qu'il y a plusieurs protocoles (ou informatif)
        self.combo_cloud_protocol.setEnabled(len(spec.protocols) > 1)

        # Région pCloud
        self.lbl_pcloud_region.setVisible(is_pcloud)
        self.combo_pcloud_region.setVisible(is_pcloud)

        # Endpoint serveur HTTPS (pCloud, WebDAV, S3)
        show_endpoint = is_pcloud or is_webdav or is_s3
        self.lbl_endpoint.setVisible(show_endpoint)
        self.input_cloud_endpoint.setVisible(show_endpoint)

        # S3 spécifique
        self.lbl_s3_region.setVisible(is_s3)
        self.input_s3_region.setVisible(is_s3)
        self.lbl_s3_bucket.setVisible(is_s3)
        self.input_s3_bucket.setVisible(is_s3)

        # Utilisateur (WebDAV) / Access Key ID (S3)
        show_user = is_webdav or is_s3
        self.lbl_username.setVisible(show_user)
        self.input_cloud_username.setVisible(show_user)
        if is_s3:
            self.lbl_username.setText("Access Key ID S3 :")
            self.input_cloud_username.setPlaceholderText("Clé publique S3 (ex. AKIA... ou SCW...)")
        else:
            self.lbl_username.setText("Utilisateur WebDAV :")
            self.input_cloud_username.setPlaceholderText("Adresse e-mail ou identifiant serveur")

        # OAuth2 (pCloud API, Google Drive, OneDrive, Dropbox)
        self.lbl_client_id.setVisible(is_oauth_api)
        self.input_cloud_client_id.setVisible(is_oauth_api)
        self.lbl_client_secret.setVisible(is_oauth_api)
        self.input_cloud_client_secret.setVisible(is_oauth_api)
        self.lbl_redirect_url.setVisible(is_oauth_api)
        self.oauth_row_widget.setVisible(is_oauth_api)

        # Secret principal
        if is_s3:
            self.lbl_secret.setText("Secret Access Key S3 :")
        elif is_webdav:
            self.lbl_secret.setText("Mot de passe WebDAV :")
        else:
            self.lbl_secret.setText("Jeton d'accès (Access Token) :")

        # Refresh token
        self.lbl_refresh_token.setVisible(supports_refresh)
        self.input_cloud_refresh_token.setVisible(supports_refresh)

    def _toggle_secret_visibility(self):
        if self.input_cloud_secret.echoMode() == QLineEdit.EchoMode.Password:
            self.input_cloud_secret.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.input_cloud_secret.setEchoMode(QLineEdit.EchoMode.Password)

    def _read_current_cloud_form(self) -> CloudDestinationConfig:
        spec = CLOUD_PROVIDERS_BY_ID[self._current_provider_id]
        proto = self.combo_cloud_protocol.currentData() or spec.default_protocol
        region = (
            (self.combo_pcloud_region.currentData() or "eu")
            if self._current_provider_id == "pcloud"
            else (self.input_s3_region.text().strip() or spec.default_region)
        )
        return CloudDestinationConfig(
            provider_id=self._current_provider_id,
            enabled=self.chk_cloud_enabled.isChecked(),
            protocol=proto,
            region=region,
            endpoint_url=self.input_cloud_endpoint.text().strip(),
            bucket=self.input_s3_bucket.text().strip(),
            remote_folder=self.input_remote_folder.text().strip() or DEFAULT_CLOUD_SUBFOLDER,
            username=self.input_cloud_username.text().strip(),
            client_id=self.input_cloud_client_id.text().strip(),
            client_secret=self.input_cloud_client_secret.text().strip(),
            secret=self.input_cloud_secret.text().strip(),
            refresh_token=self.input_cloud_refresh_token.text().strip(),
            redirect_url=self.input_cloud_redirect.text().strip() or DEFAULT_OAUTH_REDIRECT_URL,
        )

    def _start_oauth_login(self):
        cfg = self._read_current_cloud_form()
        state = secrets.token_urlsafe(24)
        code_verifier, code_challenge = generate_pkce_pair()
        use_pkce = cfg.provider_id in ("google_drive", "onedrive", "dropbox")

        try:
            auth_url = build_oauth_authorization_url(
                cfg,
                state=state,
                code_challenge=code_challenge if use_pkce else None,
            )
            server = OAuthCallbackServer(
                redirect_url=cfg.redirect_url,
                expected_state=state,
            )
            server.start_listening()
        except Exception as exc:
            QMessageBox.warning(self, "Configuration OAuth2", str(exc))
            return

        self.btn_oauth_connect.setEnabled(False)
        self.lbl_cloud_test_status.setText(
            "🌐 Page d'autorisation ouverte dans votre navigateur. Validez l'accès pour recevoir automatiquement votre jeton..."
        )
        self.lbl_cloud_test_status.setStyleSheet("color: #38BDF8; font-size: 12px;")

        QDesktopServices.openUrl(QUrl(auth_url))

        worker = CloudOAuthWorker(
            cfg,
            server,
            code_verifier=code_verifier if use_pkce else None,
            parent=self,
        )
        self._oauth_worker = worker

        def _on_oauth_ok(access_tok: str, refresh_tok: str):
            self.btn_oauth_connect.setEnabled(True)
            self.input_cloud_secret.setText(access_tok)
            if refresh_tok:
                self.input_cloud_refresh_token.setText(refresh_tok)
            self.lbl_cloud_test_status.setText(
                "✅ Jeton OAuth2 reçu ! Cliquez sur « Enregistrer ce serveur » puis « Tester la connexion »."
            )
            self.lbl_cloud_test_status.setStyleSheet("color: #10B981; font-size: 12px;")

        def _on_oauth_err(err: str):
            self.btn_oauth_connect.setEnabled(True)
            self.lbl_cloud_test_status.setText(f"❌ Échec OAuth2 : {err}")
            self.lbl_cloud_test_status.setStyleSheet("color: #EF4444; font-size: 12px;")

        worker.oauth_finished.connect(_on_oauth_ok)
        worker.oauth_failed.connect(_on_oauth_err)
        worker.start()

    def _save_current_cloud(self) -> bool:
        cfg = self._read_current_cloud_form()
        try:
            self.service.save_cloud_config(cfg)
            self._populate_cloud_list()
            self.settings_saved.emit()
            spec = CLOUD_PROVIDERS_BY_ID[cfg.provider_id]
            self.lbl_cloud_test_status.setText(
                f"✅ Paramètres du serveur distant {spec.name} enregistrés (identifiants chiffrés dans le coffre)."
            )
            self.lbl_cloud_test_status.setStyleSheet("color: #10B981; font-size: 12px;")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Erreur d'enregistrement", str(exc))
            return False

    def _on_worker_tokens_refreshed(
        self, provider_id: str, new_access: str, new_refresh: str
    ) -> None:
        """Persiste sur le thread principal SQLite les jetons OAuth2 renouvelés en arrière-plan."""
        try:
            settings = self.service.get_settings()
            cfg = settings.clouds.get(provider_id)
            if cfg is None:
                return
            cfg.secret = new_access
            if new_refresh:
                cfg.refresh_token = new_refresh
            self.service.save_cloud_config(cfg)
            if getattr(self, "_current_cloud_id", None) == provider_id:
                self.input_cloud_secret.setText(new_access)
                if new_refresh:
                    self.input_cloud_refresh_token.setText(new_refresh)
        except Exception:
            pass

    def _test_current_cloud(self):
        cfg = self._read_current_cloud_form()
        self.btn_test_cloud.setEnabled(False)
        self.lbl_cloud_test_status.setText("⏳ Connexion au serveur distant en cours...")
        self.lbl_cloud_test_status.setStyleSheet("color: #38BDF8; font-size: 12px;")

        worker = CloudTestWorker(cfg, parent=self)
        self._active_worker = worker

        def _on_done(ok: bool, msg: str):
            self.btn_test_cloud.setEnabled(True)
            color = "#10B981" if ok else "#EF4444"
            icon = "✅" if ok else "❌"
            self.lbl_cloud_test_status.setText(f"{icon} {msg}")
            self.lbl_cloud_test_status.setStyleSheet(f"color: {color}; font-size: 12px;")

        worker.tokens_refreshed.connect(self._on_worker_tokens_refreshed)
        worker.finished_test.connect(_on_done)
        worker.start()

    def _run_full_backup_and_sync(self):
        if not self._save_local_options():
            return
        ok, pwd = self._resolve_encrypt_password()
        if not ok:
            return

        self.btn_backup_all_now.setEnabled(False)
        self.btn_sync_clouds_tab.setEnabled(False)
        self.lbl_global_status.setText("⏳ Sauvegarde locale et envoi vers les serveurs Cloud actifs...")

        worker = BackupSyncWorker(self.conn, encrypt_password=pwd, parent=self)
        self._active_worker = worker
        worker.progress_changed.connect(lambda m: self.lbl_global_status.setText(f"⏳ {m}"))
        worker.sync_finished.connect(self._on_full_sync_finished)
        worker.sync_failed.connect(self._on_full_sync_failed)
        worker.start()

    def _on_full_sync_finished(self, result: BackupSyncResult):
        self.btn_backup_all_now.setEnabled(True)
        self.btn_sync_clouds_tab.setEnabled(True)
        self._refresh_local_backups_table()
        self.settings_saved.emit()

        lines = [
            f"• Local : ✅ {result.local_backup.filename} ({format_file_size(result.local_backup.size_bytes)})"
        ]
        if result.cloud_results:
            for pid, (ok, msg) in result.cloud_results.items():
                name = CLOUD_PROVIDERS_BY_ID[pid].name
                lines.append(f"• {name} : {'✅' if ok else '❌'} {msg}")
        else:
            lines.append("• Aucun serveur Cloud distant actif configuré (sauvegarde locale uniquement).")

        self.lbl_global_status.setText("✅ Sauvegarde terminée.")
        QMessageBox.information(self, "Sauvegarde terminée", "\n".join(lines))

    def _on_full_sync_failed(self, err: str):
        self.btn_backup_all_now.setEnabled(True)
        self.btn_sync_clouds_tab.setEnabled(True)
        self.lbl_global_status.setText(f"❌ Erreur : {err}")
        QMessageBox.critical(self, "Erreur de sauvegarde", err)

    # ------------------------------------------------------------------
    # Logique Onglet 3 : Restauration depuis un Cloud distant
    # ------------------------------------------------------------------

    def _load_remote_backups(self):
        pid = self.combo_restore_cloud.currentData()
        self._settings = self.service.get_settings()
        cfg = self._settings.clouds.get(pid)
        if cfg is None:
            return
        self.btn_list_remote.setEnabled(False)
        self.lbl_remote_status.setText("⏳ Interrogation du serveur Cloud distant...")

        worker = CloudListWorker(cfg, parent=self)
        self._active_worker = worker
        worker.tokens_refreshed.connect(self._on_worker_tokens_refreshed)
        worker.list_finished.connect(self._on_remote_list_loaded)
        worker.list_failed.connect(self._on_remote_list_failed)
        worker.start()

    def _on_remote_list_loaded(self, entries: list[RemoteBackupEntry]):
        self.btn_list_remote.setEnabled(True)
        self._remote_entries = entries
        self.table_remote_backups.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            name_item = QTableWidgetItem(entry.name)
            name_item.setData(Qt.ItemDataRole.UserRole, entry.remote_id)
            size_item = QTableWidgetItem(format_file_size(entry.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            date_item = QTableWidgetItem(_format_iso_short(entry.modified_at))
            path_item = QTableWidgetItem(entry.path_display or entry.remote_id)
            self.table_remote_backups.setItem(row, 0, name_item)
            self.table_remote_backups.setItem(row, 1, size_item)
            self.table_remote_backups.setItem(row, 2, date_item)
            self.table_remote_backups.setItem(row, 3, path_item)

        if entries:
            self.lbl_remote_status.setText(f"✅ {len(entries)} sauvegarde(s) trouvée(s) sur le serveur distant.")
        else:
            self.lbl_remote_status.setText("Aucune sauvegarde MAGECO trouvée sur ce serveur.")

    def _on_remote_list_failed(self, err: str):
        self.btn_list_remote.setEnabled(True)
        self.lbl_remote_status.setText(f"❌ {err}")

    def _restore_selected_remote(self):
        row = self.table_remote_backups.currentRow()
        if row < 0 or row >= len(self._remote_entries):
            QMessageBox.information(self, "Sélection", "Sélectionnez une sauvegarde distante dans la liste.")
            return

        entry = self._remote_entries[row]
        pid = self.combo_restore_cloud.currentData()
        cfg = self.service.get_settings().clouds.get(pid)
        if cfg is None:
            return

        self.btn_restore_remote.setEnabled(False)
        self.lbl_remote_status.setText(f"⏳ Téléchargement de {entry.name} depuis le serveur...")

        if self._dl_tempdir is not None:
            self._dl_tempdir.cleanup()
        self._dl_tempdir = tempfile.TemporaryDirectory(prefix="mageco_ui_dl_")

        worker = CloudDownloadWorker(
            cfg, entry.remote_id, entry.name, Path(self._dl_tempdir.name), parent=self
        )
        self._active_worker = worker
        worker.tokens_refreshed.connect(self._on_worker_tokens_refreshed)
        worker.download_finished.connect(self._on_remote_downloaded)
        worker.download_failed.connect(self._on_remote_download_failed)
        worker.start()

    def _on_remote_downloaded(self, local_path_str: str):
        self.btn_restore_remote.setEnabled(True)
        self.lbl_remote_status.setText("✅ Téléchargement terminé.")
        self._restore_file_with_prompts(Path(local_path_str))
        if self._dl_tempdir is not None:
            self._dl_tempdir.cleanup()
            self._dl_tempdir = None

    def _on_remote_download_failed(self, err: str):
        self.btn_restore_remote.setEnabled(True)
        self.lbl_remote_status.setText(f"❌ Échec du téléchargement : {err}")
        QMessageBox.critical(self, "Erreur de téléchargement", err)
        if self._dl_tempdir is not None:
            self._dl_tempdir.cleanup()
            self._dl_tempdir = None

    def closeEvent(self, event):
        if self._oauth_worker is not None and self._oauth_worker.isRunning():
            self._oauth_worker.stop()
        if self._dl_tempdir is not None:
            self._dl_tempdir.cleanup()
            self._dl_tempdir = None
        super().closeEvent(event)
