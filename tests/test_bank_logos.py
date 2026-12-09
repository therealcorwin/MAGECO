"""Tests unitaires pour le gestionnaire de logos bancaires et le délégué d'affichage."""
import sqlite3
from PySide6.QtCore import QModelIndex, QRect, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QTableWidget, QTableWidgetItem

from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.account import Account, AccountType
from mageco.models.transaction import Transaction, TransactionStatus
from mageco.ui.views.transactions_view import TransactionsView
from mageco.ui.widgets.bank_logo_delegate import BankLogoDelegate
from mageco.utils.bank_logo_manager import BankLogoManager, _normalize


def test_bank_logo_normalization():
    assert _normalize("Crédit Mutuel") == "credit mutuel"
    assert _normalize("Société Générale") == "societe generale"
    assert _normalize("Caisse d'Épargne") == "caisse d epargne"
    assert _normalize("  N26 - Online  ") == "n26 online"


def test_bank_logo_path_resolution():
    assert BankLogoManager.get_bank_logo_path("Crédit Mutuel").name == "credit_mutuel.png"
    assert BankLogoManager.get_bank_logo_path("Société Générale").name == "societe_generale.png"
    assert BankLogoManager.get_bank_logo_path("CCF").name == "ccf.png"
    assert BankLogoManager.get_bank_logo_path("N26").name == "n26.png"
    assert BankLogoManager.get_bank_logo_path("BNP Paribas").name == "bnp_paribas.png"
    assert BankLogoManager.get_bank_logo_path("Boursorama Banque").name == "boursorama.png"
    assert BankLogoManager.get_bank_logo_path("BoursoBank").name == "boursorama.png"
    assert BankLogoManager.get_bank_logo_path("Caisse d'Épargne").name == "caisse_epargne.png"
    assert BankLogoManager.get_bank_logo_path("Banque Populaire").name == "banque_populaire.png"
    assert BankLogoManager.get_bank_logo_path("Crédit Agricole").name == "credit_agricole.png"
    assert BankLogoManager.get_bank_logo_path("La Banque Postale").name == "la_banque_postale.png"
    assert BankLogoManager.get_bank_logo_path("LCL").name == "lcl.png"
    assert BankLogoManager.get_bank_logo_path("CIC").name == "cic.png"
    assert BankLogoManager.get_bank_logo_path("Fortuneo").name == "fortuneo.png"
    assert BankLogoManager.get_bank_logo_path("Revolut").name == "revolut.png"
    assert BankLogoManager.get_bank_logo_path("Trade Republic").name == "trade_republic.png"
    assert BankLogoManager.get_bank_logo_path("Banque Inconnue XYZ").name == "generic_bank.svg"


def test_bank_logo_icons_and_pixmaps(qtbot):
    all_banks = [
        "Crédit Mutuel", "Société Générale", "CCF", "N26", "BNP Paribas",
        "BoursoBank", "Caisse d'Épargne", "Banque Populaire", "Crédit Agricole",
        "La Banque Postale", "LCL", "CIC", "Fortuneo", "Revolut", "Trade Republic",
        "Autre",
    ]
    for bank_name in all_banks:
        icon = BankLogoManager.get_bank_icon(bank_name, size=24)
        assert isinstance(icon, QIcon)
        assert not icon.isNull()

        pix = BankLogoManager.get_bank_pixmap(bank_name, size=24)
        assert isinstance(pix, QPixmap)
        assert not pix.isNull()
        assert pix.width() in (24, 48)  # Support écrans standard et High-DPI (Retina / 2x)
        assert pix.height() in (24, 48)


def test_bank_logo_delegate_paint(qtbot):
    table = QTableWidget(1, 1)
    delegate = BankLogoDelegate(icon_size=24, parent=table)
    table.setItemDelegateForColumn(0, delegate)

    icon = BankLogoManager.get_bank_icon("Crédit Mutuel", size=24)
    item = QTableWidgetItem()
    item.setIcon(icon)
    table.setItem(0, 0, item)

    pix = QPixmap(100, 40)
    painter = QPainter(pix)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 100, 40)
    delegate.paint(painter, opt, table.model().index(0, 0))
    painter.end()


def test_transactions_view_bank_logo_column(qtbot):
    """Vérifie que la colonne Compte (colonne 2) affiche le logo de la banque sans nom de compte."""
    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    acc_repo = AccountRepository(db.connection)
    acc_id = acc_repo.create(Account(
        name="Compte Courant Perso",
        bank_name="Crédit Mutuel",
        account_type=AccountType.CHECKING,
    ))

    from datetime import date
    from mageco.models.transaction import TransactionType

    tx_repo = TransactionRepository(db.connection)
    tx_repo.insert(Transaction(
        account_id=acc_id,
        date=date.today(),
        amount=-45.50,
        type=TransactionType.DEBIT,
        label_raw="Courses Super U",
        status=TransactionStatus.CLEARED,
    ))

    view = TransactionsView(db.connection)
    qtbot.addWidget(view)
    view.refresh()

    assert view.table.rowCount() == 1
    compte_item = view.table.item(0, 2)
    assert compte_item is not None
    # 1. Le nom du compte a bien été remplacé par le logo de la banque (text vide)
    assert compte_item.text() == ""
    # 2. Une icône non nulle est bien présente
    icon = compte_item.icon()
    assert not icon.isNull()
    # 3. L'infobulle et le UserRole contiennent les infos de la banque et du compte
    assert "Crédit Mutuel" in compte_item.toolTip()
    assert "Compte Courant Perso" in compte_item.toolTip()
    assert compte_item.data(Qt.ItemDataRole.UserRole) == "Crédit Mutuel"

    view.close()
    db.close()
