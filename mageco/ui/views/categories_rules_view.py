"""Vue dédiée pour la gestion des catégories et des règles de catégorisation automatique."""
from __future__ import annotations

import html
import os
import sqlite3

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.category import Category, CategoryRule, CategoryType, MatchType
from mageco.services.categorization_service import CategorizationService
from mageco.ui.dialogs.category_dialog import CategoryDeleteDialog, CategoryDialog
from mageco.ui.dialogs.rule_dialog import RuleEditDialog


class CategoriesRulesView(QWidget):
    """Vue principale de gestion des Catégories et des Règles de catégorisation."""

    category_changed = Signal()
    rules_changed = Signal()
    tree_cats: QTreeWidget

    def __init__(self, conn: sqlite3.Connection, parent: QWidget | None = None):
        super().__init__(parent)
        self.conn = conn
        self.category_repo = CategoryRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.cat_service = CategorizationService(conn)

        self._all_categories: list[Category] = []
        self._all_rules: list[CategoryRule] = []
        self._categories_by_id: dict[int, Category] = {}

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_rules_filter)

        self._sim_timer = QTimer(self)
        self._sim_timer.setSingleShot(True)
        self._sim_timer.setInterval(200)
        self._sim_timer.timeout.connect(self._run_live_simulation)

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 20, 24, 20)
        main_layout.setSpacing(16)

        # -------------------------------------------------------------
        # En-tête de la vue
        # -------------------------------------------------------------
        header_box = QHBoxLayout()
        header_text = QVBoxLayout()
        header_text.setSpacing(4)

        title = QLabel("🏷️ Catégories & Règles de gestion")
        title.setStyleSheet("font-size: 22px; font-weight: 700; color: #FFFFFF;")
        header_text.addWidget(title)

        subtitle = QLabel(
            "Organisez votre arborescence de catégories et automatisez l'affectation de vos opérations bancaires."
        )
        subtitle.setStyleSheet("font-size: 13px; color: #94A3B8;")
        header_text.addWidget(subtitle)
        header_box.addLayout(header_text)
        header_box.addStretch()

        # Badges statistiques
        self.lbl_stats_cats = QLabel("0 catégories")
        self.lbl_stats_cats.setStyleSheet("""
            background-color: #1E293B;
            color: #38BDF8;
            font-weight: 600;
            font-size: 12px;
            padding: 6px 12px;
            border-radius: 6px;
            border: 1px solid #334155;
        """)
        header_box.addWidget(self.lbl_stats_cats)

        self.lbl_stats_rules = QLabel("0 règles actives")
        self.lbl_stats_rules.setStyleSheet("""
            background-color: #1E293B;
            color: #10B981;
            font-weight: 600;
            font-size: 12px;
            padding: 6px 12px;
            border-radius: 6px;
            border: 1px solid #334155;
        """)
        header_box.addWidget(self.lbl_stats_rules)

        main_layout.addLayout(header_box)

        # -------------------------------------------------------------
        # Onglets principaux
        # -------------------------------------------------------------
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #23232C;
                background-color: #16161A;
                border-radius: 8px;
            }
            QTabBar::tab {
                background-color: #1E1E24;
                color: #94A3B8;
                padding: 10px 20px;
                font-weight: 600;
                font-size: 13px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background-color: #16161A;
                color: #38BDF8;
                border-bottom: 2px solid #38BDF8;
            }
            QTabBar::tab:hover:!selected {
                background-color: #262630;
                color: #FFFFFF;
            }
        """)

        # Tab 1: Catégories
        tab_categories = self._build_categories_tab()
        self.tabs.addTab(tab_categories, "📁 Arborescence des Catégories")

        # Tab 2: Règles
        tab_rules = self._build_rules_tab()
        self.tabs.addTab(tab_rules, "⚡ Règles de Catégorisation Automatique")

        main_layout.addWidget(self.tabs, stretch=1)

    # =========================================================================
    # TAB 1 : Gestion des Catégories
    # =========================================================================
    def _build_categories_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Barre d'outils
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.input_search_cats = QLineEdit()
        self.input_search_cats.setPlaceholderText("🔍 Filtrer les catégories...")
        self.input_search_cats.setFixedWidth(220)
        self.input_search_cats.textChanged.connect(self._filter_categories_tree)
        toolbar.addWidget(self.input_search_cats)

        self.combo_type_filter = QComboBox()
        self.combo_type_filter.addItem("Tous les types", None)
        for t in CategoryType:
            self.combo_type_filter.addItem(t.label, t)
        self.combo_type_filter.currentIndexChanged.connect(self._filter_categories_tree)
        toolbar.addWidget(self.combo_type_filter)

        toolbar.addStretch()

        self.btn_expand_all = QPushButton("Déplier tout")
        self.btn_expand_all.setProperty("class", "Secondary")
        self.btn_expand_all.clicked.connect(lambda: self.tree_cats.expandAll())
        toolbar.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton("Replier tout")
        self.btn_collapse_all.setProperty("class", "Secondary")
        self.btn_collapse_all.clicked.connect(lambda: self.tree_cats.collapseAll())
        toolbar.addWidget(self.btn_collapse_all)

        self.btn_add_cat = QPushButton("+ Nouvelle catégorie")
        self.btn_add_cat.setStyleSheet(
            "background-color: #3B82F6; color: white; font-weight: bold; padding: 6px 14px;"
        )
        self.btn_add_cat.clicked.connect(self._add_category_root)
        toolbar.addWidget(self.btn_add_cat)

        self.btn_add_subcat = QPushButton("+ Sous-catégorie")
        self.btn_add_subcat.setProperty("class", "Secondary")
        self.btn_add_subcat.clicked.connect(self._add_subcategory)
        toolbar.addWidget(self.btn_add_subcat)

        self.btn_edit_cat = QPushButton("✏️ Modifier")
        self.btn_edit_cat.setProperty("class", "Secondary")
        self.btn_edit_cat.clicked.connect(self._edit_selected_category)
        toolbar.addWidget(self.btn_edit_cat)

        self.btn_delete_cat = QPushButton("🗑️ Supprimer")
        self.btn_delete_cat.setStyleSheet(
            "background-color: #3F1D1D; color: #FCA5A5; border: 1px solid #7F1D1D; padding: 6px 12px;"
        )
        self.btn_delete_cat.clicked.connect(self._delete_selected_category)
        toolbar.addWidget(self.btn_delete_cat)

        layout.addLayout(toolbar)

        # Arbre des catégories
        self.tree_cats = QTreeWidget()
        self.tree_cats.setColumnCount(5)
        self.tree_cats.setHeaderLabels([
            "Catégorie / Sous-catégorie", "Type", "Opérations liées", "Règles actives", "Couleur"
        ])
        hdr = self.tree_cats.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tree_cats.setColumnWidth(1, 140)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tree_cats.setColumnWidth(2, 140)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tree_cats.setColumnWidth(3, 130)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.tree_cats.setColumnWidth(4, 90)

        self.tree_cats.setAnimated(True)
        self.tree_cats.setAlternatingRowColors(True)
        self.tree_cats.itemDoubleClicked.connect(self._on_tree_item_double_clicked)
        self.tree_cats.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_cats.customContextMenuRequested.connect(self._show_tree_context_menu)
        self.tree_cats.itemSelectionChanged.connect(self._update_cat_action_buttons)

        layout.addWidget(self.tree_cats, stretch=1)
        return widget

    # =========================================================================
    # TAB 2 : Gestion des Règles de Catégorisation
    # =========================================================================
    def _build_rules_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Barre de filtres et d'actions
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.input_search_rules = QLineEdit()
        self.input_search_rules.setPlaceholderText("🔍 Rechercher par mot-clé...")
        self.input_search_rules.setFixedWidth(240)
        self.input_search_rules.textChanged.connect(self._on_rules_filter_changed)
        toolbar.addWidget(self.input_search_rules)

        self.combo_filter_rule_cat = QComboBox()
        self.combo_filter_rule_cat.setFixedWidth(220)
        self.combo_filter_rule_cat.addItem("Toutes les catégories", None)
        self.combo_filter_rule_cat.currentIndexChanged.connect(self._on_rules_filter_changed)
        toolbar.addWidget(self.combo_filter_rule_cat)

        self.combo_filter_rule_type = QComboBox()
        self.combo_filter_rule_type.addItem("Tous les types", None)
        self.combo_filter_rule_type.addItem("Contient (CONTAINS)", MatchType.CONTAINS)
        self.combo_filter_rule_type.addItem("Exact (EXACT)", MatchType.EXACT)
        self.combo_filter_rule_type.addItem("Regex (REGEX)", MatchType.REGEX)
        self.combo_filter_rule_type.currentIndexChanged.connect(self._on_rules_filter_changed)
        toolbar.addWidget(self.combo_filter_rule_type)

        self.combo_filter_rule_status = QComboBox()
        self.combo_filter_rule_status.addItem("Tous les statuts", None)
        self.combo_filter_rule_status.addItem("Actives uniquement", True)
        self.combo_filter_rule_status.addItem("Inactives uniquement", False)
        self.combo_filter_rule_status.currentIndexChanged.connect(self._on_rules_filter_changed)
        toolbar.addWidget(self.combo_filter_rule_status)

        toolbar.addStretch()

        self.btn_add_rule = QPushButton("+ Ajouter une règle")
        self.btn_add_rule.setStyleSheet(
            "background-color: #3B82F6; color: white; font-weight: bold; padding: 6px 14px;"
        )
        self.btn_add_rule.clicked.connect(self._add_rule)
        toolbar.addWidget(self.btn_add_rule)

        self.btn_load_defaults = QPushButton("📥 Règles standard (France)")
        self.btn_load_defaults.setProperty("class", "Secondary")
        self.btn_load_defaults.setToolTip("Charger les ~400 règles par défaut pour les enseignes courantes françaises")
        self.btn_load_defaults.clicked.connect(self._load_default_rules)
        toolbar.addWidget(self.btn_load_defaults)

        self.btn_apply_rules = QPushButton("⚡ Ré-appliquer")
        self.btn_apply_rules.setProperty("class", "Secondary")
        self.btn_apply_rules.setToolTip("Appliquer les règles actives à toutes les opérations sans catégorie")
        self.btn_apply_rules.clicked.connect(self._apply_rules_to_uncategorized)
        toolbar.addWidget(self.btn_apply_rules)

        layout.addLayout(toolbar)

        # Ligne d'information sur les résultats
        info_row = QHBoxLayout()
        self.lbl_rules_count = QLabel("Chargement des règles...")
        self.lbl_rules_count.setStyleSheet("color: #94A3B8; font-size: 11px;")
        info_row.addWidget(self.lbl_rules_count)
        info_row.addStretch()
        layout.addLayout(info_row)

        # Tableau des règles
        self.table_rules = QTableWidget()
        self.table_rules.setColumnCount(6)
        self.table_rules.setHorizontalHeaderLabels([
            "Actif", "Mot-clé / Motif", "Type", "Catégorie associée", "Priorité", "Actions"
        ])
        r_hdr = self.table_rules.horizontalHeader()
        r_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_rules.setColumnWidth(0, 60)
        r_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        r_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_rules.setColumnWidth(2, 110)
        r_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table_rules.setColumnWidth(3, 240)
        r_hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_rules.setColumnWidth(4, 80)
        r_hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table_rules.setColumnWidth(5, 110)

        self.table_rules.verticalHeader().setVisible(False)
        self.table_rules.verticalHeader().setDefaultSectionSize(34)
        self.table_rules.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_rules.cellDoubleClicked.connect(self._on_rule_double_clicked)
        self.table_rules.itemChanged.connect(self._on_table_item_changed)

        layout.addWidget(self.table_rules, stretch=1)

        # -------------------------------------------------------------
        # Encart : Simulateur de libellé en direct (⚡ Forte valeur ajoutée)
        # -------------------------------------------------------------
        sim_card = QFrame()
        sim_card.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        sim_layout = QVBoxLayout(sim_card)
        sim_layout.setSpacing(8)

        sim_title_row = QHBoxLayout()
        sim_title = QLabel("⚡ <b>Simulateur de catégorisation en temps réel</b>")
        sim_title.setStyleSheet("color: #38BDF8; font-size: 13px;")
        sim_title_row.addWidget(sim_title)
        sim_title_row.addStretch()
        sim_layout.addLayout(sim_title_row)

        sim_input_row = QHBoxLayout()
        self.input_sim_label = QLineEdit()
        self.input_sim_label.setPlaceholderText(
            "Tapez ou collez un libellé bancaire réel (ex: PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146)..."
        )
        self.input_sim_label.textChanged.connect(lambda: self._sim_timer.start())
        sim_input_row.addWidget(self.input_sim_label, stretch=1)

        self.btn_clear_sim = QPushButton("Effacer")
        self.btn_clear_sim.setProperty("class", "Secondary")
        self.btn_clear_sim.clicked.connect(self.input_sim_label.clear)
        sim_input_row.addWidget(self.btn_clear_sim)
        sim_layout.addLayout(sim_input_row)

        self.lbl_sim_result = QLabel("Saisissez un libellé ci-dessus pour observer l'analyse du moteur.")
        self.lbl_sim_result.setWordWrap(True)
        self.lbl_sim_result.setStyleSheet("color: #94A3B8; font-size: 12px;")
        sim_layout.addWidget(self.lbl_sim_result)

        layout.addWidget(sim_card)
        return widget

    # =========================================================================
    # Rafraîchissement & Chargement des données
    # =========================================================================
    def refresh(self):
        """Recharge les données complètes depuis la base SQLite."""
        self._all_categories = self.category_repo.list_all()
        self._categories_by_id = {c.id: c for c in self._all_categories}
        self._all_rules = self.category_repo.list_rules(only_active=False)

        # Mettre à jour les badges d'en-tête
        active_rules_count = sum(1 for r in self._all_rules if r.is_active)
        self.lbl_stats_cats.setText(f"{len(self._all_categories)} catégories")
        self.lbl_stats_rules.setText(f"{active_rules_count} règles actives")

        # Rafraîchir les deux onglets
        self._refresh_categories_tree()
        self._refresh_rules_combos()
        self._apply_rules_filter()
        self._update_cat_action_buttons()

    def _refresh_categories_tree(self):
        """Construit l'arborescence hiérarchique des catégories."""
        self.tree_cats.clear()

        # Compter le nombre de transactions par catégorie en une seule requête SQL
        tx_counts = {}
        rows_tx = self.conn.execute(
            "SELECT category_id, COUNT(*) as cnt FROM transactions WHERE category_id IS NOT NULL GROUP BY category_id"
        ).fetchall()
        for r in rows_tx:
            tx_counts[r["category_id"]] = r["cnt"]

        # Compter le nombre de règles par catégorie
        rule_counts = {}
        rows_rules = self.conn.execute(
            "SELECT category_id, COUNT(*) as cnt FROM category_rules WHERE is_active = 1 GROUP BY category_id"
        ).fetchall()
        for r in rows_rules:
            rule_counts[r["category_id"]] = r["cnt"]

        # Organiser parents et enfants
        parents: list[Category] = [c for c in self._all_categories if c.parent_id is None]
        children_by_parent: dict[int, list[Category]] = {}
        for c in self._all_categories:
            if c.parent_id is not None:
                children_by_parent.setdefault(c.parent_id, []).append(c)

        for parent in parents:
            p_item = QTreeWidgetItem(self.tree_cats)
            p_icon = parent.icon or "📁"
            if os.path.exists(os.path.expanduser(p_icon)):
                p_item.setIcon(0, QIcon(os.path.expanduser(p_icon)))
                p_item.setText(0, parent.name)
            else:
                p_item.setText(0, f"{p_icon}  {parent.name}")
            p_item.setText(1, parent.type.label)
            p_item.setText(2, f"{tx_counts.get(parent.id, 0)} op.")
            p_item.setText(3, f"{rule_counts.get(parent.id, 0)} règles")
            p_item.setText(4, "●")
            if parent.color:
                p_item.setForeground(4, QColor(parent.color))
            p_item.setData(0, Qt.ItemDataRole.UserRole, parent.id)

            # Style gras pour les parents
            font = p_item.font(0)
            font.setBold(True)
            p_item.setFont(0, font)

            # Enfants
            subcats = children_by_parent.get(parent.id, [])
            for child in subcats:
                c_item = QTreeWidgetItem(p_item)
                c_icon = child.icon or "📄"
                if os.path.exists(os.path.expanduser(c_icon)):
                    c_item.setIcon(0, QIcon(os.path.expanduser(c_icon)))
                    c_item.setText(0, f"    {child.name}")
                else:
                    c_item.setText(0, f"    {c_icon}  {child.name}")
                c_item.setText(1, child.type.label)
                c_item.setText(2, f"{tx_counts.get(child.id, 0)} op.")
                c_item.setText(3, f"{rule_counts.get(child.id, 0)} règles")
                c_item.setText(4, "●")
                if child.color:
                    c_item.setForeground(4, QColor(child.color))
                c_item.setData(0, Qt.ItemDataRole.UserRole, child.id)

        self.tree_cats.expandAll()

    def _refresh_rules_combos(self):
        """Met à jour les sélecteurs de catégories pour les filtres de règles."""
        current_cat_data = self.combo_filter_rule_cat.currentData()
        self.combo_filter_rule_cat.blockSignals(True)
        self.combo_filter_rule_cat.clear()
        self.combo_filter_rule_cat.addItem("Toutes les catégories", None)

        for cat in self._all_categories:
            icon = cat.icon or "📁"
            indent = "    " if cat.parent_id is not None else ""
            self.combo_filter_rule_cat.addItem(f"{indent}{icon} {cat.name}", cat.id)

        if current_cat_data is not None:
            idx = self.combo_filter_rule_cat.findData(current_cat_data)
            if idx >= 0:
                self.combo_filter_rule_cat.setCurrentIndex(idx)
        self.combo_filter_rule_cat.blockSignals(False)

    # =========================================================================
    # Logique Catégories (Actions)
    # =========================================================================
    def _get_selected_category(self) -> Category | None:
        selected = self.tree_cats.selectedItems()
        if not selected:
            return None
        cat_id = selected[0].data(0, Qt.ItemDataRole.UserRole)
        return self._categories_by_id.get(cat_id)

    def _update_cat_action_buttons(self):
        has_sel = self._get_selected_category() is not None
        self.btn_edit_cat.setEnabled(has_sel)
        self.btn_delete_cat.setEnabled(has_sel)
        self.btn_add_subcat.setEnabled(has_sel)

    def _add_category_root(self):
        dialog = CategoryDialog(self._all_categories, parent=self)
        if dialog.exec():
            new_cat = dialog.get_category()
            self.category_repo.create(new_cat)
            self.refresh()
            self.category_changed.emit()

    def _add_subcategory(self):
        parent_cat = self._get_selected_category()
        parent_id = parent_cat.id if parent_cat else None
        dialog = CategoryDialog(self._all_categories, parent_id=parent_id, parent=self)
        if dialog.exec():
            new_cat = dialog.get_category()
            self.category_repo.create(new_cat)
            self.refresh()
            self.category_changed.emit()

    def _edit_selected_category(self):
        cat = self._get_selected_category()
        if not cat:
            return
        dialog = CategoryDialog(self._all_categories, category=cat, parent=self)
        if dialog.exec():
            updated_cat = dialog.get_category()
            self.category_repo.update(updated_cat)
            self.refresh()
            self.category_changed.emit()

    def _on_tree_item_double_clicked(self, item: QTreeWidgetItem, column: int):
        self._edit_selected_category()

    def _show_tree_context_menu(self, pos):
        item = self.tree_cats.itemAt(pos)
        menu = QMenu(self)
        if item:
            menu.addAction("✏️ Modifier la catégorie", self._edit_selected_category)
            menu.addAction("+ Ajouter une sous-catégorie", self._add_subcategory)
            menu.addSeparator()
            menu.addAction("🗑️ Supprimer la catégorie", self._delete_selected_category)
        else:
            menu.addAction("+ Nouvelle catégorie principale", self._add_category_root)
        menu.exec(self.tree_cats.viewport().mapToGlobal(pos))

    def _delete_selected_category(self):
        cat = self._get_selected_category()
        if not cat or cat.id is None:
            return

        tx_count = self.category_repo.count_transactions(cat.id)
        rule_count = self.category_repo.count_rules(cat.id)
        child_count = self.category_repo.count_children(cat.id)

        other_cats = [c for c in self._all_categories if c.id != cat.id]
        dialog = CategoryDeleteDialog(
            cat, other_cats, tx_count, rule_count, child_count, parent=self
        )
        if dialog.exec():
            reassign_to_id = dialog.get_reassign_target_id()
            self.category_repo.delete(cat.id, reassign_to_id=reassign_to_id)
            self.refresh()
            self.category_changed.emit()

    def _filter_categories_tree(self):
        query = self.input_search_cats.text().strip().lower()
        selected_type = self.combo_type_filter.currentData()

        for i in range(self.tree_cats.topLevelItemCount()):
            parent_item = self.tree_cats.topLevelItem(i)
            p_cat = self._categories_by_id.get(parent_item.data(0, Qt.ItemDataRole.UserRole))

            parent_matches = True
            if query and query not in parent_item.text(0).lower():
                parent_matches = False
            if selected_type is not None and p_cat and p_cat.type != selected_type:
                parent_matches = False

            any_child_matches = False
            for j in range(parent_item.childCount()):
                child_item = parent_item.child(j)
                c_cat = self._categories_by_id.get(child_item.data(0, Qt.ItemDataRole.UserRole))

                c_matches = True
                if query and query not in child_item.text(0).lower():
                    c_matches = False
                if selected_type is not None and c_cat and c_cat.type != selected_type:
                    c_matches = False

                child_item.setHidden(not c_matches)
                if c_matches:
                    any_child_matches = True

            parent_item.setHidden(not (parent_matches or any_child_matches))
            if any_child_matches:
                parent_item.setExpanded(True)

    # =========================================================================
    # Logique Règles (Filtrage, Tableau, Actions)
    # =========================================================================
    def _on_rules_filter_changed(self):
        self._filter_timer.start()

    def _apply_rules_filter(self):
        query = self.input_search_rules.text().strip().upper()
        selected_cat_id = self.combo_filter_rule_cat.currentData()
        selected_type = self.combo_filter_rule_type.currentData()
        selected_status = self.combo_filter_rule_status.currentData()

        filtered: list[CategoryRule] = []
        for r in self._all_rules:
            if query and query not in r.pattern.upper():
                cat = self._categories_by_id.get(r.category_id)
                if not (cat and query in cat.name.upper()):
                    continue
            if selected_cat_id is not None and r.category_id != selected_cat_id:
                continue
            if selected_type is not None and r.match_type != selected_type:
                continue
            if selected_status is not None and r.is_active != selected_status:
                continue
            filtered.append(r)

        self._populate_rules_table(filtered)

    def _populate_rules_table(self, rules: list[CategoryRule]):
        self.table_rules.blockSignals(True)
        self.table_rules.setRowCount(len(rules))
        self.lbl_rules_count.setText(f"Affichage de {len(rules)} règle(s) sur {len(self._all_rules)}")

        for row, rule in enumerate(rules):
            cat = self._categories_by_id.get(rule.category_id)

            # Col 0: Actif (case à cocher interactive)
            item_active = QTableWidgetItem()
            item_active.setCheckState(Qt.CheckState.Checked if rule.is_active else Qt.CheckState.Unchecked)
            item_active.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_active.setData(Qt.ItemDataRole.UserRole, rule.id)
            self.table_rules.setItem(row, 0, item_active)

            # Col 1: Motif
            item_pat = QTableWidgetItem(rule.pattern)
            item_pat.setData(Qt.ItemDataRole.UserRole, rule.id)
            if not rule.is_active:
                item_pat.setForeground(QColor("#64748B"))
            self.table_rules.setItem(row, 1, item_pat)

            # Col 2: Type
            item_type = QTableWidgetItem(rule.match_type.value)
            item_type.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if rule.match_type == MatchType.CONTAINS:
                item_type.setForeground(QColor("#38BDF8"))
            elif rule.match_type == MatchType.EXACT:
                item_type.setForeground(QColor("#A855F7"))
            else:
                item_type.setForeground(QColor("#F59E0B"))
            self.table_rules.setItem(row, 2, item_type)

            # Col 3: Catégorie
            cat_name = f"{cat.icon or '📁'} {cat.name}" if cat else f"Catégorie #{rule.category_id}"
            item_cat = QTableWidgetItem(cat_name)
            if cat and cat.icon and os.path.exists(os.path.expanduser(cat.icon)):
                item_cat.setIcon(QIcon(os.path.expanduser(cat.icon)))
                item_cat.setText(cat.name)
            if cat and cat.color:
                item_cat.setForeground(QColor(cat.color))
            self.table_rules.setItem(row, 3, item_cat)

            # Col 4: Priorité
            item_prio = QTableWidgetItem(str(rule.priority))
            item_prio.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_rules.setItem(row, 4, item_prio)

            # Col 5: Actions (✏️ 🗑️)
            action_widget = QWidget()
            act_layout = QHBoxLayout(action_widget)
            act_layout.setContentsMargins(4, 2, 4, 2)
            act_layout.setSpacing(4)

            btn_edit = QPushButton("✏️")
            btn_edit.setFixedSize(26, 26)
            btn_edit.setToolTip("Modifier cette règle")
            btn_edit.setProperty("class", "Secondary")
            btn_edit.clicked.connect(lambda _, r_id=rule.id: self._edit_rule_by_id(r_id))
            act_layout.addWidget(btn_edit)

            btn_del = QPushButton("🗑️")
            btn_del.setFixedSize(26, 26)
            btn_del.setToolTip("Supprimer cette règle")
            btn_del.setStyleSheet("""
                QPushButton {
                    background-color: #3F1D1D;
                    color: #FCA5A5;
                    border: 1px solid #7F1D1D;
                    border-radius: 4px;
                    padding: 0;
                }
                QPushButton:hover {
                    background-color: #EF4444;
                    color: white;
                }
            """)
            btn_del.clicked.connect(lambda _, r_id=rule.id: self._delete_rule_by_id(r_id))
            act_layout.addWidget(btn_del)

            self.table_rules.setCellWidget(row, 5, action_widget)

        self.table_rules.blockSignals(False)

    def _on_table_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            rule_id = item.data(Qt.ItemDataRole.UserRole)
            if rule_id is not None:
                is_active = (item.checkState() == Qt.CheckState.Checked)
                self.category_repo.toggle_rule_active(rule_id, is_active)
                # Mettre à jour en mémoire sans tout recharger
                for r in self._all_rules:
                    if r.id == rule_id:
                        r.is_active = is_active
                        break
                active_rules_count = sum(1 for r in self._all_rules if r.is_active)
                self.lbl_stats_rules.setText(f"{active_rules_count} règles actives")
                self.rules_changed.emit()

    def _add_rule(self):
        default_pat = self.input_sim_label.text().strip()
        dialog = RuleEditDialog(
            self._all_categories, default_pattern=default_pat, parent=self
        )
        if dialog.exec():
            new_rule = dialog.get_rule()
            self.category_repo.add_rule(new_rule)
            self.refresh()
            self.rules_changed.emit()

    def _edit_rule_by_id(self, rule_id: int):
        rule = self.category_repo.get_rule_by_id(rule_id)
        if not rule:
            return
        dialog = RuleEditDialog(self._all_categories, rule=rule, parent=self)
        if dialog.exec():
            updated = dialog.get_rule()
            self.category_repo.update_rule(updated)
            self.refresh()
            self.rules_changed.emit()

    def _on_rule_double_clicked(self, row: int, col: int):
        item = self.table_rules.item(row, 1)
        if item:
            rule_id = item.data(Qt.ItemDataRole.UserRole)
            if rule_id is not None:
                self._edit_rule_by_id(rule_id)

    def _delete_rule_by_id(self, rule_id: int):
        reply = QMessageBox.question(
            self,
            "Supprimer la règle",
            "Voulez-vous vraiment supprimer cette règle de catégorisation ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.category_repo.delete_rule(rule_id)
            self.refresh()
            self.rules_changed.emit()

    def _load_default_rules(self):
        reply = QMessageBox.question(
            self,
            "Recharger les règles standard",
            "Cette opération va insérer l'ensemble des ~400 règles prédéfinies pour les enseignes françaises.\n"
            "Les règles existantes ne seront pas écrasées.\n\nContinuer ?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self.cat_service.load_default_rules()
            QMessageBox.information(
                self,
                "Règles chargées",
                f"{count} nouvelle(s) règle(s) standard ont été ajoutées avec succès !",
            )
            self.refresh()
            self.rules_changed.emit()

    def _apply_rules_to_uncategorized(self):
        count = self.cat_service.auto_categorize_uncategorized()
        if count > 0:
            QMessageBox.information(
                self,
                "Opérations catégorisées",
                f"✅ {count} opération(s) en attente ont été automatiquement catégorisées !",
            )
            self.refresh()
            self.category_changed.emit()
        else:
            QMessageBox.information(
                self,
                "Opérations à jour",
                "Toutes vos opérations sont déjà catégorisées ou aucune règle active ne correspond.",
            )

    def closeEvent(self, event):
        self._filter_timer.stop()
        self._sim_timer.stop()
        super().closeEvent(event)

    # =========================================================================
    # Simulateur de libellé en temps réel
    # =========================================================================
    def _run_live_simulation(self):
        if not self.isVisible():
            return
        raw_text = self.input_sim_label.text().strip()
        if not raw_text:
            self.lbl_sim_result.setText("Saisissez un libellé ci-dessus pour observer l'analyse du moteur.")
            self.lbl_sim_result.setStyleSheet("color: #94A3B8; font-size: 12px;")
            return

        try:
            res = self.cat_service.simulate_label(raw_text)
        except Exception:
            return
        primary_cat: Category | None = res.get("primary_category")
        primary_rule: CategoryRule | None = res.get("primary_rule")
        confidence = res.get("confidence", 0.0)
        explanation = res.get("explanation", "")
        cleaned_m = res.get("cleaned_merchant", "")
        all_matches = res.get("all_matches", [])

        if primary_cat:
            icon = html.escape(str(primary_cat.icon or "📁"))
            safe_cat_name = html.escape(str(primary_cat.name))
            safe_explanation = html.escape(str(explanation))
            safe_cleaned_m = html.escape(str(cleaned_m)) if cleaned_m else ""
            rule_info = (
                f"Règle #{primary_rule.id} ({html.escape(primary_rule.match_type.value)}: "
                f"'{html.escape(primary_rule.pattern)}', Priorité {primary_rule.priority})"
                if primary_rule
                else "Bénéficiaire mémorisé"
            )

            extra_matches = ""
            if len(all_matches) > 1:
                extra_matches = f"<br><span style='color: #94A3B8;'>ℹ️ {len(all_matches) - 1} autre(s) règle(s) correspondent avec une priorité inférieure.</span>"

            merchant_info = f" • Marchand extrait : <b>{safe_cleaned_m}</b>" if safe_cleaned_m else ""

            result_html = f"""
                <div style='line-height: 1.5;'>
                    👉 Résultat : <span style='background-color: #065F46; color: #6EE7B7; font-weight: bold; padding: 2px 8px; border-radius: 4px;'>{icon} {safe_cat_name}</span>
                    <span style='color: #E2E8F0; margin-left: 8px;'>({safe_explanation}{merchant_info})</span><br>
                    <span style='color: #38BDF8;'>⚡ {rule_info}</span> • <span style='color: #10B981;'>Confiance : {int(confidence * 100)}%</span>
                    {extra_matches}
                </div>
            """
            self.lbl_sim_result.setText(result_html)
            self.lbl_sim_result.setStyleSheet("font-size: 12px;")
        else:
            safe_cleaned_m = html.escape(str(cleaned_m)) if cleaned_m else ""
            merchant_info = f" (Marchand extrait : '{safe_cleaned_m}')" if safe_cleaned_m else ""
            self.lbl_sim_result.setText(
                f"⚠️ <b>Aucune règle ne correspond à ce libellé{merchant_info}.</b><br>"
                f"<span style='color: #94A3B8;'>Cliquez sur <b>'+ Ajouter une règle'</b> pour associer automatiquement ce marchand.</span>"
            )
            self.lbl_sim_result.setStyleSheet("color: #FBBF24; font-size: 12px;")
