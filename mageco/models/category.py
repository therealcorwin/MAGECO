"""Modèle Category et CategoryRule — catégorisation hiérarchique des transactions."""
from __future__ import annotations

import enum
from dataclasses import dataclass


class CategoryType(enum.Enum):
    EXPENSE = "EXPENSE"
    INCOME = "INCOME"
    TRANSFER = "TRANSFER"
    INVESTMENT = "INVESTMENT"

    @property
    def label(self) -> str:
        labels = {
            CategoryType.EXPENSE: "Dépense",
            CategoryType.INCOME: "Revenu",
            CategoryType.TRANSFER: "Transfert",
            CategoryType.INVESTMENT: "Investissement",
        }
        return labels.get(self, self.value)


class MatchType(enum.Enum):
    CONTAINS = "CONTAINS"
    EXACT = "EXACT"
    REGEX = "REGEX"


@dataclass
class Category:
    name: str
    type: CategoryType
    id: int | None = None
    parent_id: int | None = None
    icon: str | None = None
    color: str | None = None
    sort_order: int = 0


@dataclass
class CategoryRule:
    category_id: int
    pattern: str
    match_type: MatchType = MatchType.CONTAINS
    id: int | None = None
    priority: int = 0
    is_active: bool = True

