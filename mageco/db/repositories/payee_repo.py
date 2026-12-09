"""Repository pour la gestion des bénéficiaires (Payees)."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from mageco.models.transaction import Payee


class PayeeRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> list[Payee]:
        rows = self.conn.execute(
            "SELECT * FROM payees ORDER BY name ASC"
        ).fetchall()
        return [self._row_to_payee(r) for r in rows]

    def get_by_id(self, payee_id: int) -> Payee | None:
        row = self.conn.execute(
            "SELECT * FROM payees WHERE id = ?", (payee_id,)
        ).fetchone()
        return self._row_to_payee(row) if row else None

    def get_by_name(self, name: str) -> Payee | None:
        row = self.conn.execute(
            "SELECT * FROM payees WHERE UPPER(name) = UPPER(?)", (name.strip(),)
        ).fetchone()
        return self._row_to_payee(row) if row else None

    def get_or_create(
        self,
        name: str,
        default_category_id: int | None = None,
        clean_pattern: str | None = None,
    ) -> Payee:
        clean_name = name.strip()
        existing = self.get_by_name(clean_name)
        if existing:
            if default_category_id is not None and existing.default_category_id != default_category_id:
                existing.default_category_id = default_category_id
                self.update(existing)
            return existing

        cursor = self.conn.execute(
            """INSERT INTO payees (name, default_category_id, clean_pattern)
               VALUES (?, ?, ?)""",
            (clean_name, default_category_id, clean_pattern),
        )
        self.conn.commit()
        return Payee(
            id=cursor.lastrowid,
            name=clean_name,
            default_category_id=default_category_id,
            clean_pattern=clean_pattern,
        )

    def update(self, payee: Payee) -> None:
        if not payee.id:
            return
        self.conn.execute(
            """UPDATE payees
               SET name = ?, default_category_id = ?, clean_pattern = ?
               WHERE id = ?""",
            (payee.name.strip(), payee.default_category_id, payee.clean_pattern, payee.id),
        )
        self.conn.commit()

    def delete(self, payee_id: int) -> None:
        self.conn.execute("DELETE FROM payees WHERE id = ?", (payee_id,))
        self.conn.commit()

    @staticmethod
    def _row_to_payee(row: sqlite3.Row) -> Payee:
        return Payee(
            id=row["id"],
            name=row["name"],
            default_category_id=row["default_category_id"],
            clean_pattern=row["clean_pattern"],
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
        )
