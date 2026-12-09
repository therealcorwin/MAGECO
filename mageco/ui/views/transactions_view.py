"""Vue détaillée des Opérations bancaires (Phase 1 : CRUD, Splits, Tags, Payees, Pointage 3 états, Review Queue & Échéancier)."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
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
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.payee_repo import PayeeRepository
from mageco.db.repositories.schedule_repo import ScheduleRepository
from mageco.db.repositories.tag_repo import TagRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.transaction import (
    ReviewStatus,
    ScheduledTransaction,
    TransactionFilter,
    TransactionStatus,
)
from mageco.providers.csv.custom_mapper import export_transactions_to_csv
from mageco.services.categorization_service import extract_clean_merchant
from mageco.services.schedule_service import ScheduleService
from mageco.services.transaction_service import TransactionService
from mageco.ui.views.transactions_dialogs import (
    AddScheduleDialog,
    CollapsedInspectorBar,
    ManualTransactionDialog,
    ReconcileAccountDialog,
    SplitTransactionDialog,
)
from mageco.ui.widgets.bank_logo_delegate import BankLogoDelegate
from mageco.ui.widgets.propagation_dialog import CategoryPropagationDialog
from mageco.ui.widgets.quick_category_picker import QuickCategoryPickerDialog
from mageco.utils.bank_logo_manager import BankLogoManager
from mageco.utils.currency import format_amount
from mageco.utils.date_utils import format_date_fr

__all__ = [
    "AddScheduleDialog",
    "CollapsedInspectorBar",
    "ManualTransactionDialog",
    "ReconcileAccountDialog",
    "SplitTransactionDialog",
    "TransactionsView",
]


class TransactionsView(QWidget):
    data_modified = Signal()
    sync_requested = Signal()

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.category_repo = CategoryRepository(conn)
        self.payee_repo = PayeeRepository(conn)
        self.tag_repo = TagRepository(conn)
        self.schedule_repo = ScheduleRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.tx_service = TransactionService(conn)
        self.schedule_service = ScheduleService(conn)
        self.selected_tx_id: int | None = None
        self.selected_tx_ids: list[int] = []
        self._combos_cache_key: tuple | None = None
        self._accounts_map: dict = {}
        self._categories_map: dict = {}

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._refresh_register_only)

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        # En-tête + Barre d'actions rapides
        header = QHBoxLayout()
        title = QLabel("Opérations & Échéancier")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        header.addWidget(title)
        header.addStretch()

        self.btn_sync_banks = QPushButton("🔄 Synchro banques")
        self.btn_sync_banks.setProperty("class", "Secondary")
        self.btn_sync_banks.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_banks.setToolTip("Synchroniser les comptes bancaires connectés (F5)")
        self.btn_sync_banks.clicked.connect(self.sync_requested.emit)
        header.addWidget(self.btn_sync_banks)

        self.btn_add_tx = QPushButton("+ Nouvelle opération")
        self.btn_add_tx.clicked.connect(self._on_add_manual_tx)
        header.addWidget(self.btn_add_tx)

        self.btn_split_tx = QPushButton("✂️ Ventiler (Split)")
        self.btn_split_tx.setProperty("class", "Secondary")
        self.btn_split_tx.clicked.connect(self._on_split_tx)
        header.addWidget(self.btn_split_tx)

        self.btn_reconcile = QPushButton("🔒 Rapprocher")
        self.btn_reconcile.setProperty("class", "Secondary")
        self.btn_reconcile.clicked.connect(self._on_reconcile_account)
        header.addWidget(self.btn_reconcile)

        self.btn_approve_review = QPushButton("✅ Valider révision (0)")
        self.btn_approve_review.setProperty("class", "Success")
        self.btn_approve_review.clicked.connect(self._on_approve_all_reviews)
        header.addWidget(self.btn_approve_review)

        self.btn_export_csv = QPushButton("📤 Exporter CSV")
        self.btn_export_csv.setProperty("class", "Secondary")
        self.btn_export_csv.clicked.connect(self._on_export_csv)
        header.addWidget(self.btn_export_csv)

        layout.addLayout(header)

        # Onglets : 1. Registre des opérations | 2. Échéancier & Abonnements (Schedules)
        self.sub_tabs = QTabWidget()
        self.sub_tabs.setStyleSheet("""
            QTabWidget::pane { border: none; background: transparent; }
            QTabBar::tab {
                background: #181820; color: #94A3B8; font-weight: 600;
                padding: 8px 18px; border-radius: 6px; margin-right: 6px;
            }
            QTabBar::tab:selected { background: #3B82F6; color: #FFFFFF; }
        """)

        # =========================================================================
        # ONGLET 1 : Registre des opérations + Panneau Inspecteur Latéral
        # =========================================================================
        tab_register = QWidget()
        reg_layout = QVBoxLayout(tab_register)
        reg_layout.setContentsMargins(0, 8, 0, 0)
        reg_layout.setSpacing(12)

        # Barre de filtres enrichie
        filter_bar = QFrame()
        filter_bar.setProperty("class", "Card")
        fb_layout = QHBoxLayout(filter_bar)
        fb_layout.setContentsMargins(12, 8, 12, 8)
        fb_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Rechercher un libellé, bénéficiaire ou note...")
        self.search_input.textChanged.connect(lambda _: self._search_timer.start())
        fb_layout.addWidget(self.search_input, stretch=2)

        self.account_combo = QComboBox()
        self.account_filter = self.account_combo
        self.account_combo.currentIndexChanged.connect(self._refresh_register_only)
        fb_layout.addWidget(self.account_combo, stretch=1)

        self.category_combo = QComboBox()
        self.category_combo.currentIndexChanged.connect(self._refresh_register_only)
        fb_layout.addWidget(self.category_combo, stretch=1)

        self.tag_combo = QComboBox()
        self.tag_combo.currentIndexChanged.connect(self._refresh_register_only)
        fb_layout.addWidget(self.tag_combo, stretch=1)

        self.status_combo = QComboBox()
        self.status_combo.addItem("Tous les statuts", None)
        self.status_combo.addItem("🔍 À vérifier (Review Queue)", "NEEDS_REVIEW")
        self.status_combo.addItem("⚪ Non pointé", "UNCLEARED")
        self.status_combo.addItem("🟢 Pointé (Cleared)", "CLEARED")
        self.status_combo.addItem("🔒 Rapproché (Reconciled)", "RECONCILED")
        self.status_combo.currentIndexChanged.connect(self._refresh_register_only)
        fb_layout.addWidget(self.status_combo, stretch=1)

        self.btn_auto_cat = QPushButton("⚡ Auto-catégoriser")
        self.btn_auto_cat.setProperty("class", "Secondary")
        self.btn_auto_cat.clicked.connect(self._run_auto_categorize)
        fb_layout.addWidget(self.btn_auto_cat)

        reg_layout.addWidget(filter_bar)

        # Zone centrale : Table + Panneau Inspecteur Latéral droit (dépliable vers la gauche)
        split_body = QHBoxLayout()
        split_body.setSpacing(10)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            "État", "Date", "Compte", "Libellé / Bénéficiaire", "Catégorie", "Tags", "Montant"
        ])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 68)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 100)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 85)
        self.table.setItemDelegateForColumn(2, BankLogoDelegate(icon_size=24, parent=self.table))
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(4, 175)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(5, 115)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(6, 115)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellClicked.connect(self._on_row_clicked)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        table_container = QWidget()
        table_layout = QVBoxLayout(table_container)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(6)
        table_layout.addWidget(self.table, stretch=1)

        # Barre d'actions groupées flottante (visible lors d'une multi-sélection)
        self.bulk_bar = QFrame()
        self.bulk_bar.setObjectName("BulkActionBar")
        self.bulk_bar.setStyleSheet("""
            QFrame#BulkActionBar {
                background-color: #1E293B;
                border: 1.5px solid #0284C7;
                border-radius: 8px;
                padding: 4px 10px;
            }
        """)
        bulk_layout = QHBoxLayout(self.bulk_bar)
        bulk_layout.setContentsMargins(8, 4, 8, 4)
        bulk_layout.setSpacing(8)

        self.bulk_info_lbl = QLabel("⚡ 0 opérations sélectionnées")
        self.bulk_info_lbl.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 10pt;")
        bulk_layout.addWidget(self.bulk_info_lbl)

        bulk_layout.addStretch()

        self.btn_bulk_cat = QPushButton("🏷️ Catégoriser")
        self.btn_bulk_cat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bulk_cat.setStyleSheet("""
            QPushButton {
                background-color: #0284C7;
                color: #FFFFFF;
                font-weight: 700;
                border-radius: 6px;
                padding: 5px 12px;
                font-size: 9pt;
            }
            QPushButton:hover {
                background-color: #0369A1;
            }
        """)
        self.btn_bulk_cat.clicked.connect(self._on_bulk_categorize)
        bulk_layout.addWidget(self.btn_bulk_cat)

        self.btn_bulk_clear = QPushButton("🟢 Pointer")
        self.btn_bulk_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bulk_clear.setProperty("class", "Secondary")
        self.btn_bulk_clear.clicked.connect(lambda: self._on_bulk_status(TransactionStatus.CLEARED))
        bulk_layout.addWidget(self.btn_bulk_clear)

        self.btn_bulk_unclear = QPushButton("⚪ Dépointer")
        self.btn_bulk_unclear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bulk_unclear.setProperty("class", "Secondary")
        self.btn_bulk_unclear.clicked.connect(lambda: self._on_bulk_status(TransactionStatus.UNCLEARED))
        bulk_layout.addWidget(self.btn_bulk_unclear)

        self.btn_bulk_del = QPushButton("🗑️ Supprimer")
        self.btn_bulk_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bulk_del.setStyleSheet("""
            QPushButton {
                background-color: #7F1D1D;
                color: #FECACA;
                border: 1px solid #DC2626;
                border-radius: 6px;
                padding: 5px 10px;
                font-size: 9pt;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #991B1B;
                color: #FFFFFF;
            }
        """)
        self.btn_bulk_del.clicked.connect(self._on_bulk_delete)
        bulk_layout.addWidget(self.btn_bulk_del)

        self.btn_bulk_cancel = QPushButton("✕")
        self.btn_bulk_cancel.setToolTip("Désélectionner tout")
        self.btn_bulk_cancel.setFixedSize(26, 26)
        self.btn_bulk_cancel.clicked.connect(self.table.clearSelection)
        bulk_layout.addWidget(self.btn_bulk_cancel)

        self.bulk_bar.setVisible(False)
        table_layout.addWidget(self.bulk_bar)

        split_body.addWidget(table_container, stretch=1)

        # Conteneur pour l'Inspecteur d'Opération (Dépliable / Repliable)
        self.inspector_container = QWidget()
        insp_cont_layout = QHBoxLayout(self.inspector_container)
        insp_cont_layout.setContentsMargins(0, 0, 0, 0)
        insp_cont_layout.setSpacing(0)

        # 1. Bandeau latéral replié (Cliquer pour déployer)
        self.collapsed_bar = CollapsedInspectorBar()
        self.collapsed_bar.clicked.connect(lambda: self.toggle_inspector(True))
        insp_cont_layout.addWidget(self.collapsed_bar)

        # 2. Panneau complet Inspecteur
        self.inspector_panel = QFrame()
        self.inspector_panel.setObjectName("InspectorPanel")
        self.inspector_panel.setFixedWidth(300)
        insp_layout = QVBoxLayout(self.inspector_panel)
        insp_layout.setSpacing(10)

        insp_header = QHBoxLayout()
        insp_title = QLabel("🔎 Inspecteur d'Opération")
        insp_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #38BDF8;")
        insp_header.addWidget(insp_title, stretch=1)

        self.btn_collapse_insp = QPushButton("▶")
        self.btn_collapse_insp.setToolTip("Replier l'inspecteur d'opération (agrandir le tableau)")
        self.btn_collapse_insp.setFixedSize(28, 28)
        self.btn_collapse_insp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse_insp.setStyleSheet("""
            QPushButton {
                background-color: #262635;
                color: #94A3B8;
                border: 1px solid #333345;
                border-radius: 6px;
                font-size: 12px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #333348;
                color: #38BDF8;
                border-color: #38BDF8;
            }
        """)
        self.btn_collapse_insp.clicked.connect(lambda: self.toggle_inspector(False))
        insp_header.addWidget(self.btn_collapse_insp)
        insp_layout.addLayout(insp_header)

        # Badge d'information de l'opération sélectionnée
        self.insp_tx_info_lbl = QLabel("Aucune opération sélectionnée")
        self.insp_tx_info_lbl.setStyleSheet(
            "font-size: 11px; padding: 5px 8px; background-color: #242432; border-radius: 6px; border: 1px solid #2E2E3E;"
        )
        self.insp_tx_info_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.insp_tx_info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        insp_layout.addWidget(self.insp_tx_info_lbl)

        self.insp_label_edit = QLineEdit()
        self.insp_label_edit.setPlaceholderText("Libellé / Bénéficiaire")
        insp_layout.addWidget(QLabel("Bénéficiaire / Libellé :"))
        insp_layout.addWidget(self.insp_label_edit)

        self.insp_cat_combo = QComboBox()
        insp_layout.addWidget(QLabel("Catégorie :"))
        insp_layout.addWidget(self.insp_cat_combo)

        self.insp_status_combo = QComboBox()
        for st in TransactionStatus:
            self.insp_status_combo.addItem(f"{st.icon} {st.label}", st)
        insp_layout.addWidget(QLabel("Statut de pointage :"))
        insp_layout.addWidget(self.insp_status_combo)

        self.insp_tag_combo = QComboBox()
        insp_layout.addWidget(QLabel("Tag (#Projet) :"))
        insp_layout.addWidget(self.insp_tag_combo)

        self.insp_notes_edit = QLineEdit()
        self.insp_notes_edit.setPlaceholderText("Notes...")
        insp_layout.addWidget(QLabel("Notes :"))
        insp_layout.addWidget(self.insp_notes_edit)

        insp_btns = QHBoxLayout()
        self.btn_insp_save = QPushButton("💾 Enregistrer")
        self.btn_insp_save.clicked.connect(self._on_inspector_save)
        self.btn_insp_del = QPushButton("🗑️")
        self.btn_insp_del.setProperty("class", "Danger")
        self.btn_insp_del.clicked.connect(self._on_inspector_delete)
        insp_btns.addWidget(self.btn_insp_save, stretch=1)
        insp_btns.addWidget(self.btn_insp_del)
        insp_layout.addLayout(insp_btns)

        insp_layout.addStretch()
        insp_cont_layout.addWidget(self.inspector_panel)
        split_body.addWidget(self.inspector_container)

        # Double-clic sur le panneau de l'inspecteur pour le replier
        self.inspector_panel.setToolTip("Double-cliquez pour replier l'inspecteur")
        insp_title.setToolTip("Double-cliquez pour replier l'inspecteur")
        self.inspector_panel.installEventFilter(self)
        if hasattr(self, "sub_tabs"):
            self.sub_tabs.tabBar().installEventFilter(self)
        for child in self.inspector_panel.findChildren(QWidget):
            if not isinstance(child, (QLineEdit, QComboBox, QDoubleSpinBox)):
                child.installEventFilter(self)

        # État initial : replié vers la droite pour agrandir la visibilité de la table
        self.is_inspector_expanded = False
        self.inspector_panel.setVisible(False)
        self.collapsed_bar.setVisible(True)

        reg_layout.addLayout(split_body, stretch=1)

        # Barre de résumé basse
        summary_bar = QHBoxLayout()
        self.summary_count_lbl = QLabel("0 opération(s)")
        self.summary_count_lbl.setStyleSheet("color: #94A3B8; font-weight: 500;")

        self.summary_totals_lbl = QLabel("")
        self.summary_totals_lbl.setStyleSheet("color: #FFFFFF; font-weight: 600;")

        summary_bar.addWidget(self.summary_count_lbl)
        summary_bar.addStretch()
        summary_bar.addWidget(self.summary_totals_lbl)
        reg_layout.addLayout(summary_bar)

        self.sub_tabs.addTab(tab_register, "💳 Registre des Opérations")

        # =========================================================================
        # ONGLET 2 : Échéancier & Abonnements récurrents (Schedules)
        # =========================================================================
        tab_schedules = QWidget()
        sched_layout = QVBoxLayout(tab_schedules)
        sched_layout.setContentsMargins(0, 8, 0, 0)
        sched_layout.setSpacing(12)

        # Bandeau de prévision de solde à 30 jours
        self.forecast_banner = QFrame()
        self.forecast_banner.setProperty("class", "Card")
        fb_sched = QHBoxLayout(self.forecast_banner)
        self.lbl_forecast_summary = QLabel("")
        self.lbl_forecast_summary.setStyleSheet("font-size: 13px; color: #E2E2EA;")
        fb_sched.addWidget(self.lbl_forecast_summary, stretch=1)

        self.btn_add_schedule = QPushButton("+ Nouvelle échéance récurrente")
        self.btn_add_schedule.clicked.connect(self._on_add_schedule)
        fb_sched.addWidget(self.btn_add_schedule)
        sched_layout.addWidget(self.forecast_banner)

        self.table_schedules = QTableWidget()
        self.table_schedules.setColumnCount(7)
        self.table_schedules.setHorizontalHeaderLabels([
            "Prochaine date", "Compte", "Libellé", "Catégorie", "Périodicité", "Montant", "Actions"
        ])
        s_hdr = self.table_schedules.horizontalHeader()
        s_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_schedules.setColumnWidth(0, 110)
        s_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table_schedules.setColumnWidth(1, 85)
        self.table_schedules.setItemDelegateForColumn(1, BankLogoDelegate(icon_size=24, parent=self.table_schedules))
        s_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        s_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table_schedules.setColumnWidth(3, 170)
        s_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_schedules.setColumnWidth(4, 110)
        s_hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table_schedules.setColumnWidth(5, 115)
        s_hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table_schedules.setColumnWidth(6, 150)
        self.table_schedules.verticalHeader().setVisible(False)
        self.table_schedules.verticalHeader().setDefaultSectionSize(36)
        sched_layout.addWidget(self.table_schedules, stretch=1)

        self.sub_tabs.addTab(tab_schedules, "📅 Échéancier & Abonnements")
        layout.addWidget(self.sub_tabs, stretch=1)

    def populate_combos(self):
        all_accs = self.account_repo.list_all()
        active_accs = [a for a in all_accs if a.is_active]
        all_cats = self.category_repo.list_all()
        all_tags = self.tag_repo.list_all()

        self._accounts_map = {a.id: a for a in all_accs}
        self._categories_map = {c.id: c for c in all_cats}

        cache_key = (
            tuple((a.id, a.name, a.bank_name) for a in active_accs),
            tuple((c.id, c.name, c.icon) for c in all_cats),
            tuple((t.id, t.name) for t in all_tags),
        )
        if self._combos_cache_key == cache_key:
            return
        self._combos_cache_key = cache_key

        current_acc_id = self.account_combo.currentData()
        current_cat_id = self.category_combo.currentData()
        current_tag_id = self.tag_combo.currentData()

        self.account_combo.blockSignals(True)
        self.account_combo.clear()
        self.account_combo.addItem("Tous les comptes", None)
        for acc in active_accs:
            bank_icon = BankLogoManager.get_bank_icon(acc.bank_name, size=18)
            self.account_combo.addItem(bank_icon, f"{acc.name} ({acc.bank_name})", acc.id)
        if current_acc_id is not None:
            idx = self.account_combo.findData(current_acc_id)
            if idx >= 0:
                self.account_combo.setCurrentIndex(idx)
        self.account_combo.blockSignals(False)

        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("Toutes les catégories", None)
        self.category_combo.addItem("❓ Non catégorisé", -1)
        for cat in all_cats:
            self.category_combo.addItem(f"{cat.icon or '📁'} {cat.name}", cat.id)
        if current_cat_id is not None:
            idx = self.category_combo.findData(current_cat_id)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)
        self.category_combo.blockSignals(False)

        self.tag_combo.blockSignals(True)
        self.tag_combo.clear()
        self.tag_combo.addItem("Tous les tags", None)
        for t in all_tags:
            self.tag_combo.addItem(f"🏷️ #{t.name}", t.id)
        if current_tag_id is not None:
            idx = self.tag_combo.findData(current_tag_id)
            if idx >= 0:
                self.tag_combo.setCurrentIndex(idx)
        self.tag_combo.blockSignals(False)

        # Inspecteur combos
        self._populate_inspector_combos()

    def _populate_inspector_combos(self):
        """Remplit les menus déroulants de l'inspecteur."""
        all_cats = self.category_repo.list_all()
        all_tags = self.tag_repo.list_all()

        self.insp_cat_combo.blockSignals(True)
        self.insp_cat_combo.clear()
        self.insp_cat_combo.addItem("— Aucune catégorie —", None)
        for cat in all_cats:
            self.insp_cat_combo.addItem(f"{cat.icon or '📁'} {cat.name}", cat.id)
        self.insp_cat_combo.blockSignals(False)

        self.insp_status_combo.blockSignals(True)
        self.insp_status_combo.clear()
        for st in TransactionStatus:
            self.insp_status_combo.addItem(f"{st.icon} {st.label}", st)
        self.insp_status_combo.blockSignals(False)

        self.insp_tag_combo.blockSignals(True)
        self.insp_tag_combo.clear()
        self.insp_tag_combo.addItem("— Aucun tag —", None)
        for t in all_tags:
            self.insp_tag_combo.addItem(f"#{t.name}", t.id)
        self.insp_tag_combo.blockSignals(False)

    def _refresh_register_only(self):
        if not self._accounts_map and not self._categories_map:
            self.populate_combos()

        account_id = self.account_combo.currentData()
        cat_id = self.category_combo.currentData()
        tag_id = self.tag_combo.currentData()
        status_filter = self.status_combo.currentData()
        search = self.search_input.text().strip() or None

        review_count = self.tx_repo.count_needs_review()
        self.btn_approve_review.setText(f"✅ Valider révision ({review_count})")
        self.btn_approve_review.setEnabled(review_count > 0)

        tx_status = None
        rev_status = None
        if status_filter == "NEEDS_REVIEW":
            rev_status = ReviewStatus.NEEDS_REVIEW
        elif status_filter in ("UNCLEARED", "CLEARED", "RECONCILED"):
            tx_status = TransactionStatus(status_filter)

        if cat_id == -1:
            txs = self.tx_repo.find_uncategorized(account_id=account_id)
            if search:
                txs = [t for t in txs if search.lower() in t.label_raw.lower()]
        else:
            txs = self.tx_repo.find(
                filters=TransactionFilter(
                    account_id=account_id,
                    category_id=cat_id,
                    search_query=search,
                    status=tx_status,
                    review_status=rev_status,
                    tag_id=tag_id,
                    limit=500,
                )
            )

        accounts_map = self._accounts_map
        categories_map = self._categories_map
        self.current_transactions = txs

        total_income = 0.0
        total_expense = 0.0

        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(txs))
            for row, tx in enumerate(txs):
                acc = accounts_map.get(tx.account_id)
                if acc:
                    bank_icon = BankLogoManager.get_bank_icon(acc.bank_name, size=24)
                    acc_item = QTableWidgetItem()
                    acc_item.setIcon(bank_icon)
                    acc_item.setText("")  # Remplacement du nom du compte par le logo officiel de la banque
                    acc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    acc_item.setToolTip(f"{acc.bank_name}\nCompte : {acc.name}\nType : {acc.account_type.label}")
                    acc_item.setData(Qt.ItemDataRole.UserRole, acc.bank_name)
                else:
                    acc_item = QTableWidgetItem("?")
                    acc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                if tx.is_split:
                    cat_name = f"✂️ Ventilé ({len(tx.splits)} lignes)"
                else:
                    cat = categories_map.get(tx.category_id)
                    cat_name = f"{cat.icon or '📁'} {cat.name}" if cat else "❓ Non catégorisé"

                state_str = tx.status.icon
                if tx.review_status == ReviewStatus.NEEDS_REVIEW:
                    state_str += " 🔍"

                state_item = QTableWidgetItem(state_str)
                state_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                date_item = QTableWidgetItem(format_date_fr(tx.date))
                label_item = QTableWidgetItem(tx.label_clean or tx.label_raw)
                # Info-bulle au survol pour afficher l'intégralité du libellé/bénéficiaire sans double-cliquer
                tooltip_parts = []
                if tx.label_clean and tx.label_clean != tx.label_raw:
                    tooltip_parts.append(f"Bénéficiaire : {tx.label_clean}")
                    tooltip_parts.append(f"Libellé brut : {tx.label_raw}")
                else:
                    tooltip_parts.append(tx.label_raw)
                if tx.notes:
                    tooltip_parts.append(f"Notes : {tx.notes}")
                label_item.setToolTip("\n".join(tooltip_parts))

                cat_item = QTableWidgetItem(cat_name)
                tags_str = " ".join(f"#{t.name}" for t in tx.tags)
                tags_item = QTableWidgetItem(tags_str)
                tags_item.setForeground(Qt.GlobalColor.cyan)

                amount_str = format_amount(tx.amount, tx.currency)
                amount_item = QTableWidgetItem(amount_str)
                amount_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if tx.amount >= 0:
                    amount_item.setForeground(Qt.GlobalColor.green)
                    total_income += tx.amount
                else:
                    amount_item.setForeground(Qt.GlobalColor.white)
                    total_expense += abs(tx.amount)

                if not tx.category_id and not tx.is_split:
                    cat_item.setForeground(Qt.GlobalColor.yellow)

                self.table.setItem(row, 0, state_item)
                self.table.setItem(row, 1, date_item)
                self.table.setItem(row, 2, acc_item)
                self.table.setItem(row, 3, label_item)
                self.table.setItem(row, 4, cat_item)
                self.table.setItem(row, 5, tags_item)
                self.table.setItem(row, 6, amount_item)
        finally:
            self.table.blockSignals(False)
            self.table.setUpdatesEnabled(True)

        if self.selected_tx_id and hasattr(self, "current_transactions"):
            for r, tx in enumerate(self.current_transactions):
                if tx.id == self.selected_tx_id:
                    self.table.selectRow(r)
                    break

        self.summary_count_lbl.setText(f"{len(txs)} opération(s) affichée(s)")
        self.summary_totals_lbl.setText(
            f"Revenus : +{format_amount(total_income)}   |   Dépenses : -{format_amount(total_expense)}"
        )

    def refresh(self):
        self.populate_combos()
        self._refresh_register_only()
        self._refresh_schedules_tab(self._accounts_map, self._categories_map)

    def _refresh_schedules_tab(self, accounts_map: dict, categories_map: dict):
        forecast = self.schedule_service.forecast_cashflow(days=30)
        self.lbl_forecast_summary.setText(
            f"🔮 <b>Prévision Trésorerie (30 jours) :</b> Solde actuel : <b>{format_amount(forecast['current_balance'])}</b> "
            f"| Entrées prévues : <span style='color:#10B981'>+{format_amount(forecast['expected_income'])}</span> "
            f"| Sorties prévues : <span style='color:#EF4444'>-{format_amount(forecast['expected_expense'])}</span> "
            f"➔ Solde projeté : <b>{format_amount(forecast['projected_balance'])}</b>"
        )

        schedules = self.schedule_repo.list_all()
        self.table_schedules.setUpdatesEnabled(False)
        self.table_schedules.blockSignals(True)
        try:
            self.table_schedules.setRowCount(len(schedules))
            for row, sc in enumerate(schedules):
                acc = accounts_map.get(sc.account_id)
                if acc:
                    bank_icon = BankLogoManager.get_bank_icon(acc.bank_name, size=24)
                    sched_acc_item = QTableWidgetItem()
                    sched_acc_item.setIcon(bank_icon)
                    sched_acc_item.setText("")
                    sched_acc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    sched_acc_item.setToolTip(f"{acc.bank_name}\nCompte : {acc.name}\nType : {acc.account_type.label}")
                    sched_acc_item.setData(Qt.ItemDataRole.UserRole, acc.bank_name)
                else:
                    sched_acc_item = QTableWidgetItem("?")
                    sched_acc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                cat = categories_map.get(sc.category_id)
                cat_name = f"{cat.icon or '📁'} {cat.name}" if cat else "—"

                self.table_schedules.setItem(row, 0, QTableWidgetItem(format_date_fr(sc.next_date)))
                self.table_schedules.setItem(row, 1, sched_acc_item)
                sc_label_item = QTableWidgetItem(sc.label)
                sc_label_item.setToolTip(sc.label)
                self.table_schedules.setItem(row, 2, sc_label_item)
                self.table_schedules.setItem(row, 3, QTableWidgetItem(cat_name))
                self.table_schedules.setItem(row, 4, QTableWidgetItem(sc.frequency.label))

                amt_item = QTableWidgetItem(format_amount(sc.amount))
                amt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table_schedules.setItem(row, 5, amt_item)

                act_w = QWidget()
                act_l = QHBoxLayout(act_w)
                act_l.setContentsMargins(2, 2, 2, 2)
                btn_enter = QPushButton("▶️ Saisir")
                btn_enter.setProperty("class", "Secondary")
                btn_enter.clicked.connect(lambda _, s=sc: self._enter_schedule_now(s))
                btn_del = QPushButton("🗑️")
                btn_del.setProperty("class", "Danger")
                btn_del.clicked.connect(lambda _, s_id=sc.id: self._delete_schedule(s_id))
                act_l.addWidget(btn_enter)
                act_l.addWidget(btn_del)
                self.table_schedules.setCellWidget(row, 6, act_w)
        finally:
            self.table_schedules.blockSignals(False)
            self.table_schedules.setUpdatesEnabled(True)

    def _on_row_clicked(self, row: int, column: int):
        if not hasattr(self, "current_transactions") or row >= len(self.current_transactions):
            return
        tx = self.current_transactions[row]

        # Clic sur la colonne 0 (État) : bascule rapide Non pointé <-> Pointé
        if column == 0 and tx.id and tx.status != TransactionStatus.RECONCILED:
            new_st = (
                TransactionStatus.CLEARED
                if tx.status == TransactionStatus.UNCLEARED
                else TransactionStatus.UNCLEARED
            )
            self.tx_repo.update_status(tx.id, new_st)
            tx.status = new_st
            self._refresh_register_only()
            return

        self._load_tx_in_inspector(tx)

        # Clic sur la colonne Catégorie (colonne 4) : déplie automatiquement l'inspecteur pour attribuer une catégorie
        if column == 4 and not self.is_inspector_expanded:
            self.toggle_inspector(True)

    def _load_tx_in_inspector(self, tx):
        """Remplit les champs de l'inspecteur avec les détails de la transaction donnée."""
        self.selected_tx_id = tx.id
        self.selected_tx_ids = [tx.id] if tx.id is not None else []
        self.insp_label_edit.setEnabled(True)
        self.insp_label_edit.setText(tx.label_clean or tx.label_raw)
        idx_cat = self.insp_cat_combo.findData(tx.category_id)
        self.insp_cat_combo.setCurrentIndex(idx_cat if idx_cat >= 0 else 0)

        idx_st = self.insp_status_combo.findData(tx.status)
        if idx_st >= 0:
            self.insp_status_combo.setCurrentIndex(idx_st)

        first_tag_id = tx.tags[0].id if tx.tags else None
        idx_tag = self.insp_tag_combo.findData(first_tag_id)
        self.insp_tag_combo.setCurrentIndex(idx_tag if idx_tag >= 0 else 0)

        self.insp_notes_edit.setText(tx.notes or "")
        self.insp_notes_edit.setPlaceholderText("Notes...")

        if hasattr(self, "insp_tx_info_lbl"):
            amount_str = format_amount(tx.amount, tx.currency)
            color = "#10B981" if tx.amount >= 0 else "#EF4444"
            date_str = format_date_fr(tx.date)
            self.insp_tx_info_lbl.setText(
                f"<span style='color:#94A3B8;'>📅 {date_str}</span> &nbsp;•&nbsp; "
                f"<span style='color:{color}; font-weight:700;'>{amount_str}</span>"
            )

        if hasattr(self, "btn_insp_save"):
            self.btn_insp_save.setText("💾 Enregistrer")
        if hasattr(self, "btn_insp_delete"):
            self.btn_insp_delete.setText("🗑️ Supprimer")
        if hasattr(self, "btn_split"):
            self.btn_split.setEnabled(True)
        if hasattr(self, "btn_schedule"):
            self.btn_schedule.setEnabled(True)
        if hasattr(self, "bulk_bar"):
            self.bulk_bar.setVisible(False)

    def _load_multi_selection_in_inspector(self, rows: list[int]):
        """Affiche les informations globales et configure l'inspecteur pour une modification par lot."""
        count = len(rows)
        txs = [self.current_transactions[r] for r in rows if r < len(self.current_transactions)]
        total = sum(t.amount for t in txs)
        color = "#10B981" if total >= 0 else "#EF4444"
        total_str = format_amount(total, "EUR")

        if hasattr(self, "insp_tx_info_lbl"):
            self.insp_tx_info_lbl.setText(
                f"<span style='color:#38BDF8; font-weight:700;'>⚡ {count} opérations sélectionnées</span><br>"
                f"<span style='color:#94A3B8;'>Total : </span><span style='color:{color}; font-weight:700;'>{total_str}</span>"
            )

        self.insp_label_edit.setText("(Opérations multiples)")
        self.insp_label_edit.setEnabled(False)
        self.insp_notes_edit.setText("")
        self.insp_notes_edit.setPlaceholderText("(Laisser vide pour ne pas modifier)")

        # Si toutes les transactions partagent la même catégorie, on l'affiche, sinon "Aucune catégorie" (index 0)
        distinct_cats = {t.category_id for t in txs}
        if len(distinct_cats) == 1:
            common_cat = list(distinct_cats)[0]
            idx_cat = self.insp_cat_combo.findData(common_cat)
            self.insp_cat_combo.setCurrentIndex(idx_cat if idx_cat >= 0 else 0)
        else:
            self.insp_cat_combo.setCurrentIndex(0)

        # Si toutes les transactions partagent le même statut, on l'affiche, sinon premier statut
        distinct_status = {t.status for t in txs}
        if len(distinct_status) == 1:
            common_st = list(distinct_status)[0]
            idx_st = self.insp_status_combo.findData(common_st)
            self.insp_status_combo.setCurrentIndex(idx_st if idx_st >= 0 else 0)
        else:
            self.insp_status_combo.setCurrentIndex(0)

        # Si toutes les transactions partagent le même tag, on l'affiche, sinon "Aucun tag"
        distinct_tags = {tx.tags[0].id if tx.tags else None for tx in txs}
        if len(distinct_tags) == 1:
            common_tag = list(distinct_tags)[0]
            idx_tag = self.insp_tag_combo.findData(common_tag)
            self.insp_tag_combo.setCurrentIndex(idx_tag if idx_tag >= 0 else 0)
        else:
            self.insp_tag_combo.setCurrentIndex(0)

        if hasattr(self, "btn_insp_save"):
            self.btn_insp_save.setText(f"💾 Enregistrer le lot ({count})")
        if hasattr(self, "btn_insp_delete"):
            self.btn_insp_delete.setText(f"🗑️ Supprimer ({count})")
        if hasattr(self, "btn_split"):
            self.btn_split.setEnabled(False)
        if hasattr(self, "btn_schedule"):
            self.btn_schedule.setEnabled(False)

        if hasattr(self, "bulk_bar"):
            self.bulk_info_lbl.setText(f"⚡ {count} opérations sélectionnées ({total_str})")
            self.bulk_bar.setVisible(True)

    def toggle_inspector(self, visible: bool):
        """Déploie (visible=True) ou replie (visible=False) l'inspecteur d'opérations."""
        self.is_inspector_expanded = visible
        self.collapsed_bar.setVisible(not visible)
        self.inspector_panel.setVisible(visible)

        if visible:
            # Si aucune transaction n'était explicitement sélectionnée, charger la ligne courante ou la première
            if not self.selected_tx_id and hasattr(self, "current_transactions") and self.current_transactions:
                cur_row = self.table.currentRow()
                if cur_row < 0 or cur_row >= len(self.current_transactions):
                    cur_row = 0
                self.table.selectRow(cur_row)
                self._load_tx_in_inspector(self.current_transactions[cur_row])
            self.insp_cat_combo.setFocus()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton:
                if getattr(self, "is_inspector_expanded", False):
                    # Replier l'inspecteur si double-clic sur l'inspecteur (titre, fond, badges) ou l'onglet
                    if (
                        watched == getattr(self, "inspector_panel", None)
                        or (hasattr(self, "inspector_panel") and self.inspector_panel.isAncestorOf(watched))
                        or (hasattr(self, "sub_tabs") and watched == self.sub_tabs.tabBar())
                    ):
                        if not isinstance(watched, (QLineEdit, QComboBox, QDoubleSpinBox)):
                            self.toggle_inspector(False)
                            return True
        return super().eventFilter(watched, event)

    def _on_selection_changed(self):
        """Gère les changements de sélection dans la table (unique ou multiple)."""
        selected_rows = sorted(list({idx.row() for idx in self.table.selectedIndexes()}))
        if not hasattr(self, "current_transactions") or not self.current_transactions:
            self.selected_tx_ids = []
            self.selected_tx_id = None
            if hasattr(self, "bulk_bar"):
                self.bulk_bar.setVisible(False)
            return

        valid_rows = [r for r in selected_rows if r < len(self.current_transactions)]
        self.selected_tx_ids = [
            self.current_transactions[r].id
            for r in valid_rows
            if self.current_transactions[r].id is not None
        ]

        if len(valid_rows) == 0:
            self.selected_tx_id = None
            if hasattr(self, "bulk_bar"):
                self.bulk_bar.setVisible(False)
            if hasattr(self, "insp_tx_info_lbl"):
                self.insp_tx_info_lbl.setText("Aucune opération sélectionnée")
        elif len(valid_rows) == 1:
            self.selected_tx_id = self.selected_tx_ids[0]
            if hasattr(self, "bulk_bar"):
                self.bulk_bar.setVisible(False)
            self._load_tx_in_inspector(self.current_transactions[valid_rows[0]])
        else:
            self.selected_tx_id = None
            self._load_multi_selection_in_inspector(valid_rows)

    def _on_table_context_menu(self, pos: QPoint):
        """Affiche le menu contextuel clic-droit pour catégoriser ou agir sur la sélection."""
        item = self.table.itemAt(pos)
        if not item:
            return
        row = item.row()
        selected_rows = sorted(list({idx.row() for idx in self.table.selectedIndexes()}))
        if row not in selected_rows:
            self.table.selectRow(row)
            selected_rows = [row]

        valid_rows = [r for r in selected_rows if r < len(self.current_transactions)]
        target_ids = [
            self.current_transactions[r].id
            for r in valid_rows
            if self.current_transactions[r].id is not None
        ]
        if not target_ids:
            return

        menu = QMenu(self)
        count = len(target_ids)

        act_cat = menu.addAction(
            f"🏷️ Attribuer une catégorie ({count})..." if count > 1 else "🏷️ Attribuer une catégorie..."
        )

        quick_menu = menu.addMenu("⚡ Accès rapide")
        all_cats = self.category_repo.list_all()
        popular_names = [
            "Supermarché",
            "Restaurants & Cafés",
            "Carburant",
            "Téléphone & Internet",
            "Salaire & Rémunération",
        ]
        popular_cats = [c for c in all_cats if c.name in popular_names][:5]
        for c in popular_cats:
            sub_act = quick_menu.addAction(f"{c.icon or '📁'} {c.name}")
            sub_act.triggered.connect(
                lambda checked=False, target_cat_id=c.id: self._quick_assign_category(
                    target_ids, target_cat_id
                )
            )
        quick_menu.addSeparator()
        sub_no_cat = quick_menu.addAction("🚫 — Aucune catégorie —")
        sub_no_cat.triggered.connect(
            lambda: self._quick_assign_category(target_ids, None)
        )

        act_no_cat = menu.addAction(
            f"🚫 Retirer la catégorie ({count})" if count > 1 else "🚫 Retirer la catégorie"
        )

        menu.addSeparator()
        act_clear = menu.addAction("🟢 Marquer comme pointé (Cleared)")
        act_unclear = menu.addAction("⚪ Marquer comme non pointé (Uncleared)")
        menu.addSeparator()
        act_del = menu.addAction(f"🗑️ Supprimer ({count})")

        action = menu.exec(self.table.viewport().mapToGlobal(pos))
        if action == act_cat:
            self.selected_tx_ids = target_ids
            self._on_bulk_categorize()
        elif action == act_no_cat:
            self._quick_assign_category(target_ids, None)
        elif action == act_clear:
            self.tx_repo.bulk_update_status(target_ids, TransactionStatus.CLEARED)
            self.refresh()
            self.data_modified.emit()
        elif action == act_unclear:
            self.tx_repo.bulk_update_status(target_ids, TransactionStatus.UNCLEARED)
            self.refresh()
            self.data_modified.emit()
        elif action == act_del:
            self.selected_tx_ids = target_ids
            self._on_bulk_delete()

    def _on_bulk_categorize(self):
        """Ouvre le sélecteur rapide de catégorie pour l'ensemble des opérations sélectionnées."""
        if not self.selected_tx_ids:
            return
        categories = self.category_repo.list_all()
        count = len(self.selected_tx_ids)
        title = f"Catégoriser {count} opérations" if count > 1 else "Attribuer une catégorie"
        dlg = QuickCategoryPickerDialog(
            categories=categories,
            title_hint=title,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            cat_id = dlg.get_selected_category_id()
            self.tx_service.set_transactions_category(
                self.selected_tx_ids, cat_id, learn=False if cat_id is None else True
            )
            self.refresh()
            self.data_modified.emit()

    def _quick_assign_category(self, target_ids: list[int], category_id: int | None):
        """Attribue immédiatement une catégorie (ou Aucune) à une liste d'IDs et vérifie la propagation."""
        if not target_ids:
            return
        self.tx_service.set_transactions_category(
            target_ids, category_id, learn=category_id is not None
        )
        if len(target_ids) == 1 and category_id is not None:
            self._prompt_propagation_if_similar(target_ids[0], category_id)
        self.refresh()
        self.data_modified.emit()

    def _on_bulk_status(self, status: TransactionStatus):
        """Change le statut de pointage en lot."""
        if not self.selected_tx_ids:
            return
        self.tx_repo.bulk_update_status(self.selected_tx_ids, status)
        self.refresh()
        self.data_modified.emit()

    def _on_bulk_delete(self):
        """Supprime en lot les opérations sélectionnées après confirmation."""
        if not self.selected_tx_ids:
            return
        count = len(self.selected_tx_ids)
        resp = QMessageBox.question(
            self,
            "Confirmer la suppression",
            f"Voulez-vous vraiment supprimer ces <b>{count}</b> opérations ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.tx_service.bulk_delete_transactions(self.selected_tx_ids)
            self.selected_tx_ids = []
            self.selected_tx_id = None
            self.refresh()
            self.data_modified.emit()

    def _prompt_propagation_if_similar(self, tx_id: int, new_cat_id: int):
        """Propose proactivement à l'utilisateur de propager la catégorie aux opérations du même commerçant."""
        similar = self.tx_service.find_similar_uncategorized(tx_id)
        if not similar:
            return
        cat = self.category_repo.get_by_id(new_cat_id)
        cat_name = cat.name if cat else "cette catégorie"
        source_tx = self.tx_repo.get_by_id(tx_id)
        raw_text = source_tx.label_clean or source_tx.label_raw if source_tx else ""
        merchant = extract_clean_merchant(raw_text)

        dlg = CategoryPropagationDialog(
            merchant=merchant,
            category_name=cat_name,
            transactions=similar,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            selected_ids = dlg.get_selected_transaction_ids()
            if selected_ids:
                self.tx_service.propagate_category_to_similar(
                    tx_id, new_cat_id, selected_ids=selected_ids
                )
                self.refresh()
                self.data_modified.emit()

    def _on_inspector_save(self):
        # Cas 1 : multi-sélection
        if len(self.selected_tx_ids) > 1:
            cat_id = self.insp_cat_combo.currentData()
            status = self.insp_status_combo.currentData()
            tag_id = self.insp_tag_combo.currentData()

            # Attribution de la catégorie choisie (y compris None pour "Aucune catégorie")
            self.tx_service.set_transactions_category(
                self.selected_tx_ids, cat_id, learn=False if cat_id is None else True
            )

            # Attribution du statut
            if status is not None:
                self.tx_repo.bulk_update_status(self.selected_tx_ids, status)

            # Attribution du tag
            for tx_id in self.selected_tx_ids:
                self.tag_repo.set_transaction_tags(
                    tx_id, [tag_id] if tag_id is not None else []
                )

            self.refresh()
            self.data_modified.emit()
            return

        # Cas 2 : opération unique
        if not self.selected_tx_id:
            return
        tx = self.tx_repo.get_by_id(self.selected_tx_id)
        if not tx:
            return
        tx.label_clean = self.insp_label_edit.text().strip() or tx.label_raw
        new_cat_id = self.insp_cat_combo.currentData()
        tx.category_id = new_cat_id
        tx.status = self.insp_status_combo.currentData()
        tx.review_status = ReviewStatus.APPROVED
        tx.notes = self.insp_notes_edit.text().strip() or None

        tag_id = self.insp_tag_combo.currentData()
        self.tx_service.update_transaction(
            tx,
            payee_name=tx.label_clean,
            tag_ids=[tag_id] if tag_id else [],
        )

        if new_cat_id is not None:
            self.tx_service.set_transaction_category(tx.id, new_cat_id, learn=True)
            self._prompt_propagation_if_similar(tx.id, new_cat_id)
        else:
            self.tx_service.set_transaction_category(tx.id, None, learn=False)

        self.refresh()
        self.data_modified.emit()

    def _on_inspector_delete(self):
        if len(self.selected_tx_ids) > 1:
            self._on_bulk_delete()
            return
        if not self.selected_tx_id:
            return
        self.tx_service.delete_transaction(self.selected_tx_id)
        self.selected_tx_id = None
        self.selected_tx_ids = []
        if hasattr(self, "insp_tx_info_lbl"):
            self.insp_tx_info_lbl.setText("Aucune opération sélectionnée")
        self.refresh()
        self.data_modified.emit()

    def _on_row_double_clicked(self, row: int, column: int):
        if not hasattr(self, "current_transactions") or row >= len(self.current_transactions):
            return
        tx = self.current_transactions[row]
        if not tx.id:
            return
        categories = self.category_repo.list_all()

        dlg = QuickCategoryPickerDialog(
            categories=categories,
            current_cat_id=tx.category_id,
            title_hint=f"Opération : {tx.label_clean or tx.label_raw}",
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_cat_id = dlg.get_selected_category_id()
            self.tx_service.set_transaction_category(tx.id, new_cat_id, learn=True)
            if new_cat_id is not None:
                self._prompt_propagation_if_similar(tx.id, new_cat_id)
            self.refresh()
            self.data_modified.emit()

    def _on_add_manual_tx(self):
        accounts = self.account_repo.list_all(only_active=True)
        if not accounts:
            QMessageBox.warning(self, "Aucun compte", "Créez d'abord un compte bancaire dans les Paramètres.")
            return
        cats = self.category_repo.list_all()
        tags = self.tag_repo.list_all()
        dlg = ManualTransactionDialog(accounts, cats, tags, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            self.tx_service.create_manual_transaction(**data)
            self.refresh()
            self.data_modified.emit()

    def _on_split_tx(self):
        if not self.selected_tx_id:
            QMessageBox.information(self, "Sélection requise", "Sélectionnez d'abord une opération dans le tableau pour la ventiler.")
            return
        tx = self.tx_repo.get_by_id(self.selected_tx_id)
        if not tx:
            return
        cats = self.category_repo.list_all()
        dlg = SplitTransactionDialog(tx.label_clean or tx.label_raw, tx.amount, cats, tx.splits, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                splits = dlg.get_splits()
                self.tx_service.split_transaction(tx.id, splits)  # type: ignore[arg-type]
                self.refresh()
                self.data_modified.emit()
            except ValueError as e:
                QMessageBox.warning(self, "Montant invalide", str(e))

    def _on_reconcile_account(self):
        accounts = self.account_repo.list_all(only_active=True)
        if not accounts:
            return
        dlg = ReconcileAccountDialog(accounts, self.account_combo.currentData(), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            res = self.tx_service.reconcile_account(**data)
            QMessageBox.information(
                self,
                "Rapprochement terminé",
                f"🔒 {res.reconciled_count} opération(s) rapprochée(s).\n"
                f"Écart avant ajustement : {format_amount(res.difference)}",
            )
            self.refresh()
            self.data_modified.emit()

    def _on_approve_all_reviews(self):
        count = self.tx_repo.bulk_approve_review()
        self.refresh()
        QMessageBox.information(
            self, "File de révision validée", f"✅ {count} opération(s) ont été marquées comme vérifiées."
        )

    def _on_export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter les opérations en CSV", "mageco_operations.csv", "Fichier CSV (*.csv)"
        )
        if not path:
            return
        accs_map = {a.id: a.name for a in self.account_repo.list_all() if a.id}
        cats_map = {c.id: c.name for c in self.category_repo.list_all() if c.id}
        count = export_transactions_to_csv(path, getattr(self, "current_transactions", []), accs_map, cats_map)
        QMessageBox.information(self, "Export réussi", f"📤 {count} opération(s) exportée(s) vers {path}.")

    def _on_add_schedule(self):
        accounts = self.account_repo.list_all(only_active=True)
        if not accounts:
            return
        cats = self.category_repo.list_all()
        dlg = AddScheduleDialog(accounts, cats, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            sched = dlg.get_schedule()
            self.schedule_repo.create(sched)
            self.refresh()
            self.data_modified.emit()

    def _enter_schedule_now(self, sched: ScheduledTransaction):
        self.schedule_service.enter_scheduled_transaction(sched, advance=True)
        self.refresh()
        self.data_modified.emit()

    def _delete_schedule(self, schedule_id: int | None):
        if schedule_id:
            self.schedule_repo.delete(schedule_id)
            self.refresh()
            self.data_modified.emit()

    def _run_auto_categorize(self):
        count = self.tx_service.categorization_service.auto_categorize_uncategorized()
        self.refresh()
        if count > 0:
            QMessageBox.information(
                self,
                "Auto-catégorisation terminée",
                f"✅ {count} opération(s) ont été catégorisées automatiquement.",
            )
        else:
            QMessageBox.information(
                self,
                "Auto-catégorisation",
                "Aucune nouvelle opération n'a pu être catégorisée avec les règles actuelles.\n\n"
                "💡 Astuce : Vous pouvez charger le dictionnaire de règles françaises dans les Paramètres, "
                "ou double-cliquer sur une opération pour lui attribuer une catégorie et l'apprendre automatiquement.",
            )
