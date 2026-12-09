"""Widget Sélecteur Rapide de Catégorie (Quick Category Picker).

Offre une expérience fluide et ultra-rapide (zero-friction) :
- Recherche instantanée au clavier
- Accès en 1 clic aux catégories récentes / fréquentes (chips)
- Navigation clavier intégrale (Flèches, Entrée pour valider, Échap pour fermer)
"""
from __future__ import annotations

from collections.abc import Sequence
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mageco.models.category import Category, CategoryType
from mageco.services.categorization_service import strip_accents


class QuickCategoryPickerDialog(QDialog):
    """Dialogue modal rapide avec recherche instantanée et favoris."""

    category_selected = Signal(object)

    def __init__(
        self,
        categories: Sequence[Category],
        current_cat_id: int | None = None,
        frequent_cat_ids: Sequence[int] | None = None,
        title_hint: str = "Attribuer une catégorie",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Attribuer une catégorie")
        self.setMinimumWidth(420)
        self.setMinimumHeight(460)
        self.setModal(True)

        self.categories = list(categories)
        self.cat_by_id = {c.id: c for c in self.categories if c.id is not None}
        self.current_cat_id = current_cat_id
        self.selected_category_id: int | None = current_cat_id

        # Mapping parents
        self.parents_by_id = {c.id: c.name for c in self.categories if c.id is not None and c.parent_id is None}

        self._init_ui(title_hint, frequent_cat_ids or [])
        self._populate_list("")

    def _init_ui(self, title_hint: str, frequent_cat_ids: Sequence[int]):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # En-tête
        header_lbl = QLabel(title_hint)
        header_lbl.setStyleSheet("font-size: 13.5pt; font-weight: 700; color: #38BDF8;")
        layout.addWidget(header_lbl)

        # Barre de recherche instantanée
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 Tapez pour chercher (ex: courses, resto, salaire)...")
        self.search_edit.setStyleSheet("""
            QLineEdit {
                background-color: #0F172A;
                color: #FFFFFF;
                border: 1.5px solid #38BDF8;
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 10pt;
            }
            QLineEdit:focus {
                border-color: #60A5FA;
                background-color: #1E293B;
            }
        """)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        layout.addWidget(self.search_edit)

        # Section Favoris / Récents (Chips en 1 clic)
        valid_frequent = [cid for cid in frequent_cat_ids if cid in self.cat_by_id]
        if not valid_frequent:
            # Sélection par défaut des catégories les plus populaires
            default_popular = ["Supermarché", "Restaurants & Cafés", "Carburant", "Téléphone & Internet", "Salaire & Rémunération"]
            valid_frequent = [c.id for c in self.categories if c.name in default_popular and c.id is not None][:4]

        if valid_frequent:
            frequent_container = QWidget()
            freq_layout = QVBoxLayout(frequent_container)
            freq_layout.setContentsMargins(0, 0, 0, 0)
            freq_layout.setSpacing(6)

            freq_title = QLabel("⚡ Récents & Fréquents :")
            freq_title.setStyleSheet("font-size: 8.5pt; font-weight: 600; color: #94A3B8; text-transform: uppercase;")
            freq_layout.addWidget(freq_title)

            chips_row = QHBoxLayout()
            chips_row.setSpacing(6)
            for cid in valid_frequent[:4]:
                cat = self.cat_by_id.get(cid)
                if not cat:
                    continue
                icon = cat.icon or "📁"
                btn = QPushButton(f"{icon} {cat.name}")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: #1E293B;
                        color: #E2E8F0;
                        border: 1px solid #334155;
                        border-radius: 14px;
                        padding: 4px 10px;
                        font-size: 9pt;
                        font-weight: 600;
                    }
                    QPushButton:hover {
                        background-color: #0284C7;
                        color: #FFFFFF;
                        border-color: #38BDF8;
                    }
                """)
                btn.clicked.connect(lambda checked=False, target_id=cid: self._select_and_accept(target_id))
                chips_row.addWidget(btn)
            chips_row.addStretch()
            freq_layout.addLayout(chips_row)
            layout.addWidget(frequent_container)

        # Liste filtrable
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #0F172A;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 4px;
                font-size: 9.5pt;
                color: #F8FAFC;
            }
            QListWidget::item {
                padding: 8px 10px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:hover {
                background-color: #1E293B;
                color: #FFFFFF;
            }
            QListWidget::item:selected {
                background-color: #0284C7;
                color: #FFFFFF;
                font-weight: 600;
            }
        """)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget, stretch=1)

        # Boutons d'action
        btns_layout = QHBoxLayout()
        self.btn_clear = QPushButton("Aucune catégorie")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #94A3B8;
                border: 1px dashed #475569;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 9pt;
            }
            QPushButton:hover {
                color: #F87171;
                border-color: #EF4444;
            }
        """)
        self.btn_clear.clicked.connect(lambda: self._select_and_accept(None))
        btns_layout.addWidget(self.btn_clear)

        btns_layout.addStretch()

        self.btn_cancel = QPushButton("Annuler")
        self.btn_cancel.setProperty("class", "Secondary")
        self.btn_cancel.clicked.connect(self.reject)
        btns_layout.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton("✔ Valider")
        self.btn_ok.setProperty("class", "Primary")
        self.btn_ok.setStyleSheet("background-color: #0284C7; color: #FFFFFF; font-weight: 700; border-radius: 6px; padding: 6px 16px;")
        self.btn_ok.clicked.connect(self._on_ok_clicked)
        btns_layout.addWidget(self.btn_ok)

        layout.addLayout(btns_layout)

    def _populate_list(self, filter_text: str):
        self.list_widget.clear()
        query_norm = strip_accents(filter_text.strip().upper())

        # Option "Aucune catégorie" disponible dès l'ouverture ou lors d'une recherche adéquate
        none_label = "🚫 — Aucune catégorie —"
        norm_none = "AUCUNE SANS SUPPRIMER VIDE RESET AUCUN"
        if not query_norm or any(token in norm_none for token in query_norm.split()):
            item_none = QListWidgetItem(none_label)
            item_none.setData(Qt.ItemDataRole.UserRole, None)
            item_none.setForeground(QColor("#94A3B8"))
            if self.current_cat_id is None:
                item_none.setSelected(True)
            self.list_widget.addItem(item_none)

        for cat in self.categories:
            if cat.id is None:
                continue

            full_label = cat.name
            parent_name = self.parents_by_id.get(cat.parent_id) if cat.parent_id else None
            if parent_name:
                display_text = f"{cat.icon or '📁'} {parent_name} › {cat.name}"
            else:
                display_text = f"{cat.icon or '📁'} {cat.name}"

            if cat.type == CategoryType.INCOME:
                display_text += "  [Revenu]"
            elif cat.type == CategoryType.TRANSFER:
                display_text += "  [Transfert]"

            norm_name = strip_accents(full_label.upper())
            norm_parent = strip_accents(parent_name.upper()) if parent_name else ""

            if not query_norm or query_norm in norm_name or query_norm in norm_parent:
                item = QListWidgetItem(display_text)
                item.setData(Qt.ItemDataRole.UserRole, cat.id)
                if cat.id == self.current_cat_id:
                    item.setSelected(True)
                self.list_widget.addItem(item)

        if self.list_widget.count() > 0 and not self.list_widget.selectedItems():
            self.list_widget.setCurrentRow(0)

    def _on_search_text_changed(self, text: str):
        self._populate_list(text)

    def _select_and_accept(self, cat_id: int | None):
        self.selected_category_id = cat_id
        self.category_selected.emit(cat_id)
        self.accept()

    def _on_item_double_clicked(self, item: QListWidgetItem):
        cat_id = item.data(Qt.ItemDataRole.UserRole)
        self._select_and_accept(cat_id)

    def _on_ok_clicked(self):
        cur = self.list_widget.currentItem()
        if cur:
            cat_id = cur.data(Qt.ItemDataRole.UserRole)
            self._select_and_accept(cat_id)
        else:
            self.accept()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.list_widget.setFocus()
            self.list_widget.keyPressEvent(event)
            return
        elif event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            self._on_ok_clicked()
            return
        super().keyPressEvent(event)

    def get_selected_category_id(self) -> int | None:
        return self.selected_category_id
