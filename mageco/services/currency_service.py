"""Service de gestion multi-devises et conversion des taux de change."""
from __future__ import annotations

import sqlite3

import requests


class CurrencyService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def get_rate(self, currency_from: str, currency_to: str = "EUR") -> float:
        c_from = currency_from.upper().strip()
        c_to = currency_to.upper().strip()
        if c_from == c_to:
            return 1.0

        row = self.conn.execute(
            "SELECT rate FROM exchange_rates WHERE currency_from = ? AND currency_to = ?",
            (c_from, c_to),
        ).fetchone()
        if row:
            return float(row["rate"])

        # Essayer le taux inverse
        inv_row = self.conn.execute(
            "SELECT rate FROM exchange_rates WHERE currency_from = ? AND currency_to = ?",
            (c_to, c_from),
        ).fetchone()
        if inv_row and float(inv_row["rate"]) > 0:
            return round(1.0 / float(inv_row["rate"]), 6)

        return 1.0

    def set_rate(self, currency_from: str, currency_to: str, rate: float) -> None:
        if rate <= 0:
            raise ValueError("Le taux de change doit être strictement positif.")
        self.conn.execute(
            """INSERT INTO exchange_rates (currency_from, currency_to, rate, updated_at)
               VALUES (?, ?, ?, datetime('now'))
               ON CONFLICT(currency_from, currency_to) DO UPDATE SET
                   rate = excluded.rate,
                   updated_at = datetime('now')""",
            (currency_from.upper().strip(), currency_to.upper().strip(), float(rate)),
        )
        self.conn.commit()

    def convert(self, amount: float, currency_from: str, currency_to: str = "EUR") -> float:
        rate = self.get_rate(currency_from, currency_to)
        return round(amount * rate, 2)

    def list_rates(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT currency_from, currency_to, rate, updated_at FROM exchange_rates ORDER BY currency_from ASC"
        ).fetchall()
        return [
            {
                "currency_from": r["currency_from"],
                "currency_to": r["currency_to"],
                "rate": float(r["rate"]),
                "updated_at": r["updated_at"],
            }
            for r in rows
            if r["currency_from"] != r["currency_to"]
        ]

    def refresh_live_rates(self, timeout: float = 4.0) -> int:
        """Met à jour les taux de change depuis l'API publique de la BCE (Frankfurter)."""
        updated = 0
        try:
            resp = requests.get("https://api.frankfurter.app/latest?from=EUR", timeout=timeout)
            if resp.status_code == 200:
                rates = resp.json().get("rates", {})
                for curr, eur_to_curr in rates.items():
                    if curr in ("USD", "GBP", "CHF", "CAD", "JPY") and float(eur_to_curr) > 0:
                        curr_to_eur = round(1.0 / float(eur_to_curr), 6)
                        self.set_rate(curr, "EUR", curr_to_eur)
                        updated += 1
        except Exception:
            pass
        return updated
