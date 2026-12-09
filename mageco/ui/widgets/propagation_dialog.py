"""Dialogue modal pour la propagation sélective de catégorie aux opérations similaires.

Permet à l'utilisateur de :
- Consulter toutes les opérations similaires détectées dans une table avec défilement (scroll)
- Cocher ou décocher individuellement chaque opération pour éviter toute erreur d'attribution
- Tout cocher ou tout décocher en 1 clic
- Visualiser le montant total sélectionné et le nombre d'opérations concernées
- Valider la propagation uniquement sur les opérations confirmées
"""
from __future__ import annotations

import html
from collections.abc import Sequence
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.models.transaction import Transaction
from mageco.utils.currency import format_amount
from mageco.utils.date_utils import format_date_fr


class CategoryPropagationDialog(QDialog):
    """Dialogue modal avec tableau défilant et sélection par cases à cocher."""

    def __init__(
        self,
        merchant: str,
        category_name: str,
        transactions: Sequence[Transaction],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Propagation de catégorie — MAGECO")
        self.setMinimumWidth(720)
        self.setMinimumHeight(460)
        self.resize(780, 520)
        self.setSizeGripEnabled(True)
        self.setModal(True)

        self.merchant = merchant
        self.category_name = category_name
        self.transactions = list(transactions)

        self._init_ui()
        self._populate_table()
        self._update_selection_state()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(12)

        # 1. En-tête informatif stylisé
        header_card = QFrame()
        header_card.setObjectName("HeaderCard")
        header_card.setStyleSheet("""
            QFrame#HeaderCard {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 12px 14px;
            }
        """)
        h_layout = QVBoxLayout(header_card)
        h_layout.setContentsMargins(10, 10, 10, 10)
        h_layout.setSpacing(6)

        title_lbl = QLabel("💡 <b>Propagation proactive de catégorie</b>")
        title_lbl.setStyleSheet("font-size: 14px; color: #F8FAFC;")
        h_layout.addWidget(title_lbl)

        sub_lbl = QLabel(
            f"Commerçant détecté : <b style='color:#38BDF8;'>« {html.escape(self.merchant)} »</b> &nbsp;&nbsp;•&nbsp;&nbsp; "
            f"Catégorie cible : <b style='color:#10B981;'>« {html.escape(self.category_name)} »</b>"
        )
        sub_lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        h_layout.addWidget(sub_lbl)

        instr_lbl = QLabel(
            "Faites défiler les enregistrements pour vérifier les correspondances. "
            "Cochez ou décochez les opérations à inclure :"
        )
        instr_lbl.setStyleSheet("font-size: 11px; color: #94A3B8;")
        h_layout.addWidget(instr_lbl)

        main_layout.addWidget(header_card)

        # 2. Barre d'outils de sélection (Tout cocher / Tout décocher / Compteur)
        tools_layout = QHBoxLayout()
        tools_layout.setContentsMargins(0, 4, 0, 4)

        self.btn_select_all = QPushButton("☑ Tout cocher")
        self.btn_select_all.setStyleSheet("""
            QPushButton {
                background-color: #333342;
                color: #E2E2EA;
                border: 1px solid #44445A;
                border-radius: 6px;
                padding: 5px 12px;
                font-size: 12px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #424256;
                color: #FFFFFF;
            }
        """)
        self.btn_select_all.clicked.connect(self._select_all)
        tools_layout.addWidget(self.btn_select_all)

        self.btn_deselect_all = QPushButton("☐ Tout décocher")
        self.btn_deselect_all.setStyleSheet("""
            QPushButton {
                background-color: #333342;
                color: #E2E2EA;
                border: 1px solid #44445A;
                border-radius: 6px;
                padding: 5px 12px;
                font-size: 12px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #424256;
                color: #FFFFFF;
            }
        """)
        self.btn_deselect_all.clicked.connect(self._deselect_all)
        tools_layout.addWidget(self.btn_deselect_all)

        tools_layout.addStretch()

        self.count_label = QLabel()
        self.count_label.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        tools_layout.addWidget(self.count_label)

        main_layout.addLayout(tools_layout)

        # 3. Tableau défilant des opérations
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["✓", "Date", "Libellé de l'opération", "Montant"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 45)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 120)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #1A1A24;
                border: 1px solid #2E2E3D;
                border-radius: 8px;
                gridline-color: transparent;
            }
            QTableWidget::item {
                padding: 6px 8px;
                border-bottom: 1px solid #242435;
                color: #E2E2EA;
            }
            QTableWidget::item:selected {
                background-color: #2D3748;
                color: #FFFFFF;
            }
            QHeaderView::section {
                background-color: #161620;
                color: #94A3B8;
                padding: 6px 8px;
                border: none;
                border-bottom: 2px solid #2E2E3D;
                font-weight: 600;
                font-size: 11px;
            }
        """)

        # Clic sur une cellule pour basculer la case à cocher
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.itemChanged.connect(self._on_item_changed)

        main_layout.addWidget(self.table, 1)

        # 4. Pied de page (Total sélectionné, Boutons Annuler et Appliquer)
        bottom_layout = QHBoxLayout()
        bottom_layout.setContentsMargins(0, 6, 0, 0)

        self.total_label = QLabel()
        self.total_label.setStyleSheet("font-size: 12px; color: #94A3B8;")
        bottom_layout.addWidget(self.total_label)

        bottom_layout.addStretch()

        self.btn_cancel = QPushButton("Annuler")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #333342;
                color: #E2E2EA;
                border: 1px solid #44445A;
                border-radius: 6px;
                padding: 8px 18px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #424256;
                color: #FFFFFF;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        bottom_layout.addWidget(self.btn_cancel)

        self.btn_apply = QPushButton("Appliquer")
        self.btn_apply.setStyleSheet("""
            QPushButton {
                background-color: #3B82F6;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 8px 20px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #2563EB;
            }
            QPushButton:disabled {
                background-color: #242434;
                color: #64748B;
            }
        """)
        self.btn_apply.clicked.connect(self.accept)
        bottom_layout.addWidget(self.btn_apply)

        main_layout.addLayout(bottom_layout)

    def _populate_table(self):
        """Remplit le tableau avec les opérations similaires détectées."""
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.transactions))

        for row, tx in enumerate(self.transactions):
            # Col 0 : Case à cocher
            chk_item = QTableWidgetItem()
            chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            chk_item.setCheckState(Qt.CheckState.Checked)
            chk_item.setData(Qt.ItemDataRole.UserRole, tx.id)
            self.table.setItem(row, 0, chk_item)

            # Col 1 : Date
            date_item = QTableWidgetItem(format_date_fr(tx.date))
            date_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 1, date_item)

            # Col 2 : Libellé propre ou brut (avec infobulle montrant le libellé brut complet)
            label_text = tx.label_clean or tx.label_raw
            lbl_item = QTableWidgetItem(label_text)
            lbl_item.setToolTip(f"Libellé bancaire d'origine :\n{tx.label_raw}")
            lbl_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(row, 2, lbl_item)

            # Col 3 : Montant formaté
            amt_str = format_amount(tx.amount, tx.currency)
            amt_item = QTableWidgetItem(amt_str)
            amt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amt_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            if tx.amount > 0:
                amt_item.setForeground(QColor("#10B981"))  # Crédit (vert)
            else:
                amt_item.setForeground(QColor("#F43F5E"))  # Débit (rouge/rose)
            self.table.setItem(row, 3, amt_item)

        self.table.blockSignals(False)

    def _on_cell_clicked(self, row: int, col: int):
        """Permet de basculer la case à cocher même en cliquant sur le libellé ou la date."""
        if col != 0:
            chk_item = self.table.item(row, 0)
            if chk_item:
                new_state = (
                    Qt.CheckState.Unchecked
                    if chk_item.checkState() == Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )
                chk_item.setCheckState(new_state)

    def _on_item_changed(self, item: QTableWidgetItem):
        """Met à jour le compteur et le bouton d'application quand une case change."""
        if item.column() == 0:
            self._update_selection_state()

    def keyPressEvent(self, event: QKeyEvent):
        """Bascule la sélection avec la barre d'espace sur la ligne courante."""
        if event.key() == Qt.Key.Key_Space:
            row = self.table.currentRow()
            if row >= 0:
                chk_item = self.table.item(row, 0)
                if chk_item:
                    new_state = (
                        Qt.CheckState.Unchecked
                        if chk_item.checkState() == Qt.CheckState.Checked
                        else Qt.CheckState.Checked
                    )
                    chk_item.setCheckState(new_state)
                    return
        super().keyPressEvent(event)

    def _select_all(self):
        """Coche toutes les opérations."""
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item:
                item.setCheckState(Qt.CheckState.Checked)
        self.table.blockSignals(False)
        self._update_selection_state()

    def _deselect_all(self):
        """Décoche toutes les opérations."""
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item:
                item.setCheckState(Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self._update_selection_state()

    def _update_selection_state(self):
        """Recalcule le nombre d'opérations sélectionnées, la somme, et met à jour l'interface."""
        total = self.table.rowCount()
        selected_ids = self.get_selected_transaction_ids()
        count = len(selected_ids)

        self.count_label.setText(
            f"<b style='color:#38BDF8;'>{count}</b> / {total} opération(s) sélectionnée(s)"
        )

        # Calcul du montant total sélectionné
        selected_txs = [tx for tx in self.transactions if tx.id in selected_ids]
        if selected_txs:
            sum_amount = sum(t.amount for t in selected_txs)
            curr = selected_txs[0].currency if selected_txs else "EUR"
            sum_str = format_amount(sum_amount, curr)
            self.total_label.setText(f"Total sélectionné : <b>{sum_str}</b>")
        else:
            self.total_label.setText("Aucune opération sélectionnée")

        # Mise à jour du bouton d'application
        if count > 0:
            self.btn_apply.setEnabled(True)
            self.btn_apply.setText(f"Appliquer à {count} opération(s)")
        else:
            self.btn_apply.setEnabled(False)
            self.btn_apply.setText("Sélectionnez au moins une opération")

    def get_selected_transaction_ids(self) -> list[int]:
        """Retourne la liste des identifiants des transactions cochées."""
        selected: list[int] = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                tx_id = item.data(Qt.ItemDataRole.UserRole)
                if tx_id is not None:
                    selected.append(tx_id)
        return selected
