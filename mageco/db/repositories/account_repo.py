"""Repository pour la gestion des comptes bancaires."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from mageco.models.account import Account, AccountType


class AccountRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def create(self, account: Account) -> int:
        ext_id = account.external_id
        if isinstance(ext_id, dict):
            ext_id = ext_id.get("iban") or ext_id.get("uid") or json.dumps(ext_id)

        init_bal = float(account.initial_balance or 0.0)
        cursor = self.conn.execute(
            """INSERT INTO accounts
               (name, bank_name, account_number, account_type, balance, initial_balance, currency,
                last_sync, is_active, is_on_budget, color, icon, external_id, connection_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(account.name),
                str(account.bank_name),
                str(account.account_number) if account.account_number else None,
                account.account_type.value,
                float(account.balance),
                init_bal,
                str(account.currency),
                account.last_sync.isoformat() if account.last_sync else None,
                int(account.is_active),
                int(bool(account.is_on_budget)),
                account.color,
                account.icon,
                str(ext_id) if ext_id is not None else None,
                int(account.connection_id) if account.connection_id else None,
            ),
        )
        self.conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("Impossible de récupérer l'ID du compte inséré.")
        account.id = int(cursor.lastrowid)
        return account.id

    def update(self, account: Account) -> None:
        if not account.id:
            raise ValueError("L'ID du compte est requis pour la mise à jour.")

        ext_id = account.external_id
        if isinstance(ext_id, dict):
            ext_id = ext_id.get("iban") or ext_id.get("uid") or json.dumps(ext_id)

        init_bal = float(account.initial_balance or 0.0)
        self.conn.execute(
            """UPDATE accounts
               SET name = ?, bank_name = ?, account_number = ?, account_type = ?,
                   balance = ?, initial_balance = ?, currency = ?, last_sync = ?, is_active = ?,
                   is_on_budget = ?, color = ?, icon = ?, external_id = ?,
                   connection_id = ?, updated_at = datetime('now')
               WHERE id = ?""",
            (
                str(account.name),
                str(account.bank_name),
                str(account.account_number) if account.account_number else None,
                account.account_type.value,
                float(account.balance),
                init_bal,
                str(account.currency),
                account.last_sync.isoformat() if account.last_sync else None,
                int(account.is_active),
                int(bool(account.is_on_budget)),
                account.color,
                account.icon,
                str(ext_id) if ext_id is not None else None,
                int(account.connection_id) if account.connection_id else None,
                account.id,
            ),
        )
        self.conn.commit()

    def get_by_id(self, account_id: int) -> Account | None:
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        return self._row_to_account(row) if row else None

    def list_all(self, only_active: bool = False) -> list[Account]:
        query = "SELECT * FROM accounts"
        params: list = []
        if only_active:
            query += " WHERE is_active = 1"
        query += " ORDER BY name ASC"
        rows = self.conn.execute(query, params).fetchall()
        return [self._row_to_account(r) for r in rows]

    def delete(self, account_id: int) -> None:
        self.conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        self.conn.commit()

    def update_balance(self, account_id: int, new_balance: float) -> None:
        self.conn.execute(
            "UPDATE accounts SET balance = ?, updated_at = datetime('now') WHERE id = ?",
            (new_balance, account_id),
        )
        self.conn.commit()

    def recalculate_balance(self, account_id: int) -> float:
        """Recalcule le solde à partir du solde initial et de la somme des transactions."""
        row = self.conn.execute(
            """SELECT
                   COALESCE(a.initial_balance, 0.0) + COALESCE(SUM(t.amount), 0.0) as total
               FROM accounts a
               LEFT JOIN transactions t ON t.account_id = a.id
               WHERE a.id = ?
               GROUP BY a.id""",
            (account_id,),
        ).fetchone()
        total = round(float(row["total"]), 2) if row else 0.0
        self.update_balance(account_id, total)
        return total

    def get_by_external_id(self, external_id: Any) -> Account | None:
        if not external_id:
            return None
        if isinstance(external_id, dict):
            external_id = external_id.get("iban") or external_id.get("uid") or json.dumps(external_id)
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE external_id = ?", (str(external_id),)
        ).fetchone()
        return self._row_to_account(row) if row else None

    def get_by_account_number(self, account_number: Any) -> Account | None:
        if not account_number:
            return None
        if isinstance(account_number, dict):
            account_number = account_number.get("iban") or json.dumps(account_number)
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE account_number = ?", (str(account_number),)
        ).fetchone()
        return self._row_to_account(row) if row else None

    def list_by_connection_id(self, connection_id: int) -> list[Account]:
        rows = self.conn.execute(
            "SELECT * FROM accounts WHERE connection_id = ? ORDER BY name ASC",
            (connection_id,),
        ).fetchall()
        return [self._row_to_account(r) for r in rows]

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> Account:
        keys = row.keys()
        acc_type = AccountType(row["account_type"])
        init_bal = (
            float(row["initial_balance"])
            if "initial_balance" in keys and row["initial_balance"] is not None
            else 0.0
        )
        return Account(
            id=row["id"],
            name=row["name"],
            bank_name=row["bank_name"],
            account_type=acc_type,
            account_number=row["account_number"],
            balance=float(row["balance"]),
            initial_balance=init_bal,
            currency=row["currency"],
            last_sync=datetime.fromisoformat(row["last_sync"]) if row["last_sync"] else None,
            is_active=bool(row["is_active"]),
            is_on_budget=bool(row["is_on_budget"]) if "is_on_budget" in keys and row["is_on_budget"] is not None else acc_type.default_on_budget,
            color=row["color"],
            icon=row["icon"],
            external_id=row["external_id"] if "external_id" in keys else None,
            connection_id=row["connection_id"] if "connection_id" in keys else None,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
