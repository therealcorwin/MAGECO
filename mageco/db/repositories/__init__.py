"""Repositories de persistance des données pour MAGECO."""

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.bank_connection_repo import BankConnectionRepository
from mageco.db.repositories.budget_repo import BudgetRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.investment_repo import InvestmentRepository
from mageco.db.repositories.loan_repo import LoanRepository
from mageco.db.repositories.payee_repo import PayeeRepository
from mageco.db.repositories.schedule_repo import ScheduleRepository
from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.db.repositories.tag_repo import TagRepository
from mageco.db.repositories.transaction_repo import TransactionRepository

__all__ = [
    "AccountRepository",
    "BankConnectionRepository",
    "BudgetRepository",
    "CategoryRepository",
    "InvestmentRepository",
    "LoanRepository",
    "PayeeRepository",
    "ScheduleRepository",
    "SettingsRepository",
    "TagRepository",
    "TransactionRepository",
]
