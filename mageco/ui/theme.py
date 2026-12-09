"""Thème visuel et styles QSS pour MAGECO (inspiré de Sure, Actual Budget & Budgero)."""
from __future__ import annotations

APP_STYLESHEET = """
QMainWindow {
    background-color: #1E1E24;
    color: #F0F0F5;
}

QWidget {
    color: #E2E2EA;
    font-family: "Segoe UI", "Inter", sans-serif;
}

QToolTip {
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #38BDF8;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}

/* Sidebar Navigation */
QListWidget#Sidebar {
    background-color: #16161A;
    border: none;
    outline: none;
    padding-top: 6px;
}

QListWidget#Sidebar::item {
    color: #A0A0B2;
    padding: 11px 16px;
    margin: 2px 8px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 500;
}

QListWidget#Sidebar::item:hover {
    background-color: #24242E;
    color: #FFFFFF;
}

QListWidget#Sidebar::item:selected {
    background-color: #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
}

/* Sidebar Accounts Mini List */
QListWidget#SidebarAccounts {
    background-color: #121216;
    border: 1px solid #23232C;
    border-radius: 8px;
    outline: none;
    padding: 4px;
    font-size: 11px;
}

QListWidget#SidebarAccounts::item {
    color: #CBD5E1;
    padding: 4px 6px;
    border-radius: 4px;
}

/* Cards & Containers */
QFrame.Card {
    background-color: #262630;
    border: 1px solid #333342;
    border-radius: 10px;
    padding: 14px;
}

QFrame#InspectorPanel {
    background-color: #1A1A22;
    border: 1px solid #2E2E3D;
    border-radius: 10px;
    padding: 14px;
}

QFrame#InspectorCollapsedBar {
    background-color: #1A1A22;
    border: 1px solid #2E2E3D;
    border-radius: 8px;
}

QFrame#InspectorCollapsedBar:hover {
    background-color: #242435;
    border-color: #38BDF8;
}

QFrame#SidebarCollapsedBar {
    background-color: #16161A;
    border-right: 1px solid #23232C;
}

QFrame#SidebarCollapsedBar:hover {
    background-color: #1E1E26;
    border-right: 1px solid #3B82F6;
}

/* Buttons */
QPushButton {
    background-color: #3B82F6;
    color: white;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #2563EB;
}

QPushButton:pressed {
    background-color: #1D4ED8;
}

QPushButton:disabled {
    background-color: #2A2A36;
    color: #64748B;
}

QPushButton.Secondary {
    background-color: #333342;
    color: #E2E2EA;
}

QPushButton.Secondary:hover {
    background-color: #424256;
}

QPushButton.Success {
    background-color: #10B981;
    color: #FFFFFF;
}

QPushButton.Success:hover {
    background-color: #059669;
}

QPushButton.Danger {
    background-color: #EF4444;
    color: #FFFFFF;
}

QPushButton.Danger:hover {
    background-color: #DC2626;
}

/* Inputs & ComboBoxes */
QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox {
    background-color: #1B1B22;
    border: 1px solid #3A3A4D;
    border-radius: 6px;
    padding: 6px 10px;
    color: #FFFFFF;
}

QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #3B82F6;
}

QComboBox::drop-down {
    border: none;
    width: 20px;
}

/* Tables */
QTableWidget, QTableView {
    background-color: #21212B;
    border: 1px solid #2E2E3D;
    border-radius: 8px;
    gridline-color: #2D2D3D;
    selection-background-color: #2D3748;
    selection-color: #FFFFFF;
}

QHeaderView::section {
    background-color: #181820;
    color: #94A3B8;
    padding: 8px;
    border: none;
    border-bottom: 2px solid #2D2D3D;
    font-weight: 600;
    font-size: 12px;
}

/* ScrollBars */
QScrollBar:vertical {
    border: none;
    background: #181820;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #3B3B4E;
    min-height: 20px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #4E4E66;
}

/* Progress Bar */
QProgressBar {
    border: none;
    border-radius: 4px;
    background-color: #1C1C24;
    text-align: center;
    color: white;
    font-size: 11px;
}

QProgressBar::chunk {
    background-color: #3B82F6;
    border-radius: 4px;
}
"""
