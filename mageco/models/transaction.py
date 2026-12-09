"""Modèle Transaction, Payee, Tag, TransactionSplit et ScheduledTransaction."""
from __future__ import annotations

import enum
import hashlib
from dataclasses import dataclass, field
from datetime import date as Date, datetime


class TransactionType(enum.Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"
    TRANSFER = "TRANSFER"


class TransactionStatus(enum.Enum):
    UNCLEARED = "UNCLEARED"     # Non pointé
    CLEARED = "CLEARED"         # Pointé
    RECONCILED = "RECONCILED"   # Rapproché (verrouillé avec relevé)

    @property
    def label(self) -> str:
        return {
            TransactionStatus.UNCLEARED: "Non pointé",
            TransactionStatus.CLEARED: "Pointé",
            TransactionStatus.RECONCILED: "Rapproché",
        }.get(self, self.value)

    @property
    def icon(self) -> str:
        return {
            TransactionStatus.UNCLEARED: "⚪",
            TransactionStatus.CLEARED: "🟢",
            TransactionStatus.RECONCILED: "🔒",
        }.get(self, "⚪")


class ReviewStatus(enum.Enum):
    NEEDS_REVIEW = "NEEDS_REVIEW"
    APPROVED = "APPROVED"


class ScheduleFrequency(enum.Enum):
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    YEARLY = "YEARLY"

    @property
    def label(self) -> str:
        return {
            ScheduleFrequency.WEEKLY: "Hebdomadaire",
            ScheduleFrequency.MONTHLY: "Mensuel",
            ScheduleFrequency.QUARTERLY: "Trimestriel",
            ScheduleFrequency.YEARLY: "Annuel",
        }.get(self, self.value)


@dataclass
class Payee:
    name: str
    id: int | None = None
    default_category_id: int | None = None
    clean_pattern: str | None = None
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class Tag:
    name: str
    color: str = "#3B82F6"
    id: int | None = None


@dataclass
class TransactionSplit:
    amount: float
    category_id: int | None = None
    notes: str | None = None
    id: int | None = None
    transaction_id: int | None = None


@dataclass
class ScheduledTransaction:
    account_id: int
    label: str
    amount: float
    next_date: Date
    frequency: ScheduleFrequency = ScheduleFrequency.MONTHLY
    type: TransactionType = TransactionType.DEBIT
    category_id: int | None = None
    payee_id: int | None = None
    is_auto_enter: bool = True
    is_active: bool = True
    id: int | None = None
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class Transaction:
    account_id: int
    date: Date
    label_raw: str
    amount: float
    type: TransactionType
    id: int | None = None
    category_id: int | None = None
    value_date: Date | None = None
    label_clean: str | None = None
    currency: str = "EUR"
    reference: str | None = None
    notes: str | None = None
    is_recurring: bool = False
    hash: str | None = None
    import_source: str | None = None
    status: TransactionStatus = TransactionStatus.CLEARED
    review_status: ReviewStatus = ReviewStatus.APPROVED
    payee_id: int | None = None
    is_split: bool = False
    splits: list[TransactionSplit] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)

    def compute_hash(self, occurrence: int = 1) -> str:
        """Calcule un hash unique pour le dédoublonnage (supporte plusieurs opérations identiques le même jour)."""
        raw = f"{self.account_id}|{self.date.isoformat()}|{self.label_raw.strip()}|{self.amount:.2f}|{self.reference or ''}"
        if occurrence > 1:
            raw = f"{raw}|#occ{occurrence}"
        self.hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return self.hash


@dataclass
class TransactionFilter:
    """Critères structurés de recherche et pagination des opérations."""

    account_id: int | None = None
    category_id: int | None = None
    start_date: Date | None = None
    end_date: Date | None = None
    search_query: str | None = None
    status: TransactionStatus | None = None
    review_status: ReviewStatus | None = None
    tag_id: int | None = None
    payee_id: int | None = None
    limit: int = 200
    offset: int = 0
