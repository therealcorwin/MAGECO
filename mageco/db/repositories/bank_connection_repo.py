"""Repository pour la gestion des connexions bancaires Open Banking."""
from __future__ import annotations

import hmac
import json
import sqlite3
from datetime import datetime

from mageco.models.bank_connection import BankConnection
from mageco.utils.vault import VaultManager, is_encrypted_value


class BankConnectionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def _protect_fields(self, session_id: str, metadata: list) -> tuple[str, str]:
        meta_json = json.dumps(metadata, ensure_ascii=False)
        if VaultManager.is_unlocked() or VaultManager.is_initialized(self.conn):
            return VaultManager.encrypt_text(session_id), VaultManager.encrypt_text(meta_json)
        return session_id, meta_json

    def create(self, connection: BankConnection) -> int:
        stored_sid, stored_meta = self._protect_fields(
            connection.session_id, connection.accounts_metadata
        )
        cursor = self.conn.execute(
            """INSERT INTO bank_connections
               (provider, aspsp_name, aspsp_country, session_id, status,
                accounts_metadata, last_sync, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                connection.provider,
                connection.aspsp_name,
                connection.aspsp_country,
                stored_sid,
                connection.status,
                stored_meta,
                connection.last_sync.isoformat() if connection.last_sync else None,
                connection.expires_at.isoformat() if connection.expires_at else None,
            ),
        )
        self.conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("Impossible de récupérer l'ID de la connexion insérée.")
        connection.id = int(cursor.lastrowid)
        return connection.id

    def update(self, connection: BankConnection) -> None:
        if not connection.id:
            raise ValueError("L'ID de connexion est requis pour la mise à jour.")
        stored_sid, stored_meta = self._protect_fields(
            connection.session_id, connection.accounts_metadata
        )
        self.conn.execute(
            """UPDATE bank_connections
               SET provider = ?, aspsp_name = ?, aspsp_country = ?, session_id = ?,
                   status = ?, accounts_metadata = ?, last_sync = ?, expires_at = ?
               WHERE id = ?""",
            (
                connection.provider,
                connection.aspsp_name,
                connection.aspsp_country,
                stored_sid,
                connection.status,
                stored_meta,
                connection.last_sync.isoformat() if connection.last_sync else None,
                connection.expires_at.isoformat() if connection.expires_at else None,
                connection.id,
            ),
        )
        self.conn.commit()

    def get_by_id(self, conn_id: int) -> BankConnection | None:
        row = self.conn.execute(
            "SELECT * FROM bank_connections WHERE id = ?", (conn_id,)
        ).fetchone()
        return self._row_to_connection(row) if row else None

    def get_by_session_id(self, session_id: str) -> BankConnection | None:
        row = self.conn.execute(
            "SELECT * FROM bank_connections WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row:
            return self._row_to_connection(row)
        for conn_obj in self.list_all():
            if hmac.compare_digest(conn_obj.session_id, session_id):
                return conn_obj
        return None

    def list_all(self) -> list[BankConnection]:
        rows = self.conn.execute(
            "SELECT * FROM bank_connections ORDER BY created_at DESC"
        ).fetchall()
        return [self._row_to_connection(r) for r in rows]

    def update_last_sync(self, conn_id: int, last_sync: datetime) -> None:
        self.conn.execute(
            "UPDATE bank_connections SET last_sync = ? WHERE id = ?",
            (last_sync.isoformat(), conn_id),
        )
        self.conn.commit()

    def delete(self, conn_id: int, delete_data: bool = False) -> None:
        """
        Supprime la connexion bancaire.
        Si delete_data=True, supprime les comptes rattachés à cette connexion
        ainsi que leurs opérations et données associées (investissements, crédits).
        Sinon, conserve les comptes en rompant la liaison (connection_id = NULL).
        """
        if delete_data:
            rows = self.conn.execute(
                "SELECT id FROM accounts WHERE connection_id = ?", (conn_id,)
            ).fetchall()
            for r in rows:
                acc_id = r["id"]
                self.conn.execute("DELETE FROM transactions WHERE account_id = ?", (acc_id,))
                self.conn.execute("DELETE FROM investments WHERE account_id = ?", (acc_id,))
                self.conn.execute("DELETE FROM loan_details WHERE account_id = ?", (acc_id,))
                self.conn.execute("DELETE FROM accounts WHERE id = ?", (acc_id,))
        else:
            self.conn.execute(
                "UPDATE accounts SET connection_id = NULL WHERE connection_id = ?", (conn_id,)
            )

        self.conn.execute("DELETE FROM bank_connections WHERE id = ?", (conn_id,))
        self.conn.commit()


    @staticmethod
    def _row_to_connection(row: sqlite3.Row) -> BankConnection:
        raw_sid = row["session_id"] or ""
        session_id = VaultManager.decrypt_text(raw_sid) if is_encrypted_value(raw_sid) else raw_sid

        raw_meta = row["accounts_metadata"]
        try:
            meta_str = VaultManager.decrypt_text(raw_meta) if is_encrypted_value(raw_meta) else raw_meta
            accounts_metadata = json.loads(meta_str) if meta_str else []
        except PermissionError:
            raise
        except Exception:
            accounts_metadata = []

        return BankConnection(
            id=row["id"],
            provider=row["provider"],
            aspsp_name=row["aspsp_name"],
            aspsp_country=row["aspsp_country"],
            session_id=session_id,
            status=row["status"],
            accounts_metadata=accounts_metadata,
            last_sync=datetime.fromisoformat(row["last_sync"]) if row["last_sync"] else None,
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else datetime.now(),
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
        )

