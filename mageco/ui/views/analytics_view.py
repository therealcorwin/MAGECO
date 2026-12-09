"""Vue Analyses & Rapports (Phase 4) — Graphiques Revenus/Dépenses, Patrimoine Net, Insights & Flux Sankey."""
from __future__ import annotations

import sqlite3
from datetime import date

import matplotlib
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.services.analytics_service import AnalyticsService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.ui.widgets.summary_card import SummaryCard
from mageco.utils.currency import format_amount, is_privacy_mode


class AnalyticsView(QWidget):
    """Vue analytique complète inspirée de YNAB Reflect, ezBookkeeping Insights et Sure Sankey."""

    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.analytics_service = AnalyticsService(conn)
        self.patrimoine_service = PatrimoineService(conn)

        today = date.today()
        self.current_year = today.year
        self.current_month = today.month
        self._dirty_tabs: set[int] = set()
        self._cached_history: list[dict] = []
        self._cached_sankey: dict = {}

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # En-tête
        header = QHBoxLayout()
        title = QLabel("Analyses & Rapports Financiers")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        header.addWidget(title)
        header.addStretch()

        self.period_combo = QComboBox()
        self.period_combo.addItem("📅 Mois en cours", "current_month")
        self.period_combo.addItem("📆 Année en cours", "current_year")
        self.period_combo.addItem("♾️ Tout l'historique", "all_time")
        self.period_combo.currentIndexChanged.connect(self.refresh)
        header.addWidget(QLabel("Période :"))
        header.addWidget(self.period_combo)

        self.btn_refresh = QPushButton("🔄 Actualiser")
        self.btn_refresh.setProperty("class", "Secondary")
        self.btn_refresh.clicked.connect(self.refresh)
        header.addWidget(self.btn_refresh)
        layout.addLayout(header)

        # KPIs Analytiques
        kpi_layout = QHBoxLayout()
        kpi_layout.setSpacing(14)
        self.card_savings_rate = SummaryCard("Taux d'Épargne", "0,0 %", "🎯", "#10B981")
        self.card_net_cashflow = SummaryCard("Cash-Flow Net", "0,00 €", "💸", "#3B82F6")
        self.card_avg_expense = SummaryCard("Dépense Mensuelle Moy.", "0,00 €", "📊", "#F59E0B")
        self.card_top_cat = SummaryCard("1er Poste de Dépense", "—", "🔥", "#EF4444")

        kpi_layout.addWidget(self.card_savings_rate)
        kpi_layout.addWidget(self.card_net_cashflow)
        kpi_layout.addWidget(self.card_avg_expense)
        kpi_layout.addWidget(self.card_top_cat)
        layout.addLayout(kpi_layout)

        # Onglets de Rapports
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #334155;
                border-radius: 8px;
                background-color: #1E1E26;
                padding: 10px;
            }
            QTabBar::tab {
                background: #181820;
                color: #94A3B8;
                font-weight: 600;
                padding: 9px 18px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                background: #3B82F6;
                color: #FFFFFF;
            }
        """)

        # --- Onglet 1 : Revenus vs Dépenses & Taux d'Épargne ---
        tab_cashflow = QWidget()
        cf_layout = QVBoxLayout(tab_cashflow)
        self.fig_cashflow = Figure(figsize=(8, 4), facecolor="#1E1E26", layout="constrained")
        self.canvas_cashflow = FigureCanvas(self.fig_cashflow)
        cf_layout.addWidget(self.canvas_cashflow)
        self.tabs.addTab(tab_cashflow, "📊 Revenus vs Dépenses (12 mois)")

        # --- Onglet 2 : Explorateur de Dépenses (Insights Explorer) ---
        tab_breakdown = QWidget()
        bd_layout = QVBoxLayout(tab_breakdown)

        dim_bar = QHBoxLayout()
        dim_bar.addWidget(QLabel("<b>Analyser les dépenses par :</b>"))
        self.dim_combo = QComboBox()
        self.dim_combo.addItem("📁 Catégorie détaillée", "category")
        self.dim_combo.addItem("🏠 Groupe de catégories parent", "parent_category")
        self.dim_combo.addItem("🏪 Bénéficiaire / Enseigne (Payee)", "payee")
        self.dim_combo.addItem("🏷️ Tag (#Vacances, #Travaux...)", "tag")
        self.dim_combo.currentIndexChanged.connect(self._refresh_breakdown_tab)
        dim_bar.addWidget(self.dim_combo)
        dim_bar.addStretch()
        bd_layout.addLayout(dim_bar)

        bd_split = QHBoxLayout()
        self.fig_donut = Figure(figsize=(4.5, 4), facecolor="#1E1E26", layout="constrained")
        self.canvas_donut = FigureCanvas(self.fig_donut)
        bd_split.addWidget(self.canvas_donut, stretch=1)

        self.table_breakdown = QTableWidget()
        self.table_breakdown.setColumnCount(3)
        self.table_breakdown.setHorizontalHeaderLabels(["Élément", "Montant", "Part (%)"])
        bd_hdr = self.table_breakdown.horizontalHeader()
        bd_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        bd_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table_breakdown.setColumnWidth(1, 120)
        bd_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_breakdown.setColumnWidth(2, 90)
        self.table_breakdown.verticalHeader().setVisible(False)
        self.table_breakdown.verticalHeader().setDefaultSectionSize(32)
        bd_split.addWidget(self.table_breakdown, stretch=1)

        bd_layout.addLayout(bd_split)
        self.tabs.addTab(tab_breakdown, "🍩 Répartition des Dépenses (Insights)")

        # --- Onglet 3 : Évolution du Patrimoine Net ---
        tab_nw = QWidget()
        nw_layout = QVBoxLayout(tab_nw)
        self.fig_nw = Figure(figsize=(8, 4), facecolor="#1E1E26", layout="constrained")
        self.canvas_nw = FigureCanvas(self.fig_nw)
        nw_layout.addWidget(self.canvas_nw)
        self.tabs.addTab(tab_nw, "🏛️ Évolution du Patrimoine Net")

        # --- Onglet 4 : Flux Cash-Flow / Diagramme de Sankey (Style Sure & Budgero) ---
        tab_sankey = QWidget()
        sk_layout = QVBoxLayout(tab_sankey)
        self.fig_sankey = Figure(figsize=(8, 4.2), facecolor="#1E1E26", layout="constrained")
        self.canvas_sankey = FigureCanvas(self.fig_sankey)
        sk_layout.addWidget(self.canvas_sankey)
        self.tabs.addTab(tab_sankey, "🌊 Flux Cash-Flow (Money Map / Sankey)")
        self.tabs.currentChanged.connect(self._on_tab_changed)

        layout.addWidget(self.tabs, stretch=1)

    def showEvent(self, event):
        super().showEvent(event)
        curr = self.tabs.currentIndex()
        if curr in self._dirty_tabs:
            self._render_tab(curr)

    def _on_tab_changed(self, index: int):
        if index in self._dirty_tabs:
            self._render_tab(index)

    def _render_tab(self, index: int):
        self._dirty_tabs.discard(index)
        if index == 0:
            self._refresh_cashflow_chart(self._cached_history)
        elif index == 1:
            self._refresh_breakdown_tab()
        elif index == 2:
            self._refresh_net_worth_chart()
        elif index == 3:
            self._refresh_sankey_chart(self._cached_sankey)

    def _get_filter_period(self) -> tuple[int | None, int | None]:
        today = date.today()
        mode = self.period_combo.currentData()
        if mode == "current_month":
            return today.year, today.month
        elif mode == "current_year":
            return today.year, None
        return None, None

    def refresh(self):
        y, m = self._get_filter_period()
        history = self.analytics_service.get_monthly_cashflow_history(months=12)
        sankey = self.analytics_service.get_sankey_flows(year=y, month=m)
        self._cached_history = history
        self._cached_sankey = sankey

        # KPIs
        inc = sankey["total_income"]
        exp = sankey["total_expense"]
        net = inc - exp
        rate = (net / inc * 100.0) if inc > 0 else 0.0

        self.card_savings_rate.set_value("•••• %" if is_privacy_mode() else f"{rate:.1f} %")
        self.card_net_cashflow.set_value(format_amount(net))

        active_months = [h["expense"] for h in history if h["expense"] > 0]
        avg_exp = sum(active_months) / len(active_months) if active_months else 0.0
        self.card_avg_expense.set_value(format_amount(avg_exp))

        groups = sankey["expense_groups"]
        if groups:
            top = groups[0]
            self.card_top_cat.set_value(f"{top['label']} ({format_amount(top['amount'])})")
        else:
            self.card_top_cat.set_value("Aucune dépense")

        self._dirty_tabs = {0, 1, 2, 3}
        if self.isVisible():
            self._render_tab(self.tabs.currentIndex())

    def _refresh_cashflow_chart(self, history: list[dict]):
        self.fig_cashflow.clear()
        ax = self.fig_cashflow.add_subplot(111)
        ax.set_facecolor("#21212B")

        labels = [h["label"] for h in history]
        incomes = [h["income"] for h in history]
        expenses = [h["expense"] for h in history]

        if labels:
            ax.grouped_bar(
                {"Revenus": incomes, "Dépenses": expenses},
                tick_labels=labels,
                colors=["#10B981", "#EF4444"],
                alpha=0.9,
            )
            ax.tick_params(axis="x", labelrotation=30, colors="#CBD5E1", labelsize=9)
            ax.tick_params(axis="y", colors="#CBD5E1")
            ax.legend(facecolor="#1E1E26", edgecolor="#334155", labelcolor="#FFFFFF")
        else:
            ax.text(0.5, 0.5, "Aucune opération sur la période", ha="center", va="center", color="#94A3B8")
            ax.axis("off")

        for spine in ax.spines.values():
            spine.set_color("#334155")
        ax.set_title("Évolution Revenus vs Dépenses (12 derniers mois)", color="#FFFFFF", fontsize=11, pad=10)
        self.canvas_cashflow.draw_idle()

    def _refresh_breakdown_tab(self):
        y, m = self._get_filter_period()
        dimension = self.dim_combo.currentData() or "category"
        items = self.analytics_service.get_spending_breakdown(year=y, month=m, dimension=dimension)

        self.table_breakdown.setUpdatesEnabled(False)
        self.table_breakdown.blockSignals(True)
        try:
            self.table_breakdown.setRowCount(len(items))
            for row, it in enumerate(items):
                lbl_item = QTableWidgetItem(f"{it['icon']} {it['label']}")
                amt_item = QTableWidgetItem(format_amount(it["amount"]))
                amt_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                pct_item = QTableWidgetItem(f"{it['percentage']:.1f} %")
                pct_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                self.table_breakdown.setItem(row, 0, lbl_item)
                self.table_breakdown.setItem(row, 1, amt_item)
                self.table_breakdown.setItem(row, 2, pct_item)
        finally:
            self.table_breakdown.blockSignals(False)
            self.table_breakdown.setUpdatesEnabled(True)

        self.fig_donut.clear()
        ax = self.fig_donut.add_subplot(111)
        ax.set_facecolor("#1E1E26")

        if items:
            fallback_palette = list(matplotlib.color_sequences["petroff10"])
            top_items = items[:7]
            values = [i["amount"] for i in top_items]
            labels = [i["label"][:18] for i in top_items]
            colors = [
                i["color"] or fallback_palette[idx % len(fallback_palette)]
                for idx, i in enumerate(top_items)
            ]
            wedges, texts, autotexts = ax.pie(
                values,
                labels=labels,
                colors=colors,
                autopct="%1.0f%%",
                startangle=140,
                pctdistance=0.78,
                wedgeprops={"width": 0.42, "edgecolor": "#1E1E26"},
                textprops={"color": "#E2E2EA", "fontsize": 8},
            )
            for autotext in autotexts:
                autotext.set_color("#FFFFFF")
                autotext.set_fontweight("bold")
        else:
            ax.text(0.5, 0.5, "Aucune dépense sur la période", ha="center", va="center", color="#94A3B8")
            ax.axis("off")

        self.canvas_donut.draw_idle()

    def _refresh_net_worth_chart(self):
        history = self.patrimoine_service.get_net_worth_history(limit=12)
        self.fig_nw.clear()
        ax = self.fig_nw.add_subplot(111)
        ax.set_facecolor("#21212B")

        if history:
            labels = [h["snapshot_date"][:7] for h in history]
            assets = [h["checking_total"] + h["savings_total"] + h["investments_total"] for h in history]
            loans = [-abs(h["loans_total"]) for h in history]
            net_worth = [h["net_worth"] for h in history]
            x = list(range(len(labels)))

            ax.bar(x, assets, width=0.45, label="Actifs Bruts", color="#3B82F6", alpha=0.8)
            ax.bar(x, loans, width=0.45, label="Dettes / Crédits", color="#EF4444", alpha=0.8)
            ax.plot(x, net_worth, color="#10B981", marker="o", linewidth=2.5, label="Patrimoine Net")

            ax.set_xticks(x)
            ax.set_xticklabels(labels, color="#CBD5E1", fontsize=9)
            ax.tick_params(axis="y", colors="#CBD5E1")
            ax.axhline(0, color="#475569", linewidth=1)
            ax.legend(facecolor="#1E1E26", edgecolor="#334155", labelcolor="#FFFFFF")
        else:
            ax.text(0.5, 0.5, "Aucun historique de patrimoine disponible", ha="center", va="center", color="#94A3B8")

        for spine in ax.spines.values():
            spine.set_color("#334155")
        ax.set_title("Évolution Actifs vs Passifs & Patrimoine Net", color="#FFFFFF", fontsize=11, pad=10)
        self.canvas_nw.draw_idle()

    def _refresh_sankey_chart(self, sankey: dict):
        """Dessine la carte des flux Cash-Flow (Entrées -> Répartition Sorties & Épargne)."""
        self.fig_sankey.clear()
        ax = self.fig_sankey.add_subplot(111)
        ax.set_facecolor("#21212B")

        outflows = list(sankey["expense_groups"][:6])
        if sankey["net_savings"] > 0:
            outflows.insert(
                0,
                {
                    "label": "Épargne Nette Dégagée",
                    "amount": sankey["net_savings"],
                    "color": "#10B981",
                },
            )

        if outflows:
            labels = [o["label"] for o in outflows][::-1]
            amounts = [o["amount"] for o in outflows][::-1]
            colors = [o.get("color") or "#3B82F6" for o in outflows][::-1]
            y_pos = list(range(len(labels)))

            bars = ax.barh(y_pos, amounts, color=colors, height=0.58, alpha=0.9)
            ax.set_yticks(y_pos)
            ax.set_yticklabels(labels, color="#E2E2EA", fontsize=9)
            ax.tick_params(axis="x", colors="#CBD5E1")

            for bar, amt in zip(bars, amounts, strict=False):
                ax.text(
                    bar.get_width() + (max(amounts) * 0.015 if amounts else 1),
                    bar.get_y() + bar.get_height() / 2,
                    format_amount(amt),
                    va="center",
                    color="#FFFFFF",
                    fontsize=9,
                    fontweight="bold",
                )
            ax.set_xlim(0, max(amounts) * 1.25 if amounts and max(amounts) > 0 else 100)
        else:
            ax.text(0.5, 0.5, "Aucun flux enregistré sur la période", ha="center", va="center", color="#94A3B8")

        for spine in ax.spines.values():
            spine.set_color("#334155")
        ax.set_title(
            f"Flux Cash-Flow — Revenus : {format_amount(sankey['total_income'])} → Dépenses : {format_amount(sankey['total_expense'])} | Épargne : {format_amount(sankey['net_savings'])}",
            color="#FFFFFF",
            fontsize=10.5,
            pad=10,
        )
        self.canvas_sankey.draw_idle()
