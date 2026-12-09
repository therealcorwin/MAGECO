"""Service de suivi et de gestion budgétaire Dual-Mode (Mode Simple & Mode Hybride Souple)."""
from __future__ import annotations

import sqlite3
from datetime import date

from mageco.db.repositories.budget_repo import BudgetRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.budget import BudgetMode, CategoryTarget, TargetType
from mageco.models.category import CategoryType
from mageco.utils.date_utils import prev_month


class BudgetAlert:
    def __init__(self, category_name: str, limit: float, spent: float, percentage: float):
        self.category_name = category_name
        self.limit = limit
        self.spent = spent
        self.percentage = percentage

    @property
    def is_exceeded(self) -> bool:
        return self.spent > self.limit


def _prev_year_month(year: int, month: int) -> tuple[int, int]:
    return prev_month(year, month)


class BudgetService:
    BUDGET_MODE_KEY = "budget_mode"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.budget_repo = BudgetRepository(conn)
        self.category_repo = CategoryRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.settings_repo = SettingsRepository(conn)

    # --- Sélecteur Dual-Mode (Mode Simple <-> Mode Hybride Souple) ---
    def get_budget_mode(self) -> BudgetMode:
        raw = self.settings_repo.get(self.BUDGET_MODE_KEY, default=BudgetMode.HYBRID.value)
        try:
            return BudgetMode(raw)
        except ValueError:
            return BudgetMode.HYBRID

    def set_budget_mode(self, mode: BudgetMode | str) -> BudgetMode:
        resolved = BudgetMode(mode) if isinstance(mode, str) else mode
        self.settings_repo.set(self.BUDGET_MODE_KEY, resolved.value)
        return resolved

    def _sync_rollovers(self, budget_id: int, year: int, month: int) -> None:
        """Calcule et met à jour le solde reporté (carried_over) depuis M-1 pour les lignes avec rollover_enabled."""
        prev_y, prev_m = _prev_year_month(year, month)
        prev_row = self.conn.execute(
            "SELECT id FROM budgets WHERE year = ? AND month = ?", (prev_y, prev_m)
        ).fetchone()
        if not prev_row:
            return

        prev_lines = self.budget_repo.get_lines_with_spent(prev_row["id"], prev_y, prev_m)
        prev_map = {l["category_id"]: l for l in prev_lines}

        current_rows = self.conn.execute(
            "SELECT category_id, limit_amount, rollover_enabled, COALESCE(carried_over, 0.0) as carried_over FROM budget_lines WHERE budget_id = ?",
            (budget_id,),
        ).fetchall()

        for r in current_rows:
            cat_id = r["category_id"]
            if r["rollover_enabled"] and cat_id in prev_map:
                prev_avail = max(0.0, float(prev_map[cat_id]["available_amount"]))
                if abs(float(r["carried_over"]) - prev_avail) > 0.005:
                    self.budget_repo.set_line_limit(
                        budget_id,
                        cat_id,
                        float(r["limit_amount"]),
                        rollover_enabled=True,
                        carried_over=prev_avail,
                    )

    def _compute_needed_for_target(
        self, line: dict, year: int, month: int
    ) -> tuple[float, str]:
        """Calcule le montant restant à allouer pour atteindre l'objectif (Target) et son statut."""
        t_type = line.get("target_type")
        t_amt = line.get("target_amount")
        assigned = float(line["limit_amount"])
        carried = float(line["carried_over"]) if line["rollover_enabled"] else 0.0
        available = float(line["available_amount"])

        if available < 0:
            return abs(available), "OVERSPENT"

        if not t_type or not t_amt or t_amt <= 0:
            return 0.0, "FUNDED" if assigned > 0 else "NONE"

        if t_type == TargetType.MONTHLY_SPEND.value:
            # Enveloppe financée à hauteur de target_amount (incluant report éventuel)
            needed = max(0.0, t_amt - (assigned + carried))
        elif t_type == TargetType.MONTHLY_SAVINGS.value:
            # Ajout mensuel fixe de target_amount
            needed = max(0.0, t_amt - assigned)
        elif t_type == TargetType.TARGET_BALANCE.value:
            current_total = assigned + carried
            needed = max(0.0, t_amt - current_total)
        elif t_type == TargetType.TARGET_BY_DATE.value:
            t_date_str = line.get("target_date")
            if t_date_str:
                t_date = date.fromisoformat(t_date_str)
                months_left = max(1, (t_date.year - year) * 12 + (t_date.month - month) + 1)
                remaining_to_save = max(0.0, t_amt - carried)
                monthly_req = round(remaining_to_save / months_left, 2)
                needed = max(0.0, monthly_req - assigned)
            else:
                needed = max(0.0, t_amt - assigned)
        else:
            needed = 0.0

        status = "UNDERFUNDED" if needed > 0.01 else "FUNDED"
        return round(needed, 2), status

    def get_monthly_status(self, year: int | None = None, month: int | None = None) -> list[dict]:
        """Retourne la liste des enveloppes de budget avec progression, moyennes et objectifs pour le mois."""
        today = date.today()
        y = year or today.year
        m = month or today.month

        budget = self.budget_repo.get_or_create_monthly_budget(y, m)
        if not budget.id:
            return []

        self._sync_rollovers(budget.id, y, m)
        lines = self.budget_repo.get_lines_with_spent(budget.id, y, m)
        if not lines:
            return []

        avg_map = self.budget_repo.get_categories_avg_spent(y, m, 3)
        for line in lines:
            line["avg_3m_spent"] = avg_map.get(line["category_id"], 0.0)
            needed, t_status = self._compute_needed_for_target(line, y, m)
            line["underfunded_amount"] = needed
            line["target_status"] = t_status

        return lines

    def get_monthly_cockpit(self, year: int, month: int) -> dict:
        """Retourne les indicateurs globaux du mois (Revenus, Alloué, Prêt à assigner, Dépensé, Disponible)."""
        mode = self.get_budget_mode()
        lines = self.get_monthly_status(year, month)
        tx_summary = self.tx_repo.get_monthly_summary(year, month)
        monthly_income = tx_summary["income"]

        total_assigned = sum(l["limit_amount"] for l in lines)
        total_carried = sum(l["carried_over"] for l in lines if l["rollover_enabled"])
        total_spent = sum(l["spent_amount"] for l in lines)
        total_available = sum(
            l["available_amount"] if mode == BudgetMode.HYBRID else l["remaining_amount"]
            for l in lines
        )
        underfunded_total = sum(l.get("underfunded_amount", 0.0) for l in lines)
        ready_to_assign = monthly_income - total_assigned

        return {
            "mode": mode,
            "monthly_income": monthly_income,
            "total_assigned": total_assigned,
            "total_carried": total_carried,
            "total_spent": total_spent,
            "total_available": total_available,
            "ready_to_assign": ready_to_assign,
            "underfunded_total": underfunded_total,
            "lines": lines,
        }

    def set_category_budget(
        self,
        category_id: int,
        limit_amount: float,
        year: int,
        month: int,
        rollover_enabled: bool | None = None,
    ) -> None:
        budget = self.budget_repo.get_or_create_monthly_budget(year, month)
        if budget.id:
            self.budget_repo.set_line_limit(
                budget.id,
                category_id,
                limit_amount,
                rollover_enabled=rollover_enabled,
            )

    def set_category_rollover(self, category_id: int, enabled: bool, year: int, month: int) -> None:
        budget = self.budget_repo.get_or_create_monthly_budget(year, month)
        if budget.id:
            self.budget_repo.set_rollover_enabled(budget.id, category_id, enabled)

    def set_category_target(
        self,
        category_id: int,
        target_type: TargetType,
        target_amount: float,
        target_date: date | None = None,
    ) -> None:
        target = CategoryTarget(
            category_id=category_id,
            target_type=target_type,
            target_amount=target_amount,
            target_date=target_date,
        )
        self.budget_repo.set_target(target)
        # S'assurer qu'une ligne de budget existe pour le mois courant afin qu'elle apparaisse
        today = date.today()
        budget = self.budget_repo.get_or_create_monthly_budget(today.year, today.month)
        if budget.id:
            existing = self.conn.execute(
                "SELECT id FROM budget_lines WHERE budget_id = ? AND category_id = ?",
                (budget.id, category_id),
            ).fetchone()
            if not existing:
                self.budget_repo.set_line_limit(budget.id, category_id, 0.0)

    def delete_category_target(self, category_id: int) -> None:
        self.budget_repo.delete_target(category_id)

    def cover_overspending(
        self, from_category_id: int, to_category_id: int, amount: float, year: int, month: int
    ) -> None:
        """Déplace un montant alloué d'une catégorie excédentaire vers une catégorie en dépassement."""
        if amount <= 0 or from_category_id == to_category_id:
            return
        budget = self.budget_repo.get_or_create_monthly_budget(year, month)
        if not budget.id:
            return
        lines = {l["category_id"]: l for l in self.budget_repo.get_lines_with_spent(budget.id, year, month)}
        from_limit = float(lines[from_category_id]["limit_amount"]) if from_category_id in lines else 0.0
        to_limit = float(lines[to_category_id]["limit_amount"]) if to_category_id in lines else 0.0

        new_from = max(0.0, from_limit - amount)
        actual_moved = from_limit - new_from
        new_to = to_limit + actual_moved

        self.budget_repo.set_line_limit(budget.id, from_category_id, new_from)
        self.budget_repo.set_line_limit(budget.id, to_category_id, new_to)

    def auto_assign(self, year: int, month: int, strategy: str = "underfunded") -> int:
        """
        Remplit automatiquement le budget du mois selon la stratégie choisie :
        - 'underfunded' : finance tous les objectifs (Targets) et couvre les dépassements
        - 'last_month' : copie les montants alloués du mois précédent
        - 'avg_3m' : alloue la moyenne dépensée des 3 derniers mois
        - 'reset' : remet toutes les allocations du mois à 0 €
        """
        if strategy not in ("underfunded", "last_month", "avg_3m", "reset"):
            raise ValueError(
                f"Stratégie d'auto-allocation inconnue : '{strategy}'. "
                "Attendu : 'underfunded', 'last_month', 'avg_3m' ou 'reset'."
            )

        budget = self.budget_repo.get_or_create_monthly_budget(year, month)
        if not budget.id:
            return 0

        updated = 0
        if strategy == "reset":
            lines = self.budget_repo.get_lines_with_spent(budget.id, year, month)
            for l in lines:
                self.budget_repo.set_line_limit(budget.id, l["category_id"], 0.0)
                updated += 1
            return updated

        if strategy == "last_month":
            prev_y, prev_m = _prev_year_month(year, month)
            prev_budget = self.budget_repo.get_or_create_monthly_budget(prev_y, prev_m)
            if prev_budget.id:
                prev_lines = self.budget_repo.get_lines_with_spent(prev_budget.id, prev_y, prev_m)
                for pl in prev_lines:
                    self.budget_repo.set_line_limit(
                        budget.id,
                        pl["category_id"],
                        pl["limit_amount"],
                        rollover_enabled=pl["rollover_enabled"],
                    )
                    updated += 1
            return updated

        if strategy == "avg_3m":
            expense_cats = [
                c for c in self.category_repo.list_all() if c.type == CategoryType.EXPENSE and c.id is not None
            ]
            avg_map = self.budget_repo.get_categories_avg_spent(year, month, 3)
            for cat in expense_cats:
                avg = avg_map.get(cat.id, 0.0)  # type: ignore[arg-type]
                if avg > 0:
                    self.budget_repo.set_line_limit(budget.id, cat.id, avg)  # type: ignore[arg-type]
                    updated += 1
            return updated

        # Default: 'underfunded'
        # Ensure all categories with a target exist in this month's budget_lines
        targets = self.budget_repo.list_targets()
        existing_ids = {l["category_id"] for l in self.budget_repo.get_lines_with_spent(budget.id, year, month)}
        for cat_id in targets:
            if cat_id not in existing_ids:
                self.budget_repo.set_line_limit(budget.id, cat_id, 0.0)

        lines = self.get_monthly_status(year, month)
        for l in lines:
            needed = float(l.get("underfunded_amount", 0.0))
            if needed > 0:
                new_limit = round(float(l["limit_amount"]) + needed, 2)
                self.budget_repo.set_line_limit(budget.id, l["category_id"], new_limit)
                updated += 1
        return updated

    def get_alerts(
        self,
        year: int | None = None,
        month: int | None = None,
        threshold_percent: float = 85.0,
        lines: list[dict] | None = None,
    ) -> list[BudgetAlert]:
        """Détecte les catégories approchant ou dépassant leur plafond budgétaire."""
        status_lines = lines if lines is not None else self.get_monthly_status(year, month)
        alerts = []
        for line in status_lines:
            if line["percentage_spent"] >= threshold_percent and line["limit_amount"] > 0:
                alerts.append(
                    BudgetAlert(
                        category_name=line["category_name"],
                        limit=line["limit_amount"],
                        spent=line["spent_amount"],
                        percentage=line["percentage_spent"],
                    )
                )
        return alerts
