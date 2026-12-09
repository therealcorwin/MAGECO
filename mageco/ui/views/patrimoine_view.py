"""Vue Patrimoine 360° (Phase 3) — Investissements (PRU/Cours live), Crédits & Simulateur Loan Planner."""
from __future__ import annotations

import sqlite3
from datetime import date

from PySide6.QtCore import QDate, Qt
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
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.investment_repo import InvestmentRepository
from mageco.db.repositories.loan_repo import LoanRepository
from mageco.models.account import Account, AccountType
from mageco.models.investment import Investment, InvestmentType
from mageco.models.loan import LoanDetail
from mageco.services.loan_service import LoanService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.ui.widgets.summary_card import SummaryCard
from mageco.utils.currency import format_amount
from mageco.utils.date_utils import format_date_fr


class AddInvestmentDialog(QDialog):
    """Dialogue complet d'ajout/édition d'une ligne d'investissement (Compte, Type, ISIN, Ticker, PRU, Cours)."""

    def __init__(self, accounts: list[Account], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ajouter un actif financier au portefeuille")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.acc_combo = QComboBox()
        inv_accs = [a for a in accounts if a.account_type in (AccountType.INVESTMENT, AccountType.LIFE_INSURANCE)]
        target_accs = inv_accs if inv_accs else accounts
        for a in target_accs:
            self.acc_combo.addItem(f"{a.name} ({a.bank_name})", a.id)
        form.addRow("Compte support (PEA/CTO/AV) :", self.acc_combo)

        self.type_combo = QComboBox()
        for t in InvestmentType:
            self.type_combo.addItem(t.label, t)
        form.addRow("Type d'actif :", self.type_combo)

        self.label_input = QLineEdit()
        self.label_input.setPlaceholderText("Ex: Amundi MSCI World, Air Liquide...")
        form.addRow("Nom du titre :", self.label_input)

        self.isin_input = QLineEdit()
        self.isin_input.setPlaceholderText("Ex: LU1681043599, FR0000120073")
        form.addRow("Code ISIN :", self.isin_input)

        self.ticker_input = QLineEdit()
        self.ticker_input.setPlaceholderText("Ex: CW8.PA, AI.PA, AAPL, BTC-EUR (pour cours live)")
        form.addRow("Symbole Ticker (Yahoo) :", self.ticker_input)

        self.qty_spin = QDoubleSpinBox()
        self.qty_spin.setRange(0.0001, 10_000_000.0)
        self.qty_spin.setDecimals(4)
        self.qty_spin.setValue(10.0)
        form.addRow("Quantité détenue :", self.qty_spin)

        self.pru_spin = QDoubleSpinBox()
        self.pru_spin.setRange(0.0, 10_000_000.0)
        self.pru_spin.setDecimals(2)
        self.pru_spin.setValue(90.0)
        self.pru_spin.setSuffix(" €")
        form.addRow("PRU (Prix de Revient Unitaire) :", self.pru_spin)

        self.price_spin = QDoubleSpinBox()
        self.price_spin.setRange(0.0, 10_000_000.0)
        self.price_spin.setDecimals(2)
        self.price_spin.setValue(100.0)
        self.price_spin.setSuffix(" €")
        form.addRow("Cours actuel unitaire :", self.price_spin)

        self.div_spin = QDoubleSpinBox()
        self.div_spin.setRange(0.0, 10_000_000.0)
        self.div_spin.setDecimals(2)
        self.div_spin.setValue(0.0)
        self.div_spin.setSuffix(" €")
        form.addRow("Dividendes cumulés reçus :", self.div_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_data(self) -> dict:
        qty = self.qty_spin.value()
        price = self.price_spin.value()
        return {
            "account_id": self.acc_combo.currentData(),
            "type": self.type_combo.currentData(),
            "label": self.label_input.text().strip() or "Actif financier",
            "isin": self.isin_input.text().strip() or None,
            "ticker": self.ticker_input.text().strip() or None,
            "quantity": qty,
            "pru": self.pru_spin.value(),
            "unit_price": price,
            "total_value": round(qty * price, 2),
            "dividends_received": self.div_spin.value(),
        }


class AddLoanDialog(QDialog):
    """Dialogue de configuration ou de modification d'un prêt immobilier ou crédit à la consommation."""

    def __init__(
        self,
        accounts: list[Account],
        existing_loan: LoanDetail | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.existing_loan = existing_loan
        self.setWindowTitle(
            "✏️ Modifier le Prêt / Crédit" if existing_loan else "🏦 Configurer un Prêt / Crédit"
        )
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.acc_combo = QComboBox()
        loan_accs = [a for a in accounts if a.account_type == AccountType.LOAN]
        target_accs = loan_accs if loan_accs else accounts
        for a in target_accs:
            self.acc_combo.addItem(f"{a.name} ({a.bank_name})", a.id)
        form.addRow("Compte de prêt associé :", self.acc_combo)

        self.initial_spin = QDoubleSpinBox()
        self.initial_spin.setRange(100.0, 50_000_000.0)
        self.initial_spin.setDecimals(2)
        self.initial_spin.setValue(200_000.0)
        self.initial_spin.setSuffix(" €")
        form.addRow("Capital initial emprunté :", self.initial_spin)

        self.remaining_spin = QDoubleSpinBox()
        self.remaining_spin.setRange(0.0, 50_000_000.0)
        self.remaining_spin.setDecimals(2)
        self.remaining_spin.setValue(165_000.0)
        self.remaining_spin.setSuffix(" €")
        form.addRow("Capital restant dû actuel :", self.remaining_spin)

        self.rate_spin = QDoubleSpinBox()
        self.rate_spin.setRange(0.0, 30.0)
        self.rate_spin.setDecimals(2)
        self.rate_spin.setValue(3.20)
        self.rate_spin.setSuffix(" %")
        form.addRow("Taux d'intérêt nominal annuel :", self.rate_spin)

        self.ins_spin = QDoubleSpinBox()
        self.ins_spin.setRange(0.0, 10.0)
        self.ins_spin.setDecimals(2)
        self.ins_spin.setValue(0.30)
        self.ins_spin.setSuffix(" %")
        form.addRow("Taux d'assurance annuel :", self.ins_spin)

        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(1, 480)
        self.duration_spin.setValue(240)
        self.duration_spin.setSuffix(" mois")
        form.addRow("Durée restante / totale :", self.duration_spin)

        self.payment_spin = QDoubleSpinBox()
        self.payment_spin.setRange(0.0, 500_000.0)
        self.payment_spin.setDecimals(2)
        self.payment_spin.setValue(0.0)
        self.payment_spin.setSuffix(" € (0 = calcul auto)")
        form.addRow("Mensualité actuelle :", self.payment_spin)

        self.start_date_edit = QDateEdit(QDate.currentDate())
        self.start_date_edit.setCalendarPopup(True)
        form.addRow("Date de départ :", self.start_date_edit)

        if existing_loan:
            for i in range(self.acc_combo.count()):
                if self.acc_combo.itemData(i) == existing_loan.account_id:
                    self.acc_combo.setCurrentIndex(i)
                    break
            self.initial_spin.setValue(existing_loan.initial_amount)
            self.remaining_spin.setValue(existing_loan.remaining_amount)
            self.rate_spin.setValue(existing_loan.interest_rate)
            self.ins_spin.setValue(existing_loan.insurance_rate)
            self.duration_spin.setValue(max(1, existing_loan.duration_months or 240))
            self.payment_spin.setValue(existing_loan.monthly_payment)
            if existing_loan.start_date:
                sd = existing_loan.start_date
                self.start_date_edit.setDate(QDate(sd.year, sd.month, sd.day))

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_loan(self) -> LoanDetail:
        qd = self.start_date_edit.date()
        return LoanDetail(
            id=self.existing_loan.id if self.existing_loan else None,
            account_id=self.acc_combo.currentData(),
            initial_amount=self.initial_spin.value(),
            remaining_amount=self.remaining_spin.value(),
            interest_rate=self.rate_spin.value(),
            insurance_rate=self.ins_spin.value(),
            duration_months=self.duration_spin.value(),
            monthly_payment=self.payment_spin.value(),
            start_date=date(qd.year(), qd.month(), qd.day()),
        )


class RecordLoanPaymentDialog(QDialog):
    """Dialogue pour pointer une échéance mensuelle ou enregistrer un remboursement anticipé."""

    def __init__(
        self,
        loan: LoanDetail,
        loan_name: str,
        accounts: list[Account],
        parent=None,
    ):
        super().__init__(parent)
        self.loan = loan
        self.setWindowTitle(f"✅ Pointer une échéance — {loan_name}")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        form.addRow("Date du remboursement :", self.date_edit)

        self.chk_regular = QCheckBox("Inclure l'échéance mensuelle normale")
        self.chk_regular.setChecked(True)
        self.chk_regular.toggled.connect(self._update_preview)
        form.addRow("Type d'opération :", self.chk_regular)

        self.extra_spin = QDoubleSpinBox()
        self.extra_spin.setRange(0.0, 50_000_000.0)
        self.extra_spin.setDecimals(2)
        self.extra_spin.setSingleStep(100.0)
        self.extra_spin.setValue(0.0)
        self.extra_spin.setSuffix(" €")
        self.extra_spin.valueChanged.connect(self._update_preview)
        form.addRow("Capital supplémentaire (anticipé) :", self.extra_spin)

        self.chk_debit_checking = QCheckBox("Enregistrer aussi le débit sur un compte courant")
        self.chk_debit_checking.setChecked(False)
        self.chk_debit_checking.toggled.connect(self._on_toggle_checking)
        form.addRow("Compte courant :", self.chk_debit_checking)

        self.checking_combo = QComboBox()
        checking_accs = [a for a in accounts if a.account_type == AccountType.CHECKING]
        target_accs = checking_accs if checking_accs else accounts
        for a in target_accs:
            self.checking_combo.addItem(f"{a.name} ({a.bank_name})", a.id)
        self.checking_combo.setEnabled(False)
        form.addRow("Débiter le compte :", self.checking_combo)

        layout.addLayout(form)

        self.lbl_preview = QLabel("")
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet(
            "background-color: #162420; border: 1px solid #10B981; border-radius: 8px; "
            "padding: 10px; color: #E2E8F0; font-size: 12px;"
        )
        layout.addWidget(self.lbl_preview)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._update_preview()

    def _on_toggle_checking(self, checked: bool):
        self.checking_combo.setEnabled(checked)

    def _update_preview(self):
        balance = max(0.0, self.loan.remaining_amount)
        r = (self.loan.interest_rate / 100.0) / 12.0
        include_reg = self.chk_regular.isChecked()
        ins = round((self.loan.initial_amount * (self.loan.insurance_rate / 100.0)) / 12.0, 2) if include_reg else 0.0
        interest = round(balance * r, 2) if include_reg else 0.0
        sched_principal = max(0.0, round((self.loan.monthly_payment - ins) - interest, 2)) if include_reg else 0.0
        extra = self.extra_spin.value()
        total_principal = min(balance, round(sched_principal + extra, 2))
        total_pmt = round(total_principal + interest + ins, 2)
        new_rem = round(max(0.0, balance - total_principal), 2)
        new_repaid = round(max(0.0, self.loan.initial_amount - new_repaid_val if (new_repaid_val := new_rem) >= 0 else 0.0), 2)
        new_pct = (new_repaid / self.loan.initial_amount * 100.0) if self.loan.initial_amount > 0 else 0.0

        self.lbl_preview.setText(
            f"<b>Détail de l'opération :</b><br>"
            f"• Total prélevé : <b>{format_amount(total_pmt)}</b><br>"
            f"• Capital amorti (remboursé) : <b style='color:#34D399'>+{format_amount(total_principal)}</b><br>"
            f"• Intérêts + Assurance : <b>{format_amount(interest + ins)}</b> ({format_amount(interest)} int. + {format_amount(ins)} assur.)<br>"
            f"• Nouveau capital restant dû : <b>{format_amount(new_rem)}</b> (remboursé à <b>{new_pct:.1f}%</b>)"
        )

    def get_data(self) -> dict:
        qd = self.date_edit.date()
        return {
            "payment_date": date(qd.year(), qd.month(), qd.day()),
            "include_regular_installment": self.chk_regular.isChecked(),
            "extra_principal": self.extra_spin.value(),
            "checking_account_id": self.checking_combo.currentData() if self.chk_debit_checking.isChecked() else None,
        }


class PatrimoineView(QWidget):
    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.investment_repo = InvestmentRepository(conn)
        self.loan_repo = LoanRepository(conn)
        self.loan_service = LoanService(conn)
        self.patrimoine_service = PatrimoineService(conn)

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # En-tête
        title = QLabel("Patrimoine, Investissements & Crédits")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(title)

        # KPIs Patrimoine
        kpis = QHBoxLayout()
        kpis.setSpacing(14)
        self.card_net = SummaryCard("Patrimoine Net", "0,00 €", "🏛️", "#3B82F6")
        self.card_savings = SummaryCard("Épargne & Livrets", "0,00 €", "🛡️", "#10B981")
        self.card_investments = SummaryCard("Investissements (Actions/ETF)", "0,00 €", "📈", "#8B5CF6")
        self.card_loans = SummaryCard("Crédits en cours", "0,00 €", "📉", "#EF4444")

        kpis.addWidget(self.card_net)
        kpis.addWidget(self.card_savings)
        kpis.addWidget(self.card_investments)
        kpis.addWidget(self.card_loans)
        layout.addLayout(kpis)

        # Onglets Patrimoine 360°
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #334155; border-radius: 8px;
                background-color: #1E1E26; padding: 10px;
            }
            QTabBar::tab {
                background: #181820; color: #94A3B8; font-weight: 600;
                padding: 9px 18px; border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 4px;
            }
            QTabBar::tab:selected { background: #3B82F6; color: #FFFFFF; }
        """)

        # =========================================================================
        # ONGLET 1 : Portefeuille d'Investissement (PRU, +/- Value, Cours Live)
        # =========================================================================
        tab_inv = QWidget()
        sec_layout = QVBoxLayout(tab_inv)

        sec_header = QHBoxLayout()
        sec_title = QLabel("Portefeuille d'Investissement")
        sec_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        sec_header.addWidget(sec_title)

        self.lbl_portfolio_perf = QLabel("")
        self.lbl_portfolio_perf.setStyleSheet("font-size: 13px; font-weight: 600; margin-left: 12px;")
        sec_header.addWidget(self.lbl_portfolio_perf)
        sec_header.addStretch()

        self.btn_refresh_quotes = QPushButton("🔄 Actualiser les cours (Live)")
        self.btn_refresh_quotes.setProperty("class", "Secondary")
        self.btn_refresh_quotes.clicked.connect(self._on_refresh_quotes)
        sec_header.addWidget(self.btn_refresh_quotes)

        self.btn_add_inv = QPushButton("+ Ajouter une ligne")
        self.btn_add_inv.clicked.connect(self._on_add_investment)
        sec_header.addWidget(self.btn_add_inv)
        sec_layout.addLayout(sec_header)

        self.table_investments = QTableWidget()
        self.table_investments.setColumnCount(9)
        self.table_investments.setHorizontalHeaderLabels([
            "Actif / Titre",
            "ISIN / Ticker",
            "Type",
            "Quantité",
            "PRU",
            "Prix Unitaire",
            "Valorisation Totale",
            "+/- Value (€ / %)",
            "Poids (%)",
        ])
        inv_hdr = self.table_investments.horizontalHeader()
        inv_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, w in enumerate((130, 110, 85, 100, 100, 130, 150, 85), start=1):
            inv_hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table_investments.setColumnWidth(col, w)
        self.table_investments.verticalHeader().setVisible(False)
        self.table_investments.verticalHeader().setDefaultSectionSize(32)
        sec_layout.addWidget(self.table_investments)

        self.tabs.addTab(tab_inv, "📈 Portefeuille Titres (PEA / CTO / AV)")

        # =========================================================================
        # ONGLET 2 : Crédits & Simulateur Loan Planner (Style YNAB)
        # =========================================================================
        tab_loans = QWidget()
        loans_layout = QVBoxLayout(tab_loans)
        loans_layout.setSpacing(12)

        loan_top = QHBoxLayout()
        loan_top.addWidget(QLabel("<b>Crédits & Emprunts actifs</b>"))
        loan_top.addStretch()
        self.btn_record_loan_pmt = QPushButton("✅ Pointer une échéance")
        self.btn_record_loan_pmt.setProperty("class", "Secondary")
        self.btn_record_loan_pmt.clicked.connect(lambda: self._on_record_loan_payment())
        loan_top.addWidget(self.btn_record_loan_pmt)

        self.btn_add_loan = QPushButton("+ Configurer un prêt")
        self.btn_add_loan.clicked.connect(self._on_add_loan)
        loan_top.addWidget(self.btn_add_loan)
        loans_layout.addLayout(loan_top)

        self.table_loans = QTableWidget()
        self.table_loans.setColumnCount(8)
        self.table_loans.setHorizontalHeaderLabels([
            "Compte",
            "Capital initial",
            "Capital remboursé",
            "Capital restant dû",
            "Taux + Assur.",
            "Mensualité",
            "Progression remboursée",
            "Actions",
        ])
        ln_hdr = self.table_loans.horizontalHeader()
        ln_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c, w in enumerate((115, 125, 125, 110, 105, 175, 145), start=1):
            ln_hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.table_loans.setColumnWidth(c, w)
        self.table_loans.verticalHeader().setVisible(False)
        self.table_loans.verticalHeader().setDefaultSectionSize(36)
        self.table_loans.setMaximumHeight(165)
        loans_layout.addWidget(self.table_loans)

        # Simulateur Loan Planner
        sim_card = QFrame()
        sim_card.setProperty("class", "Card")
        sim_layout = QVBoxLayout(sim_card)

        sim_ctrl = QHBoxLayout()
        sim_ctrl.addWidget(QLabel("🚀 <b>Simulateur Loan Planner (Remboursement anticipé) :</b>"))
        self.combo_sim_loan = QComboBox()
        self.combo_sim_loan.currentIndexChanged.connect(self._refresh_loan_simulation)
        sim_ctrl.addWidget(self.combo_sim_loan)

        sim_ctrl.addWidget(QLabel("Mensualité + :"))
        self.spin_extra_monthly = QDoubleSpinBox()
        self.spin_extra_monthly.setRange(0.0, 50_000.0)
        self.spin_extra_monthly.setSingleStep(50.0)
        self.spin_extra_monthly.setValue(100.0)
        self.spin_extra_monthly.setSuffix(" €/mois")
        self.spin_extra_monthly.valueChanged.connect(self._refresh_loan_simulation)
        sim_ctrl.addWidget(self.spin_extra_monthly)

        sim_ctrl.addWidget(QLabel("Apport ponctuel + :"))
        self.spin_lump_sum = QDoubleSpinBox()
        self.spin_lump_sum.setRange(0.0, 1_000_000.0)
        self.spin_lump_sum.setSingleStep(1000.0)
        self.spin_lump_sum.setValue(0.0)
        self.spin_lump_sum.setSuffix(" €")
        self.spin_lump_sum.valueChanged.connect(self._refresh_loan_simulation)
        sim_ctrl.addWidget(self.spin_lump_sum)
        sim_layout.addLayout(sim_ctrl)

        self.lbl_sim_results = QLabel("Ajoutez un prêt pour simuler vos économies d'intérêts et de durée.")
        self.lbl_sim_results.setStyleSheet("""
            background-color: #162420; border: 1px solid #10B981; border-radius: 8px;
            padding: 8px 12px; color: #34D399; font-weight: 600; font-size: 13px;
        """)
        sim_layout.addWidget(self.lbl_sim_results)

        self.table_amortization = QTableWidget()
        self.table_amortization.setColumnCount(6)
        self.table_amortization.setHorizontalHeaderLabels([
            "Mois #", "Date", "Mensualité totale", "Capital amorti", "Intérêts + Assur.", "Capital restant dû"
        ])
        for c in range(6):
            self.table_amortization.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        self.table_amortization.verticalHeader().setVisible(False)
        sim_layout.addWidget(self.table_amortization)

        loans_layout.addWidget(sim_card, stretch=1)
        self.tabs.addTab(tab_loans, "🏦 Crédits & Simulateur Loan Planner")

        # =========================================================================
        # ONGLET 3 : Allocation d'Actifs & Historique Patrimonial
        # =========================================================================
        tab_alloc = QWidget()
        alloc_layout = QVBoxLayout(tab_alloc)
        alloc_layout.addWidget(QLabel("<b>Répartition du Patrimoine Brut par Classe d'Actifs</b>"))
        self.alloc_bars_layout = QVBoxLayout()
        alloc_layout.addLayout(self.alloc_bars_layout)

        alloc_layout.addSpacing(12)
        alloc_layout.addWidget(QLabel("<b>Historique des Snapshots Mensuels de Patrimoine Net</b>"))
        self.table_snapshots = QTableWidget()
        self.table_snapshots.setColumnCount(5)
        self.table_snapshots.setHorizontalHeaderLabels([
            "Date Snapshot", "Liquidités", "Épargne", "Investissements", "Patrimoine Net"
        ])
        for c in range(5):
            self.table_snapshots.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        self.table_snapshots.verticalHeader().setVisible(False)
        alloc_layout.addWidget(self.table_snapshots, stretch=1)

        self.tabs.addTab(tab_alloc, "🛡️ Allocation & Historique")

        layout.addWidget(self.tabs, stretch=1)

    def refresh(self):
        summary = self.patrimoine_service.get_summary()
        self.card_net.set_value(format_amount(summary.net_worth))
        self.card_savings.set_value(format_amount(summary.savings_total))
        self.card_investments.set_value(format_amount(summary.investments_total))
        self.card_loans.set_value(format_amount(summary.loans_total))

        sign = "+" if summary.portfolio_gain_loss >= 0 else ""
        color = "#10B981" if summary.portfolio_gain_loss >= 0 else "#EF4444"
        self.lbl_portfolio_perf.setText(
            f"Performance latente : <span style='color:{color}'>{sign}{format_amount(summary.portfolio_gain_loss)} ({sign}{summary.portfolio_gain_loss_pct:.2f} %)</span>"
        )

        # 1. Investissements
        investments = self.investment_repo.list_all()
        total_port = sum(i.total_value for i in investments)
        self.table_investments.setUpdatesEnabled(False)
        self.table_investments.blockSignals(True)
        try:
            self.table_investments.setRowCount(len(investments))

            for row, inv in enumerate(investments):
                lbl_item = QTableWidgetItem(inv.label)
                code_str = inv.isin or inv.ticker or "—"
                if inv.isin and inv.ticker:
                    code_str = f"{inv.isin} ({inv.ticker})"
                isin_item = QTableWidgetItem(code_str)
                type_item = QTableWidgetItem(inv.type.label)
                qty_item = QTableWidgetItem(f"{inv.quantity:.2f}")
                pru_item = QTableWidgetItem(format_amount(inv.pru if inv.pru > 0 else inv.unit_price))
                price_item = QTableWidgetItem(format_amount(inv.unit_price))
                val_item = QTableWidgetItem(format_amount(inv.total_value))
                val_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                gl_sign = "+" if inv.gain_loss >= 0 else ""
                gl_item = QTableWidgetItem(f"{gl_sign}{format_amount(inv.gain_loss)} ({gl_sign}{inv.gain_loss_percent:.1f}%)")
                gl_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                gl_item.setForeground(Qt.GlobalColor.green if inv.gain_loss >= 0 else Qt.GlobalColor.red)

                weight = (inv.total_value / total_port * 100.0) if total_port > 0 else 0.0
                weight_item = QTableWidgetItem(f"{weight:.1f} %")
                weight_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                self.table_investments.setItem(row, 0, lbl_item)
                self.table_investments.setItem(row, 1, isin_item)
                self.table_investments.setItem(row, 2, type_item)
                self.table_investments.setItem(row, 3, qty_item)
                self.table_investments.setItem(row, 4, pru_item)
                self.table_investments.setItem(row, 5, price_item)
                self.table_investments.setItem(row, 6, val_item)
                self.table_investments.setItem(row, 7, gl_item)
                self.table_investments.setItem(row, 8, weight_item)
        finally:
            self.table_investments.blockSignals(False)
            self.table_investments.setUpdatesEnabled(True)

        # 2. Crédits & Loan Planner
        loans = self.loan_repo.list_all()
        accounts_map = {a.id: a for a in self.account_repo.list_all()}
        self.table_loans.setUpdatesEnabled(False)
        self.table_loans.blockSignals(True)
        self.combo_sim_loan.blockSignals(True)
        try:
            self.table_loans.setRowCount(len(loans))
            self.combo_sim_loan.clear()
            for row, ln in enumerate(loans):
                acc_name = accounts_map[ln.account_id].name if ln.account_id in accounts_map else f"Prêt #{ln.id}"
                self.combo_sim_loan.addItem(f"🏦 {acc_name} ({format_amount(ln.remaining_amount)})", ln.id)

                repaid_item = QTableWidgetItem(f"+{format_amount(ln.principal_repaid)}")
                repaid_item.setForeground(Qt.GlobalColor.green)

                self.table_loans.setItem(row, 0, QTableWidgetItem(acc_name))
                self.table_loans.setItem(row, 1, QTableWidgetItem(format_amount(ln.initial_amount)))
                self.table_loans.setItem(row, 2, repaid_item)
                self.table_loans.setItem(row, 3, QTableWidgetItem(format_amount(ln.remaining_amount)))
                self.table_loans.setItem(row, 4, QTableWidgetItem(f"{ln.interest_rate:.2f}% + {ln.insurance_rate:.2f}%"))
                self.table_loans.setItem(row, 5, QTableWidgetItem(format_amount(ln.monthly_payment)))

                repaid_pct = ln.repaid_percentage
                pbar = QProgressBar()
                pbar.setValue(max(0, min(100, int(repaid_pct))))
                pbar.setFormat(f"{repaid_pct:.1f}% ({format_amount(ln.principal_repaid)})")
                self.table_loans.setCellWidget(row, 6, pbar)

                act_widget = QWidget()
                act_layout = QHBoxLayout(act_widget)
                act_layout.setContentsMargins(4, 2, 4, 2)
                act_layout.setSpacing(4)

                btn_pmt = QPushButton("✅ Échéance")
                btn_pmt.setToolTip("Pointer une échéance mensuelle ou un remboursement anticipé")
                btn_pmt.clicked.connect(lambda _=False, lid=ln.id: self._on_record_loan_payment(lid))
                act_layout.addWidget(btn_pmt)

                btn_edit = QPushButton("✏️")
                btn_edit.setFixedWidth(32)
                btn_edit.setProperty("class", "Secondary")
                btn_edit.setToolTip("Modifier les paramètres du prêt")
                btn_edit.clicked.connect(lambda _=False, lid=ln.id: self._on_edit_loan(lid))
                act_layout.addWidget(btn_edit)

                self.table_loans.setCellWidget(row, 7, act_widget)
        finally:
            self.combo_sim_loan.blockSignals(False)
            self.table_loans.blockSignals(False)
            self.table_loans.setUpdatesEnabled(True)
        self._refresh_loan_simulation()

        # 3. Allocation & Snapshots
        while self.alloc_bars_layout.count():
            item = self.alloc_bars_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for alloc in self.patrimoine_service.get_asset_allocation(summary=summary):
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 2, 0, 2)
            hl.addWidget(QLabel(f"<b>{alloc['label']}</b> ({format_amount(alloc['amount'])})"), stretch=1)
            pb = QProgressBar()
            pb.setValue(int(alloc["percentage"]))
            pb.setFormat(f"{alloc['percentage']:.1f}%")
            pb.setFixedWidth(240)
            hl.addWidget(pb)
            self.alloc_bars_layout.addWidget(w)

        snaps = self.patrimoine_service.get_net_worth_history(limit=12, summary=summary)
        self.table_snapshots.setUpdatesEnabled(False)
        self.table_snapshots.blockSignals(True)
        try:
            self.table_snapshots.setRowCount(len(snaps))
            for r_idx, sn in enumerate(snaps):
                self.table_snapshots.setItem(r_idx, 0, QTableWidgetItem(sn["snapshot_date"]))
                self.table_snapshots.setItem(r_idx, 1, QTableWidgetItem(format_amount(sn["checking_total"])))
                self.table_snapshots.setItem(r_idx, 2, QTableWidgetItem(format_amount(sn["savings_total"])))
                self.table_snapshots.setItem(r_idx, 3, QTableWidgetItem(format_amount(sn["investments_total"])))
                self.table_snapshots.setItem(r_idx, 4, QTableWidgetItem(format_amount(sn["net_worth"])))
        finally:
            self.table_snapshots.blockSignals(False)
            self.table_snapshots.setUpdatesEnabled(True)

    def _refresh_loan_simulation(self):
        loan_id = self.combo_sim_loan.currentData()
        if not loan_id:
            self.table_amortization.setRowCount(0)
            return
        loan = self.loan_repo.get_by_id(loan_id)
        if not loan:
            return

        rep_summary = self.loan_service.get_repayment_summary(loan)
        sim = self.loan_service.simulate_early_payoff(
            loan,
            extra_monthly=self.spin_extra_monthly.value(),
            lump_sum=self.spin_lump_sum.value(),
        )
        years_saved = sim.months_saved // 12
        rem_months = sim.months_saved % 12
        self.lbl_sim_results.setText(
            f"✅ Capital déjà remboursé : <b>{format_amount(rep_summary['principal_repaid'])} ({rep_summary['repaid_percentage']:.1f}%)</b>   |   "
            f"📌 Prochaine échéance : <b>{format_amount(rep_summary['next_principal'])} capital</b> + "
            f"<b>{format_amount(rep_summary['next_interest'] + rep_summary['next_insurance'])} int./assur.</b><br>"
            f"⏱️ Temps gagné : <b>{years_saved} an(s) et {rem_months} mois</b> ({sim.accelerated_months} mois au lieu de {sim.baseline_months})   |   "
            f"💰 Coût économisé (Intérêts + Assur.) : <b>{format_amount(sim.total_cost_saved)}</b>   |   "
            f"📅 Fin du prêt : <b>{format_date_fr(sim.payoff_date_accelerated)}</b>"
        )

        sched = sim.accelerated_schedule
        self.table_amortization.setUpdatesEnabled(False)
        self.table_amortization.blockSignals(True)
        try:
            self.table_amortization.setRowCount(len(sched))
            for row, r in enumerate(sched):
                self.table_amortization.setItem(row, 0, QTableWidgetItem(str(r.period)))
                self.table_amortization.setItem(row, 1, QTableWidgetItem(format_date_fr(r.payment_date)))
                self.table_amortization.setItem(row, 2, QTableWidgetItem(format_amount(r.payment_total)))
                self.table_amortization.setItem(row, 3, QTableWidgetItem(format_amount(r.principal_paid)))
                self.table_amortization.setItem(row, 4, QTableWidgetItem(format_amount(r.interest_paid + r.insurance_paid)))
                self.table_amortization.setItem(row, 5, QTableWidgetItem(format_amount(r.remaining_balance)))
        finally:
            self.table_amortization.blockSignals(False)
            self.table_amortization.setUpdatesEnabled(True)

    def _on_add_investment(self):
        accounts = self.account_repo.list_all()
        if not accounts:
            return

        dlg = AddInvestmentDialog(accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            inv = Investment(
                account_id=data.get("account_id") or accounts[0].id or 1,
                label=data["label"],
                isin=data.get("isin"),
                ticker=data.get("ticker"),
                type=data.get("type", InvestmentType.STOCK),
                quantity=data["quantity"],
                pru=data.get("pru", data["unit_price"]),
                unit_price=data["unit_price"],
                total_value=data["total_value"],
                dividends_received=data.get("dividends_received", 0.0),
            )
            inv.recompute_metrics()
            self.investment_repo.create(inv)
            self.refresh()

    def _on_refresh_quotes(self):
        updated = self.patrimoine_service.refresh_live_quotes()
        self.refresh()
        QMessageBox.information(
            self,
            "Actualisation des cours",
            f"📈 {updated} ligne(s) d'investissement dotée(s) d'un Ticker ont été mises à jour.",
        )

    def _on_add_loan(self):
        accounts = self.account_repo.list_all()
        if not accounts:
            QMessageBox.warning(self, "Aucun compte", "Créez d'abord un compte (ex: type Prêt / Crédit) dans les Paramètres.")
            return
        dlg = AddLoanDialog(accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            loan = dlg.get_loan()
            self.loan_service.create_or_update_loan(loan)
            self.refresh()

    def _on_edit_loan(self, loan_id: int | None):
        if not loan_id:
            return
        loan = self.loan_repo.get_by_id(loan_id)
        if not loan:
            return
        accounts = self.account_repo.list_all()
        dlg = AddLoanDialog(accounts, existing_loan=loan, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated_loan = dlg.get_loan()
            self.loan_service.create_or_update_loan(updated_loan, allow_zero_remaining=True)
            self.refresh()

    def _on_record_loan_payment(self, loan_id: int | None = None):
        target_id = loan_id or self.combo_sim_loan.currentData()
        if not target_id:
            QMessageBox.information(
                self,
                "Aucun prêt sélectionné",
                "Configurez d'abord un prêt immobilier ou un crédit pour pointer une échéance.",
            )
            return
        loan = self.loan_repo.get_by_id(target_id)
        if not loan or loan.id is None:
            return

        accounts = self.account_repo.list_all()
        acc_map = {a.id: a for a in accounts}
        loan_name = acc_map[loan.account_id].name if loan.account_id in acc_map else f"Prêt #{loan.id}"

        dlg = RecordLoanPaymentDialog(loan, loan_name, accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            res = self.loan_service.record_payment(
                loan_id=loan.id,
                extra_principal=data["extra_principal"],
                payment_date=data["payment_date"],
                checking_account_id=data["checking_account_id"],
                include_regular_installment=data["include_regular_installment"],
            )
            self.refresh()
            QMessageBox.information(
                self,
                "Échéance enregistrée",
                f"✅ Remboursement pointé sur {loan_name} :\n"
                f"• Capital amorti : +{format_amount(res['principal_paid'])}\n"
                f"• Intérêts + Assurance : {format_amount(res['interest_paid'] + res['insurance_paid'])}\n"
                f"• Capital total remboursé : {format_amount(res['principal_repaid'])} ({res['repaid_percentage']:.1f}%)\n"
                f"• Nouveau capital restant dû : {format_amount(res['remaining_amount'])}",
            )
