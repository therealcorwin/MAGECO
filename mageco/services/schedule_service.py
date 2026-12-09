"""Service de gestion de l'échéancier récurrent (Schedules) et prévision de trésorerie."""
from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.schedule_repo import ScheduleRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.transaction import (
    ReviewStatus,
    ScheduledTransaction,
    ScheduleFrequency,
    Transaction,
    TransactionStatus,
    TransactionType,
)


def advance_schedule_date(current: date, frequency: ScheduleFrequency) -> date:
    """Calcule la prochaine date d'échéance selon la périodicité."""
    if frequency == ScheduleFrequency.WEEKLY:
        return current + timedelta(days=7)
    elif frequency == ScheduleFrequency.MONTHLY:
        month = current.month + 1
        year = current.year
        if month > 12:
            month = 1
            year += 1
        max_day = calendar.monthrange(year, month)[1]
        return date(year, month, min(current.day, max_day))
    elif frequency == ScheduleFrequency.QUARTERLY:
        month = current.month + 3
        year = current.year
        if month > 12:
            month -= 12
            year += 1
        max_day = calendar.monthrange(year, month)[1]
        return date(year, month, min(current.day, max_day))
    elif frequency == ScheduleFrequency.YEARLY:
        year = current.year + 1
        max_day = calendar.monthrange(year, current.month)[1]
        return date(year, current.month, min(current.day, max_day))
    return current + timedelta(days=30)


class ScheduleService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.schedule_repo = ScheduleRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.account_repo = AccountRepository(conn)

    def process_due_schedules(self, as_of: date | None = None) -> list[Transaction]:
        """
        Génère les opérations pour toutes les échéances arrivées à terme avec is_auto_enter=True,
        et avance leur next_date.
        """
        cutoff = as_of or date.today()
        due_list = self.schedule_repo.list_due(as_of=cutoff)
        created_txs: list[Transaction] = []

        for sched in due_list:
            if not sched.is_auto_enter:
                continue
            while sched.next_date <= cutoff:
                tx = self.enter_scheduled_transaction(sched, tx_date=sched.next_date)
                if tx:
                    created_txs.append(tx)
                sched.next_date = advance_schedule_date(sched.next_date, sched.frequency)
                self.schedule_repo.update(sched)

        return created_txs

    def enter_scheduled_transaction(
        self, sched: ScheduledTransaction, tx_date: date | None = None, advance: bool = False
    ) -> Transaction | None:
        """Transforme immédiatement une échéance en opération réelle sur le compte."""
        effective_date = tx_date or sched.next_date
        tx_type = TransactionType.CREDIT if sched.amount >= 0 else TransactionType.DEBIT
        tx = Transaction(
            account_id=sched.account_id,
            category_id=sched.category_id,
            payee_id=sched.payee_id,
            date=effective_date,
            label_raw=sched.label,
            label_clean=sched.label,
            amount=sched.amount,
            type=tx_type,
            is_recurring=True,
            status=TransactionStatus.UNCLEARED,
            review_status=ReviewStatus.APPROVED,
            import_source="schedule",
            reference=f"sched-{sched.id}-{effective_date.isoformat()}",
        )
        tx_id = self.tx_repo.insert(tx)
        if tx_id > 0:
            tx.id = tx_id
            self.account_repo.recalculate_balance(sched.account_id)
            if advance and sched.id:
                sched.next_date = advance_schedule_date(sched.next_date, sched.frequency)
                self.schedule_repo.update(sched)
            return tx
        return None

    def forecast_cashflow(self, account_id: int | None = None, days: int = 30) -> dict:
        """
        Projette le solde de trésorerie sur les N prochains jours à partir des échéances actives.
        """
        today = date.today()
        horizon = today + timedelta(days=days)

        if account_id is not None:
            acc = self.account_repo.get_by_id(account_id)
            current_balance = acc.balance if acc else 0.0
        else:
            accounts = [a for a in self.account_repo.list_all(only_active=True) if a.is_on_budget]
            current_balance = sum(a.balance for a in accounts)

        schedules = self.schedule_repo.list_all(only_active=True)
        if account_id is not None:
            schedules = [s for s in schedules if s.account_id == account_id]

        upcoming_events: list[dict] = []
        expected_income = 0.0
        expected_expense = 0.0

        for sched in schedules:
            sim_date = sched.next_date
            while sim_date <= horizon:
                if sim_date >= today:
                    upcoming_events.append(
                        {
                            "schedule_id": sched.id,
                            "date": sim_date,
                            "label": sched.label,
                            "amount": sched.amount,
                            "account_id": sched.account_id,
                            "category_id": sched.category_id,
                        }
                    )
                    if sched.amount >= 0:
                        expected_income += sched.amount
                    else:
                        expected_expense += abs(sched.amount)
                sim_date = advance_schedule_date(sim_date, sched.frequency)

        upcoming_events.sort(key=lambda x: x["date"])
        projected_balance = current_balance + expected_income - expected_expense

        return {
            "current_balance": current_balance,
            "expected_income": expected_income,
            "expected_expense": expected_expense,
            "projected_balance": projected_balance,
            "horizon_days": days,
            "upcoming_events": upcoming_events,
        }
