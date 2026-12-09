"""Modèle Account — représente un compte bancaire, d'épargne, d'investissement ou un prêt."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime


class AccountType(enum.Enum):
    CHECKING = "CHECKING"           # Compte courant
    SAVINGS = "SAVINGS"             # Livret d'épargne
    INVESTMENT = "INVESTMENT"       # PEA, Compte-titres
    LOAN = "LOAN"                   # Prêt immobilier / conso
    CREDIT_CARD = "CREDIT_CARD"     # Carte de crédit
    LIFE_INSURANCE = "LIFE_INSURANCE"  # Assurance-vie

    @property
    def label(self) -> str:
        labels = {
            AccountType.CHECKING: "Compte courant",
            AccountType.SAVINGS: "Épargne / Livret",
            AccountType.INVESTMENT: "Investissement (PEA/CTO)",
            AccountType.LOAN: "Prêt / Crédit",
            AccountType.CREDIT_CARD: "Carte de crédit",
            AccountType.LIFE_INSURANCE: "Assurance-vie",
        }
        return labels.get(self, self.value)

    @property
    def default_on_budget(self) -> bool:
        return self in (AccountType.CHECKING, AccountType.CREDIT_CARD)


@dataclass
class Account:
    name: str
    bank_name: str
    account_type: AccountType
    id: int | None = None
    account_number: str | None = None
    balance: float = 0.0
    initial_balance: float | None = None
    currency: str = "EUR"
    last_sync: datetime | None = None
    is_active: bool = True
    is_on_budget: bool | None = None
    color: str = "#4A90D9"
    icon: str | None = None
    external_id: str | None = None
    connection_id: int | None = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def __post_init__(self) -> None:
        if self.is_on_budget is None:
            self.is_on_budget = self.account_type.default_on_budget
        if self.initial_balance is None:
            self.initial_balance = (
                0.0 if self.account_type == AccountType.LOAN else float(self.balance)
            )
        elif self.balance == 0.0 and self.initial_balance != 0.0 and self.id is None:
            self.balance = float(self.initial_balance)
