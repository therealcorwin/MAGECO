"""Modèles Budget, BudgetMode et CategoryTarget."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime


class BudgetMode(enum.Enum):
    SIMPLE = "simple"   # Plafonds mensuels indépendants
    HYBRID = "hybrid"   # Enveloppes, Reste à allouer, Rollover & Objectifs


class TargetType(enum.Enum):
    MONTHLY_SPEND = "MONTHLY_SPEND"       # Besoin mensuel de dépense
    MONTHLY_SAVINGS = "MONTHLY_SAVINGS"   # Épargne mensuelle constante
    TARGET_BY_DATE = "TARGET_BY_DATE"     # Objectif d'épargne à date cible
    TARGET_BALANCE = "TARGET_BALANCE"     # Réserve / Solde cible sans date

    @property
    def label(self) -> str:
        return {
            TargetType.MONTHLY_SPEND: "Dépense mensuelle cible",
            TargetType.MONTHLY_SAVINGS: "Épargne mensuelle fixe",
            TargetType.TARGET_BY_DATE: "Montant cible à une date",
            TargetType.TARGET_BALANCE: "Réserve cible (sans date)",
        }.get(self, self.value)


@dataclass
class CategoryTarget:
    category_id: int
    target_type: TargetType
    target_amount: float
    target_date: date | None = None
    id: int | None = None


@dataclass
class Budget:
    name: str
    year: int
    month: int = 0  # 0 = budget annuel
    id: int | None = None
    total_limit: float | None = None
    created_at: datetime = field(default_factory=datetime.now)
