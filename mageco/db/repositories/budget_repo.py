"""Repository pour la gestion des budgets, lignes de budget et objectifs (Targets)."""
from __future__ import annotations

import sqlite3
from datetime import date

from mageco.models.budget import Budget, CategoryTarget, TargetType
from mageco.utils.date_utils import prev_month, shift_months


class BudgetRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def get_or_create_monthly_budget(self, year: int, month: int, name: str | None = None) -> Budget:
        row = self.conn.execute(
            "SELECT * FROM budgets WHERE year = ? AND month = ?", (year, month)
        ).fetchone()

        if row:
            return Budget(
                id=row["id"],
                name=row["name"],
                year=row["year"],
                month=row["month"],
                total_limit=float(row["total_limit"]) if row["total_limit"] is not None else None,
            )

        budget_name = name or f"Budget {month:02d}/{year}"
        cursor = self.conn.execute(
            "INSERT INTO budgets (name, year, month) VALUES (?, ?, ?)",
            (budget_name, year, month),
        )
        self.conn.commit()
        return Budget(
            id=cursor.lastrowid,
            name=budget_name,
            year=year,
            month=month,
        )

    def set_line_limit(
        self,
        budget_id: int,
        category_id: int,
        limit_amount: float,
        rollover_enabled: bool | None = None,
        carried_over: float | None = None,
    ) -> None:
        existing = self.conn.execute(
            "SELECT rollover_enabled, carried_over FROM budget_lines WHERE budget_id = ? AND category_id = ?",
            (budget_id, category_id),
        ).fetchone()

        roll_val = int(rollover_enabled) if rollover_enabled is not None else (int(existing["rollover_enabled"]) if existing else 0)
        carry_val = float(carried_over) if carried_over is not None else (float(existing["carried_over"]) if existing else 0.0)

        self.conn.execute(
            """INSERT INTO budget_lines (budget_id, category_id, limit_amount, rollover_enabled, carried_over)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(budget_id, category_id) DO UPDATE SET
                   limit_amount = excluded.limit_amount,
                   rollover_enabled = excluded.rollover_enabled,
                   carried_over = excluded.carried_over""",
            (budget_id, category_id, limit_amount, roll_val, carry_val),
        )
        self.conn.commit()

    def set_rollover_enabled(self, budget_id: int, category_id: int, enabled: bool) -> None:
        existing = self.conn.execute(
            "SELECT limit_amount, carried_over FROM budget_lines WHERE budget_id = ? AND category_id = ?",
            (budget_id, category_id),
        ).fetchone()
        limit_amt = float(existing["limit_amount"]) if existing else 0.0
        carry_amt = float(existing["carried_over"]) if existing else 0.0
        self.set_line_limit(budget_id, category_id, limit_amt, rollover_enabled=enabled, carried_over=carry_amt)

    def get_all_categories_spent_for_month(self, year: int, month: int) -> dict[int, float]:
        """Calcule en une seule requête SQL le montant dépensé par catégorie sur le mois (en EUR)."""
        start_d = f"{year:04d}-{month:02d}-01"
        end_d = f"{year:04d}-{month:02d}-31"
        rows = self.conn.execute(
            """SELECT sub.category_id, COALESCE(ABS(SUM(sub.amount_eur)), 0.0) as spent
               FROM (
                   SELECT t.category_id, t.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transactions t
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE t.category_id IS NOT NULL AND t.date >= ? AND t.date <= ? AND t.amount < 0
                     AND COALESCE(t.is_split, 0) = 0 AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
                   UNION ALL
                   SELECT ts.category_id, ts.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transaction_splits ts
                   JOIN transactions t ON ts.transaction_id = t.id
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE ts.category_id IS NOT NULL AND t.date >= ? AND t.date <= ? AND ts.amount < 0
                     AND COALESCE(t.is_split, 0) = 1 AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
               ) sub
               GROUP BY sub.category_id""",
            (start_d, end_d, start_d, end_d),
        ).fetchall()
        return {int(r["category_id"]): round(float(r["spent"]), 2) for r in rows}

    def get_categories_avg_spent(self, year: int, month: int, months_back: int = 3) -> dict[int, float]:
        """Calcule en une seule requête la moyenne mensuelle dépensée par catégorie sur les N mois précédents."""
        if months_back <= 0:
            return {}
        end_y, end_m = prev_month(year, month)
        start_y, start_m = shift_months(year, month, -months_back)

        start_d = f"{start_y:04d}-{start_m:02d}-01"
        end_d = f"{end_y:04d}-{end_m:02d}-31"
        rows = self.conn.execute(
            """SELECT sub.category_id, COALESCE(ABS(SUM(sub.amount_eur)), 0.0) as total_spent
               FROM (
                   SELECT t.category_id, t.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transactions t
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE t.category_id IS NOT NULL AND t.date >= ? AND t.date <= ? AND t.amount < 0
                     AND COALESCE(t.is_split, 0) = 0 AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
                   UNION ALL
                   SELECT ts.category_id, ts.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transaction_splits ts
                   JOIN transactions t ON ts.transaction_id = t.id
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE ts.category_id IS NOT NULL AND t.date >= ? AND t.date <= ? AND ts.amount < 0
                     AND COALESCE(t.is_split, 0) = 1 AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
               ) sub
               GROUP BY sub.category_id""",
            (start_d, end_d, start_d, end_d),
        ).fetchall()
        return {int(r["category_id"]): round(float(r["total_spent"]) / months_back, 2) for r in rows}

    def get_lines_with_spent(self, budget_id: int, year: int, month: int) -> list[dict]:
        """Retourne les lignes de budget avec les montants dépensés réels calculés (incluant splits et objectifs)."""
        rows = self.conn.execute(
            """SELECT
                bl.id,
                bl.budget_id,
                bl.category_id,
                c.name as category_name,
                c.parent_id as parent_id,
                p.name as parent_name,
                p.icon as parent_icon,
                c.color as category_color,
                c.icon as category_icon,
                bl.limit_amount,
                COALESCE(bl.rollover_enabled, 0) as rollover_enabled,
                COALESCE(bl.carried_over, 0.0) as carried_over,
                ct.target_type,
                ct.target_amount,
                ct.target_date
               FROM budget_lines bl
               JOIN categories c ON bl.category_id = c.id
               LEFT JOIN categories p ON c.parent_id = p.id
               LEFT JOIN category_targets ct ON ct.category_id = c.id
               WHERE bl.budget_id = ?
               ORDER BY COALESCE(p.sort_order, c.sort_order), c.sort_order, c.name""",
            (budget_id,),
        ).fetchall()

        if not rows:
            return []

        spent_map = self.get_all_categories_spent_for_month(year, month)
        results = []
        for r in rows:
            cat_id = r["category_id"]
            spent = spent_map.get(cat_id, 0.0)
            limit_amt = float(r["limit_amount"])
            roll_enabled = bool(r["rollover_enabled"])
            carried = float(r["carried_over"]) if roll_enabled else 0.0

            remaining_simple = limit_amt - spent
            available_hybrid = (limit_amt + carried) - spent
            pct_simple = (spent / limit_amt * 100.0) if limit_amt > 0 else 0.0
            base_hybrid = limit_amt + carried
            pct_hybrid = (spent / base_hybrid * 100.0) if base_hybrid > 0 else 0.0

            results.append(
                {
                    "id": r["id"],
                    "budget_id": r["budget_id"],
                    "category_id": cat_id,
                    "category_name": r["category_name"],
                    "parent_id": r["parent_id"],
                    "parent_name": r["parent_name"] or r["category_name"],
                    "parent_icon": r["parent_icon"] or r["category_icon"] or "📁",
                    "category_color": r["category_color"],
                    "category_icon": r["category_icon"] or r["parent_icon"] or "📁",
                    "limit_amount": limit_amt,
                    "spent_amount": spent,
                    "remaining_amount": remaining_simple,
                    "available_amount": available_hybrid,
                    "rollover_enabled": roll_enabled,
                    "carried_over": carried,
                    "percentage_spent": pct_simple,
                    "percentage_hybrid": pct_hybrid,
                    "target_type": r["target_type"],
                    "target_amount": float(r["target_amount"]) if r["target_amount"] is not None else None,
                    "target_date": r["target_date"],
                }
            )
        return results

    # --- Gestion des Objectifs (Targets) ---
    def set_target(self, target: CategoryTarget) -> None:
        self.conn.execute(
            """INSERT INTO category_targets (category_id, target_type, target_amount, target_date, updated_at)
               VALUES (?, ?, ?, ?, datetime('now'))
               ON CONFLICT(category_id) DO UPDATE SET
                   target_type = excluded.target_type,
                   target_amount = excluded.target_amount,
                   target_date = excluded.target_date,
                   updated_at = datetime('now')""",
            (
                target.category_id,
                target.target_type.value,
                target.target_amount,
                target.target_date.isoformat() if target.target_date else None,
            ),
        )
        self.conn.commit()

    def list_targets(self) -> dict[int, CategoryTarget]:
        rows = self.conn.execute("SELECT * FROM category_targets").fetchall()
        return {
            r["category_id"]: CategoryTarget(
                id=r["id"],
                category_id=r["category_id"],
                target_type=TargetType(r["target_type"]),
                target_amount=float(r["target_amount"]),
                target_date=date.fromisoformat(r["target_date"]) if r["target_date"] else None,
            )
            for r in rows
        }

    def delete_target(self, category_id: int) -> None:
        self.conn.execute("DELETE FROM category_targets WHERE category_id = ?", (category_id,))
        self.conn.commit()
