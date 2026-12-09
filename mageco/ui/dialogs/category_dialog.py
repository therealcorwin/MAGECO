"""Dialogues de création, édition et suppression sécurisée des catégories."""
from __future__ import annotations

import html
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from mageco.models.category import Category, CategoryType

POPULAR_EMOJIS = [
    "🛒", "🍽️", "🥖", "🍕", "🚗", "⛽", "🚆", "🏠",
    "⚡", "💧", "💊", "🏥", "💼", "💰", "🎓", "🎮",
    "🎁", "✈️", "👔", "🛡️", "📱", "📦", "🏦", "🐾",
]


class CategoryDialog(QDialog):
    """Dialogue de création ou d'édition d'une catégorie."""

    def __init__(
        self,
        all_categories: list[Category],
        category: Category | None = None,
        parent_id: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.category = category
        self.all_categories = all_categories
        self.default_parent_id = parent_id
        default_parent = next((c for c in all_categories if c.id == parent_id), None) if parent_id is not None else None
        self._default_icon = (
            category.icon
            if category and category.icon
            else (default_parent.icon if default_parent and default_parent.icon else "📁")
        )
        self._current_color = (
            category.color
            if category and category.color
            else (default_parent.color if default_parent and default_parent.color else "#3B82F6")
        )

        is_edit = category is not None
        title = f"Modifier la catégorie : {category.name}" if is_edit else "Nouvelle catégorie"
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.resize(520, 480)

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)

        # 1. Nom de la catégorie
        lbl_name = QLabel("<b>Nom de la catégorie :</b>")
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("ex: Supermarché & Épicerie...")
        if self.category:
            self.name_input.setText(self.category.name)
        layout.addWidget(lbl_name)
        layout.addWidget(self.name_input)

        # 2. Type et Parent
        row_type_parent = QHBoxLayout()
        row_type_parent.setSpacing(14)

        vbox_type = QVBoxLayout()
        vbox_type.addWidget(QLabel("<b>Type :</b>"))
        self.type_combo = QComboBox()
        for t in CategoryType:
            self.type_combo.addItem(t.label, t)
        if self.category:
            idx = self.type_combo.findData(self.category.type)
            if idx >= 0:
                self.type_combo.setCurrentIndex(idx)
        vbox_type.addWidget(self.type_combo)
        row_type_parent.addLayout(vbox_type, stretch=1)

        vbox_parent = QVBoxLayout()
        vbox_parent.addWidget(QLabel("<b>Catégorie parente :</b>"))
        self.parent_combo = QComboBox()
        self.parent_combo.addItem("📁 (Catégorie principale / racine)", None)

        # Exclure la catégorie elle-même si on est en édition pour éviter les cycles
        current_id = self.category.id if self.category else None
        target_parent = self.category.parent_id if self.category else self.default_parent_id

        for cat in self.all_categories:
            if current_id is not None and cat.id == current_id:
                continue
            # N'autoriser comme parent que les catégories racines (parent_id is None)
            if cat.parent_id is None:
                icon = cat.icon or "📁"
                self.parent_combo.addItem(f"{icon} {cat.name}", cat.id)

        if target_parent is not None:
            idx = self.parent_combo.findData(target_parent)
            if idx >= 0:
                self.parent_combo.setCurrentIndex(idx)

        vbox_parent.addWidget(self.parent_combo)
        row_type_parent.addLayout(vbox_parent, stretch=1)

        layout.addLayout(row_type_parent)

        # 3. Icône / Emoji
        lbl_icon = QLabel("<b>Icône / Illustration :</b>")
        layout.addWidget(lbl_icon)

        icon_row = QHBoxLayout()
        icon_row.setSpacing(10)

        # Aperçu grand format de l'icône choisie
        self.lbl_icon_preview = QLabel()
        self.lbl_icon_preview.setFixedSize(48, 48)
        self.lbl_icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_icon_preview.setStyleSheet("""
            QLabel {
                background-color: #1E293B;
                border: 2px solid #334155;
                border-radius: 8px;
                font-size: 26px;
            }
        """)
        icon_row.addWidget(self.lbl_icon_preview)

        # Champ texte de la valeur icône
        self.icon_input = QLineEdit()
        self.icon_input.setPlaceholderText("Emoji ou chemin d'icône...")
        self.icon_input.setText(self._default_icon)
        self.icon_input.textChanged.connect(self._update_icon_preview)
        icon_row.addWidget(self.icon_input, stretch=1)

        # Bouton Sélecteur d'icônes avec catalogue et animations
        self.btn_browse_icons = QPushButton("✨ Bibliothèque d'icônes & Flaticon...")
        self.btn_browse_icons.setStyleSheet("""
            QPushButton {
                background-color: #0284C7;
                color: white;
                font-weight: 600;
                padding: 7px 12px;
                border-radius: 6px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #0369A1;
            }
        """)
        self.btn_browse_icons.clicked.connect(self._open_icon_picker)
        icon_row.addWidget(self.btn_browse_icons)

        layout.addLayout(icon_row)

        # Grille de sélection rapide d'émojis
        emoji_grid = QGridLayout()
        emoji_grid.setSpacing(4)
        for i, emo in enumerate(POPULAR_EMOJIS):
            btn = QPushButton(emo)
            btn.setFixedSize(30, 30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #23232C;
                    border: 1px solid #2E2E3D;
                    border-radius: 4px;
                    font-size: 14px;
                    padding: 0;
                }
                QPushButton:hover {
                    background-color: #38BDF8;
                }
            """)
            btn.clicked.connect(lambda _, e=emo: self.icon_input.setText(e))
            emoji_grid.addWidget(btn, i // 8, i % 8)

        layout.addLayout(emoji_grid)
        self._update_icon_preview()

        # 4. Couleur et Ordre
        row_color_order = QHBoxLayout()
        row_color_order.setSpacing(14)

        vbox_color = QVBoxLayout()
        vbox_color.addWidget(QLabel("<b>Couleur :</b>"))
        self.btn_color = QPushButton()
        self.btn_color.setFixedHeight(34)
        self.btn_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_color_btn()
        self.btn_color.clicked.connect(self._pick_color)
        vbox_color.addWidget(self.btn_color)
        row_color_order.addLayout(vbox_color, stretch=1)

        vbox_order = QVBoxLayout()
        vbox_order.addWidget(QLabel("<b>Ordre d'affichage :</b>"))
        self.spin_order = QSpinBox()
        self.spin_order.setRange(0, 999)
        self.spin_order.setValue(self.category.sort_order if self.category else 0)
        vbox_order.addWidget(self.spin_order)
        row_color_order.addLayout(vbox_order, stretch=1)

        layout.addLayout(row_color_order)

        layout.addStretch()

        # 5. Boutons Enregistrer / Annuler
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        btn_box.button(QDialogButtonBox.StandardButton.Save).setStyleSheet(
            "background-color: #3B82F6; color: white; padding: 6px 16px; font-weight: bold;"
        )
        btn_box.accepted.connect(self._validate_and_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _update_color_btn(self):
        self.btn_color.setText(f"  {self._current_color}  ")
        self.btn_color.setStyleSheet(f"""
            QPushButton {{
                background-color: {self._current_color};
                color: #FFFFFF;
                font-weight: bold;
                border: 1px solid rgba(255,255,255,0.3);
                border-radius: 6px;
            }}
            QPushButton:hover {{
                border: 2px solid #FFFFFF;
            }}
        """)

    def _update_icon_preview(self):
        val = self.icon_input.text().strip()
        if not val:
            self.lbl_icon_preview.setPixmap(QPixmap())
            self.lbl_icon_preview.setText("📁")
            return

        exp_path = os.path.expanduser(val)
        if os.path.exists(exp_path) and os.path.isfile(exp_path):
            pix = QPixmap(exp_path).scaled(
                36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self.lbl_icon_preview.setPixmap(pix)
            self.lbl_icon_preview.setText("")
        else:
            self.lbl_icon_preview.setPixmap(QPixmap())
            self.lbl_icon_preview.setText(val)

    def _open_icon_picker(self):
        from mageco.ui.widgets.icon_picker import IconPickerDialog

        dialog = IconPickerDialog(self.icon_input.text().strip(), parent=self)
        if dialog.exec():
            self.icon_input.setText(dialog.selected_icon)
            self._update_icon_preview()

    def _pick_color(self):
        initial = QColor(self._current_color)
        color = QColorDialog.getColor(initial, self, "Choisir une couleur")
        if color.isValid():
            self._current_color = color.name()
            self._update_color_btn()

    def _validate_and_accept(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Nom requis", "Veuillez saisir un nom pour la catégorie.")
            self.name_input.setFocus()
            return
        self.accept()

    def get_category(self) -> Category:
        """Retourne l'objet Category configuré."""
        cat_id = self.category.id if self.category else None
        return Category(
            id=cat_id,
            name=self.name_input.text().strip(),
            type=self.type_combo.currentData(),
            parent_id=self.parent_combo.currentData(),
            icon=self.icon_input.text().strip() or "📁",
            color=self._current_color,
            sort_order=self.spin_order.value(),
        )


class CategoryDeleteDialog(QDialog):
    """
    Dialogue de suppression sécurisée d'une catégorie :
    Avertit si des transactions, règles ou sous-catégories sont associées,
    et propose la réaffectation vers une autre catégorie.
    """

    def __init__(
        self,
        category: Category,
        other_categories: list[Category],
        tx_count: int,
        rule_count: int,
        child_count: int,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.category = category
        self.other_categories = other_categories
        self.tx_count = tx_count
        self.rule_count = rule_count
        self.child_count = child_count

        self.setWindowTitle(f"Supprimer la catégorie : {category.name}")
        self.setMinimumWidth(460)
        self.resize(500, 360)

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)

        has_dependencies = (self.tx_count > 0 or self.rule_count > 0 or self.child_count > 0)

        if not has_dependencies:
            # Cas simple : aucun élément associé
            icon_lbl = QLabel("🗑️")
            icon_lbl.setStyleSheet("font-size: 32px;")
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(icon_lbl)

            safe_icon = html.escape(str(self.category.icon or "📁"))
            safe_name = html.escape(str(self.category.name))
            msg = QLabel(
                f"Voulez-vous vraiment supprimer définitivement la catégorie "
                f"<b>{safe_icon} {safe_name}</b> ?<br><br>"
                f"Aucune transaction ni règle n'est actuellement liée à cette catégorie."
            )
            msg.setWordWrap(True)
            msg.setStyleSheet("font-size: 13px; line-height: 1.4;")
            layout.addWidget(msg)
            layout.addStretch()

            self.radio_reassign = None
            self.combo_target = None
        else:
            # Cas avec dépendances : avertissement et réaffectation
            warn_card = QFrame()
            warn_card.setStyleSheet("""
                QFrame {
                    background-color: #2D2012;
                    border: 1px solid #D97706;
                    border-radius: 8px;
                    padding: 12px;
                }
            """)
            warn_layout = QVBoxLayout(warn_card)
            warn_layout.setSpacing(6)

            title_warn = QLabel("⚠️ <b>Attention : Dépendances détectées</b>")
            title_warn.setStyleSheet("color: #FBBF24; font-size: 14px;")
            warn_layout.addWidget(title_warn)

            details = []
            if self.tx_count > 0:
                details.append(f"• <b>{self.tx_count}</b> transaction(s)")
            if self.rule_count > 0:
                details.append(f"• <b>{self.rule_count}</b> règle(s) automatique(s)")
            if self.child_count > 0:
                details.append(f"• <b>{self.child_count}</b> sous-catégorie(s)")

            safe_name = html.escape(str(self.category.name))
            desc = QLabel(
                f"La catégorie <b>{safe_name}</b> est actuellement utilisée par :<br>"
                + "<br>".join(details)
            )
            desc.setStyleSheet("color: #F3F4F6; font-size: 12px;")
            desc.setWordWrap(True)
            warn_layout.addWidget(desc)
            layout.addWidget(warn_card)

            lbl_choice = QLabel("<b>Que souhaitez-vous faire des éléments existants ?</b>")
            layout.addWidget(lbl_choice)

            self.btn_group = QButtonGroup(self)

            # Option 1 : Réaffecter
            self.radio_reassign = QRadioButton("Transférer toutes les transactions et règles vers :")
            self.radio_reassign.setChecked(True)
            self.btn_group.addButton(self.radio_reassign)
            layout.addWidget(self.radio_reassign)

            self.combo_target = QComboBox()
            for cat in self.other_categories:
                if cat.id != self.category.id:
                    icon = cat.icon or "📁"
                    self.combo_target.addItem(f"{icon} {cat.name}", cat.id)

            self.radio_reassign.toggled.connect(self.combo_target.setEnabled)
            layout.addWidget(self.combo_target)

            # Option 2 : Détacher
            self.radio_detach = QRadioButton("Détacher les transactions (sans catégorie) et supprimer les règles")
            self.btn_group.addButton(self.radio_detach)
            layout.addWidget(self.radio_detach)

            layout.addStretch()

        # Boutons d'action
        btn_box = QDialogButtonBox()
        btn_delete = QPushButton("🗑️ Supprimer la catégorie")
        btn_delete.setStyleSheet("background-color: #EF4444; color: white; font-weight: bold; padding: 6px 14px;")
        btn_cancel = QPushButton("Annuler")

        btn_box.addButton(btn_delete, QDialogButtonBox.ButtonRole.AcceptRole)
        btn_box.addButton(btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)

        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def get_reassign_target_id(self) -> int | None:
        """Retourne l'id de la catégorie de réaffectation, ou None si détachement."""
        if self.radio_reassign is not None and self.radio_reassign.isChecked():
            return self.combo_target.currentData()
        return None
