"""Dialogues auxiliaires et bandeau replié utilisés par la vue Opérations & Échéancier."""
from __future__ import annotations

import html
from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mageco.models.transaction import (
    ScheduledTransaction,
    ScheduleFrequency,
    TransactionSplit,
    TransactionStatus,
    TransactionType,
)
from mageco.utils.currency import format_amount


class ManualTransactionDialog(QDialog):
    """Dialogue d'ajout d'une opération manuelle (avec Bénéficiaire, Catégorie, Statut & Tags)."""

    def __init__(self, accounts: list, categories: list, tags: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nouvelle opération manuelle")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.acc_combo = QComboBox()
        for a in accounts:
            self.acc_combo.addItem(f"{a.name} ({a.bank_name})", a.id)
        form.addRow("Compte :", self.acc_combo)

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        form.addRow("Date :", self.date_edit)

        self.payee_input = QLineEdit()
        self.payee_input.setPlaceholderText("Ex: Carrefour, EDF, Employeur...")
        form.addRow("Bénéficiaire (Payee) :", self.payee_input)

        self.label_input = QLineEdit()
        self.label_input.setPlaceholderText("Libellé de l'opération")
        form.addRow("Libellé :", self.label_input)

        self.amount_spin = QDoubleSpinBox()
        self.amount_spin.setRange(-1_000_000.0, 1_000_000.0)
        self.amount_spin.setDecimals(2)
        self.amount_spin.setValue(-25.00)
        self.amount_spin.setSuffix(" €")
        form.addRow("Montant (- dépense / + revenu) :", self.amount_spin)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("— Auto / Non catégorisé —", None)
        for c in categories:
            self.cat_combo.addItem(f"{c.icon or '📁'} {c.name}", c.id)
        form.addRow("Catégorie :", self.cat_combo)

        self.status_combo = QComboBox()
        for st in TransactionStatus:
            self.status_combo.addItem(f"{st.icon} {st.label}", st)
        self.status_combo.setCurrentIndex(1)  # CLEARED
        form.addRow("Statut :", self.status_combo)

        self.tag_combo = QComboBox()
        self.tag_combo.addItem("— Aucun tag —", None)
        for t in tags:
            self.tag_combo.addItem(f"#{t.name}", t.id)
        form.addRow("Tag principal :", self.tag_combo)

        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Notes optionnelles...")
        form.addRow("Notes :", self.notes_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_data(self) -> dict:
        qd = self.date_edit.date()
        tag_id = self.tag_combo.currentData()
        payee = self.payee_input.text().strip()
        label = self.label_input.text().strip() or payee or "Opération manuelle"
        return {
            "account_id": self.acc_combo.currentData(),
            "tx_date": date(qd.year(), qd.month(), qd.day()),
            "label": label,
            "payee_name": payee or None,
            "amount": self.amount_spin.value(),
            "category_id": self.cat_combo.currentData(),
            "status": self.status_combo.currentData(),
            "tag_ids": [tag_id] if tag_id else [],
            "notes": self.notes_input.text().strip() or None,
        }


class SplitTransactionDialog(QDialog):
    """Dialogue de ventilation d'une opération sur plusieurs catégories (Split Transactions)."""

    def __init__(
        self,
        tx_label: str,
        tx_amount: float,
        categories: list,
        existing_splits: list[TransactionSplit],
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("✂️ Ventiler l'opération (Split Transaction)")
        self.setMinimumSize(540, 360)
        self.tx_amount = tx_amount
        self.categories = categories

        layout = QVBoxLayout(self)
        info = QLabel(
            f"Opération : <b>{html.escape(tx_label)}</b> — "
            f"Montant total : <b>{html.escape(format_amount(tx_amount))}</b>"
        )
        info.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(info)

        self.rows_layout = QVBoxLayout()
        self.split_rows: list[tuple[QComboBox, QDoubleSpinBox, QLineEdit]] = []
        layout.addLayout(self.rows_layout)

        if existing_splits:
            for sp in existing_splits:
                self._add_split_row(sp.category_id, sp.amount, sp.notes or "")
        else:
            half = round(tx_amount / 2.0, 2)
            self._add_split_row(None, half, "Sous-ligne 1")
            self._add_split_row(None, round(tx_amount - half, 2), "Sous-ligne 2")

        btn_add_line = QPushButton("+ Ajouter une sous-ligne")
        btn_add_line.setProperty("class", "Secondary")
        btn_add_line.clicked.connect(lambda: self._add_split_row(None, 0.0, ""))
        layout.addWidget(btn_add_line)

        self.rem_label = QLabel("")
        self.rem_label.setStyleSheet("font-weight: 700; font-size: 13px;")
        layout.addWidget(self.rem_label)
        self._update_remaining()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_split_row(self, cat_id: int | None, amount: float, notes: str):
        row_w = QWidget()
        h = QHBoxLayout(row_w)
        h.setContentsMargins(0, 2, 0, 2)

        combo = QComboBox()
        for c in self.categories:
            combo.addItem(f"{c.icon or '📁'} {c.name}", c.id)
        if cat_id is not None:
            idx = combo.findData(cat_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)

        spin = QDoubleSpinBox()
        spin.setRange(-1_000_000.0, 1_000_000.0)
        spin.setDecimals(2)
        spin.setValue(amount)
        spin.setSuffix(" €")
        spin.valueChanged.connect(self._update_remaining)

        note_in = QLineEdit(notes)
        note_in.setPlaceholderText("Note...")

        h.addWidget(combo, stretch=2)
        h.addWidget(spin, stretch=1)
        h.addWidget(note_in, stretch=2)
        self.rows_layout.addWidget(row_w)
        self.split_rows.append((combo, spin, note_in))

    def _update_remaining(self):
        current_sum = round(sum(s.value() for _, s, _ in self.split_rows), 2)
        diff = round(self.tx_amount - current_sum, 2)
        if abs(diff) <= 0.01:
            self.rem_label.setText("✅ Ventilation équilibrée (Reste : 0,00 €)")
            self.rem_label.setStyleSheet("color: #10B981; font-weight: 700;")
        else:
            self.rem_label.setText(f"⚠️ Reste à ventiler : {format_amount(diff)}")
            self.rem_label.setStyleSheet("color: #F59E0B; font-weight: 700;")

    def get_splits(self) -> list[TransactionSplit]:
        return [
            TransactionSplit(
                category_id=combo.currentData(),
                amount=round(spin.value(), 2),
                notes=note.text().strip() or None,
            )
            for combo, spin, note in self.split_rows
            if abs(spin.value()) > 0.0
        ]


class ReconcileAccountDialog(QDialog):
    """Dialogue de rapprochement bancaire face au relevé (Style Actual Budget / YNAB)."""

    def __init__(self, accounts: list, current_account_id: int | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🔒 Rapprocher un compte bancaire")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.acc_combo = QComboBox()
        for a in accounts:
            self.acc_combo.addItem(
                f"{a.name} — Solde : {format_amount(a.balance, a.currency)}", a.id
            )
        if current_account_id is not None:
            idx = self.acc_combo.findData(current_account_id)
            if idx >= 0:
                self.acc_combo.setCurrentIndex(idx)
        form.addRow("Compte à rapprocher :", self.acc_combo)

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        form.addRow("Date du relevé :", self.date_edit)

        self.balance_spin = QDoubleSpinBox()
        self.balance_spin.setRange(-10_000_000.0, 10_000_000.0)
        self.balance_spin.setDecimals(2)
        if accounts:
            self.balance_spin.setValue(accounts[0].balance)
        self.balance_spin.setSuffix(" €")
        form.addRow("Solde figurant sur le relevé :", self.balance_spin)

        self.chk_adjust = QCheckBox(
            "Créer automatiquement une écriture d'ajustement si écart"
        )
        self.chk_adjust.setChecked(True)
        form.addRow("", self.chk_adjust)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_data(self) -> dict:
        qd = self.date_edit.date()
        return {
            "account_id": self.acc_combo.currentData(),
            "statement_date": date(qd.year(), qd.month(), qd.day()),
            "statement_balance": self.balance_spin.value(),
            "create_adjustment": self.chk_adjust.isChecked(),
        }


class AddScheduleDialog(QDialog):
    """Dialogue de création d'une opération récurrente dans l'échéancier."""

    def __init__(self, accounts: list, categories: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("📅 Nouvelle échéance récurrente")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.acc_combo = QComboBox()
        for a in accounts:
            self.acc_combo.addItem(f"{a.name} ({a.bank_name})", a.id)
        form.addRow("Compte :", self.acc_combo)

        self.label_input = QLineEdit()
        self.label_input.setPlaceholderText("Ex: Loyer, Salaire, Netflix, Électricité...")
        form.addRow("Libellé :", self.label_input)

        self.amount_spin = QDoubleSpinBox()
        self.amount_spin.setRange(-1_000_000.0, 1_000_000.0)
        self.amount_spin.setDecimals(2)
        self.amount_spin.setValue(-50.0)
        self.amount_spin.setSuffix(" €")
        form.addRow("Montant :", self.amount_spin)

        self.freq_combo = QComboBox()
        for f in ScheduleFrequency:
            self.freq_combo.addItem(f.label, f)
        self.freq_combo.setCurrentIndex(1)  # MONTHLY
        form.addRow("Périodicité :", self.freq_combo)

        self.next_date_edit = QDateEdit(QDate.currentDate())
        self.next_date_edit.setCalendarPopup(True)
        form.addRow("Prochaine échéance :", self.next_date_edit)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("— Aucune catégorie —", None)
        for c in categories:
            self.cat_combo.addItem(f"{c.icon or '📁'} {c.name}", c.id)
        form.addRow("Catégorie :", self.cat_combo)

        self.chk_auto = QCheckBox(
            "Saisir automatiquement dans le registre à la date d'échéance"
        )
        self.chk_auto.setChecked(True)
        form.addRow("", self.chk_auto)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_schedule(self) -> ScheduledTransaction:
        qd = self.next_date_edit.date()
        amt = self.amount_spin.value()
        return ScheduledTransaction(
            account_id=self.acc_combo.currentData(),
            label=self.label_input.text().strip() or "Échéance récurrente",
            amount=amt,
            type=TransactionType.CREDIT if amt >= 0 else TransactionType.DEBIT,
            frequency=self.freq_combo.currentData(),
            next_date=date(qd.year(), qd.month(), qd.day()),
            category_id=self.cat_combo.currentData(),
            is_auto_enter=self.chk_auto.isChecked(),
        )


class CollapsedInspectorBar(QFrame):
    """Bandeau latéral replié pour l'inspecteur d'opérations (style moderne repliable)."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("InspectorCollapsedBar")
        self.setFixedWidth(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("🔎 Cliquer pour déployer l'Inspecteur d'Opération")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 12, 4, 12)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        arrow_lbl = QLabel("◀")
        arrow_lbl.setStyleSheet("color: #38BDF8; font-size: 14px; font-weight: bold;")
        arrow_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(arrow_lbl)

        icon_lbl = QLabel("🔎")
        icon_lbl.setStyleSheet("font-size: 14px;")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_lbl)

        text_lbl = QLabel("I\nN\nS\nP\nE\nC\nT\nE\nU\nR")
        text_lbl.setStyleSheet(
            "color: #94A3B8; font-size: 9px; font-weight: 700; line-height: 1.1;"
        )
        text_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(text_lbl)

        layout.addStretch()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
