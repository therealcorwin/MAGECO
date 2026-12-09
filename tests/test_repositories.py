"""Tests pour les repositories de données (CRUD & logique métier)."""
from datetime import date
from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.db.repositories.budget_repo import BudgetRepository
from mageco.db.repositories.investment_repo import InvestmentRepository
from mageco.models.account import Account, AccountType
from mageco.models.transaction import Transaction, TransactionType
from mageco.models.investment import Investment, InvestmentType


def setup_db():
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    return db


def test_account_crud():
    db = setup_db()
    repo = AccountRepository(db.connection)

    acc = Account(
        name="Courant SG",
        bank_name="Société Générale",
        account_type=AccountType.CHECKING,
        balance=100.0,
    )
    acc_id = repo.create(acc)
    assert acc_id > 0

    fetched = repo.get_by_id(acc_id)
    assert fetched is not None
    assert fetched.name == "Courant SG"
    assert fetched.bank_name == "Société Générale"
    assert fetched.balance == 100.0

    repo.update_balance(acc_id, 250.50)
    updated = repo.get_by_id(acc_id)
    assert updated.balance == 250.50

    accounts = repo.list_all()
    assert len(accounts) == 1

    repo.delete(acc_id)
    assert repo.get_by_id(acc_id) is None
    db.close()


def test_transaction_deduplication():
    db = setup_db()
    acc_repo = AccountRepository(db.connection)
    tx_repo = TransactionRepository(db.connection)

    acc = Account(name="Test", bank_name="Test", account_type=AccountType.CHECKING)
    acc_id = acc_repo.create(acc)

    tx1 = Transaction(
        account_id=acc_id,
        date=date(2026, 10, 14),
        label_raw="CARREFOUR CONTACT",
        amount=-45.20,
        type=TransactionType.DEBIT,
    )
    tx2 = Transaction(
        account_id=acc_id,
        date=date(2026, 10, 14),
        label_raw="CARREFOUR CONTACT",
        amount=-45.20,
        type=TransactionType.DEBIT,
    )

    id1 = tx_repo.insert(tx1)
    id2 = tx_repo.insert(tx2)

    assert id1 > 0
    assert id2 == 0  # Doublon détecté et ignoré !

    txs = tx_repo.find(account_id=acc_id)
    assert len(txs) == 1

    db.close()


def test_investment_and_budget_repo():
    db = setup_db()
    acc_repo = AccountRepository(db.connection)
    cat_repo = CategoryRepository(db.connection)
    inv_repo = InvestmentRepository(db.connection)
    bgt_repo = BudgetRepository(db.connection)

    acc_id = acc_repo.create(Account(name="PEA", bank_name="SG", account_type=AccountType.INVESTMENT))

    inv = Investment(
        account_id=acc_id,
        label="Amundi MSCI World",
        isin="LU1681043599",
        type=InvestmentType.ETF,
        quantity=10,
        unit_price=520.0,
        total_value=5200.0,
    )
    inv_id = inv_repo.create(inv)
    assert inv_id > 0
    assert inv_repo.get_portfolio_total() == 5200.0

    # Budget
    cats = cat_repo.list_all()
    cat_id = cats[0].id
    budget = bgt_repo.get_or_create_monthly_budget(2026, 10)
    bgt_repo.set_line_limit(budget.id, cat_id, 350.0)

    lines = bgt_repo.get_lines_with_spent(budget.id, 2026, 10)
    assert len(lines) == 1
    assert lines[0]["limit_amount"] == 350.0

    db.close()

