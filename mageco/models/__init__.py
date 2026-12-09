"""Modèles de données pour MAGECO."""

from mageco.models.account import Account, AccountType
from mageco.models.bank_connection import BankConnection
from mageco.models.budget import (
    Budget,
    BudgetMode,
    CategoryTarget,
    TargetType,
)
from mageco.models.category import Category, CategoryRule, CategoryType, MatchType
from mageco.models.investment import Investment, InvestmentType
from mageco.models.loan import AmortizationRow, LoanDetail, LoanSimulationResult
from mageco.models.transaction import (
    Payee,
    ReviewStatus,
    ScheduledTransaction,
    ScheduleFrequency,
    Tag,
    Transaction,
    TransactionFilter,
    TransactionSplit,
    TransactionStatus,
    TransactionType,
)

__all__ = [
    "Account",
    "AccountType",
    "AmortizationRow",
    "BankConnection",
    "Budget",
    "BudgetMode",
    "Category",
    "CategoryRule",
    "CategoryTarget",
    "CategoryType",
    "Investment",
    "InvestmentType",
    "LoanDetail",
    "LoanSimulationResult",
    "MatchType",
    "Payee",
    "ReviewStatus",
    "ScheduledTransaction",
    "ScheduleFrequency",
    "Tag",
    "TargetType",
    "Transaction",
    "TransactionFilter",
    "TransactionSplit",
    "TransactionStatus",
    "TransactionType",
]
