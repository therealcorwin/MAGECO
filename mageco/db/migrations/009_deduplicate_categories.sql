-- mageco/db/migrations/009_deduplicate_categories.sql
-- Déduplication des catégories et contrainte d'unicité sur le nom

-- 1. Réassigner les références de transactions
UPDATE transactions
SET category_id = (
    SELECT MIN(c2.id)
    FROM categories c2
    WHERE LOWER(TRIM(c2.name)) = (
        SELECT LOWER(TRIM(c1.name))
        FROM categories c1
        WHERE c1.id = transactions.category_id
    )
)
WHERE category_id IS NOT NULL;

-- 2. Réassigner les ventilations (splits)
UPDATE transaction_splits
SET category_id = (
    SELECT MIN(c2.id)
    FROM categories c2
    WHERE LOWER(TRIM(c2.name)) = (
        SELECT LOWER(TRIM(c1.name))
        FROM categories c1
        WHERE c1.id = transaction_splits.category_id
    )
)
WHERE category_id IS NOT NULL;

-- 3. Réassigner les règles de catégorisation
UPDATE category_rules
SET category_id = (
    SELECT MIN(c2.id)
    FROM categories c2
    WHERE LOWER(TRIM(c2.name)) = (
        SELECT LOWER(TRIM(c1.name))
        FROM categories c1
        WHERE c1.id = category_rules.category_id
    )
)
WHERE category_id IS NOT NULL;

-- 4. Réassigner les bénéficiaires
UPDATE payees
SET default_category_id = (
    SELECT MIN(c2.id)
    FROM categories c2
    WHERE LOWER(TRIM(c2.name)) = (
        SELECT LOWER(TRIM(c1.name))
        FROM categories c1
        WHERE c1.id = payees.default_category_id
    )
)
WHERE default_category_id IS NOT NULL;

-- 5. Réassigner les échéances programmées
UPDATE scheduled_transactions
SET category_id = (
    SELECT MIN(c2.id)
    FROM categories c2
    WHERE LOWER(TRIM(c2.name)) = (
        SELECT LOWER(TRIM(c1.name))
        FROM categories c1
        WHERE c1.id = scheduled_transactions.category_id
    )
)
WHERE category_id IS NOT NULL;

-- 6. Nettoyer les doublons dans category_targets si présents avant réassignation
DELETE FROM category_targets
WHERE category_id NOT IN (
    SELECT MIN(id)
    FROM categories
    GROUP BY LOWER(TRIM(name))
);

-- 7. Supprimer les catégories en doublon (garde l'ID le plus petit pour chaque nom)
DELETE FROM categories
WHERE id NOT IN (
    SELECT MIN(id)
    FROM categories
    GROUP BY LOWER(TRIM(name))
);

-- 8. Créer l'index d'unicité insensible à la casse pour interdire tout doublon futur
CREATE UNIQUE INDEX IF NOT EXISTS uq_categories_name ON categories(name COLLATE NOCASE);
