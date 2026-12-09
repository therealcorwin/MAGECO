"""Vue de gestion et de suivi des budgets mensuels Dual-Mode (Mode Simple <-> Mode Hybride Souple)."""
from __future__ import annotations

import html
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
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mageco.db.repositories.category_repo import CategoryRepository
from mageco.models.budget import BudgetMode, TargetType
from mageco.models.category import CategoryType
from mageco.services.budget_service import BudgetService
from mageco.ui.forms import Ui_BudgetLimitDialog
from mageco.utils.currency import format_amount
from mageco.utils.date_utils import format_month_year


class SetBudgetLimitDialog(QDialog):
    def __init__(self, category_name: str, current_limit: float, parent=None):
        super().__init__(parent)
        self.ui = Ui_BudgetLimitDialog()
        self.ui.setupUi(self)
        self.ui.category_label.setText(f"Plafond mensuel alloué pour <b>{html.escape(category_name)}</b> :")
        self.ui.spin_limit.setValue(current_limit)

    def get_limit(self) -> float:
        return self.ui.spin_limit.value()


class AddCategoryBudgetDialog(QDialog):
    """Dialogue permettant de choisir n'importe quelle catégorie de dépense et de définir son budget."""

    def __init__(self, categories: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Définir un budget de catégorie")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.cat_combo = QComboBox()
        for c in categories:
            self.cat_combo.addItem(f"{c.icon or '📁'} {c.name}", c.id)
        form.addRow("Catégorie :", self.cat_combo)

        self.spin_limit = QDoubleSpinBox()
        self.spin_limit.setRange(0.0, 1_000_000.0)
        self.spin_limit.setDecimals(2)
        self.spin_limit.setValue(200.0)
        self.spin_limit.setSuffix(" €")
        form.addRow("Montant mensuel alloué :", self.spin_limit)

        self.chk_rollover = QCheckBox("🔄 Reporter le solde non dépensé au mois suivant (Enveloppe)")
        form.addRow("", self.chk_rollover)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_data(self) -> tuple[int | None, float, bool]:
        return (
            self.cat_combo.currentData(),
            self.spin_limit.value(),
            self.chk_rollover.isChecked(),
        )


class BudgetView(QWidget):
    def __init__(self, conn: sqlite3.Connection, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.budget_service = BudgetService(conn)
        self.category_repo = CategoryRepository(conn)

        today = date.today()
        self.current_year = today.year
        self.current_month = today.month
        self.selected_category_id: int | None = None

        self._init_ui()
        self.refresh()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        # 1. En-tête : Titre + Sélecteur Dual-Mode (Simple <-> Hybride) + Navigation Mois
        header = QHBoxLayout()
        title = QLabel("Budgets mensuels")
        title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        header.addWidget(title)
        header.addSpacing(16)

        # Sélecteur Dual-Mode (Mode Simple vs Mode Hybride Souple)
        mode_box = QFrame()
        mode_box.setStyleSheet("""
            QFrame {
                background-color: #16161D;
                border: 1px solid #2E2E3E;
                border-radius: 8px;
                padding: 2px;
            }
        """)
        mode_layout = QHBoxLayout(mode_box)
        mode_layout.setContentsMargins(3, 3, 3, 3)
        mode_layout.setSpacing(4)

        self.btn_mode_simple = QPushButton("🔹 Mode Simple (Plafonds)")
        self.btn_mode_simple.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_simple.clicked.connect(lambda: self._switch_mode(BudgetMode.SIMPLE))

        self.btn_mode_hybrid = QPushButton("🔶 Mode Hybride Souple (Enveloppes)")
        self.btn_mode_hybrid.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_hybrid.clicked.connect(lambda: self._switch_mode(BudgetMode.HYBRID))

        mode_layout.addWidget(self.btn_mode_simple)
        mode_layout.addWidget(self.btn_mode_hybrid)
        header.addWidget(mode_box)

        header.addStretch()

        self.btn_prev = QPushButton("◀ Mois préc.")
        self.btn_prev.setProperty("class", "Secondary")
        self.btn_prev.clicked.connect(self._prev_month)

        self.month_label = QLabel("")
        self.month_label.setStyleSheet("font-size: 16px; font-weight: 700; color: #3B82F6; min-width: 140px;")
        self.month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_next = QPushButton("Mois suiv. ▶")
        self.btn_next.setProperty("class", "Secondary")
        self.btn_next.clicked.connect(self._next_month)

        header.addWidget(self.btn_prev)
        header.addWidget(self.month_label)
        header.addWidget(self.btn_next)
        layout.addLayout(header)

        # 2. Bandeau Cockpit Budgétaire (s'adapte selon Mode Simple ou Mode Hybride)
        self.cockpit_frame = QFrame()
        self.cockpit_frame.setProperty("class", "Card")
        cockpit_layout = QHBoxLayout(self.cockpit_frame)
        cockpit_layout.setContentsMargins(14, 10, 14, 10)

        self.lbl_cockpit_metrics = QLabel("")
        self.lbl_cockpit_metrics.setStyleSheet("font-size: 13px; color: #E2E2EA;")
        cockpit_layout.addWidget(self.lbl_cockpit_metrics, stretch=1)

        self.lbl_rta_badge = QLabel("")
        self.lbl_rta_badge.setStyleSheet("""
            background-color: rgba(16, 185, 129, 0.2);
            color: #34D399;
            border: 1px solid #10B981;
            border-radius: 8px;
            padding: 6px 14px;
            font-weight: 700;
            font-size: 13px;
        """)
        cockpit_layout.addWidget(self.lbl_rta_badge)

        # Auto-Assign en 1 clic
        self.combo_auto_assign = QComboBox()
        self.combo_auto_assign.addItem("⚡ Auto-Assign : Financer les objectifs", "underfunded")
        self.combo_auto_assign.addItem("📋 Copier le budget du mois dernier", "last_month")
        self.combo_auto_assign.addItem("📊 Allouer la moyenne (3 mois)", "avg_3m")
        self.combo_auto_assign.addItem("🧹 Réinitialiser le mois à 0 €", "reset")
        cockpit_layout.addWidget(self.combo_auto_assign)

        self.btn_auto_assign = QPushButton("Appliquer")
        self.btn_auto_assign.setProperty("class", "Secondary")
        self.btn_auto_assign.clicked.connect(self._on_auto_assign)
        cockpit_layout.addWidget(self.btn_auto_assign)

        layout.addWidget(self.cockpit_frame)

        # 3. Alertes bandeau (si dépassement)
        self.alert_frame = QFrame()
        self.alert_frame.setStyleSheet("""
            QFrame {
                background-color: rgba(239, 68, 68, 0.15);
                border: 1px solid #EF4444;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        self.alert_layout = QVBoxLayout(self.alert_frame)
        layout.addWidget(self.alert_frame)
        self.alert_frame.setVisible(False)

        # 4. Zone Centrale : Tableau des budgets + Panneau Inspecteur d'Objectifs (Targets)
        body_layout = QHBoxLayout()
        body_layout.setSpacing(14)

        self.table = QTableWidget()
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.cellClicked.connect(self._on_row_clicked)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)
        body_layout.addWidget(self.table, stretch=3)

        # Panneau Inspecteur Latéral (Targets, Rollover & Couverture de dépassement)
        self.inspector_panel = QFrame()
        self.inspector_panel.setObjectName("InspectorPanel")
        self.inspector_panel.setFixedWidth(300)
        insp_layout = QVBoxLayout(self.inspector_panel)
        insp_layout.setSpacing(10)

        self.insp_title = QLabel("🎯 Inspecteur & Objectifs")
        self.insp_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #38BDF8;")
        insp_layout.addWidget(self.insp_title)

        self.insp_cat_lbl = QLabel("Sélectionnez une catégorie dans le tableau")
        self.insp_cat_lbl.setWordWrap(True)
        self.insp_cat_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        insp_layout.addWidget(self.insp_cat_lbl)

        self.insp_avg_lbl = QLabel("Moyenne dépensée (3 mois) : —")
        self.insp_avg_lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        insp_layout.addWidget(self.insp_avg_lbl)

        self.chk_insp_rollover = QCheckBox("🔄 Reporter le solde restant (Rollover)")
        self.chk_insp_rollover.toggled.connect(self._on_toggle_rollover)
        insp_layout.addWidget(self.chk_insp_rollover)

        # Section Objectif (Target style YNAB)
        insp_layout.addWidget(QLabel("<b>Définir un Objectif (Target) :</b>"))
        self.combo_target_type = QComboBox()
        for tt in TargetType:
            self.combo_target_type.addItem(tt.label, tt)
        insp_layout.addWidget(self.combo_target_type)

        self.spin_target_amt = QDoubleSpinBox()
        self.spin_target_amt.setRange(0.0, 1_000_000.0)
        self.spin_target_amt.setDecimals(2)
        self.spin_target_amt.setSuffix(" €")
        insp_layout.addWidget(QLabel("Montant de l'objectif :"))
        insp_layout.addWidget(self.spin_target_amt)

        self.date_target = QDateEdit(QDate.currentDate().addMonths(6))
        self.date_target.setCalendarPopup(True)
        insp_layout.addWidget(QLabel("Date cible (si applicable) :"))
        insp_layout.addWidget(self.date_target)

        target_btns = QHBoxLayout()
        self.btn_save_target = QPushButton("💾 Fixer l'objectif")
        self.btn_save_target.clicked.connect(self._on_save_target)
        self.btn_del_target = QPushButton("🗑️")
        self.btn_del_target.setProperty("class", "Danger")
        self.btn_del_target.clicked.connect(self._on_delete_target)
        target_btns.addWidget(self.btn_save_target, stretch=1)
        target_btns.addWidget(self.btn_del_target)
        insp_layout.addLayout(target_btns)

        # Section Couvrir un dépassement (Roll with the punches)
        insp_layout.addSpacing(6)
        insp_layout.addWidget(QLabel("<b>🔄 Couvrir un dépassement depuis :</b>"))
        self.combo_cover_from = QComboBox()
        insp_layout.addWidget(self.combo_cover_from)
        self.btn_cover = QPushButton("Transférer pour couvrir")
        self.btn_cover.setProperty("class", "Secondary")
        self.btn_cover.clicked.connect(self._on_cover_overspending)
        insp_layout.addWidget(self.btn_cover)

        insp_layout.addStretch()
        body_layout.addWidget(self.inspector_panel)
        layout.addLayout(body_layout, stretch=1)

        # 5. Barre basse
        btn_layout = QHBoxLayout()
        help_lbl = QLabel("💡 Double-cliquez sur une ligne pour modifier son allocation, ou utilisez le sélecteur en haut pour tester les 2 modes.")
        help_lbl.setStyleSheet("color: #71717A; font-style: italic;")
        btn_layout.addWidget(help_lbl)
        btn_layout.addStretch()

        self.btn_add_budget = QPushButton("+ Définir un budget")
        self.btn_add_budget.clicked.connect(self._on_add_budget_clicked)
        btn_layout.addWidget(self.btn_add_budget)
        layout.addLayout(btn_layout)

    def _switch_mode(self, mode: BudgetMode):
        self.budget_service.set_budget_mode(mode)
        self.refresh()

    def _prev_month(self):
        if self.current_month == 1:
            self.current_month = 12
            self.current_year -= 1
        else:
            self.current_month -= 1
        self.refresh()

    def _next_month(self):
        if self.current_month == 12:
            self.current_month = 1
            self.current_year += 1
        else:
            self.current_month += 1
        self.refresh()

    def refresh(self):
        self.month_label.setText(format_month_year(self.current_year, self.current_month))
        cockpit = self.budget_service.get_monthly_cockpit(self.current_year, self.current_month)
        mode: BudgetMode = cockpit["mode"]
        lines: list[dict] = cockpit["lines"]
        self.current_lines = lines

        # Style actif du sélecteur Dual-Mode
        active_style = "background-color: #3B82F6; color: #FFFFFF; font-weight: 700; padding: 6px 12px; border-radius: 6px;"
        inactive_style = "background-color: transparent; color: #94A3B8; font-weight: 500; padding: 6px 12px; border-radius: 6px;"
        if mode == BudgetMode.SIMPLE:
            self.btn_mode_simple.setStyleSheet(active_style)
            self.btn_mode_hybrid.setStyleSheet(inactive_style)
            self.lbl_cockpit_metrics.setText(
                f"🔹 <b>Mode Simple (Plafonds mensuels)</b> — "
                f"Plafonds cumulés : <b>{format_amount(cockpit['total_assigned'])}</b> | "
                f"Dépensé ce mois : <b>{format_amount(cockpit['total_spent'])}</b>"
            )
            self.lbl_rta_badge.setText(f"Reste sur plafonds : {format_amount(cockpit['total_available'])}")
            self.lbl_rta_badge.setStyleSheet("""
                background-color: rgba(59, 130, 246, 0.2); color: #60A5FA;
                border: 1px solid #3B82F6; border-radius: 8px; padding: 6px 14px; font-weight: 700;
            """)
        else:
            self.btn_mode_simple.setStyleSheet(inactive_style)
            self.btn_mode_hybrid.setStyleSheet(active_style)
            self.lbl_cockpit_metrics.setText(
                f"🔶 <b>Mode Hybride Souple (Enveloppes)</b> — "
                f"Revenus : <b>{format_amount(cockpit['monthly_income'])}</b> | "
                f"Report M-1 : <b>{format_amount(cockpit['total_carried'])}</b> | "
                f"Alloué : <b>{format_amount(cockpit['total_assigned'])}</b> | "
                f"Dépensé : <b>{format_amount(cockpit['total_spent'])}</b>"
            )
            rta = cockpit["ready_to_assign"]
            self.lbl_rta_badge.setText(f"Prêt à assigner : {format_amount(rta)}")
            if rta >= 0:
                self.lbl_rta_badge.setStyleSheet("""
                    background-color: rgba(16, 185, 129, 0.2); color: #34D399;
                    border: 1px solid #10B981; border-radius: 8px; padding: 6px 14px; font-weight: 700;
                """)
            else:
                self.lbl_rta_badge.setStyleSheet("""
                    background-color: rgba(239, 68, 68, 0.2); color: #F87171;
                    border: 1px solid #EF4444; border-radius: 8px; padding: 6px 14px; font-weight: 700;
                """)

        # Alertes
        alerts = self.budget_service.get_alerts(self.current_year, self.current_month, lines=lines)
        while self.alert_layout.count():
            item = self.alert_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if alerts:
            self.alert_frame.setVisible(True)
            for a in alerts:
                safe_name = html.escape(str(a.category_name))
                if a.is_exceeded:
                    msg = f"⚠️ <b>Dépassement de budget :</b> {safe_name} ({format_amount(a.spent)} sur {format_amount(a.limit)} alloués)"
                else:
                    msg = f"⚠️ <b>Attention :</b> {safe_name} a atteint {a.percentage:.0f}% du budget."
                lbl = QLabel(msg)
                lbl.setStyleSheet("color: #F87171; font-weight: 500;")
                self.alert_layout.addWidget(lbl)
        else:
            self.alert_frame.setVisible(False)

        # Remplissage du tableau selon le mode actif
        if mode == BudgetMode.SIMPLE:
            self._populate_simple_table(lines)
        else:
            self._populate_hybrid_table(lines)

        # Mettre à jour la liste des enveloppes excédentaires pour couvrir un dépassement
        self.combo_cover_from.clear()
        for l in lines:
            avail = l["available_amount"] if mode == BudgetMode.HYBRID else l["remaining_amount"]
            if avail > 0:
                self.combo_cover_from.addItem(
                    f"{l['category_icon'] or '📁'} {l['category_name']} ({format_amount(avail)})",
                    l["category_id"],
                )

    def _populate_simple_table(self, lines: list[dict]):
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        try:
            self.table.setColumnCount(6)
            self.table.setHorizontalHeaderLabels([
                "Catégorie", "Plafond", "Moyenne (3m)", "Dépensé", "Reste", "Progression"
            ])
            hdr = self.table.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            for col in (1, 2, 3, 4):
                hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(col, 120)
            hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(5, 200)
            self.table.verticalHeader().setDefaultSectionSize(34)
            self.table.setRowCount(len(lines))

            for row, line in enumerate(lines):
                cat_text = f"{line['category_icon'] or '📁'} {line['category_name']}"
                cat_item = QTableWidgetItem(cat_text)

                limit_item = QTableWidgetItem(format_amount(line["limit_amount"]))
                limit_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                avg_item = QTableWidgetItem(format_amount(line.get("avg_3m_spent", 0.0)))
                avg_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                avg_item.setForeground(Qt.GlobalColor.gray)

                spent_item = QTableWidgetItem(format_amount(line["spent_amount"]))
                spent_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                remaining_item = QTableWidgetItem(format_amount(line["remaining_amount"]))
                remaining_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                pct = line["percentage_spent"]
                if pct > 100:
                    remaining_item.setForeground(Qt.GlobalColor.red)
                    bar_color = "#EF4444"
                elif pct >= 80:
                    bar_color = "#F59E0B"
                else:
                    bar_color = "#10B981"

                pbar = self._build_progress_bar(pct, bar_color)

                self.table.setItem(row, 0, cat_item)
                self.table.setItem(row, 1, limit_item)
                self.table.setItem(row, 2, avg_item)
                self.table.setItem(row, 3, spent_item)
                self.table.setItem(row, 4, remaining_item)
                self.table.setCellWidget(row, 5, pbar)
        finally:
            self.table.blockSignals(False)
            self.table.setUpdatesEnabled(True)

    def _populate_hybrid_table(self, lines: list[dict]):
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        try:
            self.table.setColumnCount(6)
            self.table.setHorizontalHeaderLabels([
                "Catégorie (Groupe)", "Report M-1 🔄", "Alloué ce mois", "Dépensé", "Disponible (Enveloppe)", "Objectif & Statut"
            ])
            hdr = self.table.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            for col in (1, 2, 3, 4):
                hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(col, 130)
            hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(5, 220)
            self.table.verticalHeader().setDefaultSectionSize(34)
            self.table.setRowCount(len(lines))

            for row, line in enumerate(lines):
                cat_text = f"{line['category_icon'] or '📁'} {line['category_name']}"
                cat_item = QTableWidgetItem(cat_text)

                roll_str = f"🔄 +{format_amount(line['carried_over'])}" if line["rollover_enabled"] else "—"
                roll_item = QTableWidgetItem(roll_str)
                roll_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                limit_item = QTableWidgetItem(format_amount(line["limit_amount"]))
                limit_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                spent_item = QTableWidgetItem(format_amount(line["spent_amount"]))
                spent_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                avail = line["available_amount"]
                avail_item = QTableWidgetItem(format_amount(avail))
                avail_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                t_status = line.get("target_status", "NONE")
                pct = line.get("percentage_hybrid", line["percentage_spent"])
                if avail < 0 or t_status == "OVERSPENT":
                    avail_item.setForeground(Qt.GlobalColor.red)
                    bar_color = "#EF4444"
                    badge = f"🔴 Dépassé ({format_amount(avail)})"
                elif t_status == "UNDERFUNDED":
                    avail_item.setForeground(Qt.GlobalColor.yellow)
                    bar_color = "#F59E0B"
                    badge = f"🟡 Manque {format_amount(line.get('underfunded_amount', 0.0))}"
                else:
                    avail_item.setForeground(Qt.GlobalColor.green)
                    bar_color = "#10B981"
                    badge = f"🟢 Financé ({pct:.0f}%)"

                pbar = self._build_progress_bar(pct, bar_color, custom_text=badge)

                self.table.setItem(row, 0, cat_item)
                self.table.setItem(row, 1, roll_item)
                self.table.setItem(row, 2, limit_item)
                self.table.setItem(row, 3, spent_item)
                self.table.setItem(row, 4, avail_item)
                self.table.setCellWidget(row, 5, pbar)
        finally:
            self.table.blockSignals(False)
            self.table.setUpdatesEnabled(True)

    @staticmethod
    def _build_progress_bar(pct: float, bar_color: str, custom_text: str | None = None) -> QProgressBar:
        pbar = QProgressBar()
        pbar.setValue(min(max(int(pct), 0), 100))
        pbar.setFormat(custom_text or f"{pct:.0f}%")
        pbar.setStyleSheet(f"""
            QProgressBar {{
                background-color: #1A1A24;
                border-radius: 4px;
                text-align: center;
                color: white;
                font-size: 10px;
                font-weight: 600;
                min-height: 18px;
            }}
            QProgressBar::chunk {{
                background-color: {bar_color};
                border-radius: 4px;
            }}
        """)
        return pbar

    def _on_row_clicked(self, row: int, column: int):
        if not hasattr(self, "current_lines") or row >= len(self.current_lines):
            return
        line = self.current_lines[row]
        self.selected_category_id = line["category_id"]

        safe_icon = html.escape(str(line['category_icon'] or '📁'))
        safe_cat = html.escape(str(line['category_name']))
        self.insp_cat_lbl.setText(f"Catégorie : <b>{safe_icon} {safe_cat}</b>")
        self.insp_avg_lbl.setText(f"Moyenne dépensée (3 mois) : <b>{format_amount(line.get('avg_3m_spent', 0.0))}</b>")

        self.chk_insp_rollover.blockSignals(True)
        self.chk_insp_rollover.setChecked(bool(line.get("rollover_enabled")))
        self.chk_insp_rollover.blockSignals(False)

        if line.get("target_type"):
            idx = self.combo_target_type.findData(TargetType(line["target_type"]))
            if idx >= 0:
                self.combo_target_type.setCurrentIndex(idx)
            self.spin_target_amt.setValue(float(line.get("target_amount") or 0.0))
        else:
            self.spin_target_amt.setValue(float(line["limit_amount"]))

    def _on_toggle_rollover(self, checked: bool):
        if not self.selected_category_id:
            return
        self.budget_service.set_category_rollover(
            self.selected_category_id, checked, self.current_year, self.current_month
        )
        self.refresh()

    def _on_save_target(self):
        if not self.selected_category_id:
            QMessageBox.information(self, "Sélection requise", "Sélectionnez d'abord une catégorie dans le tableau.")
            return
        t_type = self.combo_target_type.currentData()
        t_amt = self.spin_target_amt.value()
        qd = self.date_target.date()
        t_date = date(qd.year(), qd.month(), qd.day()) if t_type == TargetType.TARGET_BY_DATE else None

        self.budget_service.set_category_target(self.selected_category_id, t_type, t_amt, t_date)
        self.refresh()

    def _on_delete_target(self):
        if not self.selected_category_id:
            return
        self.budget_service.delete_category_target(self.selected_category_id)
        self.refresh()

    def _on_cover_overspending(self):
        if not self.selected_category_id:
            return
        from_cat_id = self.combo_cover_from.currentData()
        if not from_cat_id or from_cat_id == self.selected_category_id:
            return
        line = next((l for l in self.current_lines if l["category_id"] == self.selected_category_id), None)
        if not line:
            return
        deficit = abs(min(0.0, float(line["available_amount"])))
        amount_to_move = deficit if deficit > 0 else 50.0
        self.budget_service.cover_overspending(
            from_cat_id, self.selected_category_id, amount_to_move, self.current_year, self.current_month
        )
        self.refresh()

    def _on_auto_assign(self):
        strategy = self.combo_auto_assign.currentData() or "underfunded"
        self.budget_service.auto_assign(self.current_year, self.current_month, strategy=strategy)
        self.refresh()

    def _on_row_double_clicked(self, row: int, column: int):
        if not hasattr(self, "current_lines") or row >= len(self.current_lines):
            return
        line = self.current_lines[row]
        dlg = SetBudgetLimitDialog(line["category_name"], line["limit_amount"], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_limit = dlg.get_limit()
            self.budget_service.set_category_budget(
                line["category_id"], new_limit, self.current_year, self.current_month
            )
            self.refresh()

    def _on_add_budget_clicked(self):
        all_cats = [c for c in self.category_repo.list_all() if c.type == CategoryType.EXPENSE]
        if not all_cats:
            return

        dlg = AddCategoryBudgetDialog(all_cats, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            cat_id, new_limit, rollover = dlg.get_data()
            if cat_id:
                self.budget_service.set_category_budget(
                    cat_id, new_limit, self.current_year, self.current_month, rollover_enabled=rollover
                )
                self.refresh()
