"""Vue Paramètres — Gestion des comptes bancaires, règles de catégorisation, Open Banking, Multi-devises et MCP."""
from __future__ import annotations

import html
from pathlib import Path
import sqlite3

from PySide6.QtCore import QSize, Qt, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.models.account import Account, AccountType
from mageco.services.backup_service import BackupService, format_file_size
from mageco.services.currency_service import CurrencyService
from mageco.services.enable_banking_service import EnableBankingService
from mageco.providers.cloud import CLOUD_PROVIDERS_BY_ID
from mageco.ui.dialogs.backup_dialog import BackupCloudDialog, BackupSyncWorker
from mageco.ui.dialogs.vault_dialog import (
    ChangeMasterPasswordDialog,
    MasterPasswordSetupDialog,
    RegenerateRecoveryKeyDialog,
)
from mageco.ui.forms import Ui_AccountDialog
from mageco.utils.currency import format_amount
from mageco.utils.vault import VaultManager


class CreateAccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_AccountDialog()
        self.ui.setupUi(self)

        for t in AccountType:
            self.ui.type_combo.addItem(t.label, t)

        # Ajout du champ Solde initial (initial_balance)
        self.lbl_initial_balance = QLabel("Solde initial du compte (€) :", self)
        self.initial_balance_spin = QDoubleSpinBox(self)
        self.initial_balance_spin.setRange(-50_000_000.0, 50_000_000.0)
        self.initial_balance_spin.setDecimals(2)
        self.initial_balance_spin.setValue(0.0)
        self.initial_balance_spin.setSuffix(" €")
        idx_spacer = max(0, self.ui.verticalLayout.count() - 2)
        self.ui.verticalLayout.insertWidget(idx_spacer, self.lbl_initial_balance)
        self.ui.verticalLayout.insertWidget(idx_spacer + 1, self.initial_balance_spin)
        self.resize(420, 340)

    def get_account(self) -> Account:
        acc_type: AccountType = self.ui.type_combo.currentData()
        init_bal = round(self.initial_balance_spin.value(), 2)
        return Account(
            name=self.ui.name_input.text().strip() or "Nouveau compte",
            bank_name=self.ui.bank_combo.currentText().strip() or "Banque",
            account_type=acc_type,
            account_number=self.ui.number_input.text().strip() or None,
            balance=init_bal,
            initial_balance=init_bal,
            is_on_budget=acc_type.default_on_budget,
        )


class SettingsView(QWidget):
    account_changed = Signal()
    open_categories_rules_requested = Signal()
    backup_restored = Signal()

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.category_repo = CategoryRepository(conn)
        self.eb_service = EnableBankingService(conn)
        self.currency_service = CurrencyService(conn)
        self.backup_service = BackupService(conn)
        self._backup_worker: BackupSyncWorker | None = None

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(24)

        title = QLabel("Paramètres")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(title)

        # -------------------------------------------------------------
        # 1. Section Comptes bancaires
        # -------------------------------------------------------------
        acc_frame = QFrame()
        acc_frame.setProperty("class", "Card")
        acc_layout = QVBoxLayout(acc_frame)

        acc_header = QHBoxLayout()
        acc_header.addWidget(QLabel("<b>Comptes bancaires configurés</b>"))
        acc_header.addStretch()
        self.btn_add_acc = QPushButton("+ Ajouter un compte")
        self.btn_add_acc.clicked.connect(self._add_account)
        acc_header.addWidget(self.btn_add_acc)
        acc_layout.addLayout(acc_header)

        self.table_accounts = QTableWidget()
        self.table_accounts.setColumnCount(5)
        self.table_accounts.setHorizontalHeaderLabels(["Nom", "Banque", "Type", "Solde", "Action"])
        acc_hdr = self.table_accounts.horizontalHeader()
        acc_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        acc_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table_accounts.setColumnWidth(1, 150)
        acc_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table_accounts.setColumnWidth(2, 165)
        acc_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_accounts.setColumnWidth(3, 120)
        acc_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_accounts.setColumnWidth(4, 110)
        self.table_accounts.verticalHeader().setVisible(False)
        self.table_accounts.verticalHeader().setDefaultSectionSize(36)
        self.table_accounts.setMinimumHeight(160)
        acc_layout.addWidget(self.table_accounts)

        layout.addWidget(acc_frame)

        # -------------------------------------------------------------
        # 2. Section Règles de catégorisation (raccourci vers l'éditeur complet)
        # -------------------------------------------------------------
        rules_frame = QFrame()
        rules_frame.setProperty("class", "Card")
        rules_layout = QVBoxLayout(rules_frame)

        rules_header = QHBoxLayout()
        rules_header.addWidget(QLabel("<b>Règles de catégorisation automatique</b>"))
        rules_header.addStretch()

        self.btn_open_categories_rules = QPushButton("🏷️ Gérer dans l'éditeur complet")
        self.btn_open_categories_rules.setStyleSheet("color: #38BDF8; font-weight: bold;")
        self.btn_open_categories_rules.clicked.connect(self.open_categories_rules_requested.emit)
        rules_header.addWidget(self.btn_open_categories_rules)

        self.btn_load_defaults = QPushButton("📥 Charger les règles standard (France)")
        self.btn_load_defaults.setProperty("class", "Secondary")
        self.btn_load_defaults.clicked.connect(self._load_default_rules)
        rules_header.addWidget(self.btn_load_defaults)
        rules_layout.addLayout(rules_header)

        rules_info = QLabel(
            "La création, l'édition, la priorisation et la simulation des règles s'effectuent "
            "désormais dans l'onglet dédié « Catégories & Règles »."
        )
        rules_info.setWordWrap(True)
        rules_info.setStyleSheet("color: #94A3B8; font-size: 12px;")
        rules_layout.addWidget(rules_info)

        layout.addWidget(rules_frame)

        # -------------------------------------------------------------
        # 2b. Section Sécurité & Coffre-fort (Mot de passe maître)
        # -------------------------------------------------------------
        vault_frame = QFrame()
        vault_frame.setProperty("class", "Card")
        vault_layout = QVBoxLayout(vault_frame)
        vault_layout.setSpacing(10)

        vault_header = QHBoxLayout()
        vault_title = QLabel("<b>🔐 Sécurité & Coffre-fort local (AES-256-GCM)</b>")
        vault_title.setStyleSheet("font-size: 15px; color: #10B981;")
        vault_header.addWidget(vault_title)
        vault_header.addStretch()

        self.btn_regen_recovery = QPushButton("🛟 Nouveau code de secours")
        self.btn_regen_recovery.setProperty("class", "Secondary")
        self.btn_regen_recovery.clicked.connect(self._on_regenerate_recovery_key)
        vault_header.addWidget(self.btn_regen_recovery)

        self.btn_change_master_pwd = QPushButton("🔑 Modifier le mot de passe maître")
        self.btn_change_master_pwd.setProperty("class", "Secondary")
        self.btn_change_master_pwd.clicked.connect(self._on_manage_master_password)
        vault_header.addWidget(self.btn_change_master_pwd)
        vault_layout.addLayout(vault_header)

        self.lbl_vault_status = QLabel("")
        self.lbl_vault_status.setWordWrap(True)
        self.lbl_vault_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        vault_layout.addWidget(self.lbl_vault_status)

        layout.addWidget(vault_frame)

        # -------------------------------------------------------------
        # 2c. Section Sauvegardes Locales & Cloud (pCloud, Google Drive, OneDrive...)
        # -------------------------------------------------------------
        backup_frame = QFrame()
        backup_frame.setProperty("class", "Card")
        backup_layout = QVBoxLayout(backup_frame)
        backup_layout.setSpacing(10)

        backup_header = QHBoxLayout()
        backup_title = QLabel("<b>💾 Sauvegardes Locales & Cloud</b>")
        backup_title.setStyleSheet("font-size: 15px; color: #38BDF8;")
        backup_header.addWidget(backup_title)
        backup_header.addStretch()

        self.btn_backup_now = QPushButton("💾 Sauvegarder maintenant")
        self.btn_backup_now.clicked.connect(self._on_quick_backup_now)
        backup_header.addWidget(self.btn_backup_now)

        self.btn_manage_backups = QPushButton("☁️ Configurer Local & Clouds...")
        self.btn_manage_backups.setProperty("class", "Secondary")
        self.btn_manage_backups.clicked.connect(self._on_open_backup_dialog)
        backup_header.addWidget(self.btn_manage_backups)

        backup_layout.addLayout(backup_header)

        self.lbl_backup_status = QLabel("")
        self.lbl_backup_status.setWordWrap(True)
        self.lbl_backup_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
        backup_layout.addWidget(self.lbl_backup_status)

        layout.addWidget(backup_frame)

        # -------------------------------------------------------------
        # 3. Section Open Banking (Enable Banking)
        # -------------------------------------------------------------
        eb_frame = QFrame()
        eb_frame.setProperty("class", "Card")
        eb_layout = QVBoxLayout(eb_frame)
        eb_layout.setSpacing(14)

        eb_header = QHBoxLayout()
        eb_title = QLabel("<b>🌐 Open Banking — Connexion directe Enable Banking</b>")
        eb_title.setStyleSheet("font-size: 15px; color: #38BDF8;")
        eb_header.addWidget(eb_title)
        eb_header.addStretch()
        eb_layout.addLayout(eb_header)

        eb_desc = QLabel(
            "Configurez vos identifiants d'API Enable Banking pour synchroniser automatiquement "
            "vos comptes et opérations sans manipulation manuelle de fichiers CSV/OFX."
        )
        eb_desc.setWordWrap(True)
        eb_desc.setStyleSheet("color: #94A3B8; font-size: 12px;")
        eb_layout.addWidget(eb_desc)

        form_box = QVBoxLayout()
        form_box.setSpacing(10)

        app_id_row = QHBoxLayout()
        lbl_app = QLabel("Application ID :")
        lbl_app.setFixedWidth(140)
        self.input_eb_app_id = QLineEdit()
        self.input_eb_app_id.setPlaceholderText("UUID de votre application (depuis le Control Panel Enable Banking)")
        app_id_row.addWidget(lbl_app)
        app_id_row.addWidget(self.input_eb_app_id)
        form_box.addLayout(app_id_row)

        key_row = QHBoxLayout()
        lbl_key = QLabel("Clé privée (.pem) :")
        lbl_key.setFixedWidth(140)
        self.input_eb_key_path = QLineEdit()
        self.input_eb_key_path.setPlaceholderText("Chemin vers le fichier private_key.pem...")
        self.btn_browse_key = QPushButton("Parcourir...")
        self.btn_browse_key.setProperty("class", "Secondary")
        self.btn_browse_key.clicked.connect(self._browse_key_file)
        self.btn_clear_key = QPushButton("🗑️ Effacer la clé")
        self.btn_clear_key.setProperty("class", "Danger")
        self.btn_clear_key.clicked.connect(self._clear_eb_key)
        key_row.addWidget(lbl_key)
        key_row.addWidget(self.input_eb_key_path, stretch=1)
        key_row.addWidget(self.btn_browse_key)
        key_row.addWidget(self.btn_clear_key)
        form_box.addLayout(key_row)

        env_row = QHBoxLayout()
        lbl_env = QLabel("Environnement :")
        lbl_env.setFixedWidth(140)
        self.combo_eb_env = QComboBox()
        self.combo_eb_env.addItem("🧪 Sandbox (Test / Mock)", "sandbox")
        self.combo_eb_env.addItem("🔒 Production (Comptes réels)", "production")
        env_row.addWidget(lbl_env)
        env_row.addWidget(self.combo_eb_env, stretch=1)

        lbl_redir = QLabel("Redirect URL :")
        self.input_eb_redirect = QLineEdit()
        self.input_eb_redirect.setPlaceholderText("http://localhost:8080/callback")
        env_row.addWidget(lbl_redir)
        env_row.addWidget(self.input_eb_redirect, stretch=1)
        form_box.addLayout(env_row)

        eb_layout.addLayout(form_box)

        eb_btn_bar = QHBoxLayout()
        self.btn_save_eb = QPushButton("💾 Enregistrer la configuration")
        self.btn_save_eb.clicked.connect(self._save_eb_settings)
        eb_btn_bar.addWidget(self.btn_save_eb)

        self.btn_test_eb = QPushButton("⚡ Tester la connexion API")
        self.btn_test_eb.setProperty("class", "Secondary")
        self.btn_test_eb.clicked.connect(self._test_eb_connection)
        eb_btn_bar.addWidget(self.btn_test_eb)

        eb_btn_bar.addStretch()
        eb_layout.addLayout(eb_btn_bar)

        self.eb_status_box = QFrame()
        self.eb_status_box.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        self.eb_status_layout = QVBoxLayout(self.eb_status_box)
        self.eb_status_label = QLabel("Configuration non vérifiée.")
        self.eb_status_label.setStyleSheet("color: #94A3B8; font-size: 12px;")
        self.eb_status_layout.addWidget(self.eb_status_label)
        eb_layout.addWidget(self.eb_status_box)

        lbl_conns = QLabel("<b>Banques actuellement connectées :</b>")
        lbl_conns.setStyleSheet("font-size: 13px; margin-top: 8px;")
        eb_layout.addWidget(lbl_conns)

        self.table_eb_connections = QTableWidget()
        self.table_eb_connections.setColumnCount(5)
        self.table_eb_connections.setHorizontalHeaderLabels([
            "Banque", "Pays", "Comptes autorisés", "Dernière synchro", "Action"
        ])
        eb_hdr = self.table_eb_connections.horizontalHeader()
        eb_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        eb_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table_eb_connections.setColumnWidth(1, 80)
        eb_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_eb_connections.setColumnWidth(2, 130)
        eb_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_eb_connections.setColumnWidth(3, 140)
        eb_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_eb_connections.setColumnWidth(4, 120)
        self.table_eb_connections.verticalHeader().setVisible(False)
        self.table_eb_connections.verticalHeader().setDefaultSectionSize(36)
        self.table_eb_connections.setMinimumHeight(120)
        eb_layout.addWidget(self.table_eb_connections)

        layout.addWidget(eb_frame)

        # -------------------------------------------------------------
        # 4. Section Multi-devises (Taux de change) & Serveur IA MCP
        # -------------------------------------------------------------
        fx_frame = QFrame()
        fx_frame.setProperty("class", "Card")
        fx_layout = QVBoxLayout(fx_frame)
        fx_layout.setSpacing(12)

        fx_header = QHBoxLayout()
        fx_title = QLabel("<b>💱 Multi-devises (Taux de change) & 🤖 Serveur IA MCP</b>")
        fx_title.setStyleSheet("font-size: 15px; color: #A855F7;")
        fx_header.addWidget(fx_title)
        fx_header.addStretch()

        self.btn_refresh_fx = QPushButton("🔄 Actualiser les taux (BCE)")
        self.btn_refresh_fx.setProperty("class", "Secondary")
        self.btn_refresh_fx.clicked.connect(self._refresh_fx_rates)
        fx_header.addWidget(self.btn_refresh_fx)
        fx_layout.addLayout(fx_header)

        add_fx_row = QHBoxLayout()
        self.fx_base_input = QLineEdit("USD")
        self.fx_base_input.setFixedWidth(60)
        self.fx_target_input = QLineEdit("EUR")
        self.fx_target_input.setFixedWidth(60)
        self.fx_rate_spin = QDoubleSpinBox()
        self.fx_rate_spin.setRange(0.0001, 100000.0)
        self.fx_rate_spin.setDecimals(4)
        self.fx_rate_spin.setValue(0.9200)
        self.btn_save_fx = QPushButton("+ Enregistrer taux")
        self.btn_save_fx.clicked.connect(self._save_custom_fx_rate)
        add_fx_row.addWidget(QLabel("Devise source :"))
        add_fx_row.addWidget(self.fx_base_input)
        add_fx_row.addWidget(QLabel("→ Cible :"))
        add_fx_row.addWidget(self.fx_target_input)
        add_fx_row.addWidget(QLabel("Taux :"))
        add_fx_row.addWidget(self.fx_rate_spin)
        add_fx_row.addWidget(self.btn_save_fx)
        add_fx_row.addStretch()
        fx_layout.addLayout(add_fx_row)

        self.table_fx = QTableWidget()
        self.table_fx.setColumnCount(4)
        self.table_fx.setHorizontalHeaderLabels(["De", "Vers", "Taux", "Mis à jour le"])
        self.table_fx.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table_fx.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_fx.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table_fx.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table_fx.verticalHeader().setVisible(False)
        self.table_fx.setMinimumHeight(120)
        fx_layout.addWidget(self.table_fx)

        mcp_info = QLabel(
            "🤖 <b>Serveur Model Context Protocol (MCP) intégré :</b> Connectez votre assistant IA local "
            "(Claude Desktop, Cursor, Antigravity) en exécutant : <code>python -m mageco.mcp.server</code>"
        )
        mcp_info.setWordWrap(True)
        mcp_info.setStyleSheet("color: #94A3B8; font-size: 12px; padding-top: 6px;")
        fx_layout.addWidget(mcp_info)

        layout.addWidget(fx_frame)

        # -------------------------------------------------------------
        # 5. Section À propos & Identité MAGECO (Concept 4)
        # -------------------------------------------------------------
        about_frame = QFrame()
        about_frame.setProperty("class", "Card")
        about_layout = QHBoxLayout(about_frame)
        about_layout.setContentsMargins(18, 14, 18, 14)
        about_layout.setSpacing(18)

        logo_lbl = QLabel()
        logo_path = Path(__file__).resolve().parent.parent.parent / "resources" / "logo.svg"
        if logo_path.exists():
            logo_lbl.setPixmap(QIcon(str(logo_path)).pixmap(QSize(200, 42)))
            logo_lbl.setFixedSize(200, 42)
        about_layout.addWidget(logo_lbl)

        about_text = QVBoxLayout()
        about_text.setSpacing(3)
        lbl_app_name = QLabel("<b>MAGECO — Gestion de Patrimoine & Budget Familial</b>")
        lbl_app_name.setStyleSheet("font-size: 13px; color: #FFFFFF;")
        lbl_desc = QLabel(
            "Application locale, sécurisée et souveraine pour le suivi de vos comptes, "
            "votre budget et votre patrimoine financier et immobilier."
        )
        lbl_desc.setStyleSheet("color: #94A3B8; font-size: 12px;")
        lbl_version = QLabel("Version 1.0.0 • Python & Qt (PySide6) • Base locale SQLite")
        lbl_version.setStyleSheet("color: #64748B; font-size: 11px;")

        about_text.addWidget(lbl_app_name)
        about_text.addWidget(lbl_desc)
        about_text.addWidget(lbl_version)
        about_layout.addLayout(about_text, stretch=1)

        layout.addWidget(about_frame)

        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll)

    def _refresh_accounts(self):
        accounts = self.account_repo.list_all()
        self.table_accounts.setUpdatesEnabled(False)
        self.table_accounts.blockSignals(True)
        try:
            self.table_accounts.setRowCount(len(accounts))
            for row, acc in enumerate(accounts):
                name_item = QTableWidgetItem(acc.name)
                bank_item = QTableWidgetItem(acc.bank_name)
                type_item = QTableWidgetItem(acc.account_type.label)
                balance_item = QTableWidgetItem(format_amount(acc.balance, acc.currency))
                balance_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                btn_del = QPushButton("Supprimer")
                btn_del.setProperty("class", "Danger")
                btn_del.clicked.connect(lambda _, a_id=acc.id: self._delete_account(a_id))

                self.table_accounts.setItem(row, 0, name_item)
                self.table_accounts.setItem(row, 1, bank_item)
                self.table_accounts.setItem(row, 2, type_item)
                self.table_accounts.setItem(row, 3, balance_item)
                self.table_accounts.setCellWidget(row, 4, btn_del)
        finally:
            self.table_accounts.blockSignals(False)
            self.table_accounts.setUpdatesEnabled(True)

    def _refresh_vault_section(self):
        if VaultManager.is_initialized(self.conn):
            state_txt = "Déverrouillé en mémoire" if VaultManager.is_unlocked() else "Verrouillé"
            rec_txt = (
                "Code de secours actif"
                if VaultManager.has_recovery_key(self.conn)
                else "Aucun code de secours configuré"
            )
            kdf_lbl = VaultManager.get_kdf_label(self.conn)
            self.lbl_vault_status.setText(
                f"✅ Verrouillage au démarrage actif ({state_txt} · {rec_txt}) — "
                f"Chiffrement {kdf_lbl} + AES-256-GCM dans mageco.db (aucune trace dans le Coffre Windows)."
            )
            self.btn_change_master_pwd.setText("🔑 Modifier le mot de passe maître")
            self.btn_regen_recovery.setVisible(True)
        else:
            self.lbl_vault_status.setText(
                "⚠️ Aucun mot de passe maître n'est encore défini sur cette base. "
                "Il sera demandé au prochain démarrage ou vous pouvez l'activer maintenant."
            )
            self.btn_change_master_pwd.setText("🔐 Définir un mot de passe maître")
            self.btn_regen_recovery.setVisible(False)

    def _refresh_backup_section(self):
        settings = self.backup_service.get_settings()
        local_backups = self.backup_service.list_local_backups()
        active_clouds = [
            CLOUD_PROVIDERS_BY_ID[pid].name
            for pid, cfg in settings.clouds.items()
            if cfg.enabled and pid in CLOUD_PROVIDERS_BY_ID
        ]
        clouds_txt = ", ".join(active_clouds) if active_clouds else "Aucun Cloud actif"
        enc_txt = " · Chiffrement E2E actif" if settings.encrypt_enabled else ""
        last_txt = settings.last_backup_at[:16].replace("T", " ") + " UTC" if settings.last_backup_at else "Jamais"
        self.lbl_backup_status.setText(
            f"📁 Local : {self.backup_service.get_local_backup_dir()} ({len(local_backups)} sauvegarde(s)) · "
            f"Format : {settings.compression.upper()}{enc_txt}\n"
            f"☁️ Serveurs Cloud actifs : {clouds_txt} (pCloud, Google Drive, OneDrive, Dropbox, kDrive, Nextcloud/WebDAV, S3) · "
            f"Dernière sauvegarde : {last_txt}"
        )

    def _on_open_backup_dialog(self):
        dlg = BackupCloudDialog(self.conn, parent=self)
        dlg.settings_saved.connect(self._refresh_backup_section)
        dlg.backup_restored.connect(self._on_backup_restored_from_dialog)
        dlg.exec()
        self._refresh_backup_section()

    def _on_backup_restored_from_dialog(self):
        self.refresh()
        self.backup_restored.emit()

    def _on_quick_backup_now(self):
        if self._backup_worker and self._backup_worker.isRunning():
            return
        settings = self.backup_service.get_settings()
        pwd: str | None = None
        if settings.encrypt_enabled:
            from PySide6.QtWidgets import QInputDialog
            entered, ok = QInputDialog.getText(
                self,
                "Mot de passe de chiffrement",
                "Saisissez le mot de passe pour chiffrer cette sauvegarde (min. 8 caractères) :",
                QLineEdit.EchoMode.Password,
            )
            if not ok or len(entered) < 8:
                if ok:
                    QMessageBox.warning(
                        self,
                        "Mot de passe trop court",
                        "Le mot de passe doit contenir au moins 8 caractères.",
                    )
                return
            pwd = entered

        self.btn_backup_now.setEnabled(False)
        self.btn_backup_now.setText("⏳ Sauvegarde...")

        worker = BackupSyncWorker(self.conn, encrypt_password=pwd, parent=self)
        self._backup_worker = worker

        def _on_done(res):
            self.btn_backup_now.setEnabled(True)
            self.btn_backup_now.setText("💾 Sauvegarder maintenant")
            self._refresh_backup_section()
            lines = [
                f"• Local : ✅ {res.local_backup.filename} ({format_file_size(res.local_backup.size_bytes)})"
            ]
            for pid, (ok_cloud, msg) in res.cloud_results.items():
                name = CLOUD_PROVIDERS_BY_ID[pid].name
                lines.append(f"• {name} : {'✅' if ok_cloud else '❌'} {msg}")
            QMessageBox.information(self, "Sauvegarde effectuée", "\n".join(lines))

        def _on_fail(err: str):
            self.btn_backup_now.setEnabled(True)
            self.btn_backup_now.setText("💾 Sauvegarder maintenant")
            QMessageBox.critical(self, "Erreur de sauvegarde", err)

        worker.sync_finished.connect(_on_done)
        worker.sync_failed.connect(_on_fail)
        worker.start()

    def _on_regenerate_recovery_key(self):
        dlg = RegenerateRecoveryKeyDialog(self.conn, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_vault_section()

    def _on_manage_master_password(self):
        if VaultManager.is_initialized(self.conn):
            dlg = ChangeMasterPasswordDialog(self.conn, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._refresh_vault_section()
                self._refresh_eb_section()
                QMessageBox.information(
                    self,
                    "Mot de passe mis à jour",
                    "✅ Votre mot de passe maître a été modifié et tous les secrets en base ont été re-chiffrés.",
                )
        else:
            dlg = MasterPasswordSetupDialog(self.conn, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._refresh_vault_section()
                self._refresh_eb_section()
                QMessageBox.information(
                    self,
                    "Coffre-fort activé",
                    "🔐 Votre mot de passe maître est actif et vos secrets existants ont été chiffrés dans mageco.db.",
                )

    def _clear_eb_key(self):
        self.eb_service.clear_private_key()
        self.input_eb_key_path.clear()
        self._refresh_eb_section()
        QMessageBox.information(
            self,
            "Clé supprimée",
            "🗑️ La clé privée RSA a été intégralement supprimée de la base de données MAGECO.",
        )

    def _refresh_eb_section(self):
        eb_settings = self.eb_service.get_settings()
        self.input_eb_app_id.setText(eb_settings["app_id"])
        self.input_eb_key_path.setText(eb_settings["key_path"])
        self.input_eb_redirect.setText(eb_settings["redirect_url"])
        self.btn_clear_key.setEnabled(bool(eb_settings["key_path"]) or self.eb_service.has_encrypted_key())

        env_val = eb_settings["env"]
        idx = self.combo_eb_env.findData(env_val)
        if idx >= 0:
            self.combo_eb_env.setCurrentIndex(idx)

        if self.eb_service.is_configured():
            if self.eb_service.has_encrypted_key():
                self.eb_status_label.setText(
                    f"🔒 Clé RSA chiffrée dans mageco.db (Mode {env_val.capitalize()}) — "
                    "Vous pouvez supprimer le fichier .pem en clair de votre disque."
                )
            else:
                self.eb_status_label.setText(
                    f"✓ Configuration détectée (Mode {env_val.capitalize()}). Cliquez sur 'Tester la connexion' pour vérifier."
                )
            self.eb_status_label.setStyleSheet("color: #38BDF8; font-size: 12px;")
        else:
            self.eb_status_label.setText(
                "⚠️ Enable Banking non configuré. Veuillez renseigner l'Application ID et sélectionner votre clé privée .pem."
            )
            self.eb_status_label.setStyleSheet("color: #FBBF24; font-size: 12px;")

        connections = self.eb_service.conn_repo.list_all()
        self.table_eb_connections.setUpdatesEnabled(False)
        self.table_eb_connections.blockSignals(True)
        try:
            self.table_eb_connections.setRowCount(len(connections))
            for row, conn in enumerate(connections):
                bank_item = QTableWidgetItem(conn.aspsp_name)
                country_item = QTableWidgetItem(conn.aspsp_country)
                acc_count = len(conn.accounts_metadata)
                accounts_item = QTableWidgetItem(f"{acc_count} compte(s)")

                sync_str = conn.last_sync.strftime("%d/%m/%Y %H:%M") if conn.last_sync else "Jamais"
                sync_item = QTableWidgetItem(sync_str)

                btn_del_conn = QPushButton("Déconnecter")
                btn_del_conn.setProperty("class", "Danger")
                btn_del_conn.clicked.connect(lambda _, c_id=conn.id: self._delete_connection(c_id))

                self.table_eb_connections.setItem(row, 0, bank_item)
                self.table_eb_connections.setItem(row, 1, country_item)
                self.table_eb_connections.setItem(row, 2, accounts_item)
                self.table_eb_connections.setItem(row, 3, sync_item)
                self.table_eb_connections.setCellWidget(row, 4, btn_del_conn)
        finally:
            self.table_eb_connections.blockSignals(False)
            self.table_eb_connections.setUpdatesEnabled(True)

    def _refresh_fx_section(self):
        rates = self.currency_service.list_rates()
        self.table_fx.setUpdatesEnabled(False)
        self.table_fx.blockSignals(True)
        try:
            self.table_fx.setRowCount(len(rates))
            for row, fx in enumerate(rates):
                self.table_fx.setItem(row, 0, QTableWidgetItem(fx["currency_from"]))
                self.table_fx.setItem(row, 1, QTableWidgetItem(fx["currency_to"]))
                self.table_fx.setItem(row, 2, QTableWidgetItem(f"{fx['rate']:.4f}"))
                self.table_fx.setItem(row, 3, QTableWidgetItem(str(fx["updated_at"] or "")))
        finally:
            self.table_fx.blockSignals(False)
            self.table_fx.setUpdatesEnabled(True)

    def refresh(self):
        self._refresh_accounts()
        self._refresh_vault_section()
        self._refresh_backup_section()
        self._refresh_eb_section()
        self._refresh_fx_section()

    def _refresh_fx_rates(self):
        updated = self.currency_service.refresh_live_rates()
        self._refresh_fx_section()
        QMessageBox.information(self, "Taux de change", f"{updated} taux mis à jour depuis la BCE (Frankfurter).")

    def _save_custom_fx_rate(self):
        base = self.fx_base_input.text().strip().upper()
        target = self.fx_target_input.text().strip().upper()
        rate = self.fx_rate_spin.value()
        if base and target and rate > 0:
            self.currency_service.set_rate(base, target, rate)
            self._refresh_fx_section()

    def _browse_key_file(self):
        file_filter = "Clé privée RSA (*.pem *.key);;Tous les fichiers (*.*)"
        path, _ = QFileDialog.getOpenFileName(self, "Sélectionner la clé privée Enable Banking", "", file_filter)
        if path:
            self.input_eb_key_path.setText(path)

    def _save_eb_settings(self):
        app_id = self.input_eb_app_id.text().strip()
        key_path = self.input_eb_key_path.text().strip()
        env = self.combo_eb_env.currentData()
        redirect_url = self.input_eb_redirect.text().strip() or "http://localhost:8080/callback"

        try:
            self.eb_service.save_settings(app_id, key_path, env, redirect_url)
        except ValueError as e:
            QMessageBox.warning(self, "Paramètre invalide", str(e))
            return
        QMessageBox.information(
            self, "Configuration enregistrée", "Vos paramètres Enable Banking ont bien été sauvegardés."
        )
        self._refresh_eb_section()

    def _test_eb_connection(self):
        try:
            app_id = self.input_eb_app_id.text().strip()
            key_path = self.input_eb_key_path.text().strip()
            env = self.combo_eb_env.currentData()
            redirect_url = self.input_eb_redirect.text().strip() or "http://localhost:8080/callback"
            self.eb_service.save_settings(app_id, key_path, env, redirect_url)
        except ValueError as e:
            QMessageBox.warning(self, "Paramètre invalide", str(e))
            return
        ok, msg = self.eb_service.test_connection()
        self.eb_status_label.setTextFormat(Qt.TextFormat.PlainText)
        if ok:
            self.eb_status_label.setText(f"✅ {msg}")
            self.eb_status_label.setStyleSheet("color: #34D399; font-size: 12px; font-weight: 600;")
            QMessageBox.information(self, "Test réussi", msg)
        else:
            self.eb_status_label.setText(f"❌ {msg}")
            self.eb_status_label.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
            QMessageBox.critical(self, "Échec de connexion", msg)

    def _on_data_changed(self):
        try:
            self.refresh()
            self.account_changed.emit()
        except RuntimeError:
            pass

    def _delete_connection(self, conn_id: int | None):
        if not conn_id:
            return

        conn = self.eb_service.conn_repo.get_by_id(conn_id)
        if not conn:
            return

        accounts = self.eb_service.account_repo.list_by_connection_id(conn_id)
        acc_count = len(accounts)
        tx_count = 0
        if acc_count > 0:
            acc_ids = [a.id for a in accounts if a.id is not None]
            if acc_ids:
                placeholders = ",".join("?" * len(acc_ids))
                row = self.eb_service.conn.execute(
                    f"SELECT COUNT(*) as cnt FROM transactions WHERE account_id IN ({placeholders})",  # noqa: S608  # nosec B608
                    acc_ids,
                ).fetchone()
                tx_count = row["cnt"] if row else 0

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Supprimer la connexion bancaire")
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setTextFormat(Qt.TextFormat.RichText)
        msg_box.setText(f"Voulez-vous supprimer la connexion bancaire <b>{html.escape(conn.aspsp_name)}</b> ?")

        info_text = (
            f"Cette banque est associée à <b>{acc_count} compte(s)</b> et <b>{tx_count} opération(s)</b>.<br><br>"
            "Que souhaitez-vous faire des données relatives à cette banque ?<br><br>"
            "• <b>Conserver les données</b> : La connexion bancaire est supprimée, mais vos comptes et opérations restent conservés dans MAGECO.<br>"
            "• <b>Supprimer les données</b> : La connexion ainsi que tous les comptes et opérations de cette banque seront définitivement supprimés.<br>"
            "• <b>Annuler</b> : Ne rien modifier."
        )
        msg_box.setInformativeText(info_text)

        msg_box.addButton("Conserver les données", QMessageBox.ButtonRole.AcceptRole)
        btn_delete_data = msg_box.addButton("Supprimer les données", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = msg_box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        msg_box.setDefaultButton(btn_cancel)

        msg_box.exec()
        clicked = msg_box.clickedButton()

        if clicked == btn_cancel or not clicked:
            return

        delete_data = (clicked == btn_delete_data)

        if delete_data and (acc_count > 0 or tx_count > 0):
            confirm = QMessageBox.warning(
                self,
                "Confirmation de suppression définitive",
                f"⚠️ Attention : Cette action est irréversible !\n\n"
                f"Confirmez-vous la suppression définitive des données relatives à {conn.aspsp_name} "
                f"({acc_count} compte(s) et {tx_count} opération(s)) ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        try:
            self.eb_service.delete_connection(conn_id, delete_data=delete_data)
            QTimer.singleShot(0, self._on_data_changed)
        except Exception as e:
            QMessageBox.critical(self, "Erreur", f"Erreur lors de la suppression de la connexion : {str(e)}")

    def _add_account(self):
        dlg = CreateAccountDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            acc = dlg.get_account()
            self.account_repo.create(acc)
            self._refresh_accounts()
            self.account_changed.emit()

    def _delete_account(self, account_id: int | None):
        if not account_id:
            return
        reply = QMessageBox.question(
            self,
            "Confirmer la suppression",
            "Voulez-vous vraiment supprimer ce compte et toutes ses opérations associées ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                self.account_repo.delete(account_id)
                QTimer.singleShot(0, self._on_data_changed)
            except Exception as e:
                QMessageBox.critical(self, "Erreur", f"Erreur lors de la suppression du compte : {str(e)}")

    def _load_default_rules(self):
        reply = QMessageBox.question(
            self,
            "Charger les règles par défaut",
            "Voulez-vous charger le dictionnaire standard de règles de catégorisation pour les enseignes et services français ?\n\n"
            "Les règles existantes seront conservées et les nouvelles règles seront ajoutées.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            from mageco.services.categorization_service import CategorizationService

            cat_service = CategorizationService(self.conn)
            inserted = cat_service.load_default_rules()
            self.account_changed.emit()

            ask_auto = QMessageBox.question(
                self,
                "Règles chargées avec succès",
                f"✅ {inserted} nouvelle(s) règle(s) ajoutée(s) à votre base !\n\n"
                "Souhaitez-vous appliquer ces règles immédiatement à toutes vos opérations non catégorisées ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ask_auto == QMessageBox.StandardButton.Yes:
                cat_count = cat_service.auto_categorize_uncategorized()
                self.account_changed.emit()
                QMessageBox.information(
                    self,
                    "Catégorisation terminée",
                    f"🎉 {cat_count} opération(s) ont été automatiquement catégorisées !",
                )
        except Exception as e:
            QMessageBox.critical(
                self, "Erreur", f"Erreur lors du chargement des règles par défaut : {str(e)}"
            )
