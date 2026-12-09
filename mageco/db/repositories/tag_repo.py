"""Repository pour la gestion des tags transversaux (#projets, #vacances...)."""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from mageco.models.transaction import Tag


class TagRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> list[Tag]:
        rows = self.conn.execute("SELECT * FROM tags ORDER BY name ASC").fetchall()
        return [Tag(id=r["id"], name=r["name"], color=r["color"] or "#3B82F6") for r in rows]

    def get_or_create(self, name: str, color: str = "#3B82F6") -> Tag:
        clean_name = name.strip().lstrip("#")
        row = self.conn.execute(
            "SELECT * FROM tags WHERE UPPER(name) = UPPER(?)", (clean_name,)
        ).fetchone()
        if row:
            return Tag(id=row["id"], name=row["name"], color=row["color"] or color)

        cursor = self.conn.execute(
            "INSERT INTO tags (name, color) VALUES (?, ?)", (clean_name, color)
        )
        self.conn.commit()
        return Tag(id=cursor.lastrowid, name=clean_name, color=color)

    def delete(self, tag_id: int) -> None:
        self.conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
        self.conn.commit()

    def set_transaction_tags(self, transaction_id: int, tag_ids: Sequence[int]) -> None:
        self.conn.execute(
            "DELETE FROM transaction_tags WHERE transaction_id = ?", (transaction_id,)
        )
        for tid in set(tag_ids):
            self.conn.execute(
                "INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)",
                (transaction_id, tid),
            )
        self.conn.commit()

    def get_transaction_tags(self, transaction_id: int) -> list[Tag]:
        rows = self.conn.execute(
            """SELECT t.id, t.name, t.color
               FROM tags t
               JOIN transaction_tags tt ON tt.tag_id = t.id
               WHERE tt.transaction_id = ?
               ORDER BY t.name ASC""",
            (transaction_id,),
        ).fetchall()
        return [Tag(id=r["id"], name=r["name"], color=r["color"] or "#3B82F6") for r in rows]

    def get_tags_map_for_transactions(self, transaction_ids: Sequence[int]) -> dict[int, list[Tag]]:
        if not transaction_ids:
            return {}
        ids = list(transaction_ids)
        result: dict[int, list[Tag]] = {}
        chunk_size = 500
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i : i + chunk_size]
            placeholders = ",".join("?" * len(chunk))
            rows = self.conn.execute(
                f"""SELECT tt.transaction_id, t.id, t.name, t.color
                    FROM transaction_tags tt
                    JOIN tags t ON tt.tag_id = t.id
                    WHERE tt.transaction_id IN ({placeholders})
                    ORDER BY t.name ASC""",  # noqa: S608  # nosec B608
                chunk,
            ).fetchall()
            for r in rows:
                tx_id = r["transaction_id"]
                result.setdefault(tx_id, []).append(
                    Tag(id=r["id"], name=r["name"], color=r["color"] or "#3B82F6")
                )
        return result
