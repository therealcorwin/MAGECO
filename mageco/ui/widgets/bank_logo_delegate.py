"""Délégué Qt pour l'affichage élégant et centré des logos de banque dans les tableaux."""
from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRect, Qt
from PySide6.QtGui import QIcon, QPainter
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem


class BankLogoDelegate(QStyledItemDelegate):
    """Affiche le logo officiel de la banque centré avec lissage et support complet de la sélection."""

    def __init__(self, icon_size: int = 24, parent=None):
        super().__init__(parent)
        self.icon_size = icon_size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        self.initStyleOption(option, index)
        widget = option.widget
        style = widget.style() if widget else QApplication.style()

        # 1. Rendu de l'arrière-plan et de la sélection de ligne
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, widget)

        # 2. Rendu de l'icône du logo bancaire
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon) and not icon.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

            rect = option.rect
            x = rect.left() + (rect.width() - self.icon_size) // 2
            y = rect.top() + (rect.height() - self.icon_size) // 2
            target_rect = QRect(x, y, self.icon_size, self.icon_size)

            icon.paint(painter, target_rect, Qt.AlignmentFlag.AlignCenter)
            painter.restore()
        else:
            # Affichage du texte de repli si aucune icône n'est fournie
            super().paint(painter, option, index)
