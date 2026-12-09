"""Modèle LoanDetail, AmortizationRow et LoanSimulationResult — suivi des prêts et Loan Planner."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class LoanDetail:
    account_id: int
    initial_amount: float
    id: int | None = None
    remaining_amount: float = 0.0
    interest_rate: float = 0.0  # Pourcentage annuel (ex: 2.5 pour 2.5%)
    start_date: date | None = None
    end_date: date | None = None
    duration_months: int = 0
    monthly_payment: float = 0.0
    total_interest: float = 0.0
    insurance_rate: float = 0.0
    updated_at: datetime = field(default_factory=datetime.now)

    @property
    def principal_repaid(self) -> float:
        """Montant en euros du capital déjà remboursé."""
        return round(max(0.0, self.initial_amount - self.remaining_amount), 2)

    @property
    def repaid_percentage(self) -> float:
        """Pourcentage du capital initial déjà remboursé."""
        if self.initial_amount <= 0:
            return 0.0
        pct = (self.principal_repaid / self.initial_amount) * 100.0
        return round(max(0.0, min(100.0, pct)), 1)


@dataclass
class AmortizationRow:
    period: int
    payment_date: date
    payment_total: float
    principal_paid: float
    interest_paid: float
    insurance_paid: float
    extra_payment: float
    remaining_balance: float


@dataclass
class LoanSimulationResult:
    baseline_months: int
    accelerated_months: int
    months_saved: int
    baseline_total_interest: float
    accelerated_total_interest: float
    interest_saved: float
    baseline_total_insurance: float
    accelerated_total_insurance: float
    total_cost_saved: float
    payoff_date_baseline: date
    payoff_date_accelerated: date
    baseline_schedule: list[AmortizationRow] = field(default_factory=list)
    accelerated_schedule: list[AmortizationRow] = field(default_factory=list)
