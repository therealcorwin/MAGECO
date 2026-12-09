"""Vue Tableau de bord (Dashboard principal enrichi avec diagramme de Sankey et prévisions)."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.services.analytics_service import AnalyticsService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.services.schedule_service import ScheduleService
from mageco.ui.widgets.sankey_widget import SankeyWidget
from mageco.ui.widgets.summary_card import SummaryCard
from mageco.utils.currency import format_amount
from mageco.utils.date_utils import format_date_fr, format_month_year


class DashboardView(QWidget):
    """Vue principale du tableau de bord affichant les KPIs, le Sankey Cashflow et les opérations récentes."""

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.patrimoine_service = PatrimoineService(conn)
        self.schedule_service = ScheduleService(conn)
        self.analytics_service = AnalyticsService(conn)

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        # Zone défilable pour s'adapter à toutes les résolutions d'écran
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        content_widget = QWidget()
        main_layout = QVBoxLayout(content_widget)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(18)

        # En-tête
        header_layout = QHBoxLayout()
        today = date.today()
        self.title_label = QLabel("Tableau de bord")
        self.title_label.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")

        self.review_badge = QLabel("")
        self.review_badge.setStyleSheet("""
            background-color: rgba(245, 158, 11, 0.2);
            color: #FBBF24;
            border: 1px solid #F59E0B;
            border-radius: 12px;
            padding: 4px 12px;
            font-size: 12px;
            font-weight: 600;
        """)
        self.review_badge.setVisible(False)

        self.date_label = QLabel(format_month_year(today.year, today.month))
        self.date_label.setStyleSheet("font-size: 14px; color: #8E8EA0; font-weight: 500;")

        header_layout.addWidget(self.title_label)
        header_layout.addSpacing(12)
        header_layout.addWidget(self.review_badge)
        header_layout.addStretch()
        header_layout.addWidget(self.date_label)
        main_layout.addLayout(header_layout)

        # Cartes KPIs (5 indicateurs : Patrimoine, Courants, Revenus, Dépenses, Prévision 30j)
        kpi_layout = QHBoxLayout()
        kpi_layout.setSpacing(12)

        self.card_net_worth = SummaryCard("Patrimoine Net", "0,00 €", "🏛️", "#3B82F6")
        self.card_checking = SummaryCard("Comptes Courants", "0,00 €", "💳", "#10B981")
        self.card_income = SummaryCard("Revenus du mois", "0,00 €", "📈", "#10B981")
        self.card_expenses = SummaryCard("Dépenses du mois", "0,00 €", "📉", "#EF4444")
        self.card_forecast = SummaryCard("Solde Prévu (30j)", "0,00 €", "🔮", "#8B5CF6")

        kpi_layout.addWidget(self.card_net_worth, 1)
        kpi_layout.addWidget(self.card_checking, 1)
        kpi_layout.addWidget(self.card_income, 1)
        kpi_layout.addWidget(self.card_expenses, 1)
        kpi_layout.addWidget(self.card_forecast, 1)
        main_layout.addLayout(kpi_layout)

        # Carte Pleine Largeur : Diagramme Sankey de Flux de Trésorerie (Proposition 2)
        self.sankey_card = QFrame()
        self.sankey_card.setObjectName("SankeyCard")
        self.sankey_card.setStyleSheet("""
            QFrame#SankeyCard {
                background-color: #23232D;
                border: 1px solid #323242;
                border-radius: 10px;
            }
        """)
        sankey_card_layout = QVBoxLayout(self.sankey_card)
        sankey_card_layout.setContentsMargins(18, 14, 18, 14)
        sankey_card_layout.setSpacing(10)

        sankey_header = QHBoxLayout()
        sk_title = QLabel("🌊 Flux de trésorerie (Cashflow)")
        sk_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #FFFFFF;")
        sk_subtitle = QLabel("Revenus ➔ Cash-Flow ➔ Dépenses & Épargne")
        sk_subtitle.setStyleSheet("font-size: 12px; color: #94A3B8; margin-left: 8px;")

        self.sankey_period_combo = QComboBox()
        self.sankey_period_combo.setObjectName("SankeyPeriodCombo")
        self.sankey_period_combo.setStyleSheet("""
            QComboBox#SankeyPeriodCombo {
                background-color: #1A1A24;
                color: #E2E2EA;
                border: 1px solid #333344;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 9.5pt;
                font-weight: 600;
            }
            QComboBox#SankeyPeriodCombo::drop-down {
                border: none;
            }
            QComboBox#SankeyPeriodCombo QAbstractItemView {
                background-color: #1E1E28;
                color: #E2E2EA;
                font-size: 9.5pt;
                selection-background-color: #3B82F6;
                selection-color: #FFFFFF;
                border: 1px solid #333344;
                border-radius: 6px;
                outline: none;
            }
        """)
        self.sankey_period_combo.addItem("📅 Ce mois-ci", "current_month")
        self.sankey_period_combo.addItem("⏱️ 30 derniers jours", "30d")
        self.sankey_period_combo.addItem("🗓️ Année en cours", "year")
        self.sankey_period_combo.currentIndexChanged.connect(self._refresh_sankey)

        sankey_header.addWidget(sk_title)
        sankey_header.addWidget(sk_subtitle)
        sankey_header.addStretch()
        sankey_header.addWidget(self.sankey_period_combo)
        sankey_card_layout.addLayout(sankey_header)

        self.sankey_widget = SankeyWidget()
        sankey_card_layout.addWidget(self.sankey_widget)

        main_layout.addWidget(self.sankey_card)

        # Grille inférieure : Mes Comptes (gauche) & Dernières opérations (droite)
        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(16)

        # Cadre Comptes
        accounts_card = QFrame()
        accounts_card.setProperty("class", "Card")
        accounts_layout = QVBoxLayout(accounts_card)
        acc_title = QLabel("Mes Comptes")
        acc_title.setStyleSheet("font-size: 15px; font-weight: 700; margin-bottom: 8px;")
        accounts_layout.addWidget(acc_title)

        self.accounts_table = QTableWidget()
        self.accounts_table.setColumnCount(3)
        self.accounts_table.setHorizontalHeaderLabels(["Compte", "Banque", "Solde"])
        acc_hdr = self.accounts_table.horizontalHeader()
        acc_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        acc_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.accounts_table.setColumnWidth(1, 110)
        acc_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.accounts_table.setColumnWidth(2, 110)
        self.accounts_table.verticalHeader().setVisible(False)
        self.accounts_table.verticalHeader().setDefaultSectionSize(32)
        self.accounts_table.setShowGrid(False)
        self.accounts_table.setMinimumHeight(180)
        accounts_layout.addWidget(self.accounts_table)

        bottom_layout.addWidget(accounts_card, 1)

        # Cadre Dernières opérations
        tx_card = QFrame()
        tx_card.setProperty("class", "Card")
        tx_layout = QVBoxLayout(tx_card)
        tx_title = QLabel("Dernières opérations")
        tx_title.setStyleSheet("font-size: 15px; font-weight: 700; margin-bottom: 8px;")
        tx_layout.addWidget(tx_title)

        self.tx_table = QTableWidget()
        self.tx_table.setColumnCount(4)
        self.tx_table.setHorizontalHeaderLabels(["Date", "Compte", "Libellé", "Montant"])
        tx_hdr = self.tx_table.horizontalHeader()
        tx_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tx_table.setColumnWidth(0, 85)
        tx_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tx_table.setColumnWidth(1, 100)
        tx_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        tx_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tx_table.setColumnWidth(3, 95)
        self.tx_table.verticalHeader().setVisible(False)
        self.tx_table.verticalHeader().setDefaultSectionSize(32)
        self.tx_table.setShowGrid(False)
        self.tx_table.setMinimumHeight(180)
        tx_layout.addWidget(self.tx_table)

        bottom_layout.addWidget(tx_card, 1)

        main_layout.addLayout(bottom_layout)

        scroll.setWidget(content_widget)
        root_layout.addWidget(scroll)

    def _refresh_sankey(self):
        """Met à jour les flux du diagramme Sankey selon la période sélectionnée."""
        today = date.today()
        period = (
            self.sankey_period_combo.currentData()
            if hasattr(self, "sankey_period_combo")
            else "current_month"
        )
        if period == "30d":
            start_date = (today - timedelta(days=30)).isoformat()
            end_date = today.isoformat()
            sankey_data = self.analytics_service.get_sankey_flows(
                start_date=start_date, end_date=end_date
            )
        elif period == "year":
            sankey_data = self.analytics_service.get_sankey_flows(year=today.year)
        else:
            sankey_data = self.analytics_service.get_sankey_flows(
                year=today.year, month=today.month
            )

        self.sankey_widget.set_data(sankey_data)

    def refresh(self):
        """Met à jour toutes les données du dashboard et traite les échéances dues."""
        today = date.today()
        self.schedule_service.process_due_schedules(as_of=today)

        # Badge Review Queue
        needs_rev = self.tx_repo.count_needs_review()
        if needs_rev > 0:
            self.review_badge.setText(f"🔍 {needs_rev} opération(s) à vérifier")
            self.review_badge.setVisible(True)
        else:
            self.review_badge.setVisible(False)

        # Patrimoine
        summary = self.patrimoine_service.get_summary()
        self.card_net_worth.set_value(format_amount(summary.net_worth))
        self.card_checking.set_value(format_amount(summary.checking_total))

        # Mois courant
        month_summary = self.tx_repo.get_monthly_summary(today.year, today.month)
        self.card_income.set_value(format_amount(month_summary["income"]))
        self.card_expenses.set_value(format_amount(month_summary["expense"]))

        # Prévision 30j
        forecast = self.schedule_service.forecast_cashflow(days=30)
        self.card_forecast.set_value(format_amount(forecast["projected_balance"]))

        # Diagramme Sankey de trésorerie
        self._refresh_sankey()

        # Liste des comptes
        accounts = self.account_repo.list_all(only_active=True)
        self.accounts_table.setUpdatesEnabled(False)
        self.accounts_table.blockSignals(True)
        try:
            self.accounts_table.setRowCount(len(accounts))
            for row, acc in enumerate(accounts):
                name_item = QTableWidgetItem(f"{acc.name}")
                bank_item = QTableWidgetItem(acc.bank_name)
                balance_str = format_amount(acc.balance, acc.currency)
                balance_item = QTableWidgetItem(balance_str)
                balance_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if acc.balance < 0:
                    balance_item.setForeground(Qt.GlobalColor.red)
                else:
                    balance_item.setForeground(Qt.GlobalColor.white)

                self.accounts_table.setItem(row, 0, name_item)
                self.accounts_table.setItem(row, 1, bank_item)
                self.accounts_table.setItem(row, 2, balance_item)
        finally:
            self.accounts_table.blockSignals(False)
            self.accounts_table.setUpdatesEnabled(True)

        # Dernières opérations
        recent_txs = self.tx_repo.find(limit=10)
        accounts_map = {a.id: a for a in accounts}
        self.tx_table.setUpdatesEnabled(False)
        self.tx_table.blockSignals(True)
        try:
            self.tx_table.setRowCount(len(recent_txs))
            for row, tx in enumerate(recent_txs):
                acc_name = accounts_map[tx.account_id].name if tx.account_id in accounts_map else "Compte"
                date_item = QTableWidgetItem(format_date_fr(tx.date))
                acc_item = QTableWidgetItem(acc_name)
                label_item = QTableWidgetItem(f"{tx.status.icon} {tx.label_clean or tx.label_raw}")

                amount_str = format_amount(tx.amount, tx.currency)
                amount_item = QTableWidgetItem(amount_str)
                amount_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if tx.amount >= 0:
                    amount_item.setForeground(Qt.GlobalColor.green)
                else:
                    amount_item.setForeground(Qt.GlobalColor.white)

                self.tx_table.setItem(row, 0, date_item)
                self.tx_table.setItem(row, 1, acc_item)
                self.tx_table.setItem(row, 2, label_item)
                self.tx_table.setItem(row, 3, amount_item)
        finally:
            self.tx_table.blockSignals(False)
            self.tx_table.setUpdatesEnabled(True)
