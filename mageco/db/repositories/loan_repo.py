"""Repository pour la gestion des prêts et crédits (loan_details)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from mageco.models.loan import LoanDetail


class LoanRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> list[LoanDetail]:
        rows = self.conn.execute(
            "SELECT * FROM loan_details ORDER BY id ASC"
        ).fetchall()
        return [self._row_to_loan(r) for r in rows]

    def get_by_id(self, loan_id: int) -> LoanDetail | None:
        row = self.conn.execute(
            "SELECT * FROM loan_details WHERE id = ?", (loan_id,)
        ).fetchone()
        return self._row_to_loan(row) if row else None

    def get_by_account_id(self, account_id: int) -> LoanDetail | None:
        row = self.conn.execute(
            "SELECT * FROM loan_details WHERE account_id = ?", (account_id,)
        ).fetchone()
        return self._row_to_loan(row) if row else None

    def create(self, loan: LoanDetail) -> int:
        cursor = self.conn.execute(
            """INSERT INTO loan_details
               (account_id, initial_amount, remaining_amount, interest_rate,
                start_date, end_date, duration_months, monthly_payment,
                total_interest, insurance_rate)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                loan.account_id,
                loan.initial_amount,
                loan.remaining_amount,
                loan.interest_rate,
                loan.start_date.isoformat() if loan.start_date else None,
                loan.end_date.isoformat() if loan.end_date else None,
                loan.duration_months,
                loan.monthly_payment,
                loan.total_interest,
                loan.insurance_rate,
            ),
        )
        self.conn.commit()
        loan.id = cursor.lastrowid
        return loan.id or 0

    def update(self, loan: LoanDetail) -> None:
        if not loan.id:
            raise ValueError("ID du prêt requis pour la mise à jour.")
        self.conn.execute(
            """UPDATE loan_details
               SET account_id = ?, initial_amount = ?, remaining_amount = ?,
                   interest_rate = ?, start_date = ?, end_date = ?,
                   duration_months = ?, monthly_payment = ?, total_interest = ?,
                   insurance_rate = ?, updated_at = datetime('now')
               WHERE id = ?""",
            (
                loan.account_id,
                loan.initial_amount,
                loan.remaining_amount,
                loan.interest_rate,
                loan.start_date.isoformat() if loan.start_date else None,
                loan.end_date.isoformat() if loan.end_date else None,
                loan.duration_months,
                loan.monthly_payment,
                loan.total_interest,
                loan.insurance_rate,
                loan.id,
            ),
        )
        self.conn.commit()

    def delete(self, loan_id: int) -> None:
        self.conn.execute("DELETE FROM loan_details WHERE id = ?", (loan_id,))
        self.conn.commit()

    @staticmethod
    def _row_to_loan(row: sqlite3.Row) -> LoanDetail:
        return LoanDetail(
            id=row["id"],
            account_id=row["account_id"],
            initial_amount=float(row["initial_amount"] or 0.0),
            remaining_amount=float(row["remaining_amount"] or 0.0),
            interest_rate=float(row["interest_rate"] or 0.0),
            start_date=date.fromisoformat(row["start_date"]) if row["start_date"] else None,
            end_date=date.fromisoformat(row["end_date"]) if row["end_date"] else None,
            duration_months=int(row["duration_months"] or 0),
            monthly_payment=float(row["monthly_payment"] or 0.0),
            total_interest=float(row["total_interest"] or 0.0),
            insurance_rate=float(row["insurance_rate"] or 0.0),
            updated_at=datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else datetime.now(),
        )
