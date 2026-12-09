"""Widget de diagramme de flux financiers Sankey (Cashflow) inspiré de Sure & Budgero."""
from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QToolTip, QWidget

from mageco.utils.currency import format_amount


class SankeyWidget(QWidget):
    """
    Composant vectoriel natif PySide6 dessinant un diagramme de Sankey fluide.
    Flux : [Sources de revenus (gauche)] ➔ [Nœud Cash-Flow (centre)] ➔ [Dépenses & Surplus/Déficit (droite)].
    """

    MARGIN_LEFT = 140.0
    MARGIN_RIGHT = 165.0
    MARGIN_Y = 30.0
    NODE_W = 8.0
    GAP = 8.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(300)
        self.setMouseTracking(True)

        self._data: dict[str, Any] = {}
        self._hovered_flow: dict[str, Any] | None = None
        self._interactive_paths: list[dict[str, Any]] = []
        self._layout_cache_key: tuple[float, float] | None = None
        self._cached_layout: dict[str, Any] | None = None

    def set_data(self, data: dict[str, Any]) -> None:
        """Met à jour les données du diagramme et redessine."""
        self._data = data or {}
        self._hovered_flow = None
        self._invalidate_layout()
        self.update()

    def resizeEvent(self, event) -> None:
        self._invalidate_layout()
        super().resizeEvent(event)

    def _invalidate_layout(self) -> None:
        self._layout_cache_key = None
        self._cached_layout = None
        self._interactive_paths.clear()

    def _prepare_flows(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float] | None:
        """Normalise les sources de revenus (gauche) et catégories de dépenses/surplus (droite)."""
        income_sources = list(self._data.get("income_sources") or [])
        total_income = float(self._data.get("total_income", 0.0))
        expense_groups = list(self._data.get("expense_groups") or [])
        total_expense = float(self._data.get("total_expense", 0.0))
        net_savings = float(self._data.get("net_savings", 0.0))
        deficit = float(self._data.get("deficit", 0.0))

        if total_income <= 0 and total_expense <= 0:
            return None

        if not income_sources:
            incomes = [
                {
                    "label": "Trésorerie / Réserves",
                    "amount": total_expense,
                    "color": QColor("#64748B"),
                }
            ]
            effective_income = total_expense
        else:
            incomes = [
                {
                    "label": inc.get("label", "Revenu"),
                    "amount": float(inc.get("amount", 0.0)),
                    "color": QColor(inc.get("color") or "#10B981"),
                }
                for inc in income_sources[:5]
            ]
            other_inc = sum(float(i.get("amount", 0.0)) for i in income_sources[5:])
            if other_inc > 0:
                incomes.append(
                    {"label": "Autres revenus", "amount": other_inc, "color": QColor("#059669")}
                )
            effective_income = sum(i["amount"] for i in incomes)

        expenses = [
            {
                "label": exp.get("label", "Dépense"),
                "icon": exp.get("icon", "🏷️"),
                "amount": float(exp.get("amount", 0.0)),
                "color": QColor(exp.get("color") or "#3B82F6"),
            }
            for exp in expense_groups[:6]
        ]
        other_exp = sum(float(e.get("amount", 0.0)) for e in expense_groups[6:])
        if other_exp > 0:
            expenses.append(
                {
                    "label": "Autres dépenses",
                    "icon": "📦",
                    "amount": other_exp,
                    "color": QColor("#64748B"),
                }
            )

        if net_savings > 0:
            expenses.append(
                {
                    "label": "Surplus (Épargne)",
                    "icon": "✨",
                    "amount": net_savings,
                    "color": QColor("#10B981"),
                    "is_surplus": True,
                }
            )
        elif deficit > 0:
            expenses.append(
                {
                    "label": "Déficit budgétaire",
                    "icon": "⚠️",
                    "amount": deficit,
                    "color": QColor("#EF4444"),
                    "is_deficit": True,
                }
            )

        return incomes, expenses, effective_income

    @staticmethod
    def _resolve_label_collisions(
        slots: list[dict[str, Any]], margin_y: float, usable_h: float, min_dist: float = 30.0
    ) -> None:
        """Ajuste verticalement les étiquettes de droite pour éviter tout chevauchement."""
        if not slots:
            return
        for i in range(1, len(slots)):
            if slots[i]["label_y"] < slots[i - 1]["label_y"] + min_dist:
                slots[i]["label_y"] = slots[i - 1]["label_y"] + min_dist

        max_bottom = margin_y + usable_h + 10.0
        if slots[-1]["label_y"] > max_bottom:
            overflow = slots[-1]["label_y"] - max_bottom
            for s in slots:
                s["label_y"] -= overflow
            if slots[0]["label_y"] < margin_y:
                slots[0]["label_y"] = margin_y
                for i in range(1, len(slots)):
                    if slots[i]["label_y"] < slots[i - 1]["label_y"] + min_dist:
                        slots[i]["label_y"] = slots[i - 1]["label_y"] + min_dist

    @staticmethod
    def _build_ribbon_path(
        x0: float, y0: float, h0: float, x1: float, y1: float, h1: float
    ) -> QPainterPath:
        """Construit un ruban Bézier cubique entre deux segments verticaux."""
        ctrl_dx = (x1 - x0) * 0.5
        path = QPainterPath()
        path.moveTo(x0, y0)
        path.cubicTo(x0 + ctrl_dx, y0, x1 - ctrl_dx, y1, x1, y1)
        path.lineTo(x1, y1 + h1)
        path.cubicTo(x1 - ctrl_dx, y1 + h1, x0 + ctrl_dx, y0 + h0, x0, y0 + h0)
        path.closeSubpath()
        return path

    def _compute_layout(self, w: float, h: float) -> dict[str, Any] | None:
        """Calcule et met en cache les positions des nœuds et les chemins Bézier pour `(w, h)`."""
        if self._layout_cache_key == (w, h):
            return self._cached_layout

        prepared = self._prepare_flows()
        self._layout_cache_key = (w, h)
        self._interactive_paths.clear()
        if prepared is None:
            self._cached_layout = None
            return None

        incomes, expenses, effective_income = prepared
        usable_w = max(100.0, w - self.MARGIN_LEFT - self.MARGIN_RIGHT)
        usable_h = max(120.0, h - 2.0 * self.MARGIN_Y)

        total_right = sum(e["amount"] for e in expenses)
        base_total = max(effective_income, total_right, 1.0)

        x_left = self.MARGIN_LEFT
        x_center = self.MARGIN_LEFT + usable_w * 0.46
        x_right = self.MARGIN_LEFT + usable_w - self.NODE_W

        scale_in = max(0.01, (usable_h - self.GAP * max(0, len(incomes) - 1)) / base_total)
        y_in = self.MARGIN_Y
        in_slots = []
        for inc in incomes:
            bh = max(8.0, inc["amount"] * scale_in)
            in_slots.append(
                {
                    "y": y_in,
                    "h": bh,
                    "color": inc["color"],
                    "amount": inc["amount"],
                    "label": inc["label"],
                    "center_y": y_in + bh / 2.0,
                    "label_y": y_in + bh / 2.0,
                }
            )
            y_in += bh + self.GAP

        scale_out = max(0.01, (usable_h - self.GAP * max(0, len(expenses) - 1)) / base_total)
        y_out = self.MARGIN_Y
        out_slots = []
        for exp in expenses:
            bh = max(8.0, exp["amount"] * scale_out)
            out_slots.append(
                {
                    "y": y_out,
                    "h": bh,
                    "color": exp["color"],
                    "amount": exp["amount"],
                    "label": exp["label"],
                    "icon": exp.get("icon", ""),
                    "is_surplus": exp.get("is_surplus", False),
                    "is_deficit": exp.get("is_deficit", False),
                    "center_y": y_out + bh / 2.0,
                    "label_y": y_out + bh / 2.0,
                }
            )
            y_out += bh + self.GAP

        self._resolve_label_collisions(out_slots, self.MARGIN_Y, usable_h)

        center_h = max(24.0, min(usable_h, effective_income * scale_in))
        center_y = self.MARGIN_Y + (usable_h - center_h) / 2.0

        # Précalcul des rubans interactifs Gauche -> Centre
        curr_cy = center_y
        in_flows = []
        for s in in_slots:
            flow_ch = max(4.0, min(center_h - (curr_cy - center_y), s["h"]))
            path = self._build_ribbon_path(
                x_left + self.NODE_W, s["y"], s["h"], x_center, curr_cy, flow_ch
            )
            flow = {
                "path": path,
                "label": s["label"],
                "amount": s["amount"],
                "color": s["color"],
                "type": "income",
            }
            in_flows.append(flow)
            self._interactive_paths.append(flow)
            curr_cy += flow_ch

        # Précalcul des rubans interactifs Centre -> Droite
        curr_cy_out = center_y
        out_flows = []
        for s in out_slots:
            path = self._build_ribbon_path(
                x_center + self.NODE_W, curr_cy_out, s["h"], x_right, s["y"], s["h"]
            )
            pct = (s["amount"] / base_total * 100.0) if base_total > 0 else 0.0
            flow = {
                "path": path,
                "label": s["label"],
                "amount": s["amount"],
                "percentage": pct,
                "color": s["color"],
                "type": "expense",
            }
            out_flows.append(flow)
            self._interactive_paths.append(flow)
            curr_cy_out += s["h"]

        self._cached_layout = {
            "x_left": x_left,
            "x_center": x_center,
            "x_right": x_right,
            "center_y": center_y,
            "center_h": center_h,
            "base_total": base_total,
            "effective_income": effective_income,
            "in_slots": in_slots,
            "out_slots": out_slots,
            "in_flows": in_flows,
            "out_flows": out_flows,
        }
        return self._cached_layout

    def _draw_flows(self, painter: QPainter, layout: dict[str, Any]) -> None:
        hovered_label = self._hovered_flow.get("label") if self._hovered_flow else None
        painter.setPen(Qt.PenStyle.NoPen)

        for flow in layout["in_flows"]:
            grad = QLinearGradient(layout["x_left"], 0, layout["x_center"], 0)
            c1 = QColor(flow["color"])
            c2 = QColor("#10B981")
            is_hover = hovered_label == flow["label"]
            c1.setAlpha(125 if is_hover else 75)
            c2.setAlpha(165 if is_hover else 105)
            grad.setColorAt(0, c1)
            grad.setColorAt(1, c2)
            painter.setBrush(grad)
            painter.drawPath(flow["path"])

        for flow in layout["out_flows"]:
            grad = QLinearGradient(layout["x_center"], 0, layout["x_right"], 0)
            c1 = QColor("#10B981")
            c2 = QColor(flow["color"])
            is_hover = hovered_label == flow["label"]
            c1.setAlpha(155 if is_hover else 95)
            c2.setAlpha(145 if is_hover else 85)
            grad.setColorAt(0, c1)
            grad.setColorAt(1, c2)
            painter.setBrush(grad)
            painter.drawPath(flow["path"])

    def _draw_nodes(self, painter: QPainter, layout: dict[str, Any]) -> None:
        x_left = layout["x_left"]
        x_center = layout["x_center"]
        x_right = layout["x_right"]
        center_y = layout["center_y"]
        center_h = layout["center_h"]
        base_total = layout["base_total"]

        # Gauche (Sources de revenus)
        for s in layout["in_slots"]:
            painter.setBrush(s["color"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(x_left, s["y"], self.NODE_W, s["h"]), 3.0, 3.0)

            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(
                QRectF(0, s["center_y"] - 15, x_left - 10, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                s["label"],
            )
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor("#94A3B8"))
            painter.drawText(
                QRectF(0, s["center_y"] + 1, x_left - 10, 15),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                format_amount(s["amount"]),
            )

        # Centre (Barre Cash-Flow)
        painter.setBrush(QColor("#10B981"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(x_center, center_y, self.NODE_W, center_h), 3.0, 3.0)

        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(
            QRectF(x_center - 45, center_y + center_h / 2.0 - 18, 90 + self.NODE_W, 16),
            Qt.AlignmentFlag.AlignCenter,
            "Cash-Flow",
        )
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            QRectF(x_center - 45, center_y + center_h / 2.0 + 1, 90 + self.NODE_W, 16),
            Qt.AlignmentFlag.AlignCenter,
            format_amount(layout["effective_income"]),
        )

        # Droite (Dépenses & Surplus)
        for s in layout["out_slots"]:
            painter.setBrush(s["color"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(x_right, s["y"], self.NODE_W, s["h"]), 3.0, 3.0)

            if abs(s["label_y"] - s["center_y"]) > 6.0:
                c = s["color"]
                line_pen = QPen(QColor(c.red(), c.green(), c.blue(), 90))
                line_pen.setWidthF(1.0)
                painter.setPen(line_pen)
                painter.drawLine(
                    QPointF(x_right + self.NODE_W + 1.0, s["center_y"]),
                    QPointF(x_right + self.NODE_W + 6.0, s["label_y"]),
                )

            prefix = f"{s['icon']} " if s.get("icon") else ""
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            if s.get("is_surplus"):
                painter.setPen(QColor("#34D399"))
            elif s.get("is_deficit"):
                painter.setPen(QColor("#F87171"))
            else:
                painter.setPen(QColor("#FFFFFF"))

            painter.drawText(
                QRectF(x_right + self.NODE_W + 9, s["label_y"] - 15, self.MARGIN_RIGHT - 10, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{prefix}{s['label']}",
            )

            pct = (s["amount"] / base_total * 100.0) if base_total > 0 else 0.0
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(QColor("#94A3B8"))
            painter.drawText(
                QRectF(x_right + self.NODE_W + 9, s["label_y"] + 1, self.MARGIN_RIGHT - 10, 15),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{format_amount(s['amount'])} ({pct:.1f} %)",
            )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        w = float(self.width())
        h = float(self.height())
        layout = self._compute_layout(w, h)
        if layout is None:
            self._draw_empty_state(painter, w, h)
            return

        self._draw_flows(painter, layout)
        self._draw_nodes(painter, layout)

    def _draw_empty_state(self, painter: QPainter, w: float, h: float) -> None:
        """Affiche un message esthétique quand il n'y a aucune donnée."""
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        painter.setPen(QColor("#E2E2EA"))
        painter.drawText(
            QRectF(0, h / 2.0 - 25, w, 24),
            Qt.AlignmentFlag.AlignCenter,
            "🌊 Aucun flux financier enregistré sur cette période",
        )
        painter.setFont(QFont("Segoe UI", 9))
        painter.setPen(QColor("#8E8EA0"))
        painter.drawText(
            QRectF(0, h / 2.0 + 5, w, 20),
            Qt.AlignmentFlag.AlignCenter,
            "Importez des opérations ou synchronisez vos comptes bancaires pour visualiser vos flux.",
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        found = None
        for item in self._interactive_paths:
            if item["path"].contains(pos):
                found = item
                break

        if found != self._hovered_flow:
            self._hovered_flow = found
            if found:
                safe_label = html.escape(str(found["label"]))
                txt = f"<b>{safe_label}</b> : {format_amount(found['amount'])}"
                if "percentage" in found:
                    txt += f" ({found['percentage']:.1f} % du flux)"
                QToolTip.showText(event.globalPosition().toPoint(), txt, self)
            else:
                QToolTip.hideText()
            self.update()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_flow:
            self._hovered_flow = None
            QToolTip.hideText()
            self.update()
        super().leaveEvent(event)
