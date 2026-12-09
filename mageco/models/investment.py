"""Modèle Investment — suivi des actifs financiers (actions, ETF, fonds, etc.)."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime


class InvestmentType(enum.Enum):
    STOCK = "STOCK"
    ETF = "ETF"
    FUND = "FUND"
    BOND = "BOND"
    CRYPTO = "CRYPTO"
    OTHER = "OTHER"

    @property
    def label(self) -> str:
        return {
            InvestmentType.STOCK: "Action",
            InvestmentType.ETF: "ETF / Tracker",
            InvestmentType.FUND: "Fonds / OPCVM",
            InvestmentType.BOND: "Obligation",
            InvestmentType.CRYPTO: "Crypto-actif",
            InvestmentType.OTHER: "Autre / SCPI",
        }.get(self, self.value)


@dataclass
class Investment:
    account_id: int
    label: str
    id: int | None = None
    isin: str | None = None
    ticker: str | None = None
    type: InvestmentType = InvestmentType.OTHER
    quantity: float = 0.0
    pru: float = 0.0
    unit_price: float = 0.0
    total_value: float = 0.0
    gain_loss: float = 0.0
    gain_loss_percent: float = 0.0
    dividends_received: float = 0.0
    currency: str = "EUR"
    valuation_date: date | None = None
    updated_at: datetime = field(default_factory=datetime.now)

    def recompute_metrics(self) -> None:
        """Recalcule la valorisation totale et la plus/moins-value latente selon le PRU et le cours unitaire."""
        self.total_value = round(self.quantity * self.unit_price, 2)
        effective_pru = self.pru if self.pru > 0 else self.unit_price
        cost_basis = self.quantity * effective_pru
        if cost_basis > 0:
            self.gain_loss = round((self.total_value - cost_basis) + self.dividends_received, 2)
            self.gain_loss_percent = round((self.gain_loss / cost_basis) * 100.0, 2)
        else:
            self.gain_loss = 0.0
            self.gain_loss_percent = 0.0
