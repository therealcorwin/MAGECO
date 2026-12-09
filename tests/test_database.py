"""Tests pour la gestion de la base de données, des migrations et de l'arborescence data/."""
import sqlite3
from pathlib import Path

from mageco.db.database import DEFAULT_DB_PATH, Database
from mageco.utils.paths import (
    DATA_DIR,
    DEFAULT_BACKUPS_DIR,
    DEFAULT_ICONS_DIR,
    DEFAULT_SSL_DIR,
    PROJECT_ROOT,
)


def test_project_root_data_layout():
    """Vérifie que les fichiers applicatifs sont bien rangés sous <projet>/data/ et non dans ~/.mageco."""
    assert DATA_DIR == PROJECT_ROOT / "data"
    assert DEFAULT_DB_PATH == DATA_DIR / "db" / "mageco.db"
    assert DEFAULT_ICONS_DIR == DATA_DIR / "icons"
    assert DEFAULT_SSL_DIR == DATA_DIR / "ssl"
    assert DEFAULT_BACKUPS_DIR == DATA_DIR / "backups"
    assert ".mageco" not in str(DEFAULT_DB_PATH)
    assert Path.home() / ".mageco" not in DEFAULT_DB_PATH.parents


def test_in_memory_database():
    db = Database(":memory:")
    conn = db.connect()
    assert isinstance(conn, sqlite3.Connection)
    db.run_migrations()

    # Vérifier que les tables principales existent
    tables = [
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    assert "accounts" in tables
    assert "transactions" in tables
    assert "categories" in tables
    assert "category_rules" in tables
    assert "budgets" in tables
    assert "budget_lines" in tables
    assert "investments" in tables
    assert "loan_details" in tables

    # Vérifier que les catégories par défaut ont été insérées
    cats = conn.execute("SELECT COUNT(*) as count FROM categories").fetchone()
    assert cats["count"] > 10

    db.close()


def test_all_default_categories_have_icons_and_colors():
    """Vérifie qu'aucune catégorie ou sous-catégorie par défaut ne manque d'icône."""
    from mageco.db.repositories.category_repo import CategoryRepository

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    cat_repo = CategoryRepository(db.connection)
    all_cats = cat_repo.list_all()
    assert len(all_cats) >= 40

    missing_icons = [c.name for c in all_cats if not c.icon or not c.icon.strip()]
    assert missing_icons == [], f"Catégories sans icône : {missing_icons}"

    missing_colors = [c.name for c in all_cats if not c.color or not c.color.strip()]
    assert missing_colors == [], f"Catégories sans couleur : {missing_colors}"

    cats_by_name = {c.name: c for c in all_cats}
    assert cats_by_name["Loyer / Crédit immo"].icon == "🔑"
    assert cats_by_name["Supermarché"].icon == "🛒"
    assert cats_by_name["Carburant"].icon == "⛽"
    assert cats_by_name["Frais bancaires"].icon == "💳"
    assert cats_by_name["Péage & Stationnement"].icon == "🛣️"
    assert cats_by_name["Maison & Bricolage"].icon == "🔨"

    db.close()


def test_migration_011_backfills_missing_icons_and_preserves_custom():
    """Vérifie que la migration 011 remplit les icônes NULL existantes sans écraser les icônes personnalisées."""
    from mageco.db.database import MIGRATIONS_DIR

    db = Database(":memory:")
    conn = db.connect()
    db.run_migrations()

    # Simuler une base existante avant la migration 011 : sous-catégories sans icône/couleur,
    # sauf 'Carburant' personnalisée par l'utilisateur, plus une sous-catégorie personnalisée sans icône.
    conn.execute("DELETE FROM _migrations WHERE filename = '011_default_subcategory_icons.sql'")
    conn.execute("UPDATE categories SET icon = NULL, color = NULL WHERE parent_id IS NOT NULL")
    conn.execute("UPDATE categories SET icon = '⭐' WHERE name = 'Carburant'")
    conn.execute(
        "INSERT INTO categories (name, parent_id, type, icon, color, sort_order) VALUES ('Sous-cat perso', 1, 'EXPENSE', NULL, NULL, 99)"
    )
    conn.commit()

    # Rejouer les migrations : 011 doit s'appliquer automatiquement
    assert (MIGRATIONS_DIR / "011_default_subcategory_icons.sql").exists()
    db.run_migrations()

    rows = {
        r["name"]: (r["icon"], r["color"])
        for r in conn.execute("SELECT name, icon, color FROM categories").fetchall()
    }
    assert all(icon and icon.strip() for icon, _ in rows.values())
    assert rows["Carburant"][0] == "⭐"  # Icône personnalisée préservée
    assert rows["Supermarché"][0] == "🛒"
    assert rows["Frais bancaires"][0] == "💳"
    assert rows["Sous-cat perso"][0] == "🏠"  # Héritée du parent Logement
    assert rows["Sous-cat perso"][1] == "#E74C3C"  # Couleur héritée du parent Logement

    db.close()


def test_category_repo_inherits_parent_icon_when_missing():
    """Vérifie que CategoryRepository garantit toujours une icône à la création."""
    from mageco.db.repositories.category_repo import CategoryRepository
    from mageco.models.category import Category, CategoryType

    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    cat_repo = CategoryRepository(db.connection)

    # Sous-catégorie sans icône -> hérite du parent Logement ('🏠')
    sub = cat_repo.get_or_create("Jardinage", CategoryType.EXPENSE, parent_id=1)
    assert sub.icon == "🏠"
    assert sub.color == "#E74C3C"

    # Catégorie racine sans icône -> repli '📁'
    root = Category(name="Divers perso", type=CategoryType.EXPENSE, icon=None)
    cat_repo.create(root)
    fetched = cat_repo.get_by_id(root.id)
    assert fetched is not None
    assert fetched.icon == "📁"

    db.close()


