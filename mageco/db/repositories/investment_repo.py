"""Repository pour la gestion des investissements et valorisations."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from mageco.models.investment import Investment, InvestmentType


class InvestmentRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> list[Investment]:
        rows = self.conn.execute(
            "SELECT * FROM investments ORDER BY label ASC"
        ).fetchall()
        return [self._row_to_investment(r) for r in rows]

    def get_by_id(self, inv_id: int) -> Investment | None:
        row = self.conn.execute(
            "SELECT * FROM investments WHERE id = ?", (inv_id,)
        ).fetchone()
        return self._row_to_investment(row) if row else None

    def create(self, inv: Investment) -> int:
        if inv.pru > 0 and inv.gain_loss == 0.0:
            inv.recompute_metrics()
        elif inv.total_value == 0.0 and inv.quantity > 0 and inv.unit_price > 0:
            inv.total_value = round(inv.quantity * inv.unit_price, 2)

        cursor = self.conn.execute(
            """INSERT INTO investments
               (account_id, label, isin, ticker, type, quantity, pru, unit_price,
                total_value, gain_loss, gain_loss_percent, dividends_received,
                currency, valuation_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                inv.account_id,
                inv.label,
                inv.isin,
                inv.ticker,
                inv.type.value,
                inv.quantity,
                inv.pru,
                inv.unit_price,
                inv.total_value,
                inv.gain_loss,
                inv.gain_loss_percent,
                inv.dividends_received,
                inv.currency,
                inv.valuation_date.isoformat() if inv.valuation_date else None,
            ),
        )
        self.conn.commit()
        inv.id = cursor.lastrowid
        return inv.id or 0

    def update(self, inv: Investment) -> None:
        if not inv.id:
            raise ValueError("ID de l'investissement manquant pour la mise à jour.")
        if inv.pru > 0:
            inv.recompute_metrics()
        self.conn.execute(
            """UPDATE investments
               SET account_id = ?, label = ?, isin = ?, ticker = ?, type = ?,
                   quantity = ?, pru = ?, unit_price = ?, total_value = ?,
                   gain_loss = ?, gain_loss_percent = ?, dividends_received = ?,
                   currency = ?, valuation_date = ?, updated_at = datetime('now')
               WHERE id = ?""",
            (
                inv.account_id,
                inv.label,
                inv.isin,
                inv.ticker,
                inv.type.value,
                inv.quantity,
                inv.pru,
                inv.unit_price,
                inv.total_value,
                inv.gain_loss,
                inv.gain_loss_percent,
                inv.dividends_received,
                inv.currency,
                inv.valuation_date.isoformat() if inv.valuation_date else None,
                inv.id,
            ),
        )
        self.conn.commit()

    def delete(self, inv_id: int) -> None:
        self.conn.execute("DELETE FROM investments WHERE id = ?", (inv_id,))
        self.conn.commit()

    def get_portfolio_total(self) -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(total_value), 0.0) as total FROM investments"
        ).fetchone()
        return float(row["total"])

    @staticmethod
    def _row_to_investment(row: sqlite3.Row) -> Investment:
        keys = row.keys()
        return Investment(
            id=row["id"],
            account_id=row["account_id"],
            label=row["label"],
            isin=row["isin"],
            ticker=row["ticker"] if "ticker" in keys else None,
            type=InvestmentType(row["type"]) if row["type"] else InvestmentType.OTHER,
            quantity=float(row["quantity"] or 0.0),
            pru=float(row["pru"] or 0.0) if "pru" in keys else 0.0,
            unit_price=float(row["unit_price"] or 0.0),
            total_value=float(row["total_value"] or 0.0),
            gain_loss=float(row["gain_loss"] or 0.0),
            gain_loss_percent=float(row["gain_loss_percent"] or 0.0),
            dividends_received=float(row["dividends_received"] or 0.0) if "dividends_received" in keys else 0.0,
            currency=row["currency"] if "currency" in keys and row["currency"] else "EUR",
            valuation_date=date.fromisoformat(row["valuation_date"]) if row["valuation_date"] else None,
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
