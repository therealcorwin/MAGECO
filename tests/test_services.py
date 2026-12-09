"""Tests pour les services métier (import end-to-end, catégorisation, budget, patrimoine)."""
from datetime import date
from pathlib import Path
from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.account import Account, AccountType
from mageco.models.category import CategoryRule, MatchType
from mageco.models.transaction import Transaction, TransactionType
from mageco.services.budget_service import BudgetService
from mageco.services.categorization_service import CategorizationService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.services.transaction_service import TransactionService

DATA_DIR = Path(__file__).parent / "test_data"


def setup_db():
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    return db


def test_categorization_and_learning():
    db = setup_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)

    # Récupérer une catégorie (Supermarché ou Courses)
    all_cats = cat_repo.list_all()
    courses_cat = next(c for c in all_cats if "Courses" in c.name or "Supermarché" in c.name)

    # 1. Règle manuelle
    rule = CategoryRule(
        category_id=courses_cat.id,
        pattern="CARREFOUR",
        match_type=MatchType.CONTAINS,
        priority=10,
    )
    cat_repo.add_rule(rule)

    tx = Transaction(
        account_id=1,
        date=date(2026, 10, 14),
        label_raw="CARREFOUR MARKET PARIS 15",
        amount=-35.0,
        type=TransactionType.DEBIT,
    )
    detected_cat = cat_service.categorize_transaction(tx)
    assert detected_cat == courses_cat.id

    # 2. Apprentissage automatique (après N associations similaires)
    tx_repo = TransactionRepository(db.connection)
    acc_repo = AccountRepository(db.connection)
    acc_id = acc_repo.create(Account(name="Test", bank_name="Test", account_type=AccountType.CHECKING))

    # Insérer 2 transactions avec le même motif non catégorisé
    tx_a = Transaction(account_id=acc_id, date=date(2026, 10, 1), label_raw="BOULANGERIE DU COIN", amount=-4.5, type=TransactionType.DEBIT)
    tx_b = Transaction(account_id=acc_id, date=date(2026, 10, 2), label_raw="BOULANGERIE DU COIN", amount=-3.8, type=TransactionType.DEBIT)
    tx_service = TransactionService(db.connection)
    id_a = tx_repo.insert(tx_a)
    id_b = tx_repo.insert(tx_b)

    tx_service.set_transaction_category(id_a, courses_cat.id, learn=True)
    tx_service.set_transaction_category(id_b, courses_cat.id, learn=True)

    # Vérifier qu'une règle a été créée automatiquement
    rules = [r for r in cat_repo.list_rules() if "BOULANGERIE" in r.pattern]
    assert len(rules) > 0

    db.close()


def test_import_file_end_to_end():
    db = setup_db()
    acc_repo = AccountRepository(db.connection)
    tx_service = TransactionService(db.connection)

    acc = Account(name="Courant CM", bank_name="Crédit Mutuel", account_type=AccountType.CHECKING)
    acc_id = acc_repo.create(acc)

    res = tx_service.import_file(DATA_DIR / "sample_credit_mutuel.csv", acc_id)
    assert res.total_found == 4
    assert res.inserted_count == 4
    assert res.duplicates_count == 0

    # Vérifier que le solde du compte a été recalculé correctement
    # -45.20 -12.99 +2450.00 -60.00 = 2331.81
    updated_acc = acc_repo.get_by_id(acc_id)
    assert round(updated_acc.balance, 2) == 2331.81

    # Ré-importation du même fichier pour vérifier le dédoublonnage
    res_second = tx_service.import_file(DATA_DIR / "sample_credit_mutuel.csv", acc_id)
    assert res_second.total_found == 4
    assert res_second.inserted_count == 0
    assert res_second.duplicates_count == 4

    db.close()


def test_budget_and_patrimoine_services():
    db = setup_db()
    acc_repo = AccountRepository(db.connection)
    bgt_service = BudgetService(db.connection)
    patri_service = PatrimoineService(db.connection)

    # Comptes
    acc_repo.create(Account(name="Courant", bank_name="SoGé", account_type=AccountType.CHECKING, balance=1500.0))
    acc_repo.create(Account(name="Livret A", bank_name="CM", account_type=AccountType.SAVINGS, balance=10000.0))
    acc_repo.create(Account(name="Prêt Immo", bank_name="CCF", account_type=AccountType.LOAN, balance=-80000.0))

    summary = patri_service.get_summary()
    assert summary.checking_total == 1500.0
    assert summary.savings_total == 10000.0
    assert summary.loans_total == 80000.0
    assert summary.net_worth == (1500.0 + 10000.0 - 80000.0)

    # Budget
    cat_repo = CategoryRepository(db.connection)
    cat = cat_repo.list_all()[0]
    bgt_service.set_category_budget(cat.id, 200.0, 2026, 10)
    status = bgt_service.get_monthly_status(2026, 10)
    assert len(status) == 1
    assert status[0]["limit_amount"] == 200.0

    db.close()

