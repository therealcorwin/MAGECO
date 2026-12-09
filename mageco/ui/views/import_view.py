"""Vue d'importation des relevés bancaires (CSV / OFX), Mapping CSV personnalisé et synchronisation directe (Enable Banking)."""
from __future__ import annotations

import html
import sqlite3
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.database import Database, get_connection_db_file
from mageco.db.repositories.account_repo import AccountRepository
from mageco.providers import (
    CCFCSVProvider,
    CreditMutuelCSVProvider,
    GenericCSVProvider,
    N26CSVProvider,
    OFXProvider,
    SocieteGeneraleCSVProvider,
)
from mageco.providers.csv.custom_mapper import (
    CSVImportProfile,
    CustomCSVMapperProvider,
    list_csv_profiles,
    save_csv_profile,
)
from mageco.services.enable_banking_service import EnableBankingService
from mageco.services.transaction_service import TransactionService
from mageco.ui.views.connect_bank_dialog import ConnectBankDialog


class SpinnerWidget(QWidget):
    """Indicateur circulaire animé (60 FPS) pour faire patienter pendant la synchronisation."""

    def __init__(self, size: int = 44, parent=None):
        super().__init__(parent)
        self._angle = 0
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._rotate)
        self._timer.start(24)

    def _rotate(self):
        self._angle = (self._angle + 12) % 360
        self.update()

    def stop(self):
        self._timer.stop()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        margin = 5
        rect = self.rect().adjusted(margin, margin, -margin, -margin)

        # Anneau de fond
        bg_pen = QPen(QColor("#334155"), 4)
        bg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(bg_pen)
        painter.drawEllipse(rect)

        # Arc rotatif lumineux
        fg_pen = QPen(QColor("#38BDF8"), 4)
        fg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(fg_pen)
        painter.drawArc(rect, -self._angle * 16, -110 * 16)
        painter.end()


class SyncProgressDialog(QDialog):
    """Pop-up non bloquante avec animation pendant la synchronisation bancaire."""

    def __init__(self, title_text: str = "Synchronisation bancaire en cours...", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Synchronisation Open Banking")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.CustomizeWindowHint
            | Qt.WindowType.WindowTitleHint
        )
        self.setMinimumSize(580, 270)
        self.resize(600, 280)
        self.setStyleSheet("""
            QDialog {
                background-color: #0F172A;
                border: 1px solid #334155;
                border-radius: 12px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        # En-tête : Spinner animé + Titre principal
        top_row = QHBoxLayout()
        top_row.setSpacing(16)
        self.spinner = SpinnerWidget(size=48, parent=self)
        top_row.addWidget(self.spinner, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.title_label = QLabel(title_text)
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        top_row.addWidget(self.title_label, stretch=1)
        layout.addLayout(top_row)

        # Carte dédiée à l'intitulé du compte et à l'étape en cours
        self.account_card = QFrame()
        self.account_card.setMinimumHeight(86)
        self.account_card.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 10px;
                padding: 12px 16px;
            }
        """)
        card_layout = QVBoxLayout(self.account_card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(6)

        self.account_label = QLabel("🏦 Connexion aux serveurs bancaires")
        self.account_label.setTextFormat(Qt.TextFormat.PlainText)
        self.account_label.setWordWrap(True)
        self.account_label.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #FFFFFF; border: none; background: transparent;"
        )
        card_layout.addWidget(self.account_label)

        self.status_label = QLabel("Initialisation de la session sécurisée...")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 13px; font-weight: 500; color: #93C5FD; border: none; background: transparent;"
        )
        card_layout.addWidget(self.status_label)

        layout.addWidget(self.account_card)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # Mode indéterminé animé
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #1E293B;
                border-radius: 4px;
                border: none;
            }
            QProgressBar::chunk {
                background-color: #38BDF8;
                border-radius: 4px;
            }
        """)
        layout.addWidget(self.progress_bar)

        hint_lbl = QLabel("Veuillez patienter, vos soldes et opérations sont en cours de mise à jour...")
        hint_lbl.setWordWrap(True)
        hint_lbl.setStyleSheet("font-size: 12px; color: #94A3B8;")
        layout.addWidget(hint_lbl)

    def set_status(self, message: str):
        if "\n" in message:
            header, step = message.split("\n", 1)
            self.account_label.setText(header.strip())
            self.status_label.setText(step.strip())
        else:
            self.status_label.setText(message.strip())

    def closeEvent(self, event):
        self.spinner.stop()
        super().closeEvent(event)


class BankSyncWorker(QThread):
    """Thread d'arrière-plan exécutant la synchronisation Enable Banking sans figer l'interface Qt."""

    progress_changed = Signal(str)
    single_finished = Signal(dict)
    all_finished = Signal(list)
    sync_failed = Signal(str)

    def __init__(
        self,
        eb_service: EnableBankingService,
        connection_id: int | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.eb_service = eb_service
        self.connection_id = connection_id

    def run(self):
        worker_db: Database | None = None
        try:
            db_file = get_connection_db_file(self.eb_service.conn)
            has_monkeypatch = (
                "sync_connection" in vars(self.eb_service)
                or "sync_all_active_connections" in vars(self.eb_service)
            )
            if db_file and not has_monkeypatch:
                worker_db = Database(db_file)
                target_service = EnableBankingService(worker_db.connect())
            else:
                target_service = self.eb_service

            if self.connection_id is not None:
                try:
                    res = target_service.sync_connection(
                        self.connection_id, on_progress=self.progress_changed.emit
                    )
                except TypeError:
                    res = target_service.sync_connection(self.connection_id)
                self.single_finished.emit(res)
            else:
                try:
                    results = target_service.sync_all_active_connections(
                        on_progress=self.progress_changed.emit
                    )
                except TypeError:
                    results = target_service.sync_all_active_connections()
                self.all_finished.emit(results)
        except Exception as e:
            self.sync_failed.emit(str(e))
        finally:
            if worker_db is not None:
                worker_db.close()


class CustomCSVMapperDialog(QDialog):
    """Assistant visuel de mapping de colonnes CSV (inspiré d'Actual Budget / ezBookkeeping)."""

    def __init__(self, conn: sqlite3.Connection, file_path: str = "", parent=None):
        super().__init__(parent)
        self.conn = conn
        self.file_path = file_path
        self.setWindowTitle("🛠️ Assistant de Mapping CSV Personnalisé")
        self.setMinimumSize(680, 520)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_input = QLineEdit("Mon Profil CSV")
        form.addRow("Nom du profil :", self.name_input)

        self.delim_combo = QComboBox()
        self.delim_combo.addItem("Point-virgule (;)", ";")
        self.delim_combo.addItem("Virgule (,)", ",")
        self.delim_combo.addItem("Tabulation (\\t)", "\t")
        self.delim_combo.currentIndexChanged.connect(self._reload_preview)
        form.addRow("Séparateur :", self.delim_combo)

        self.date_col_combo = QComboBox()
        form.addRow("Colonne Date :", self.date_col_combo)

        self.label_col_combo = QComboBox()
        form.addRow("Colonne Libellé :", self.label_col_combo)

        self.amount_col_combo = QComboBox()
        self.amount_col_combo.addItem("— Aucune (Colonnes Débit / Crédit séparées) —", None)
        form.addRow("Colonne Montant unique :", self.amount_col_combo)

        self.debit_col_combo = QComboBox()
        self.debit_col_combo.addItem("— Aucune —", None)
        form.addRow("Colonne Débit (optionnel) :", self.debit_col_combo)

        self.credit_col_combo = QComboBox()
        self.credit_col_combo.addItem("— Aucune —", None)
        form.addRow("Colonne Crédit (optionnel) :", self.credit_col_combo)

        self.invert_chk = QCheckBox("Inverser le signe des montants")
        form.addRow("", self.invert_chk)

        self.save_profile_chk = QCheckBox("Enregistrer ce profil pour les prochains imports")
        self.save_profile_chk.setChecked(True)
        form.addRow("", self.save_profile_chk)

        layout.addLayout(form)

        layout.addWidget(QLabel("<b>Aperçu des 5 premières lignes du fichier :</b>"))
        self.preview_table = QTableWidget()
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.setMinimumHeight(150)
        layout.addWidget(self.preview_table)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if self.file_path and Path(self.file_path).exists():
            self._reload_preview()

    def _reload_preview(self):
        if not self.file_path or not Path(self.file_path).exists():
            return
        delim = self.delim_combo.currentData() or ";"
        headers, rows = CustomCSVMapperProvider.preview_file(self.file_path, delimiter=delim, max_rows=5)

        for combo, allow_none in [
            (self.date_col_combo, False),
            (self.label_col_combo, False),
            (self.amount_col_combo, True),
            (self.debit_col_combo, True),
            (self.credit_col_combo, True),
        ]:
            combo.clear()
            if allow_none:
                combo.addItem("— Aucune —", -1)
            for idx, h in enumerate(headers):
                combo.addItem(f"[{idx}] {h}", idx)

        if len(headers) >= 3:
            self.date_col_combo.setCurrentIndex(0)
            self.label_col_combo.setCurrentIndex(1)
            self.amount_col_combo.setCurrentIndex(3)  # index 0 is -1, so 3 is col 2

        self.preview_table.setColumnCount(len(headers))
        self.preview_table.setHorizontalHeaderLabels(headers)
        self.preview_table.setRowCount(len(rows))
        for r_idx, r in enumerate(rows):
            for c_idx, val in enumerate(r):
                if c_idx < len(headers):
                    self.preview_table.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))

    def get_profile(self) -> CSVImportProfile:
        amt_col = self.amount_col_combo.currentData()
        deb_col = self.debit_col_combo.currentData()
        cred_col = self.credit_col_combo.currentData()
        profile = CSVImportProfile(
            name=self.name_input.text().strip() or "CSV Personnalisé",
            delimiter=self.delim_combo.currentData() or ";",
            date_col=int(self.date_col_combo.currentData() or 0),
            label_col=int(self.label_col_combo.currentData() or 1),
            amount_col=int(amt_col if amt_col is not None else 2),
            debit_col=int(deb_col if deb_col is not None else -1),
            credit_col=int(cred_col if cred_col is not None else -1),
            invert_amount=self.invert_chk.isChecked(),
        )
        if self.save_profile_chk.isChecked():
            save_csv_profile(self.conn, profile)
        return profile


class ImportView(QWidget):
    import_completed = Signal()  # Émis après un import réussi pour rafraîchir les autres vues
    switch_to_settings = Signal()  # Demande d'aller aux paramètres

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.tx_service = TransactionService(conn)
        self.eb_service = EnableBankingService(conn)
        self._sync_worker: BankSyncWorker | None = None
        self._sync_dialog: SyncProgressDialog | None = None

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 24, 24, 24)
        root_layout.setSpacing(16)

        title = QLabel("Importation & Synchronisation des comptes")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        root_layout.addWidget(title)

        subtitle = QLabel(
            "Importez vos relevés via des fichiers CSV / OFX, utilisez l'assistant de mapping personnalisé ou synchronisez vos banques en ligne."
        )
        subtitle.setStyleSheet("color: #94A3B8; font-size: 13px;")
        root_layout.addWidget(subtitle)

        # Tabs (exactement 2 onglets principaux)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #334155;
                border-radius: 8px;
                background-color: #0F172A;
                padding: 12px;
            }
            QTabBar::tab {
                background: #1E293B;
                color: #94A3B8;
                font-weight: 600;
                padding: 10px 20px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #2563EB;
                color: #FFFFFF;
            }
            QTabBar::tab:hover:!selected {
                background: #334155;
                color: #F1F5F9;
            }
        """)

        # -------------------------------------------------------------
        # Onglet 1 : Fichiers CSV / OFX
        # -------------------------------------------------------------
        tab_files = QWidget()
        files_layout = QVBoxLayout(tab_files)
        files_layout.setSpacing(16)

        form_card = QFrame()
        form_card.setProperty("class", "Card")
        form_layout = QVBoxLayout(form_card)
        form_layout.setSpacing(16)

        # 1. Sélection du compte
        acc_box = QVBoxLayout()
        acc_box.addWidget(QLabel("1. Compte de destination :"))
        self.account_combo = QComboBox()
        acc_box.addWidget(self.account_combo)
        form_layout.addLayout(acc_box)

        # 2. Format / Provider
        prov_box = QVBoxLayout()
        prov_box.addWidget(QLabel("2. Format bancaire :"))
        prov_row = QHBoxLayout()
        self.provider_combo = QComboBox()
        prov_row.addWidget(self.provider_combo, stretch=1)

        self.btn_custom_mapper = QPushButton("🛠️ Assistant Mapping CSV")
        self.btn_custom_mapper.setProperty("class", "Secondary")
        self.btn_custom_mapper.clicked.connect(self._open_custom_mapper_wizard)
        prov_row.addWidget(self.btn_custom_mapper)
        prov_box.addLayout(prov_row)
        form_layout.addLayout(prov_box)

        # 3. Sélection du fichier
        file_box = QVBoxLayout()
        file_box.addWidget(QLabel("3. Fichier de relevé :"))
        file_row = QHBoxLayout()
        self.file_path_input = QLineEdit()
        self.file_path_input.setPlaceholderText("Sélectionnez un fichier sur votre ordinateur...")
        self.file_path_input.setReadOnly(True)

        self.btn_browse = QPushButton("Parcourir...")
        self.btn_browse.setProperty("class", "Secondary")
        self.btn_browse.clicked.connect(self._browse_file)

        file_row.addWidget(self.file_path_input, stretch=1)
        file_row.addWidget(self.btn_browse)
        file_box.addLayout(file_row)
        form_layout.addLayout(file_box)

        # 4. Bouton de lancement
        self.btn_import = QPushButton("📥 Lancer l'importation du fichier")
        self.btn_import.setFixedHeight(40)
        self.btn_import.clicked.connect(self._execute_import)
        form_layout.addWidget(self.btn_import)

        files_layout.addWidget(form_card)

        # Résultat de l'import fichier
        self.result_card = QFrame()
        self.result_card.setProperty("class", "Card")
        self.result_card.setStyleSheet("""
            QFrame {
                background-color: #1A2E26;
                border: 1px solid #10B981;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        self.result_layout = QVBoxLayout(self.result_card)
        self.result_title = QLabel("✅ Importation terminée avec succès")
        self.result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #10B981;")
        self.result_details = QLabel("")
        self.result_details.setStyleSheet("font-size: 13px; color: #E2E2EA; line-height: 1.5;")
        self.result_layout.addWidget(self.result_title)
        self.result_layout.addWidget(self.result_details)
        files_layout.addWidget(self.result_card)
        self.result_card.setVisible(False)

        files_layout.addStretch()
        self.tabs.addTab(tab_files, "📁 Fichiers bancaires (CSV / OFX)")

        # -------------------------------------------------------------
        # Onglet 2 : Synchronisation Open Banking (Enable Banking)
        # -------------------------------------------------------------
        tab_api = QWidget()
        api_layout = QVBoxLayout(tab_api)
        api_layout.setSpacing(16)

        ctrl_card = QFrame()
        ctrl_card.setProperty("class", "Card")
        ctrl_layout = QVBoxLayout(ctrl_card)
        ctrl_layout.setSpacing(14)

        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("<b>Banques connectées directement via Enable Banking</b>"))
        top_bar.addStretch()

        self.btn_connect_bank = QPushButton("🔗 Connecter une banque")
        self.btn_connect_bank.clicked.connect(self._open_connect_dialog)
        top_bar.addWidget(self.btn_connect_bank)

        self.btn_sync_all = QPushButton("🔄 Tout synchroniser")
        self.btn_sync_all.setProperty("class", "Secondary")
        self.btn_sync_all.clicked.connect(self._sync_all_connections)
        top_bar.addWidget(self.btn_sync_all)

        ctrl_layout.addLayout(top_bar)

        self.not_configured_banner = QFrame()
        self.not_configured_banner.setStyleSheet("""
            QFrame {
                background-color: #2D2310;
                border: 1px solid #F59E0B;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        banner_layout = QHBoxLayout(self.not_configured_banner)
        lbl_warn = QLabel(
            "⚠️ <b>Enable Banking n'est pas encore configuré.</b> "
            "Renseignez votre Application ID et clé privée dans l'onglet Paramètres pour activer la synchronisation automatique."
        )
        lbl_warn.setWordWrap(True)
        lbl_warn.setStyleSheet("color: #FDE68A; font-size: 13px;")
        banner_layout.addWidget(lbl_warn, stretch=1)
        ctrl_layout.addWidget(self.not_configured_banner)

        self.table_api_banks = QTableWidget()
        self.table_api_banks.setColumnCount(5)
        self.table_api_banks.setHorizontalHeaderLabels([
            "Banque", "Pays", "Comptes liés", "Dernière synchro", "Action"
        ])
        api_hdr = self.table_api_banks.horizontalHeader()
        api_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        api_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table_api_banks.setColumnWidth(1, 80)
        api_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_api_banks.setColumnWidth(2, 120)
        api_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_api_banks.setColumnWidth(3, 140)
        api_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_api_banks.setColumnWidth(4, 210)
        self.table_api_banks.verticalHeader().setVisible(False)
        self.table_api_banks.verticalHeader().setDefaultSectionSize(38)
        self.table_api_banks.setMinimumHeight(140)
        ctrl_layout.addWidget(self.table_api_banks)

        api_layout.addWidget(ctrl_card)

        self.api_result_card = QFrame()
        self.api_result_card.setProperty("class", "Card")
        self.api_result_card.setStyleSheet("""
            QFrame {
                background-color: #1A2E26;
                border: 1px solid #10B981;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        api_res_layout = QVBoxLayout(self.api_result_card)
        self.api_result_title = QLabel("✅ Synchronisation réussie")
        self.api_result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #10B981;")
        self.api_result_details = QLabel("")
        self.api_result_details.setStyleSheet("font-size: 13px; color: #E2E2EA; line-height: 1.5;")
        api_res_layout.addWidget(self.api_result_title)
        api_res_layout.addWidget(self.api_result_details)
        api_layout.addWidget(self.api_result_card)
        self.api_result_card.setVisible(False)

        api_layout.addStretch()
        self.tabs.addTab(tab_api, "🌐 Synchronisation Open Banking (Enable Banking)")

        root_layout.addWidget(self.tabs)

    def _populate_providers(self):
        curr = self.provider_combo.currentData()
        self.provider_combo.clear()
        self.provider_combo.addItem("🔍 Auto-détection (Recommandé)", None)
        self.provider_combo.addItem("🏦 Crédit Mutuel (CSV)", "cm")
        self.provider_combo.addItem("🏦 Société Générale (CSV)", "sg")
        self.provider_combo.addItem("🏦 CCF / ex-HSBC (CSV)", "ccf")
        self.provider_combo.addItem("💳 N26 (CSV)", "n26")
        self.provider_combo.addItem("📄 Format universel OFX / QFX", "ofx")
        self.provider_combo.addItem("⚙️ CSV Générique", "generic")
        self.provider_combo.addItem("🛠️ CSV Personnalisé (Mapping interactif)", "custom_csv")

        for prof in list_csv_profiles(self.conn):
            self.provider_combo.addItem(f"📌 Profil CSV : {prof.name}", f"profile:{prof.id}")

        if curr is not None:
            idx = self.provider_combo.findData(curr)
            if idx >= 0:
                self.provider_combo.setCurrentIndex(idx)

    def refresh(self):
        # 1. Combo des comptes pour l'import fichier
        current_data = self.account_combo.currentData()
        self.account_combo.clear()
        for acc in self.account_repo.list_all(only_active=True):
            self.account_combo.addItem(f"{acc.name} — {acc.bank_name} ({acc.account_type.label})", acc.id)

        if current_data is not None:
            for i in range(self.account_combo.count()):
                if self.account_combo.itemData(i) == current_data:
                    self.account_combo.setCurrentIndex(i)
                    break

        self._populate_providers()

        # 2. État configuration Enable Banking
        is_cfg = self.eb_service.is_configured()
        self.not_configured_banner.setVisible(not is_cfg)
        self.btn_connect_bank.setEnabled(is_cfg)

        # 3. Tableau des banques connectées
        conns = self.eb_service.conn_repo.list_all()
        self.btn_sync_all.setEnabled(is_cfg and len(conns) > 0)
        self.table_api_banks.setUpdatesEnabled(False)
        self.table_api_banks.blockSignals(True)
        try:
            self.table_api_banks.setRowCount(len(conns))
            for row, conn in enumerate(conns):
                bank_item = QTableWidgetItem(conn.aspsp_name)
                country_item = QTableWidgetItem(conn.aspsp_country)
                acc_count = len(conn.accounts_metadata)
                accounts_item = QTableWidgetItem(f"{acc_count} compte(s)")

                sync_str = conn.last_sync.strftime("%d/%m/%Y %H:%M") if conn.last_sync else "Jamais"
                sync_item = QTableWidgetItem(sync_str)

                action_widget = QWidget()
                action_layout = QHBoxLayout(action_widget)
                action_layout.setContentsMargins(4, 2, 4, 2)
                action_layout.setSpacing(6)

                btn_sync = QPushButton("🔄 Synchro")
                btn_sync.clicked.connect(lambda _, c_id=conn.id: self._sync_single_connection(c_id))
                action_layout.addWidget(btn_sync)

                btn_del = QPushButton("Déconnecter")
                btn_del.setProperty("class", "Danger")
                btn_del.clicked.connect(lambda _, c_id=conn.id: self._delete_connection(c_id))
                action_layout.addWidget(btn_del)

                self.table_api_banks.setItem(row, 0, bank_item)
                self.table_api_banks.setItem(row, 1, country_item)
                self.table_api_banks.setItem(row, 2, accounts_item)
                self.table_api_banks.setItem(row, 3, sync_item)
                self.table_api_banks.setCellWidget(row, 4, action_widget)
        finally:
            self.table_api_banks.blockSignals(False)
            self.table_api_banks.setUpdatesEnabled(True)

    # -------------------------------------------------------------
    # Logique Import Fichier & Assistant Mapping CSV
    # -------------------------------------------------------------
    def _browse_file(self):
        file_filter = "Fichiers bancaires (*.csv *.ofx *.qfx);;Fichiers CSV (*.csv);;Fichiers OFX (*.ofx *.qfx);;Tous les fichiers (*.*)"
        path, _ = QFileDialog.getOpenFileName(self, "Choisir un relevé bancaire", "", file_filter)
        if path:
            self.file_path_input.setText(path)

    def _open_custom_mapper_wizard(self):
        file_path = self.file_path_input.text().strip()
        if not file_path:
            self._browse_file()
            file_path = self.file_path_input.text().strip()
        if not file_path:
            return
        dlg = CustomCSVMapperDialog(self.conn, file_path=file_path, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            profile = dlg.get_profile()
            self._populate_providers()
            account_id = self.account_combo.currentData()
            if account_id:
                self._run_import_with_provider(file_path, account_id, CustomCSVMapperProvider(profile))

    def _execute_import(self):
        file_path = self.file_path_input.text().strip()
        account_id = self.account_combo.currentData()

        if not file_path:
            self._show_file_error("Veuillez sélectionner un fichier à importer.")
            return

        if not account_id:
            self._show_file_error("Veuillez sélectionner un compte bancaire de destination.")
            return

        prov_key = self.provider_combo.currentData()
        chosen_provider = self._resolve_provider(prov_key, file_path)
        if chosen_provider is False:
            return
        self._run_import_with_provider(file_path, account_id, chosen_provider)

    def _resolve_provider(self, prov_key, file_path: str):
        """Instancie le fournisseur d'import correspondant à la sélection (ou False si annulé)."""
        static_factories: dict[str, Callable[[], object]] = {
            "cm": CreditMutuelCSVProvider,
            "sg": SocieteGeneraleCSVProvider,
            "ccf": CCFCSVProvider,
            "n26": N26CSVProvider,
            "ofx": OFXProvider,
            "generic": GenericCSVProvider,
        }
        factory = static_factories.get(prov_key)
        if factory is not None:
            return factory()
        if prov_key == "custom_csv":
            dlg = CustomCSVMapperDialog(self.conn, file_path=file_path, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return False
            self._populate_providers()
            return CustomCSVMapperProvider(dlg.get_profile())
        if isinstance(prov_key, str) and prov_key.startswith("profile:"):
            prof_id = int(prov_key.split(":")[1])
            profiles = {p.id: p for p in list_csv_profiles(self.conn)}
            if prof_id in profiles:
                return CustomCSVMapperProvider(profiles[prof_id])
        return None

    def _run_import_with_provider(self, file_path: str, account_id: int, chosen_provider):
        try:
            res = self.tx_service.import_file(file_path, account_id, provider=chosen_provider)

            self.result_card.setVisible(True)
            self.result_card.setStyleSheet("""
                QFrame {
                    background-color: #1A2E26;
                    border: 1px solid #10B981;
                    border-radius: 10px;
                    padding: 16px;
                }
            """)
            self.result_title.setText("✅ Importation terminée avec succès")
            self.result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #10B981;")
            safe_prov = html.escape(str(res.provider_name))
            bal_fmt = f"{res.account.balance:,.2f} €".replace(",", " ").replace(".", ",")
            self.result_details.setTextFormat(Qt.TextFormat.RichText)
            self.result_details.setText(
                f"• Format utilisé : <b>{safe_prov}</b><br>"
                f"• Opérations trouvées dans le fichier : <b>{res.total_found}</b><br>"
                f"• Nouvelles opérations ajoutées : <b>{res.inserted_count}</b><br>"
                f"• Doublons ignorés (déjà présents) : <b>{res.duplicates_count}</b><br>"
                f"• Opérations catégorisées automatiquement : <b>{res.categorized_count}</b><br>"
                f"• Nouveau solde du compte : <b>{bal_fmt}</b>"
            )
            self.import_completed.emit()
        except Exception as e:
            self._show_file_error(f"Erreur lors de l'importation : {str(e)}")

    def _show_file_error(self, message: str):
        self.result_card.setVisible(True)
        self.result_card.setStyleSheet("""
            QFrame {
                background-color: #3B1C1C;
                border: 1px solid #EF4444;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        self.result_title.setText("❌ Échec de l'importation")
        self.result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #EF4444;")
        self.result_details.setTextFormat(Qt.TextFormat.PlainText)
        self.result_details.setText(message)

    # -------------------------------------------------------------
    # Logique Open Banking (Enable Banking)
    # -------------------------------------------------------------
    def _open_connect_dialog(self):
        dlg = ConnectBankDialog(service=self.eb_service, parent=self)
        dlg.connection_successful.connect(self._on_bank_connected)
        dlg.exec()
        self.refresh()

    def _on_bank_connected(self, connection_id: int):
        self.refresh()
        self.import_completed.emit()
        self.api_result_card.setVisible(True)
        self.api_result_title.setText("✅ Nouvelle banque connectée et synchronisée")
        self.api_result_details.setText(
            "Votre compte et vos opérations ont été importés avec succès."
        )

    def _on_connection_action_completed(self):
        try:
            self.refresh()
            self.import_completed.emit()
        except RuntimeError:
            pass

    def _close_sync_dialog(self):
        if self._sync_dialog is not None:
            try:
                self._sync_dialog.close()
                self._sync_dialog.deleteLater()
            except RuntimeError:
                pass
            self._sync_dialog = None

    def _set_sync_ui_busy(self, busy: bool):
        is_cfg = self.eb_service.is_configured()
        self.btn_connect_bank.setEnabled(is_cfg and not busy)
        self.btn_sync_all.setEnabled(is_cfg and not busy)
        self.table_api_banks.setEnabled(not busy)

    def _start_sync_worker(self, connection_id: int | None, title_text: str):
        if self._sync_worker and self._sync_worker.isRunning():
            return

        self._set_sync_ui_busy(True)
        self._sync_dialog = SyncProgressDialog(title_text=title_text, parent=self)
        self._sync_dialog.show()

        self._sync_worker = BankSyncWorker(
            eb_service=self.eb_service,
            connection_id=connection_id,
            parent=self,
        )
        self._sync_worker.progress_changed.connect(
            lambda msg: self._sync_dialog.set_status(msg) if self._sync_dialog else None
        )
        self._sync_worker.single_finished.connect(self._on_single_sync_finished)
        self._sync_worker.all_finished.connect(self._on_all_sync_finished)
        self._sync_worker.sync_failed.connect(self._on_sync_failed)
        self._sync_worker.start()

    def _sync_single_connection(self, connection_id: int):
        conn = self.eb_service.conn_repo.get_by_id(connection_id)
        bank_name = conn.aspsp_name if conn else "votre banque"
        self._start_sync_worker(
            connection_id=connection_id,
            title_text=f"Synchronisation de {bank_name}...",
        )

    def _sync_all_connections(self):
        self._start_sync_worker(
            connection_id=None,
            title_text="Synchronisation de toutes vos banques...",
        )

    def _on_single_sync_finished(self, res: dict):
        self._close_sync_dialog()
        self._set_sync_ui_busy(False)
        QTimer.singleShot(0, self._on_connection_action_completed)

        self.api_result_card.setVisible(True)
        self.api_result_card.setStyleSheet("""
            QFrame {
                background-color: #1A2E26;
                border: 1px solid #10B981;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        self.api_result_title.setTextFormat(Qt.TextFormat.PlainText)
        self.api_result_title.setText(f"✅ Synchronisation de {res['aspsp_name']} réussie")
        self.api_result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #10B981;")
        self.api_result_details.setTextFormat(Qt.TextFormat.RichText)
        self.api_result_details.setText(
            f"• Comptes mis à jour : <b>{res['accounts_synced']}</b><br>"
            f"• Opérations trouvées : <b>{res['total_found']}</b><br>"
            f"• Nouvelles opérations ajoutées : <b>{res['inserted_count']}</b><br>"
            f"• Doublons ignorés : <b>{res['duplicates_count']}</b><br>"
            f"• Catégorisées automatiquement : <b>{res['categorized_count']}</b>"
        )

    def _on_all_sync_finished(self, results: list):
        self._close_sync_dialog()
        self._set_sync_ui_busy(False)
        QTimer.singleShot(0, self._on_connection_action_completed)

        total_synced = sum(r.get("accounts_synced", 0) for r in results)
        total_inserted = sum(r.get("inserted_count", 0) for r in results)
        total_dups = sum(r.get("duplicates_count", 0) for r in results)
        errors = [r for r in results if "error" in r]

        self.api_result_card.setVisible(True)
        self.api_result_card.setStyleSheet("""
            QFrame {
                background-color: #1A2E26;
                border: 1px solid #10B981;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        self.api_result_title.setText("✅ Synchronisation globale terminée")
        self.api_result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #10B981;")
        details = (
            f"• Banques synchronisées : <b>{len(results) - len(errors)}/{len(results)}</b><br>"
            f"• Comptes mis à jour : <b>{total_synced}</b><br>"
            f"• Nouvelles opérations ajoutées : <b>{total_inserted}</b><br>"
            f"• Doublons déjà présents : <b>{total_dups}</b>"
        )
        if errors:
            err_names = ", ".join(
                f"{html.escape(str(e.get('aspsp_name')))} ({html.escape(str(e.get('error')))})"
                for e in errors
            )
            details += f"<br>• ⚠️ Erreurs : <b>{err_names}</b>"
        self.api_result_details.setTextFormat(Qt.TextFormat.RichText)
        self.api_result_details.setText(details)

    def _on_sync_failed(self, err_msg: str):
        self._close_sync_dialog()
        self._set_sync_ui_busy(False)
        self._show_api_error(f"Erreur lors de la synchronisation : {err_msg}")

    def _delete_connection(self, connection_id: int):
        if not connection_id:
            return

        conn = self.eb_service.conn_repo.get_by_id(connection_id)
        if not conn:
            return

        accounts = self.eb_service.account_repo.list_by_connection_id(connection_id)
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
        msg_box.setWindowTitle("Déconnecter la banque")
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setTextFormat(Qt.TextFormat.RichText)
        msg_box.setText(f"Voulez-vous supprimer la connexion bancaire <b>{html.escape(conn.aspsp_name)}</b> ?")

        info_text = (
            f"Cette banque est associée à <b>{acc_count} compte(s)</b> et <b>{tx_count} opération(s)</b>.<br><br>"
            "Que souhaitez-vous faire des données relatives à cette banque ?<br><br>"
            "• <b>Conserver les données</b> : La connexion bancaire est révoquée, mais vos comptes et opérations restent conservés dans MAGECO.<br>"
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
            self.eb_service.delete_connection(connection_id, delete_data=delete_data)
            QTimer.singleShot(0, self._on_connection_action_completed)
        except Exception as e:
            self._show_api_error(f"Erreur lors de la déconnexion : {str(e)}")

    def _show_api_error(self, message: str):
        self.api_result_card.setVisible(True)
        self.api_result_card.setStyleSheet("""
            QFrame {
                background-color: #3B1C1C;
                border: 1px solid #EF4444;
                border-radius: 10px;
                padding: 16px;
            }
        """)
        self.api_result_title.setText("❌ Erreur de synchronisation")
        self.api_result_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #EF4444;")
        self.api_result_details.setTextFormat(Qt.TextFormat.PlainText)
        self.api_result_details.setText(message)
