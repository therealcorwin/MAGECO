"""Widget de carte d'indicateur pour les tableaux de bord."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout


def _hex_to_rgba(hex_code: str, alpha: float = 0.18) -> str:
    """Convertit un code hexadécimal (#RRGGBB ou #RGB) en notation rgba(...)."""
    h = hex_code.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha})"
    except Exception:
        return f"rgba(59, 130, 246, {alpha})"


class SummaryCard(QFrame):
    """Carte affichant un indicateur clé (KPI) avec icône et valeur."""

    def __init__(
        self,
        title: str,
        value: str,
        icon: str = "💰",
        accent_color: str = "#3B82F6",
        parent=None,
    ):
        super().__init__(parent)
        self._accent_color = accent_color
        self.setObjectName("SummaryCard")
        self.setMinimumHeight(76)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 12, 12)
        layout.setSpacing(10)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("SummaryCardTitle")
        self.title_label.setToolTip(title)

        self.value_label = QLabel(value)
        self.value_label.setObjectName("SummaryCardValue")
        self.value_label.setToolTip(value)

        info_layout.addWidget(self.title_label)
        info_layout.addWidget(self.value_label)

        self.icon_label = QLabel(icon)
        self.icon_label.setObjectName("SummaryCardIcon")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addLayout(info_layout, stretch=1)
        layout.addWidget(self.icon_label)

        self._apply_style()

    def _apply_style(self) -> None:
        tint = _hex_to_rgba(self._accent_color, 0.18)
        self.setStyleSheet(f"""
            QFrame#SummaryCard {{
                background-color: #23232D;
                border: 1px solid #323242;
                border-left: 4px solid {self._accent_color};
                border-radius: 10px;
            }}
            QFrame#SummaryCard QLabel {{
                border: none;
                background-color: transparent;
                padding: 0px;
                margin: 0px;
            }}
            QFrame#SummaryCard QLabel#SummaryCardTitle {{
                color: #94A3B8;
                font-size: 11px;
                font-weight: 700;
            }}
            QFrame#SummaryCard QLabel#SummaryCardValue {{
                color: #FFFFFF;
                font-size: 18px;
                font-weight: 700;
            }}
            QFrame#SummaryCard QLabel#SummaryCardIcon {{
                font-size: 18px;
                background-color: {tint};
                border-radius: 17px;
                min-width: 34px;
                max-width: 34px;
                min-height: 34px;
                max-height: 34px;
                border: 1px solid {self._accent_color};
            }}
        """)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)
        self.value_label.setToolTip(value)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title.upper())
        self.title_label.setToolTip(title)

    def set_icon(self, icon: str) -> None:
        self.icon_label.setText(icon)

    def set_accent_color(self, accent_color: str) -> None:
        self._accent_color = accent_color
        self._apply_style()
