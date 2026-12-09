"""Repository pour la gestion des catégories et règles de catégorisation."""
from __future__ import annotations

import sqlite3

from mageco.models.category import Category, CategoryRule, CategoryType, MatchType
from mageco.utils.security import validate_regex_pattern


class CategoryRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> list[Category]:
        rows = self.conn.execute(
            "SELECT * FROM categories ORDER BY type, sort_order, name"
        ).fetchall()
        return [self._row_to_category(r) for r in rows]

    def get_by_id(self, category_id: int) -> Category | None:
        row = self.conn.execute(
            "SELECT * FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
        return self._row_to_category(row) if row else None

    def get_by_name(self, name: str) -> Category | None:
        row = self.conn.execute(
            "SELECT * FROM categories WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) LIMIT 1",
            (name,),
        ).fetchone()
        return self._row_to_category(row) if row else None

    def _resolve_icon_and_color(
        self, icon: str | None, color: str | None, parent_id: int | None
    ) -> tuple[str, str | None]:
        """Résout une icône (et couleur) valide en héritant du parent si besoin."""
        resolved_icon = icon.strip() if icon and icon.strip() else None
        resolved_color = color.strip() if color and color.strip() else None

        if parent_id is not None and (resolved_icon is None or resolved_color is None):
            parent = self.get_by_id(parent_id)
            if parent:
                if resolved_icon is None and parent.icon and parent.icon.strip():
                    resolved_icon = parent.icon.strip()
                if resolved_color is None and parent.color and parent.color.strip():
                    resolved_color = parent.color.strip()

        return resolved_icon or "📁", resolved_color

    def get_or_create(
        self,
        name: str,
        cat_type: CategoryType = CategoryType.EXPENSE,
        parent_id: int | None = None,
        icon: str | None = None,
        color: str | None = None,
    ) -> Category:
        existing = self.get_by_name(name)
        if existing:
            return existing
        resolved_icon, resolved_color = self._resolve_icon_and_color(icon, color, parent_id)
        cat = Category(
            name=name.strip(),
            type=cat_type,
            parent_id=parent_id,
            icon=resolved_icon,
            color=resolved_color,
        )
        cat_id = self.create(cat)
        cat.id = cat_id
        return cat

    def create(self, category: Category) -> int:
        resolved_icon, resolved_color = self._resolve_icon_and_color(
            category.icon, category.color, category.parent_id
        )
        category.icon = resolved_icon
        category.color = resolved_color
        cursor = self.conn.execute(
            """INSERT INTO categories (parent_id, name, icon, color, type, sort_order)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                category.parent_id,
                category.name,
                category.icon,
                category.color,
                category.type.value if hasattr(category.type, "value") else str(category.type),
                category.sort_order,
            ),
        )
        self.conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("Impossible de récupérer l'ID de la catégorie insérée.")
        category.id = int(cursor.lastrowid)
        return category.id

    def update(self, category: Category) -> None:
        """Met à jour une catégorie existante."""
        if category.id is None:
            raise ValueError("Category ID cannot be None for update")
        resolved_icon, resolved_color = self._resolve_icon_and_color(
            category.icon, category.color, category.parent_id
        )
        category.icon = resolved_icon
        category.color = resolved_color
        self.conn.execute(
            """UPDATE categories
               SET parent_id = ?, name = ?, icon = ?, color = ?, type = ?, sort_order = ?
               WHERE id = ?""",
            (
                category.parent_id,
                category.name.strip(),
                category.icon,
                category.color,
                category.type.value if hasattr(category.type, "value") else str(category.type),
                category.sort_order,
                category.id,
            ),
        )
        self.conn.commit()

    def count_transactions(self, category_id: int) -> int:
        """Retourne le nombre d'opérations associées à une catégorie."""
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM transactions WHERE category_id = ?",
            (category_id,),
        ).fetchone()
        return row["cnt"] if row else 0

    def count_rules(self, category_id: int) -> int:
        """Retourne le nombre de règles associées à une catégorie."""
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM category_rules WHERE category_id = ?",
            (category_id,),
        ).fetchone()
        return row["cnt"] if row else 0

    def count_children(self, category_id: int) -> int:
        """Retourne le nombre de sous-catégories rattachées."""
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM categories WHERE parent_id = ?",
            (category_id,),
        ).fetchone()
        return row["cnt"] if row else 0

    def delete(self, category_id: int, reassign_to_id: int | None = None) -> None:
        """
        Supprime une catégorie en réaffectant optionnellement ses opérations et règles,
        ou en détachant les opérations si aucune destination n'est fournie.
        """
        cursor = self.conn.cursor()
        if reassign_to_id is not None and reassign_to_id != category_id:
            cursor.execute(
                "UPDATE transactions SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE transaction_splits SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE scheduled_transactions SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE category_rules SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE categories SET parent_id = ? WHERE parent_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE payees SET default_category_id = ? WHERE default_category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "UPDATE OR IGNORE budget_lines SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "DELETE FROM budget_lines WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "UPDATE OR IGNORE category_targets SET category_id = ? WHERE category_id = ?",
                (reassign_to_id, category_id),
            )
            cursor.execute(
                "DELETE FROM category_targets WHERE category_id = ?",
                (category_id,),
            )
        else:
            cursor.execute(
                "UPDATE transactions SET category_id = NULL WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "UPDATE transaction_splits SET category_id = NULL WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "UPDATE scheduled_transactions SET category_id = NULL WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "DELETE FROM category_rules WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "UPDATE categories SET parent_id = NULL WHERE parent_id = ?",
                (category_id,),
            )
            cursor.execute(
                "UPDATE payees SET default_category_id = NULL WHERE default_category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "DELETE FROM budget_lines WHERE category_id = ?",
                (category_id,),
            )
            cursor.execute(
                "DELETE FROM category_targets WHERE category_id = ?",
                (category_id,),
            )

        cursor.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        self.conn.commit()

    def list_rules(self, only_active: bool = True) -> list[CategoryRule]:
        query = "SELECT * FROM category_rules"
        if only_active:
            query += " WHERE is_active = 1"
        query += " ORDER BY priority DESC, id ASC"

        rows = self.conn.execute(query).fetchall()
        return [
            CategoryRule(
                id=r["id"],
                category_id=r["category_id"],
                pattern=r["pattern"],
                match_type=MatchType(r["match_type"]),
                priority=r["priority"],
                is_active=bool(r["is_active"]),
            )
            for r in rows
        ]

    def get_rule_by_id(self, rule_id: int) -> CategoryRule | None:
        """Récupère une règle par son identifiant unique."""
        row = self.conn.execute(
            "SELECT * FROM category_rules WHERE id = ?", (rule_id,)
        ).fetchone()
        if not row:
            return None
        return CategoryRule(
            id=row["id"],
            category_id=row["category_id"],
            pattern=row["pattern"],
            match_type=MatchType(row["match_type"]),
            priority=row["priority"],
            is_active=bool(row["is_active"]),
        )

    def update_rule(self, rule: CategoryRule) -> None:
        """Met à jour une règle de catégorisation."""
        if rule.id is None:
            raise ValueError("Rule ID cannot be None for update")
        m_val = rule.match_type.value if hasattr(rule.match_type, "value") else str(rule.match_type)
        if m_val == MatchType.REGEX.value:
            validate_regex_pattern(rule.pattern.strip())
        self.conn.execute(
            """UPDATE category_rules
               SET category_id = ?, pattern = ?, match_type = ?, priority = ?, is_active = ?
               WHERE id = ?""",
            (
                rule.category_id,
                rule.pattern.strip().upper(),
                m_val,
                rule.priority,
                int(rule.is_active),
                rule.id,
            ),
        )
        self.conn.commit()

    def toggle_rule_active(self, rule_id: int, is_active: bool) -> None:
        """Active ou désactive une règle sans la supprimer."""
        self.conn.execute(
            "UPDATE category_rules SET is_active = ? WHERE id = ?",
            (int(is_active), rule_id),
        )
        self.conn.commit()

    def add_rule(self, rule: CategoryRule) -> int:
        m_val = rule.match_type.value if hasattr(rule.match_type, "value") else str(rule.match_type)
        if m_val == MatchType.REGEX.value:
            validate_regex_pattern(rule.pattern.strip())
        cursor = self.conn.execute(
            """INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
               VALUES (?, ?, ?, ?, ?)""",
            (
                rule.category_id,
                rule.pattern,
                m_val,
                rule.priority,
                int(rule.is_active),
            ),
        )
        self.conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("Impossible de récupérer l'ID de la règle insérée.")
        rule.id = int(cursor.lastrowid)
        return rule.id

    def delete_rule(self, rule_id: int) -> None:
        self.conn.execute("DELETE FROM category_rules WHERE id = ?", (rule_id,))
        self.conn.commit()

    @staticmethod
    def _row_to_category(row: sqlite3.Row) -> Category:
        return Category(
            id=row["id"],
            parent_id=row["parent_id"],
            name=row["name"],
            icon=row["icon"],
            color=row["color"],
            type=CategoryType(row["type"]),
            sort_order=row["sort_order"],
        )

