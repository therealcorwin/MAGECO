"""Dialogue et widgets de sélection d'icônes avec micro-animations et support Flaticon/Lordicon."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mageco.utils.icon_manager import (
    import_custom_icon,
    list_imported_icons,
    search_icons,
)


class AnimatedIconButton(QPushButton):
    """Bouton d'icône avec micro-animation interactive au survol."""

    hovered = Signal(str, str)  # (icon_repr, name)

    def __init__(self, icon_data: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.icon_data = icon_data
        self.icon_repr = icon_data["icon"]
        self.icon_name = icon_data["name"]

        self.setFixedSize(46, 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{self.icon_name} ({icon_data.get('group', '')})")

        self._is_file = icon_data.get("is_file", False) or os.path.exists(os.path.expanduser(self.icon_repr))
        if self._is_file:
            self.setIcon(QIcon(os.path.expanduser(self.icon_repr)))
            self.setIconSize(QSize(30, 30))
        else:
            self.setText(self.icon_repr)
            self.setStyleSheet("font-size: 22px;")

        self._set_normal_style()

    def _set_normal_style(self):
        self.setStyleSheet("""
            AnimatedIconButton {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 8px;
                font-size: 22px;
                padding: 0;
            }
            AnimatedIconButton:hover {
                background-color: #2D3748;
                border: 2px solid #38BDF8;
            }
        """)

    def enterEvent(self, event):
        self.hovered.emit(self.icon_repr, self.icon_name)
        super().enterEvent(event)


class IconPickerDialog(QDialog):
    """Dialogue modal de sélection d'icônes avec catalogue, recherche et import Flaticon."""

    def __init__(self, current_icon: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.selected_icon: str = current_icon or "📁"
        self._buttons: list[AnimatedIconButton] = []

        self.setWindowTitle("Sélecteur d'icônes — MAGECO")
        self.setMinimumWidth(680)
        self.setMinimumHeight(520)
        self.resize(720, 560)

        self._init_ui()
        self._populate_icons()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # 1. En-tête avec barre de recherche et bouton d'import Flaticon
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        self.input_search = QLineEdit()
        self.input_search.setPlaceholderText("🔍 Rechercher une icône (ex: pain, essence, docteur, sport, train...)...")
        self.input_search.setStyleSheet("padding: 8px 12px; font-size: 13px;")
        self.input_search.textChanged.connect(self._on_search_changed)
        top_bar.addWidget(self.input_search, stretch=1)

        self.btn_import_flaticon = QPushButton("📥 Importer fichier (Flaticon / Lordicon)")
        self.btn_import_flaticon.setStyleSheet("""
            QPushButton {
                background-color: #0284C7;
                color: white;
                font-weight: 600;
                padding: 8px 14px;
                border-radius: 6px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #0369A1;
            }
        """)
        self.btn_import_flaticon.setToolTip("Importer un fichier SVG, PNG, WebP ou GIF animé téléchargé depuis Flaticon ou votre PC")
        self.btn_import_flaticon.clicked.connect(self._import_custom_file)
        top_bar.addWidget(self.btn_import_flaticon)

        layout.addLayout(top_bar)

        # 2. Boutons de filtres thématiques
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(6)

        groups = ["Toutes", "Alimentation", "Transports", "Logement", "Santé", "Loisirs", "Revenus", "Finances", "Importées"]
        self.filter_btn_group = QButtonGroup(self)

        for i, grp in enumerate(groups):
            btn = QPushButton(grp)
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #1E293B;
                    color: #94A3B8;
                    border: 1px solid #334155;
                    border-radius: 6px;
                    padding: 5px 10px;
                    font-size: 11px;
                    font-weight: 600;
                }
                QPushButton:checked {
                    background-color: #38BDF8;
                    color: #0F172A;
                    border-color: #38BDF8;
                }
                QPushButton:hover:!checked {
                    background-color: #2D3748;
                    color: white;
                }
            """)
            btn.clicked.connect(lambda _, g=grp: self._on_group_filter_clicked(g))
            self.filter_btn_group.addButton(btn)
            filter_bar.addWidget(btn)

        filter_bar.addStretch()
        layout.addLayout(filter_bar)

        # 3. Zone de défilement pour la grille d'icônes
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 1px solid #242C3D; background-color: #161E2E; border-radius: 8px; }")

        self.icons_container = QWidget()
        self.icons_grid = QGridLayout(self.icons_container)
        self.icons_grid.setContentsMargins(14, 14, 14, 14)
        self.icons_grid.setSpacing(10)
        scroll.setWidget(self.icons_container)
        layout.addWidget(scroll, stretch=1)

        # 4. Encart de prévisualisation de l'icône sélectionnée / survolée
        preview_card = QFrame()
        preview_card.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        prev_layout = QHBoxLayout(preview_card)
        prev_layout.setContentsMargins(12, 6, 12, 6)
        prev_layout.setSpacing(12)

        self.lbl_preview_icon = QLabel()
        self.lbl_preview_icon.setFixedSize(48, 48)
        self.lbl_preview_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview_icon.setStyleSheet("background-color: #0F172A; border-radius: 6px; font-size: 28px;")
        prev_layout.addWidget(self.lbl_preview_icon)

        vbox_prev_info = QVBoxLayout()
        vbox_prev_info.setSpacing(2)
        self.lbl_preview_name = QLabel("Sélectionnez ou survolez une icône")
        self.lbl_preview_name.setStyleSheet("font-weight: bold; color: white; font-size: 13px;")
        vbox_prev_info.addWidget(self.lbl_preview_name)

        self.lbl_preview_desc = QLabel("Cliquez sur n'importe quelle icône pour l'affecter à la catégorie.")
        self.lbl_preview_desc.setStyleSheet("color: #94A3B8; font-size: 11px;")
        vbox_prev_info.addWidget(self.lbl_preview_desc)
        prev_layout.addLayout(vbox_prev_info, stretch=1)

        layout.addWidget(preview_card)

        # 5. Boutons de validation
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setText("Choisir cette icône")
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setStyleSheet(
            "background-color: #3B82F6; color: white; font-weight: bold; padding: 6px 16px;"
        )
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        self._update_preview(self.selected_icon, "Icône actuellement sélectionnée")

    def _populate_icons(self):
        # Vider la grille
        while self.icons_grid.count():
            item = self.icons_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._buttons.clear()

        query = self.input_search.text().strip()
        checked_btn = self.filter_btn_group.checkedButton()
        active_group = checked_btn.text() if checked_btn else "Toutes"

        # Rassembler catalogue + importées
        all_items: list[dict] = []
        if active_group == "Importées":
            all_items = list_imported_icons()
        else:
            all_items = search_icons(query, None if active_group == "Toutes" else active_group)
            if active_group == "Toutes":
                all_items.extend(list_imported_icons())

        columns = 10
        for i, data in enumerate(all_items):
            btn = AnimatedIconButton(data, parent=self)
            btn.clicked.connect(lambda _, d=data: self._on_icon_clicked(d))
            btn.hovered.connect(self._on_icon_hovered)
            self.icons_grid.addWidget(btn, i // columns, i % columns)
            self._buttons.append(btn)

        # Spacer en bas
        self.icons_grid.setRowStretch((len(all_items) // columns) + 1, 1)

    def _on_search_changed(self):
        self._populate_icons()

    def _on_group_filter_clicked(self, group: str):
        self._populate_icons()

    def _on_icon_clicked(self, data: dict):
        self.selected_icon = data["icon"]
        self._update_preview(self.selected_icon, f"Sélectionné : {data['name']}")

    def _on_icon_hovered(self, icon_repr: str, name: str):
        self._update_preview(icon_repr, name)

    def _update_preview(self, icon_repr: str, title: str):
        self.lbl_preview_name.setText(title)
        is_file = os.path.exists(os.path.expanduser(icon_repr))
        if is_file:
            pix = QPixmap(os.path.expanduser(icon_repr)).scaled(
                36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self.lbl_preview_icon.setPixmap(pix)
            self.lbl_preview_icon.setText("")
        else:
            self.lbl_preview_icon.setPixmap(QPixmap())
            self.lbl_preview_icon.setText(icon_repr)

    def _import_custom_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir une icône téléchargée (Flaticon / Lordicon / Image)",
            "",
            "Images (*.svg *.png *.gif *.webp *.jpg *.jpeg)",
        )
        if not file_path:
            return

        try:
            target_path = import_custom_icon(file_path)
            self.selected_icon = target_path
            # Basculer vers l'onglet "Importées"
            for btn in self.filter_btn_group.buttons():
                if btn.text() == "Importées":
                    btn.setChecked(True)
                    break
            self._populate_icons()
            self._update_preview(target_path, f"Icône importée : {Path(target_path).stem}")
            QMessageBox.information(
                self,
                "Icône importée",
                f"L'icône a été enregistrée avec succès dans votre bibliothèque MAGECO !\n\nFichier : {Path(target_path).name}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Erreur d'import", f"Impossible d'importer l'icône :\n{e}")
