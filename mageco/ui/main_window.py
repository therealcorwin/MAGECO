"""Fenêtre principale de l'application MAGECO."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sqlite3

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.account_repo import AccountRepository
from mageco.services.enable_banking_service import EnableBankingService
from mageco.ui.theme import APP_STYLESHEET
from mageco.ui.views.analytics_view import AnalyticsView
from mageco.ui.views.budget_view import BudgetView
from mageco.ui.views.categories_rules_view import CategoriesRulesView
from mageco.ui.views.dashboard_view import DashboardView
from mageco.ui.views.import_view import BankSyncWorker, ImportView, SyncProgressDialog
from mageco.ui.views.patrimoine_view import PatrimoineView
from mageco.ui.views.settings_view import SettingsView
from mageco.ui.views.transactions_view import TransactionsView
from mageco.utils.currency import is_privacy_mode, toggle_privacy_mode


NAV_ITEMS: list[tuple[str, str]] = [
    ("📊", "Tableau de bord"),
    ("💳", "Opérations"),
    ("📋", "Budgets"),
    ("🏛️", "Patrimoine"),
    ("📥", "Importer"),
    ("⚙️", "Paramètres"),
    ("📈", "Analyses & Rapports"),
    ("🏷️", "Catégories & Règles"),
]


class CollapsedSidebarBar(QFrame):
    """Bandeau latéral gauche replié affichant les menus sous forme d'icônes avec infobulles."""

    clicked = Signal()
    toggle_expanded = Signal()
    nav_selected = Signal(int)
    sync_clicked = Signal()
    privacy_clicked = Signal()

    def __init__(self, nav_items: list[tuple[str, str]] | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("SidebarCollapsedBar")
        self.setFixedWidth(56)
        self.nav_items = nav_items or NAV_ITEMS
        self._current_index = 0
        self._buttons: list[QPushButton] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 10, 6, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        # Mini logo badge au sommet du rail replié (Concept 4 : Toiture protectrice & croissance)
        self.btn_mini_logo = QPushButton()
        self.btn_mini_logo.setFixedSize(38, 38)
        self.btn_mini_logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini_logo.setToolTip("MAGECO — Déplier le menu (Ctrl+B)")
        self.btn_mini_logo.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: 1px solid #2E2E3D;
                border-radius: 8px;
                padding: 2px;
            }
            QPushButton:hover {
                background-color: #1E293B;
                border-color: #38BDF8;
            }
        """)
        icon_path = Path(__file__).resolve().parent.parent / "resources" / "logo_icon.svg"
        if icon_path.exists():
            self.btn_mini_logo.setIcon(QIcon(str(icon_path)))
            self.btn_mini_logo.setIconSize(QSize(28, 28))
        else:
            self.btn_mini_logo.setText("🏠")
        self.btn_mini_logo.clicked.connect(self.clicked.emit)
        layout.addWidget(self.btn_mini_logo)

        # Bouton Déplier en haut (▶)
        self.btn_expand = QPushButton("▶")
        self.btn_expand.setFixedSize(38, 26)
        self.btn_expand.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_expand.setToolTip("Déplier le menu principal (Ctrl+B)")
        self.btn_expand.setStyleSheet("""
            QPushButton {
                background-color: #23232C;
                color: #38BDF8;
                border: 1px solid #2E2E3D;
                border-radius: 6px;
                font-size: 11px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2D2D3A;
                color: #FFFFFF;
                border-color: #38BDF8;
            }
        """)
        self.btn_expand.clicked.connect(self.clicked.emit)
        layout.addWidget(self.btn_expand)

        # Ligne de séparation fine
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setFixedWidth(36)
        sep.setStyleSheet("background-color: #23232C; margin: 2px 0;")
        layout.addWidget(sep)

        # Boutons d'icônes de navigation avec infobulle
        for idx, (icon, label) in enumerate(self.nav_items):
            btn = QPushButton(icon)
            btn.setFixedSize(40, 40)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"{icon}  {label}")
            btn.setProperty("nav_index", idx)
            btn.clicked.connect(lambda _, i=idx: self.nav_selected.emit(i))
            layout.addWidget(btn)
            self._buttons.append(btn)

        self._update_button_styles()

        layout.addStretch()

        # Mini bouton Mode Discret
        self.btn_mini_privacy = QPushButton("👁️")
        self.btn_mini_privacy.setFixedSize(38, 32)
        self.btn_mini_privacy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini_privacy.setToolTip("Mode Discret (Masquer / Afficher les montants)")
        self.btn_mini_privacy.setStyleSheet("""
            QPushButton {
                background-color: #1E293B;
                color: #CBD5E1;
                border: 1px solid #334155;
                border-radius: 6px;
                font-size: 13px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #334155;
                color: #FFFFFF;
                border-color: #94A3B8;
            }
        """)
        self.btn_mini_privacy.clicked.connect(self.privacy_clicked.emit)
        layout.addWidget(self.btn_mini_privacy)

        # Mini bouton Synchronisation
        self.btn_mini_sync = QPushButton("🔄")
        self.btn_mini_sync.setFixedSize(38, 32)
        self.btn_mini_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini_sync.setToolTip("Synchroniser les comptes bancaires (F5)")
        self.btn_mini_sync.setStyleSheet("""
            QPushButton {
                background-color: #1E293B;
                color: #38BDF8;
                border: 1px solid #334155;
                border-radius: 6px;
                font-size: 12px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #0284C7;
                color: #FFFFFF;
                border-color: #38BDF8;
            }
            QPushButton:disabled {
                background-color: #161E2E;
                color: #475569;
            }
        """)
        self.btn_mini_sync.clicked.connect(self.sync_clicked.emit)
        layout.addWidget(self.btn_mini_sync)

    def set_current_index(self, index: int):
        self._current_index = index
        self._update_button_styles()

    def _update_button_styles(self):
        for idx, btn in enumerate(self._buttons):
            is_active = (idx == self._current_index)
            if is_active:
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: #3B82F6;
                        color: #FFFFFF;
                        border: 1px solid #60A5FA;
                        border-radius: 8px;
                        font-size: 17px;
                        padding: 0px;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: transparent;
                        color: #94A3B8;
                        border: 1px solid transparent;
                        border-radius: 8px;
                        font-size: 17px;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: #24242E;
                        color: #FFFFFF;
                        border-color: #333342;
                    }
                """)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.pos())
            if child is None or child == self:
                self.clicked.emit()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    """Fenêtre principale avec barre de navigation latérale, comptes groupés, Mode Discret et gestion des vues."""

    NAV_ITEMS = NAV_ITEMS

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.eb_service = EnableBankingService(conn)
        self._sync_worker: BankSyncWorker | None = None
        self._sync_dialog: SyncProgressDialog | None = None
        self.is_sidebar_expanded: bool = True
        self._view_sync_tokens: dict[int, tuple[int, bool]] = {}

        self.setWindowTitle("MAGECO — Suivi de comptes et gestion financière")
        self.setMinimumSize(1280, 820)

        # Définition de l'icône officielle de la fenêtre
        icon_path = Path(__file__).resolve().parent.parent / "resources" / "app_icon.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._setup_ui()
        self._connect_signals()
        self._update_last_sync_label()
        self.setStyleSheet(APP_STYLESHEET)

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        root_layout = QHBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Barre latérale (Sidebar dépliable vers la droite / repliable)
        self.sidebar_container = QWidget()
        sidebar_cont_layout = QHBoxLayout(self.sidebar_container)
        sidebar_cont_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_cont_layout.setSpacing(0)

        # 1.a Bandeau latéral replié (Cliquer pour déployer vers la droite ou naviguer par icônes)
        self.collapsed_sidebar_bar = CollapsedSidebarBar(self.NAV_ITEMS)
        self.collapsed_sidebar_bar.clicked.connect(lambda: self.toggle_sidebar(True))
        self.collapsed_sidebar_bar.nav_selected.connect(self._on_collapsed_nav_selected)
        self.collapsed_sidebar_bar.sync_clicked.connect(self.sync_bank_accounts)
        self.collapsed_sidebar_bar.privacy_clicked.connect(self._toggle_privacy)
        sidebar_cont_layout.addWidget(self.collapsed_sidebar_bar)

        # 1.b Panneau complet Sidebar (déplié)
        self.sidebar_panel = QWidget()
        self.sidebar_panel.setFixedWidth(245)
        self.sidebar_panel.setStyleSheet("background-color: #16161A; border-right: 1px solid #23232C;")

        sidebar_layout = QVBoxLayout(self.sidebar_panel)
        sidebar_layout.setContentsMargins(12, 16, 12, 16)
        sidebar_layout.setSpacing(10)

        # Logo / Titre App officiel Concept 4 + Bouton Mode Discret + Bouton Replier
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(0, 0, 0, 0)
        brand_row.setSpacing(6)

        # Icône officielle du logo
        self.brand_icon = QLabel()
        self.brand_icon.setFixedSize(32, 32)
        logo_icon_path = Path(__file__).resolve().parent.parent / "resources" / "logo_icon.svg"
        if logo_icon_path.exists():
            self.brand_icon.setPixmap(QIcon(str(logo_icon_path)).pixmap(QSize(32, 32)))
        brand_row.addWidget(self.brand_icon)

        # Bloc textuel MAGECO + Sous-titre
        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(0)

        app_brand = QLabel("MAGECO")
        app_brand.setStyleSheet("""
            font-size: 16px;
            font-weight: 900;
            color: #38BDF8;
            letter-spacing: 1.5px;
            line-height: 1.1;
        """)
        app_sub = QLabel("PATRIMOINE")
        app_sub.setStyleSheet("""
            font-size: 8px;
            font-weight: 700;
            color: #94A3B8;
            letter-spacing: 1.5px;
        """)
        title_box.addWidget(app_brand)
        title_box.addWidget(app_sub)
        brand_row.addLayout(title_box)

        brand_row.addStretch()

        self.btn_privacy = QPushButton("👁️ Discret")
        self.btn_privacy.setProperty("class", "Secondary")
        self.btn_privacy.setToolTip("Masquer / Afficher tous les montants financiers (Mode Discret)")
        self.btn_privacy.setStyleSheet("padding: 4px 6px; font-size: 11px;")
        self.btn_privacy.clicked.connect(self._toggle_privacy)
        brand_row.addWidget(self.btn_privacy)

        self.btn_collapse_sidebar = QPushButton("◀")
        self.btn_collapse_sidebar.setToolTip("Masquer le menu (Ctrl+B)")
        self.btn_collapse_sidebar.setFixedSize(28, 28)
        self.btn_collapse_sidebar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse_sidebar.setStyleSheet("""
            QPushButton {
                background-color: #23232C;
                color: #94A3B8;
                border: 1px solid #2E2E3D;
                border-radius: 6px;
                font-size: 12px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #2D2D3A;
                color: #38BDF8;
                border-color: #38BDF8;
            }
        """)
        self.btn_collapse_sidebar.clicked.connect(lambda: self.toggle_sidebar(False))
        brand_row.addWidget(self.btn_collapse_sidebar)

        sidebar_layout.addLayout(brand_row)

        # Liste de navigation principale
        self.sidebar_list = QListWidget()
        self.sidebar_list.setObjectName("Sidebar")
        self.sidebar_list.itemDoubleClicked.connect(self._on_sidebar_item_double_clicked)

        for icon, label in self.NAV_ITEMS:
            item = QListWidgetItem(f"{icon}   {label}")
            self.sidebar_list.addItem(item)

        sidebar_layout.addWidget(self.sidebar_list, stretch=1)

        # Zone Synchronisation des comptes en pied de sidebar (Proposition 1)
        sync_container = QWidget()
        sync_layout = QVBoxLayout(sync_container)
        sync_layout.setContentsMargins(0, 8, 0, 4)
        sync_layout.setSpacing(4)

        self.btn_sidebar_sync = QPushButton("🔄  Synchroniser")
        self.btn_sidebar_sync.setObjectName("BtnSidebarSync")
        self.btn_sidebar_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sidebar_sync.setToolTip("Synchroniser tous les comptes bancaires connectés (F5)")
        self.btn_sidebar_sync.setStyleSheet("""
            QPushButton#BtnSidebarSync {
                background-color: #1E293B;
                color: #38BDF8;
                border: 1px solid #334155;
                border-radius: 8px;
                font-weight: 600;
                font-size: 12px;
                padding: 8px 12px;
            }
            QPushButton#BtnSidebarSync:hover {
                background-color: #0284C7;
                color: #FFFFFF;
                border-color: #38BDF8;
            }
            QPushButton#BtnSidebarSync:disabled {
                background-color: #161E2E;
                color: #475569;
                border-color: #1E293B;
            }
        """)
        self.btn_sidebar_sync.clicked.connect(self.sync_bank_accounts)
        sync_layout.addWidget(self.btn_sidebar_sync)

        self.lbl_last_sync = QLabel("Dernière synchro : Jamais")
        self.lbl_last_sync.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_last_sync.setStyleSheet("color: #64748B; font-size: 10px; margin-bottom: 2px;")
        sync_layout.addWidget(self.lbl_last_sync)

        sidebar_layout.addWidget(sync_container)

        # Version en pied de sidebar
        version_lbl = QLabel("v0.2.0 • Desktop + MCP")
        version_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version_lbl.setStyleSheet("color: #4A4A5A; font-size: 11px;")
        sidebar_layout.addWidget(version_lbl)

        sidebar_cont_layout.addWidget(self.sidebar_panel)
        root_layout.addWidget(self.sidebar_container)

        # Installation des filtres d'événements pour replier le menu sur un double-clic
        self.sidebar_panel.installEventFilter(self)
        self.sidebar_list.installEventFilter(self)
        self.sidebar_list.viewport().installEventFilter(self)

        # État initial : dépliée (active)
        self.is_sidebar_expanded = True
        self.sidebar_panel.setVisible(True)
        self.collapsed_sidebar_bar.setVisible(False)

        # Raccourci clavier Ctrl+B pour basculer le menu latéral
        shortcut_sidebar = QShortcut(QKeySequence("Ctrl+B"), self)
        shortcut_sidebar.activated.connect(lambda: self.toggle_sidebar(not self.is_sidebar_expanded))

        # Raccourci clavier F5 pour lancer la synchronisation de n'importe où
        shortcut_sync = QShortcut(QKeySequence("F5"), self)
        shortcut_sync.activated.connect(self.sync_bank_accounts)

        # 2. Conteneur principal des vues (QStackedWidget)
        self.view_stack = QStackedWidget()

        self.dashboard_view = DashboardView(self.conn)
        self.transactions_view = TransactionsView(self.conn)
        self.budget_view = BudgetView(self.conn)
        self.patrimoine_view = PatrimoineView(self.conn)
        self.import_view = ImportView(self.conn)
        self.settings_view = SettingsView(self.conn)
        self.analytics_view = AnalyticsView(self.conn)
        self.categories_rules_view = CategoriesRulesView(self.conn)

        self.view_stack.addWidget(self.dashboard_view)        # 0
        self.view_stack.addWidget(self.transactions_view)     # 1
        self.view_stack.addWidget(self.budget_view)           # 2
        self.view_stack.addWidget(self.patrimoine_view)       # 3
        self.view_stack.addWidget(self.import_view)           # 4
        self.view_stack.addWidget(self.settings_view)         # 5
        self.view_stack.addWidget(self.analytics_view)        # 6
        self.view_stack.addWidget(self.categories_rules_view) # 7

        root_layout.addWidget(self.view_stack, stretch=1)

        # Sélection par défaut : Dashboard
        token = self._current_sync_token()
        for idx in range(self.view_stack.count()):
            self._view_sync_tokens[idx] = token
        self.sidebar_list.setCurrentRow(0)
        self.sidebar_list.currentRowChanged.connect(self._on_nav_changed)

    def _current_sync_token(self) -> tuple[int, bool]:
        return (self.conn.total_changes, is_privacy_mode())

    def _toggle_privacy(self):
        active = toggle_privacy_mode()
        if active:
            self.btn_privacy.setText("🙈 Masqué")
            self.btn_privacy.setStyleSheet(
                "background-color: #7C3AED; color: white; padding: 4px 8px; font-size: 11px; border-radius: 6px;"
            )
            if hasattr(self, "collapsed_sidebar_bar") and hasattr(self.collapsed_sidebar_bar, "btn_mini_privacy"):
                self.collapsed_sidebar_bar.btn_mini_privacy.setText("🙈")
        else:
            self.btn_privacy.setText("👁️ Discret")
            self.btn_privacy.setStyleSheet("padding: 4px 8px; font-size: 11px;")
            if hasattr(self, "collapsed_sidebar_bar") and hasattr(self.collapsed_sidebar_bar, "btn_mini_privacy"):
                self.collapsed_sidebar_bar.btn_mini_privacy.setText("👁️")
        self._view_sync_tokens.clear()
        curr_idx = self.view_stack.currentIndex()
        curr_widget = self.view_stack.currentWidget()
        if curr_widget and hasattr(curr_widget, "refresh"):
            curr_widget.refresh()
            self._view_sync_tokens[curr_idx] = self._current_sync_token()

    def toggle_sidebar(self, visible: bool):
        """Déploie (visible=True) ou replie (visible=False) le menu de navigation latéral vers la droite."""
        self.is_sidebar_expanded = visible
        self.collapsed_sidebar_bar.setVisible(not visible)
        self.sidebar_panel.setVisible(visible)

    def _on_sidebar_item_double_clicked(self, item: QListWidgetItem):
        self.toggle_sidebar(False)
        # Si on est dans le menu Opérations et que l'inspecteur est déplié, le replier également
        if hasattr(self, "view_stack") and self.view_stack.currentWidget() == getattr(self, "transactions_view", None):
            if getattr(self.transactions_view, "is_inspector_expanded", False):
                self.transactions_view.toggle_inspector(False)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonDblClick:
            if watched in (
                getattr(self, "sidebar_panel", None),
                getattr(self, "sidebar_list", None),
                getattr(self.sidebar_list, "viewport", lambda: None)(),
            ):
                self.toggle_sidebar(False)
                if hasattr(self, "view_stack") and self.view_stack.currentWidget() == getattr(self, "transactions_view", None):
                    if getattr(self.transactions_view, "is_inspector_expanded", False):
                        self.transactions_view.toggle_inspector(False)
                return True
        return super().eventFilter(watched, event)

    def _on_nav_changed(self, index: int):
        if index < 0 or index >= self.view_stack.count():
            return
        if hasattr(self, "collapsed_sidebar_bar"):
            self.collapsed_sidebar_bar.set_current_index(index)
        target_widget = self.view_stack.widget(index)
        token = self._current_sync_token()
        if self._view_sync_tokens.get(index) != token and hasattr(target_widget, "refresh"):
            target_widget.refresh()
            self._view_sync_tokens[index] = self._current_sync_token()
        self.view_stack.setCurrentIndex(index)

    def _on_collapsed_nav_selected(self, index: int):
        self.sidebar_list.setCurrentRow(index)

    def _connect_signals(self):
        self.import_view.import_completed.connect(lambda: self._on_view_data_changed(4))
        self.import_view.import_completed.connect(self._update_last_sync_label)
        self.settings_view.account_changed.connect(lambda: self._on_view_data_changed(5))
        self.settings_view.backup_restored.connect(lambda: self._on_view_data_changed(-1))
        self.settings_view.open_categories_rules_requested.connect(lambda: self.sidebar_list.setCurrentRow(7))
        self.transactions_view.data_modified.connect(lambda: self._on_view_data_changed(1))
        self.transactions_view.sync_requested.connect(self.sync_bank_accounts)
        self.categories_rules_view.category_changed.connect(lambda: self._on_view_data_changed(7))
        self.categories_rules_view.rules_changed.connect(lambda: self._on_view_data_changed(7))

    def _on_view_data_changed(self, source_index: int):
        """Invalide le cache des autres vues sans re-calculer celles qui sont masquées."""
        token = self._current_sync_token()
        self._view_sync_tokens = {source_index: token}
        curr_idx = self.view_stack.currentIndex()
        if curr_idx != source_index:
            curr_widget = self.view_stack.currentWidget()
            if curr_widget and hasattr(curr_widget, "refresh"):
                curr_widget.refresh()
                self._view_sync_tokens[curr_idx] = self._current_sync_token()

    def sync_bank_accounts(self):
        """Lance la synchronisation de toutes les banques connectées en tâche de fond (QThread)."""
        if self._sync_worker and self._sync_worker.isRunning():
            return

        is_cfg = self.eb_service.is_configured()
        conns = [c for c in self.eb_service.conn_repo.list_all() if c.status == "ACTIVE"]

        if not is_cfg or not conns:
            reply = QMessageBox.information(
                self,
                "Synchronisation bancaire",
                "Aucune banque active n'est actuellement connectée.\n\n"
                "Souhaitez-vous vous rendre sur la page d'importation pour connecter votre banque ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.sidebar_list.setCurrentRow(4)  # Index 4 = Importer
            return

        self._set_global_sync_busy(True)
        self._sync_dialog = SyncProgressDialog(
            title_text="Synchronisation de vos banques...", parent=self
        )
        self._sync_dialog.show()

        self._sync_worker = BankSyncWorker(
            eb_service=self.eb_service, connection_id=None, parent=self
        )
        self._sync_worker.progress_changed.connect(
            lambda msg: self._sync_dialog.set_status(msg) if getattr(self, "_sync_dialog", None) else None
        )
        self._sync_worker.all_finished.connect(self._on_global_sync_finished)
        self._sync_worker.sync_failed.connect(self._on_global_sync_failed)
        self._sync_worker.start()

    def _on_global_sync_finished(self, results: list):
        dlg = getattr(self, "_sync_dialog", None)
        if dlg is not None:
            try:
                dlg.close()
                dlg.deleteLater()
            except RuntimeError:
                pass
            self._sync_dialog = None
        self._set_global_sync_busy(False)
        self._update_last_sync_label()

        # Invalider et rafraîchir toutes les vues
        self._on_view_data_changed(-1)

        total_imported = sum(r.get("inserted_count", 0) for r in results if isinstance(r, dict))
        total_skipped = sum(r.get("duplicates_count", 0) for r in results if isinstance(r, dict))
        total_accounts = sum(r.get("accounts_synced", 0) for r in results if isinstance(r, dict))

        msg = (
            f"Synchronisation terminée avec succès !\n\n"
            f"• Banques synchronisées : {len(results)}\n"
            f"• Comptes mis à jour : {total_accounts}\n"
            f"• Nouvelles opérations : {total_imported}"
        )
        if total_skipped > 0:
            msg += f"\n• Opérations déjà existantes : {total_skipped}"
        QMessageBox.information(self, "Synchronisation réussie", msg)

    def _on_global_sync_failed(self, err: str):
        dlg = getattr(self, "_sync_dialog", None)
        if dlg is not None:
            try:
                dlg.close()
                dlg.deleteLater()
            except RuntimeError:
                pass
            self._sync_dialog = None
        self._set_global_sync_busy(False)
        QMessageBox.warning(
            self, "Erreur de synchronisation", f"Impossible de synchroniser les comptes :\n{err}"
        )

    def _set_global_sync_busy(self, busy: bool):
        if busy:
            self.btn_sidebar_sync.setEnabled(False)
            self.btn_sidebar_sync.setText("⏳  Synchro en cours...")
            if hasattr(self, "collapsed_sidebar_bar") and hasattr(self.collapsed_sidebar_bar, "btn_mini_sync"):
                self.collapsed_sidebar_bar.btn_mini_sync.setEnabled(False)
            if hasattr(self, "transactions_view") and hasattr(self.transactions_view, "btn_sync_banks"):
                self.transactions_view.btn_sync_banks.setEnabled(False)
                self.transactions_view.btn_sync_banks.setText("⏳ Synchro...")
        else:
            self.btn_sidebar_sync.setEnabled(True)
            self.btn_sidebar_sync.setText("🔄  Synchroniser")
            if hasattr(self, "collapsed_sidebar_bar") and hasattr(self.collapsed_sidebar_bar, "btn_mini_sync"):
                self.collapsed_sidebar_bar.btn_mini_sync.setEnabled(True)
            if hasattr(self, "transactions_view") and hasattr(self.transactions_view, "btn_sync_banks"):
                self.transactions_view.btn_sync_banks.setEnabled(True)
                self.transactions_view.btn_sync_banks.setText("🔄 Synchro banques")

    def _update_last_sync_label(self):
        try:
            conns = self.eb_service.conn_repo.list_all()
            last_syncs = [c.last_sync for c in conns if c.last_sync is not None]
            if not last_syncs:
                self.lbl_last_sync.setText("Dernière synchro : Jamais")
                return
            latest = max(last_syncs)
            now = datetime.now()
            if latest.date() == now.date():
                text = f"Dernière synchro : {latest.strftime('%H:%M')}"
            else:
                text = f"Dernière synchro : {latest.strftime('%d/%m %H:%M')}"
            self.lbl_last_sync.setText(text)
        except Exception:
            self.lbl_last_sync.setText("Dernière synchro : —")
