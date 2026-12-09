"""Service de calcul, d'historisation et d'analyse du patrimoine net et du portefeuille."""
from __future__ import annotations

import re
import sqlite3
from datetime import date
from urllib.parse import quote

import requests

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.investment_repo import InvestmentRepository
from mageco.db.repositories.loan_repo import LoanRepository
from mageco.models.account import AccountType
from mageco.services.currency_service import CurrencyService

_TICKER_SAFE_RE = re.compile(r"^[A-Za-z0-9.\^=\-]{1,20}$")


class PatrimoineSummary:
    def __init__(
        self,
        checking_total: float,
        savings_total: float,
        investments_total: float,
        loans_total: float,
        portfolio_gain_loss: float = 0.0,
        portfolio_gain_loss_pct: float = 0.0,
    ):
        self.checking_total = checking_total
        self.savings_total = savings_total
        self.investments_total = investments_total
        self.loans_total = loans_total
        self.portfolio_gain_loss = portfolio_gain_loss
        self.portfolio_gain_loss_pct = portfolio_gain_loss_pct

    @property
    def total_assets(self) -> float:
        """Total des actifs (comptes courants + livrets + investissements)."""
        return self.checking_total + self.savings_total + self.investments_total

    @property
    def total_liabilities(self) -> float:
        """Total des dettes / crédits."""
        return abs(self.loans_total)

    @property
    def net_worth(self) -> float:
        """Patrimoine net = Actifs - Passifs."""
        return self.total_assets - self.total_liabilities


class PatrimoineService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.account_repo = AccountRepository(conn)
        self.investment_repo = InvestmentRepository(conn)
        self.loan_repo = LoanRepository(conn)
        self.currency_service = CurrencyService(conn)

    def get_summary(self) -> PatrimoineSummary:
        accounts = self.account_repo.list_all(only_active=True)
        loans_map = {l.account_id: l for l in self.loan_repo.list_all()}
        accounts_by_id = {a.id: a for a in accounts}

        checking = 0.0
        savings = 0.0
        loans = 0.0

        for acc in accounts:
            bal_eur = self.currency_service.convert(acc.balance, acc.currency, "EUR")
            if acc.account_type == AccountType.CHECKING:
                checking += bal_eur
            elif acc.account_type in (AccountType.SAVINGS, AccountType.LIFE_INSURANCE):
                savings += bal_eur
            elif acc.account_type == AccountType.LOAN:
                if acc.id in loans_map and loans_map[acc.id].remaining_amount > 0:
                    rem_eur = self.currency_service.convert(
                        abs(loans_map[acc.id].remaining_amount), acc.currency, "EUR"
                    )
                    loans += rem_eur
                else:
                    loans += abs(bal_eur)

        # Ajouter les prêts dont le compte ne serait pas de type LOAN explicite
        account_types = {a.id: a.account_type for a in accounts}
        for acc_id, ld in loans_map.items():
            if account_types.get(acc_id) != AccountType.LOAN and ld.remaining_amount > 0:
                curr = accounts_by_id[acc_id].currency if acc_id in accounts_by_id else "EUR"
                loans += self.currency_service.convert(abs(ld.remaining_amount), curr, "EUR")

        all_invs = self.investment_repo.list_all()
        investments = sum(
            self.currency_service.convert(i.total_value, i.currency, "EUR") for i in all_invs
        )
        total_cost = sum(
            self.currency_service.convert(
                (i.pru if i.pru > 0 else i.unit_price) * i.quantity, i.currency, "EUR"
            )
            for i in all_invs
        )
        total_gain = sum(
            self.currency_service.convert(i.gain_loss, i.currency, "EUR") for i in all_invs
        )
        gain_pct = (total_gain / total_cost * 100.0) if total_cost > 0 else 0.0

        return PatrimoineSummary(
            checking_total=round(checking, 2),
            savings_total=round(savings, 2),
            investments_total=round(investments, 2),
            loans_total=round(loans, 2),
            portfolio_gain_loss=round(total_gain, 2),
            portfolio_gain_loss_pct=round(gain_pct, 2),
        )

    def record_snapshot(
        self, snapshot_date: date | None = None, summary: PatrimoineSummary | None = None
    ) -> dict:
        """Enregistre ou met à jour une photographie du patrimoine net à la date donnée."""
        d_str = (snapshot_date or date.today()).replace(day=1).isoformat()
        summary = summary or self.get_summary()

        existing = self.conn.execute(
            """SELECT checking_total, savings_total, investments_total, loans_total, net_worth
               FROM net_worth_snapshots
               WHERE snapshot_date = ?""",
            (d_str,),
        ).fetchone()

        needs_write = (
            existing is None
            or abs(float(existing["checking_total"]) - summary.checking_total) > 0.005
            or abs(float(existing["savings_total"]) - summary.savings_total) > 0.005
            or abs(float(existing["investments_total"]) - summary.investments_total) > 0.005
            or abs(float(existing["loans_total"]) - summary.total_liabilities) > 0.005
            or abs(float(existing["net_worth"]) - summary.net_worth) > 0.005
        )

        if needs_write:
            self.conn.execute(
                """INSERT INTO net_worth_snapshots
                   (snapshot_date, checking_total, savings_total, investments_total, loans_total, net_worth)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(snapshot_date) DO UPDATE SET
                       checking_total = excluded.checking_total,
                       savings_total = excluded.savings_total,
                       investments_total = excluded.investments_total,
                       loans_total = excluded.loans_total,
                       net_worth = excluded.net_worth""",
                (
                    d_str,
                    summary.checking_total,
                    summary.savings_total,
                    summary.investments_total,
                    summary.total_liabilities,
                    summary.net_worth,
                ),
            )
            self.conn.commit()

        return {
            "snapshot_date": d_str,
            "checking_total": summary.checking_total,
            "savings_total": summary.savings_total,
            "investments_total": summary.investments_total,
            "loans_total": summary.total_liabilities,
            "net_worth": summary.net_worth,
        }

    def get_net_worth_history(
        self, limit: int = 12, summary: PatrimoineSummary | None = None
    ) -> list[dict]:
        """Retourne l'historique des snapshots de patrimoine net (et complète avec le mois courant)."""
        self.record_snapshot(summary=summary)
        rows = self.conn.execute(
            """SELECT snapshot_date, checking_total, savings_total,
                      investments_total, loans_total, net_worth
               FROM net_worth_snapshots
               ORDER BY snapshot_date DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        history = [
            {
                "snapshot_date": r["snapshot_date"],
                "checking_total": float(r["checking_total"]),
                "savings_total": float(r["savings_total"]),
                "investments_total": float(r["investments_total"]),
                "loans_total": float(r["loans_total"]),
                "net_worth": float(r["net_worth"]),
            }
            for r in rows
        ]
        history.reverse()
        return history

    def get_asset_allocation(self, summary: PatrimoineSummary | None = None) -> list[dict]:
        """Calcule la répartition du patrimoine brut par grande classe d'actifs."""
        summary = summary or self.get_summary()
        total = summary.total_assets
        raw_items: list[tuple[str, float, str]] = [
            ("Liquidités (Comptes courants)", max(0.0, summary.checking_total), "#3B82F6"),
            ("Épargne sécurisée & Livrets", max(0.0, summary.savings_total), "#10B981"),
            ("Investissements (Actions/ETF/Crypto)", max(0.0, summary.investments_total), "#8B5CF6"),
        ]
        return [
            {
                "label": label,
                "amount": amount,
                "color": color,
                "percentage": round((amount / total * 100.0), 1) if total > 0 else 0.0,
            }
            for label, amount, color in raw_items
        ]

    def refresh_live_quotes(self, timeout: float = 4.0) -> int:
        """
        Actualise le cours unitaire des lignes possédant un Ticker via l'API publique Yahoo Finance.
        Retourne le nombre de lignes mises à jour.
        """
        investments = self.investment_repo.list_all()
        updated = 0
        headers = {"User-Agent": "Mozilla/5.0"}

        for inv in investments:
            symbol = (inv.ticker or "").strip()
            if not symbol or not _TICKER_SAFE_RE.match(symbol):
                continue
            try:
                safe_symbol = quote(symbol, safe="")
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{safe_symbol}?interval=1d&range=1d"
                resp = requests.get(url, headers=headers, timeout=timeout)
                if resp.status_code == 200:
                    data = resp.json()
                    meta = data.get("chart", {}).get("result", [{}])[0].get("meta", {})
                    price = meta.get("regularMarketPrice")
                    if price and float(price) > 0:
                        inv.unit_price = round(float(price), 4)
                        inv.valuation_date = date.today()
                        inv.recompute_metrics()
                        self.investment_repo.update(inv)
                        updated += 1
            except Exception:
                continue

        if updated > 0:
            self.record_snapshot()
        return updated
