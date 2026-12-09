"""Gestionnaire de base de données SQLite avec migrations automatiques."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from mageco.utils.paths import (
    DEFAULT_DB_PATH as DEFAULT_DB_PATH,
    ensure_secure_dir,
    get_default_db_path,
)
from mageco.utils.security import restrict_path_permissions

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _split_sql_statements(sql_content: str) -> list[str]:
    """Découpe proprement un script SQL en instructions complètes (respecte les littéraux contenant ';')."""
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql_content.splitlines(keepends=True):
        stripped = line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer.append(line)
        candidate = "".join(buffer)
        if sqlite3.complete_statement(candidate):
            clean = candidate.strip()
            if clean:
                statements.append(clean)
            buffer.clear()
    leftover = "".join(buffer).strip()
    if leftover:
        statements.append(leftover)
    return statements


def get_connection_db_file(conn: sqlite3.Connection) -> str | None:
    """Retourne le chemin fichier SQLite associé à la connexion, ou None si ':memory:'."""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        if row:
            file_path = row[2] if isinstance(row, (tuple, sqlite3.Row)) else ""
            if file_path:
                return str(file_path)
    except Exception:
        pass
    return None


class Database:
    """Gestionnaire de connexion SQLite avec support migrations."""

    def __init__(self, db_path: Path | str | None = None):
        if db_path is None:
            self.db_path: Path | str = get_default_db_path()
        elif str(db_path) == ":memory:":
            self.db_path = ":memory:"
        else:
            self.db_path = Path(db_path)
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._connection is not None:
            return self._connection

        if isinstance(self.db_path, Path):
            is_new_db = not self.db_path.exists()
            ensure_secure_dir(self.db_path.parent)
            self._connection = sqlite3.connect(
                str(self.db_path), timeout=15.0, check_same_thread=False
            )
            if is_new_db and self.db_path.exists():
                restrict_path_permissions(self.db_path, is_dir=False)
        else:
            self._connection = sqlite3.connect(
                ":memory:", timeout=15.0, check_same_thread=False
            )

        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute("PRAGMA temp_store = MEMORY")
        self._connection.execute("PRAGMA cache_size = -16000")
        if self.db_path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute("PRAGMA synchronous = NORMAL")

        return self._connection

    @property
    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            return self.connect()
        return self._connection

    @staticmethod
    def _safe_rollback(conn: sqlite3.Connection) -> None:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    @classmethod
    def _apply_statements_ignoring_duplicate_columns(
        cls, conn: sqlite3.Connection, sql_content: str
    ) -> None:
        conn.execute("BEGIN")
        try:
            for stmt in _split_sql_statements(sql_content):
                try:
                    conn.execute(stmt)
                except sqlite3.OperationalError as stmt_exc:
                    if "duplicate column name" not in str(stmt_exc).lower():
                        raise
            conn.execute("COMMIT")
        except Exception:
            cls._safe_rollback(conn)
            raise

    @classmethod
    def _apply_migration_file(cls, conn: sqlite3.Connection, sql_file: Path) -> None:
        sql_content = sql_file.read_text(encoding="utf-8")
        try:
            conn.executescript(f"BEGIN;\n{sql_content}\nCOMMIT;")
        except sqlite3.OperationalError as exc:
            cls._safe_rollback(conn)
            if "duplicate column name" not in str(exc).lower():
                raise
            cls._apply_statements_ignoring_duplicate_columns(conn, sql_content)
        conn.execute(
            "INSERT INTO _migrations (filename) VALUES (?)",
            (sql_file.name,),
        )
        conn.commit()

    def run_migrations(self) -> None:
        """Exécute les scripts de migration SQL dans l'ordre alphabétique."""
        conn = self.connection
        conn.execute(
            """CREATE TABLE IF NOT EXISTS _migrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL UNIQUE,
                applied_at TEXT DEFAULT (datetime('now'))
            )"""
        )
        conn.commit()

        applied = {
            row["filename"]
            for row in conn.execute("SELECT filename FROM _migrations").fetchall()
        }

        if MIGRATIONS_DIR.exists():
            for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if sql_file.name not in applied:
                    self._apply_migration_file(conn, sql_file)

        # Index composites de performance (idempotents)
        for index_sql in (
            "CREATE INDEX IF NOT EXISTS idx_transactions_date_id ON transactions(date DESC, id DESC)",
            "CREATE INDEX IF NOT EXISTS idx_transactions_acc_date ON transactions(account_id, date)",
            "CREATE INDEX IF NOT EXISTS idx_transactions_cat_date ON transactions(category_id, date)",
            "CREATE INDEX IF NOT EXISTS idx_category_rules_pattern ON category_rules(pattern)",
        ):
            conn.execute(index_sql)
        conn.commit()

    def close(self) -> None:
        if self._connection:
            self._connection.close()
            self._connection = None

