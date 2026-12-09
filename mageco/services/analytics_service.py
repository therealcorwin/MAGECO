"""Service d'analyses financières, tendances Revenus/Dépenses, Taux d'épargne et Flux Sankey."""
from __future__ import annotations

import sqlite3
from datetime import date

from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.utils.date_utils import FRENCH_MONTHS, shift_months


def _step_back_months(year: int, month: int, steps: int) -> tuple[int, int]:
    return shift_months(year, month, -steps)


class AnalyticsService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.tx_repo = TransactionRepository(conn)

    def get_monthly_cashflow_history(
        self, months: int = 12, ref_year: int | None = None, ref_month: int | None = None
    ) -> list[dict]:
        """
        Retourne l'historique mensuel en EUR (Revenus, Dépenses, Épargne nette, Taux d'épargne %)
        sur les N derniers mois, hors virements internes et comptes de prêt.
        """
        if months <= 0:
            return []
        today = date.today()
        y0 = ref_year or today.year
        m0 = ref_month or today.month

        first_y, first_m = _step_back_months(y0, m0, months - 1)
        start_d = f"{first_y:04d}-{first_m:02d}-01"
        end_d = f"{y0:04d}-{m0:02d}-31"

        rows = self.conn.execute(
            """SELECT
                SUBSTR(t.date, 1, 7) as ym,
                COALESCE(SUM(CASE WHEN t.amount > 0 THEN t.amount * COALESCE(er.rate, 1.0) ELSE 0 END), 0.0) as income,
                COALESCE(SUM(CASE WHEN t.amount < 0 THEN t.amount * COALESCE(er.rate, 1.0) ELSE 0 END), 0.0) as expense
               FROM transactions t
               LEFT JOIN accounts a ON t.account_id = a.id
               LEFT JOIN categories c ON t.category_id = c.id
               LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
               WHERE t.date >= ? AND t.date <= ?
                 AND t.type != 'TRANSFER'
                 AND COALESCE(c.type, '') != 'TRANSFER'
                 AND COALESCE(a.account_type, '') != 'LOAN'
                 AND COALESCE(t.import_source, '') != 'loan_payment'
               GROUP BY ym""",
            (start_d, end_d),
        ).fetchall()

        by_ym = {
            r["ym"]: (round(float(r["income"]), 2), round(abs(float(r["expense"])), 2))
            for r in rows
        }

        result: list[dict] = []
        for i in range(months - 1, -1, -1):
            y, m = _step_back_months(y0, m0, i)
            ym_key = f"{y:04d}-{m:02d}"
            inc, exp = by_ym.get(ym_key, (0.0, 0.0))
            net = round(inc - exp, 2)
            savings_rate = round((net / inc) * 100.0, 1) if inc > 0 else 0.0
            short_month = FRENCH_MONTHS[m][:3] if 1 <= m <= 12 else f"{m:02d}"
            result.append(
                {
                    "year": y,
                    "month": m,
                    "label": f"{short_month} {str(y)[-2:]}",
                    "income": inc,
                    "expense": exp,
                    "net": net,
                    "savings_rate": savings_rate,
                }
            )
        return result

    def get_spending_breakdown(
        self,
        year: int | None = None,
        month: int | None = None,
        dimension: str = "category",
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict]:
        """
        Analyse les dépenses en EUR (hors virements internes et comptes de prêt) selon la dimension choisie :
        - 'category' : par catégorie / sous-catégorie
        - 'parent_category' : regroupé par grande catégorie parente
        - 'payee' : par bénéficiaire / enseigne
        - 'tag' : par tag (#Vacances, #Travaux...)
        """
        date_filter = ""
        params: list = []
        if start_date and end_date:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([start_date, end_date])
        elif year and month:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-31"])
        elif year:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([f"{year:04d}-01-01", f"{year:04d}-12-31"])

        base_excl = (
            " AND t.type != 'TRANSFER'"
            " AND COALESCE(a.account_type, '') != 'LOAN'"
            " AND COALESCE(t.import_source, '') != 'loan_payment'"
        )

        if dimension == "payee":
            rows = self.conn.execute(
                f"""SELECT
                        COALESCE(p.name, t.label_clean, t.label_raw) as label,
                        '🏪' as icon,
                        '#3B82F6' as color,
                        ABS(SUM(t.amount * COALESCE(er.rate, 1.0))) as total
                    FROM transactions t
                    LEFT JOIN accounts a ON t.account_id = a.id
                    LEFT JOIN categories c ON t.category_id = c.id
                    LEFT JOIN payees p ON t.payee_id = p.id
                    LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                    WHERE t.amount < 0 AND COALESCE(c.type, '') != 'TRANSFER' {base_excl} {date_filter}
                    GROUP BY label
                    ORDER BY total DESC
                    LIMIT 15""",  # noqa: S608  # nosec B608
                params,
            ).fetchall()
        elif dimension == "tag":
            rows = self.conn.execute(
                f"""SELECT
                        tg.name as label,
                        '🏷️' as icon,
                        COALESCE(tg.color, '#8B5CF6') as color,
                        ABS(SUM(t.amount * COALESCE(er.rate, 1.0))) as total
                    FROM transactions t
                    LEFT JOIN accounts a ON t.account_id = a.id
                    LEFT JOIN categories c ON t.category_id = c.id
                    LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                    JOIN transaction_tags tt ON tt.transaction_id = t.id
                    JOIN tags tg ON tg.id = tt.tag_id
                    WHERE t.amount < 0 AND COALESCE(c.type, '') != 'TRANSFER' {base_excl} {date_filter}
                    GROUP BY tg.id
                    ORDER BY total DESC""",  # noqa: S608  # nosec B608
                params,
            ).fetchall()
        elif dimension == "parent_category":
            rows = self.conn.execute(
                f"""SELECT
                        COALESCE(p.name, c.name, 'Non catégorisé') as label,
                        COALESCE(NULLIF(TRIM(p.icon), ''), NULLIF(TRIM(c.icon), ''), '❓') as icon,
                        COALESCE(NULLIF(TRIM(p.color), ''), NULLIF(TRIM(c.color), ''), '#95A5A6') as color,
                        ABS(SUM(sub.amount_eur)) as total
                    FROM (
                        SELECT t.category_id, t.amount * COALESCE(er.rate, 1.0) as amount_eur
                        FROM transactions t
                        LEFT JOIN accounts a ON t.account_id = a.id
                        LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                        WHERE t.amount < 0 AND COALESCE(t.is_split, 0) = 0 {base_excl} {date_filter}
                        UNION ALL
                        SELECT ts.category_id, ts.amount * COALESCE(er.rate, 1.0) as amount_eur
                        FROM transaction_splits ts
                        JOIN transactions t ON ts.transaction_id = t.id
                        LEFT JOIN accounts a ON t.account_id = a.id
                        LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                        WHERE ts.amount < 0 AND COALESCE(t.is_split, 0) = 1 {base_excl} {date_filter}
                    ) sub
                    LEFT JOIN categories c ON sub.category_id = c.id
                    LEFT JOIN categories p ON c.parent_id = p.id
                    WHERE COALESCE(c.type, '') != 'TRANSFER'
                    GROUP BY label
                    ORDER BY total DESC""",  # noqa: S608  # nosec B608
                params + params,
            ).fetchall()
        else:
            # 'category'
            rows = self.conn.execute(
                f"""SELECT
                        COALESCE(c.name, 'Non catégorisé') as label,
                        COALESCE(NULLIF(TRIM(c.icon), ''), NULLIF(TRIM(p.icon), ''), '❓') as icon,
                        COALESCE(NULLIF(TRIM(c.color), ''), NULLIF(TRIM(p.color), ''), '#95A5A6') as color,
                        ABS(SUM(sub.amount_eur)) as total
                    FROM (
                        SELECT t.category_id, t.amount * COALESCE(er.rate, 1.0) as amount_eur
                        FROM transactions t
                        LEFT JOIN accounts a ON t.account_id = a.id
                        LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                        WHERE t.amount < 0 AND COALESCE(t.is_split, 0) = 0 {base_excl} {date_filter}
                        UNION ALL
                        SELECT ts.category_id, ts.amount * COALESCE(er.rate, 1.0) as amount_eur
                        FROM transaction_splits ts
                        JOIN transactions t ON ts.transaction_id = t.id
                        LEFT JOIN accounts a ON t.account_id = a.id
                        LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                        WHERE ts.amount < 0 AND COALESCE(t.is_split, 0) = 1 {base_excl} {date_filter}
                    ) sub
                    LEFT JOIN categories c ON sub.category_id = c.id
                    LEFT JOIN categories p ON c.parent_id = p.id
                    WHERE COALESCE(c.type, '') != 'TRANSFER'
                    GROUP BY COALESCE(c.id, 0)
                    ORDER BY total DESC""",  # noqa: S608  # nosec B608
                params + params,
            ).fetchall()

        grand_total = sum(float(r["total"]) for r in rows)
        return [
            {
                "label": r["label"],
                "icon": r["icon"],
                "color": r["color"],
                "amount": round(float(r["total"]), 2),
                "percentage": round((float(r["total"]) / grand_total * 100.0), 1) if grand_total > 0 else 0.0,
            }
            for r in rows
        ]

    def get_sankey_flows(
        self,
        year: int | None = None,
        month: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        """
        Calcule les flux financiers entrants (Revenus par source) et sortants (Groupes de dépenses + Épargne)
        en EUR, hors virements internes et comptes de prêt.
        """
        date_filter = ""
        params: list = []
        if start_date and end_date:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([start_date, end_date])
        elif year and month:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-31"])
        elif year:
            date_filter = " AND t.date >= ? AND t.date <= ?"
            params.extend([f"{year:04d}-01-01", f"{year:04d}-12-31"])

        inc_rows = self.conn.execute(
            f"""SELECT
                    COALESCE(c.name, 'Autres revenus') as label,
                    COALESCE(c.color, '#10B981') as color,
                    SUM(t.amount * COALESCE(er.rate, 1.0)) as total
                FROM transactions t
                LEFT JOIN accounts a ON t.account_id = a.id
                LEFT JOIN categories c ON t.category_id = c.id
                LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                WHERE t.amount > 0
                  AND t.type != 'TRANSFER'
                  AND COALESCE(c.type, '') != 'TRANSFER'
                  AND COALESCE(a.account_type, '') != 'LOAN'
                  AND COALESCE(t.import_source, '') != 'loan_payment'
                  {date_filter}
                GROUP BY label
                ORDER BY total DESC""",  # noqa: S608  # nosec B608
            params,
        ).fetchall()

        income_sources = [
            {"label": r["label"], "color": r["color"], "amount": round(float(r["total"]), 2)}
            for r in inc_rows
            if float(r["total"]) > 0
        ]
        total_income = round(sum(i["amount"] for i in income_sources), 2)

        exp_breakdown = self.get_spending_breakdown(
            year=year,
            month=month,
            dimension="parent_category",
            start_date=start_date,
            end_date=end_date,
        )
        total_expense = round(sum(e["amount"] for e in exp_breakdown), 2)
        net_savings = round(max(0.0, total_income - total_expense), 2)

        return {
            "income_sources": income_sources,
            "total_income": total_income,
            "expense_groups": exp_breakdown,
            "total_expense": total_expense,
            "net_savings": net_savings,
            "deficit": round(max(0.0, total_expense - total_income), 2),
        }
