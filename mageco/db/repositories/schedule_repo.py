"""Repository pour la gestion des opérations récurrentes / échéancier (Schedules)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from mageco.models.transaction import (
    ScheduledTransaction,
    ScheduleFrequency,
    TransactionType,
)


class ScheduleRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self, only_active: bool = False) -> list[ScheduledTransaction]:
        query = "SELECT * FROM scheduled_transactions"
        if only_active:
            query += " WHERE is_active = 1"
        query += " ORDER BY next_date ASC, id ASC"
        rows = self.conn.execute(query).fetchall()
        return [self._row_to_schedule(r) for r in rows]

    def get_by_id(self, schedule_id: int) -> ScheduledTransaction | None:
        row = self.conn.execute(
            "SELECT * FROM scheduled_transactions WHERE id = ?", (schedule_id,)
        ).fetchone()
        return self._row_to_schedule(row) if row else None

    def create(self, sched: ScheduledTransaction) -> int:
        cursor = self.conn.execute(
            """INSERT INTO scheduled_transactions
               (account_id, category_id, payee_id, label, amount, type, frequency,
                next_date, is_auto_enter, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sched.account_id,
                sched.category_id,
                sched.payee_id,
                sched.label.strip(),
                sched.amount,
                sched.type.value,
                sched.frequency.value,
                sched.next_date.isoformat(),
                int(sched.is_auto_enter),
                int(sched.is_active),
            ),
        )
        self.conn.commit()
        sched.id = cursor.lastrowid
        return sched.id or 0

    def update(self, sched: ScheduledTransaction) -> None:
        if not sched.id:
            return
        self.conn.execute(
            """UPDATE scheduled_transactions
               SET account_id = ?, category_id = ?, payee_id = ?, label = ?,
                   amount = ?, type = ?, frequency = ?, next_date = ?,
                   is_auto_enter = ?, is_active = ?
               WHERE id = ?""",
            (
                sched.account_id,
                sched.category_id,
                sched.payee_id,
                sched.label.strip(),
                sched.amount,
                sched.type.value,
                sched.frequency.value,
                sched.next_date.isoformat(),
                int(sched.is_auto_enter),
                int(sched.is_active),
                sched.id,
            ),
        )
        self.conn.commit()

    def delete(self, schedule_id: int) -> None:
        self.conn.execute("DELETE FROM scheduled_transactions WHERE id = ?", (schedule_id,))
        self.conn.commit()

    def list_due(self, as_of: date | None = None) -> list[ScheduledTransaction]:
        target = (as_of or date.today()).isoformat()
        rows = self.conn.execute(
            """SELECT * FROM scheduled_transactions
               WHERE is_active = 1 AND next_date <= ?
               ORDER BY next_date ASC""",
            (target,),
        ).fetchall()
        return [self._row_to_schedule(r) for r in rows]

    @staticmethod
    def _row_to_schedule(row: sqlite3.Row) -> ScheduledTransaction:
        return ScheduledTransaction(
            id=row["id"],
            account_id=row["account_id"],
            category_id=row["category_id"],
            payee_id=row["payee_id"],
            label=row["label"],
            amount=float(row["amount"]),
            type=TransactionType(row["type"]),
            frequency=ScheduleFrequency(row["frequency"]),
            next_date=date.fromisoformat(row["next_date"]),
            is_auto_enter=bool(row["is_auto_enter"]),
            is_active=bool(row["is_active"]),
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
        )
