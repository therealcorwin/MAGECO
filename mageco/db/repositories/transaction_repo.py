"""Repository pour la gestion des transactions bancaires (incluant Splits, Tags, Statuts & Review Queue)."""
from __future__ import annotations

import sqlite3
from datetime import date
from collections.abc import Sequence

from mageco.db.repositories.tag_repo import TagRepository
from mageco.models.transaction import (
    ReviewStatus,
    Transaction,
    TransactionFilter,
    TransactionSplit,
    TransactionStatus,
    TransactionType,
)


_SQLITE_CHUNK_SIZE = 500


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class TransactionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.tag_repo = TagRepository(conn)

    def insert(self, tx: Transaction, commit: bool = True) -> int:
        """Insère une transaction. Ignore si le hash existe déjà."""
        if not tx.hash:
            tx.compute_hash()

        is_split = bool(tx.is_split or tx.splits)
        cursor = self.conn.execute(
            """INSERT OR IGNORE INTO transactions
               (account_id, category_id, date, value_date, label_raw, label_clean,
                amount, currency, type, reference, notes, is_recurring, hash,
                import_source, status, review_status, payee_id, is_split)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                tx.account_id,
                tx.category_id,
                tx.date.isoformat(),
                tx.value_date.isoformat() if tx.value_date else None,
                tx.label_raw,
                tx.label_clean,
                tx.amount,
                tx.currency,
                tx.type.value,
                tx.reference,
                tx.notes,
                int(tx.is_recurring),
                tx.hash,
                tx.import_source,
                tx.status.value if isinstance(tx.status, TransactionStatus) else str(tx.status),
                tx.review_status.value if isinstance(tx.review_status, ReviewStatus) else str(tx.review_status),
                tx.payee_id,
                int(is_split),
            ),
        )
        if commit:
            self.conn.commit()
        if cursor.rowcount == 0:
            return 0
        tx.id = cursor.lastrowid
        if tx.id:
            if tx.splits:
                self.set_splits(tx.id, tx.splits)
            if tx.tags:
                tag_ids = [t.id for t in tx.tags if t.id is not None]
                if tag_ids:
                    self.tag_repo.set_transaction_tags(tx.id, tag_ids)
        return tx.id or 0

    def update(self, tx: Transaction) -> None:
        """Met à jour une transaction existante (y compris son hash de dédoublonnage)."""
        if not tx.id:
            raise ValueError("L'ID de la transaction est requis pour la mise à jour.")
        new_hash = tx.compute_hash()
        conflict = self.conn.execute(
            "SELECT id FROM transactions WHERE hash = ? AND id != ?",
            (new_hash, tx.id),
        ).fetchone()
        if conflict:
            import hashlib
            new_hash = hashlib.sha256(f"{new_hash}|#id{tx.id}".encode()).hexdigest()
            tx.hash = new_hash

        is_split = bool(tx.is_split or tx.splits)
        self.conn.execute(
            """UPDATE transactions
               SET account_id = ?, category_id = ?, date = ?, value_date = ?,
                   label_raw = ?, label_clean = ?, amount = ?, currency = ?,
                   type = ?, reference = ?, notes = ?, is_recurring = ?,
                   hash = ?, status = ?, review_status = ?, payee_id = ?, is_split = ?
               WHERE id = ?""",
            (
                tx.account_id,
                tx.category_id,
                tx.date.isoformat(),
                tx.value_date.isoformat() if tx.value_date else None,
                tx.label_raw,
                tx.label_clean,
                tx.amount,
                tx.currency,
                tx.type.value,
                tx.reference,
                tx.notes,
                int(tx.is_recurring),
                tx.hash,
                tx.status.value if isinstance(tx.status, TransactionStatus) else str(tx.status),
                tx.review_status.value if isinstance(tx.review_status, ReviewStatus) else str(tx.review_status),
                tx.payee_id,
                int(is_split),
                tx.id,
            ),
        )
        self.conn.commit()
        if tx.splits:
            self.set_splits(tx.id, tx.splits)
        elif not tx.is_split:
            self.conn.execute("DELETE FROM transaction_splits WHERE transaction_id = ?", (tx.id,))
            self.conn.commit()

    def insert_batch(self, transactions: Sequence[Transaction]) -> tuple[int, int]:
        """Insère un lot de transactions en une seule transaction SQLite. Retourne (insérées, doublons_ignorés)."""
        inserted = 0
        skipped = 0
        for tx in transactions:
            row_id = self.insert(tx, commit=False)
            if row_id > 0:
                inserted += 1
            else:
                skipped += 1
        self.conn.commit()
        return inserted, skipped

    def get_by_id(self, tx_id: int) -> Transaction | None:
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
        if not row:
            return None
        tx = self._row_to_transaction(row)
        if tx.id:
            tx.tags = self.tag_repo.get_transaction_tags(tx.id)
            if tx.is_split:
                tx.splits = self.get_splits(tx.id)
        return tx

    def find(
        self,
        account_id: int | None = None,
        category_id: int | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search_query: str | None = None,
        status: TransactionStatus | None = None,
        review_status: ReviewStatus | None = None,
        tag_id: int | None = None,
        payee_id: int | None = None,
        limit: int = 200,
        offset: int = 0,
        *,
        filters: TransactionFilter | None = None,
    ) -> list[Transaction]:
        f = filters or TransactionFilter(
            account_id=account_id,
            category_id=category_id,
            start_date=start_date,
            end_date=end_date,
            search_query=search_query,
            status=status,
            review_status=review_status,
            tag_id=tag_id,
            payee_id=payee_id,
            limit=limit,
            offset=offset,
        )
        query = "SELECT DISTINCT t.* FROM transactions t"
        params: list = []

        if f.tag_id is not None:
            query += " JOIN transaction_tags tt ON tt.transaction_id = t.id"

        conditions: list[str] = []
        scalar_filters: tuple[tuple[str, object], ...] = (
            ("t.account_id = ?", f.account_id),
            ("t.date >= ?", f.start_date.isoformat() if f.start_date is not None else None),
            ("t.date <= ?", f.end_date.isoformat() if f.end_date is not None else None),
            ("t.status = ?", f.status.value if f.status is not None else None),
            ("t.review_status = ?", f.review_status.value if f.review_status is not None else None),
            ("tt.tag_id = ?", f.tag_id),
            ("t.payee_id = ?", f.payee_id),
        )
        for clause, val in scalar_filters:
            if val is not None:
                conditions.append(clause)
                params.append(val)

        if f.category_id is not None:
            conditions.append(
                "(t.category_id = ? OR EXISTS (SELECT 1 FROM transaction_splits ts WHERE ts.transaction_id = t.id AND ts.category_id = ?))"
            )
            params.extend([f.category_id, f.category_id])

        if f.search_query:
            conditions.append(
                "(t.label_raw LIKE ? ESCAPE '\\' OR t.label_clean LIKE ? ESCAPE '\\' OR t.notes LIKE ? ESCAPE '\\')"
            )
            wildcard = f"%{_escape_like(f.search_query)}%"
            params.extend([wildcard, wildcard, wildcard])

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        safe_limit = max(1, min(int(f.limit), 10000))
        safe_offset = max(0, int(f.offset))
        query += " ORDER BY t.date DESC, t.id DESC LIMIT ? OFFSET ?"
        params.extend([safe_limit, safe_offset])

        rows = self.conn.execute(query, params).fetchall()
        txs = [self._row_to_transaction(r) for r in rows]
        tx_ids = [t.id for t in txs if t.id is not None]
        if tx_ids:
            tags_map = self.tag_repo.get_tags_map_for_transactions(tx_ids)
            split_tx_ids = [t.id for t in txs if t.id is not None and t.is_split]
            splits_map = self.get_splits_map_for_transactions(split_tx_ids) if split_tx_ids else {}
            for t in txs:
                if t.id:
                    t.tags = tags_map.get(t.id, [])
                    if t.is_split:
                        t.splits = splits_map.get(t.id, [])
        return txs

    def find_by_account(
        self, account_id: int, start_date: date | None = None, end_date: date | None = None
    ) -> list[Transaction]:
        """Récupère les opérations d'un compte donné."""
        return self.find(account_id=account_id, start_date=start_date, end_date=end_date)

    def find_uncategorized(self, account_id: int | None = None) -> list[Transaction]:
        query = "SELECT * FROM transactions WHERE category_id IS NULL AND COALESCE(is_split, 0) = 0"
        params: list = []
        if account_id is not None:
            query += " AND account_id = ?"
            params.append(account_id)
        query += " ORDER BY date DESC"
        rows = self.conn.execute(query, params).fetchall()
        return [self._row_to_transaction(r) for r in rows]

    def count_needs_review(self) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) as cnt FROM transactions WHERE review_status = 'NEEDS_REVIEW'"
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def update_category(self, transaction_id: int, category_id: int | None) -> None:
        self.conn.execute(
            "UPDATE transactions SET category_id = ? WHERE id = ?",
            (category_id, transaction_id),
        )
        self.conn.commit()

    def bulk_update_category(
        self, transaction_ids: Sequence[int], category_id: int | None
    ) -> int:
        """Met à jour la catégorie de plusieurs transactions par tranches SQLite."""
        if not transaction_ids:
            return 0
        ids = list(transaction_ids)
        total_updated = 0
        for i in range(0, len(ids), _SQLITE_CHUNK_SIZE):
            chunk = ids[i : i + _SQLITE_CHUNK_SIZE]
            placeholders = ",".join("?" * len(chunk))
            cursor = self.conn.execute(
                f"UPDATE transactions SET category_id = ? WHERE id IN ({placeholders})",  # noqa: S608  # nosec B608
                [category_id, *chunk],
            )
            total_updated += cursor.rowcount
        self.conn.commit()
        return total_updated

    def bulk_delete(self, transaction_ids: Sequence[int]) -> int:
        """Supprime un lot de transactions et leurs enregistrements liés par tranches SQLite."""
        if not transaction_ids:
            return 0
        ids = list(transaction_ids)
        total_deleted = 0
        for i in range(0, len(ids), _SQLITE_CHUNK_SIZE):
            chunk = ids[i : i + _SQLITE_CHUNK_SIZE]
            placeholders = ",".join("?" * len(chunk))
            self.conn.execute(
                f"DELETE FROM transaction_splits WHERE transaction_id IN ({placeholders})",  # noqa: S608  # nosec B608
                chunk,
            )
            self.conn.execute(
                f"DELETE FROM transaction_tags WHERE transaction_id IN ({placeholders})",  # noqa: S608  # nosec B608
                chunk,
            )
            cursor = self.conn.execute(
                f"DELETE FROM transactions WHERE id IN ({placeholders})",  # noqa: S608  # nosec B608
                chunk,
            )
            total_deleted += cursor.rowcount
        self.conn.commit()
        return total_deleted

    def update_status(self, transaction_id: int, status: TransactionStatus) -> None:
        self.conn.execute(
            "UPDATE transactions SET status = ? WHERE id = ?",
            (status.value, transaction_id),
        )
        self.conn.commit()

    def bulk_update_status(self, transaction_ids: Sequence[int], status: TransactionStatus) -> int:
        if not transaction_ids:
            return 0
        ids = list(transaction_ids)
        total_updated = 0
        for i in range(0, len(ids), _SQLITE_CHUNK_SIZE):
            chunk = ids[i : i + _SQLITE_CHUNK_SIZE]
            placeholders = ",".join("?" * len(chunk))
            cursor = self.conn.execute(
                f"UPDATE transactions SET status = ? WHERE id IN ({placeholders})",  # noqa: S608  # nosec B608
                [status.value, *chunk],
            )
            total_updated += cursor.rowcount
        self.conn.commit()
        return total_updated

    def bulk_approve_review(self, transaction_ids: Sequence[int] | None = None) -> int:
        if transaction_ids is None:
            cursor = self.conn.execute(
                "UPDATE transactions SET review_status = 'APPROVED' WHERE review_status = 'NEEDS_REVIEW'"
            )
            self.conn.commit()
            return cursor.rowcount
        if len(transaction_ids) > 0:
            ids = list(transaction_ids)
            total_updated = 0
            for i in range(0, len(ids), _SQLITE_CHUNK_SIZE):
                chunk = ids[i : i + _SQLITE_CHUNK_SIZE]
                placeholders = ",".join("?" * len(chunk))
                cursor = self.conn.execute(
                    f"UPDATE transactions SET review_status = 'APPROVED' WHERE id IN ({placeholders})",  # noqa: S608  # nosec B608
                    chunk,
                )
                total_updated += cursor.rowcount
            self.conn.commit()
            return total_updated
        return 0

    def set_splits(self, transaction_id: int, splits: Sequence[TransactionSplit]) -> None:
        self.conn.execute(
            "DELETE FROM transaction_splits WHERE transaction_id = ?", (transaction_id,)
        )
        for sp in splits:
            self.conn.execute(
                """INSERT INTO transaction_splits (transaction_id, category_id, amount, notes)
                   VALUES (?, ?, ?, ?)""",
                (transaction_id, sp.category_id, sp.amount, sp.notes),
            )
        self.conn.execute(
            "UPDATE transactions SET is_split = ? WHERE id = ?",
            (1 if splits else 0, transaction_id),
        )
        self.conn.commit()

    def get_splits(self, transaction_id: int) -> list[TransactionSplit]:
        rows = self.conn.execute(
            "SELECT * FROM transaction_splits WHERE transaction_id = ? ORDER BY id ASC",
            (transaction_id,),
        ).fetchall()
        return [
            TransactionSplit(
                id=r["id"],
                transaction_id=r["transaction_id"],
                category_id=r["category_id"],
                amount=float(r["amount"]),
                notes=r["notes"],
            )
            for r in rows
        ]

    def get_splits_map_for_transactions(self, transaction_ids: Sequence[int]) -> dict[int, list[TransactionSplit]]:
        if not transaction_ids:
            return {}
        ids = list(transaction_ids)
        result: dict[int, list[TransactionSplit]] = {}
        for i in range(0, len(ids), _SQLITE_CHUNK_SIZE):
            chunk = ids[i : i + _SQLITE_CHUNK_SIZE]
            placeholders = ",".join("?" * len(chunk))
            rows = self.conn.execute(
                f"SELECT * FROM transaction_splits WHERE transaction_id IN ({placeholders}) ORDER BY id ASC",  # noqa: S608  # nosec B608
                chunk,
            ).fetchall()
            for r in rows:
                tx_id = r["transaction_id"]
                result.setdefault(tx_id, []).append(
                    TransactionSplit(
                        id=r["id"],
                        transaction_id=tx_id,
                        category_id=r["category_id"],
                        amount=float(r["amount"]),
                        notes=r["notes"],
                    )
                )
        return result

    def delete(self, transaction_id: int) -> None:
        self.conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
        self.conn.commit()

    def get_monthly_summary(self, year: int, month: int) -> dict[str, float]:
        """Calcule total revenus, dépenses et solde net en EUR (hors virements internes et comptes de prêt)."""
        start_d = f"{year:04d}-{month:02d}-01"
        end_d = f"{year:04d}-{month:02d}-31"
        row = self.conn.execute(
            """SELECT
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
                 AND COALESCE(t.import_source, '') != 'loan_payment'""",
            (start_d, end_d),
        ).fetchone()

        income = round(float(row["income"]), 2)
        expense = round(float(row["expense"]), 2)
        return {
            "income": income,
            "expense": abs(expense),
            "net": round(income + expense, 2),
        }

    def get_spending_by_category(self, year: int, month: int) -> list[dict]:
        """Retourne la répartition des dépenses par catégorie pour le mois (incluant les splits, convertie en EUR)."""
        start_d = f"{year:04d}-{month:02d}-01"
        end_d = f"{year:04d}-{month:02d}-31"
        rows = self.conn.execute(
            """SELECT
                COALESCE(c.id, 0) as category_id,
                COALESCE(c.name, 'Non catégorisé') as category_name,
                COALESCE(NULLIF(TRIM(c.color), ''), NULLIF(TRIM(p.color), ''), '#95A5A6') as color,
                COALESCE(NULLIF(TRIM(c.icon), ''), NULLIF(TRIM(p.icon), ''), '❓') as icon,
                ABS(SUM(sub.amount_eur)) as total
               FROM (
                   SELECT t.category_id, t.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transactions t
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE t.date >= ? AND t.date <= ? AND t.amount < 0
                     AND COALESCE(t.is_split, 0) = 0
                     AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
                   UNION ALL
                   SELECT ts.category_id, ts.amount * COALESCE(er.rate, 1.0) as amount_eur
                   FROM transaction_splits ts
                   JOIN transactions t ON ts.transaction_id = t.id
                   LEFT JOIN accounts a ON t.account_id = a.id
                   LEFT JOIN exchange_rates er ON UPPER(t.currency) = er.currency_from AND er.currency_to = 'EUR'
                   WHERE t.date >= ? AND t.date <= ? AND ts.amount < 0
                     AND COALESCE(t.is_split, 0) = 1
                     AND t.type != 'TRANSFER'
                     AND COALESCE(a.account_type, '') != 'LOAN'
               ) sub
               LEFT JOIN categories c ON sub.category_id = c.id
               LEFT JOIN categories p ON c.parent_id = p.id
               WHERE COALESCE(c.type, '') != 'TRANSFER'
               GROUP BY COALESCE(c.id, 0)
               ORDER BY total DESC""",
            (start_d, end_d, start_d, end_d),
        ).fetchall()

        return [
            {
                "category_id": r["category_id"],
                "category_name": r["category_name"],
                "color": r["color"],
                "icon": r["icon"],
                "total": float(r["total"]),
            }
            for r in rows
        ]

    @staticmethod
    def _row_to_transaction(row: sqlite3.Row) -> Transaction:
        keys = row.keys()
        status_val = row["status"] if "status" in keys and row["status"] else "CLEARED"
        review_val = row["review_status"] if "review_status" in keys and row["review_status"] else "APPROVED"
        return Transaction(
            id=row["id"],
            account_id=row["account_id"],
            category_id=row["category_id"],
            date=date.fromisoformat(row["date"]),
            value_date=date.fromisoformat(row["value_date"]) if row["value_date"] else None,
            label_raw=row["label_raw"],
            label_clean=row["label_clean"],
            amount=float(row["amount"]),
            currency=row["currency"],
            type=TransactionType(row["type"]),
            reference=row["reference"],
            notes=row["notes"],
            is_recurring=bool(row["is_recurring"]),
            hash=row["hash"],
            import_source=row["import_source"],
            status=TransactionStatus(status_val),
            review_status=ReviewStatus(review_val),
            payee_id=row["payee_id"] if "payee_id" in keys else None,
            is_split=bool(row["is_split"]) if "is_split" in keys else False,
        )
