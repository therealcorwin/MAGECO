-- mageco/db/migrations/011_default_subcategory_icons.sql
-- Associe une icône dédiée aux sous-catégories par défaut qui n'en avaient pas,
-- hérite de la couleur parente si absente, et garantit un repli propre pour toute catégorie sans icône.

-- 1. Icônes dédiées pour les sous-catégories par défaut (uniquement si icon est NULL ou vide)
UPDATE categories SET icon = '🔑' WHERE name = 'Loyer / Crédit immo' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🏢' WHERE name = 'Charges & Copro' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '💡' WHERE name = 'Énergie & Eau' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🛡️' WHERE name = 'Assurance habitation' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '🛒' WHERE name = 'Supermarché' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🥖' WHERE name = 'Boulangerie / Boucherie' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🍽️' WHERE name = 'Restaurants & Cafés' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '⛽' WHERE name = 'Carburant' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🚆' WHERE name = 'Transports en commun' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🛡️' WHERE name = 'Assurance auto' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🔧' WHERE name = 'Entretien véhicule' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🛣️' WHERE name = 'Péage & Stationnement' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '🩺' WHERE name = 'Médecin & Pharmacie' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🏥' WHERE name = 'Mutuelle' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '📡' WHERE name = 'Téléphone & Internet' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🎬' WHERE name = 'Streaming (Netflix, Spotify...)' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '💳' WHERE name = 'Frais bancaires' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '🏋️' WHERE name = 'Sport & Fitness' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '✈️' WHERE name = 'Vacances & Voyages' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🎭' WHERE name = 'Sorties culturelles' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

UPDATE categories SET icon = '👕' WHERE name = 'Vêtements' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '💻' WHERE name = 'High-Tech & Électronique' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');
UPDATE categories SET icon = '🔨' WHERE name = 'Maison & Bricolage' COLLATE NOCASE AND (icon IS NULL OR TRIM(icon) = '');

-- 2. Repli générique pour toute autre sous-catégorie sans icône : héritage de l'icône parente (ou '📁')
UPDATE categories
SET icon = COALESCE(
    (SELECT p.icon FROM categories p WHERE p.id = categories.parent_id AND p.icon IS NOT NULL AND TRIM(p.icon) != ''),
    '📁'
)
WHERE parent_id IS NOT NULL AND (icon IS NULL OR TRIM(icon) = '');

-- 3. Repli générique pour toute catégorie racine sans icône
UPDATE categories
SET icon = '📁'
WHERE parent_id IS NULL AND (icon IS NULL OR TRIM(icon) = '');

-- 4. Héritage de la couleur parente pour les sous-catégories sans couleur
UPDATE categories
SET color = (SELECT p.color FROM categories p WHERE p.id = categories.parent_id)
WHERE parent_id IS NOT NULL
  AND (color IS NULL OR TRIM(color) = '')
  AND EXISTS (SELECT 1 FROM categories p WHERE p.id = categories.parent_id AND p.color IS NOT NULL AND TRIM(p.color) != '');
