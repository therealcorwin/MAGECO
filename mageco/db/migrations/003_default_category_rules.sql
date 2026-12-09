-- mageco/db/migrations/003_default_category_rules.sql
-- Règles de catégorisation automatique par défaut (France)

-- 1. Création des nouvelles sous-catégories utiles
INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
SELECT 'Frais bancaires', id, 'EXPENSE', '💳', color, 10
FROM categories
WHERE name = 'Abonnements & Services' AND parent_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'frais bancaires');

INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
SELECT 'Péage & Stationnement', id, 'EXPENSE', '🛣️', color, 10
FROM categories
WHERE name = 'Transport' AND parent_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'péage & stationnement');

INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
SELECT 'Maison & Bricolage', id, 'EXPENSE', '🔨', color, 10
FROM categories
WHERE name = 'Shopping' AND parent_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'maison & bricolage');

-- 2. Insertion des règles par défaut
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CARREFOUR DRIVE', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CARREFOUR DRIVE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AUCHAN DRIVE', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AUCHAN DRIVE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LECLERC DRIVE', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LECLERC DRIVE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CHRONODRIVE', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CHRONODRIVE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'E.LECLERC', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'E.LECLERC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LECLERC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LECLERC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CARREFOUR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CARREFOUR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AUCHAN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AUCHAN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LIDL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LIDL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'INTERMARCHE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'INTERMARCHE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MONOPRIX', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MONOPRIX');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ALDI', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ALDI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BIOCOOP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BIOCOOP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SYSTEME U', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SYSTEME U');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUPER U', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUPER U');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'HYPER U', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'HYPER U');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GEANT CASINO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GEANT CASINO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUPERMARCHE CASINO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUPERMARCHE CASINO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CASINO SUPERMARCHE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CASINO SUPERMARCHE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CASINO SHOP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CASINO SHOP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FRANPRIX', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FRANPRIX');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CORA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CORA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PICARD', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PICARD');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GRAND FRAIS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GRAND FRAIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NATURALIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NATURALIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NOZ', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NOZ');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUPERMARCHE MATCH', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUPERMARCHE MATCH');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COSTCO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COSTCO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOULANGERIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Boulangerie / Boucherie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOULANGERIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOULANGERIE PAUL', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Boulangerie / Boucherie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOULANGERIE PAUL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FEUILLETTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Boulangerie / Boucherie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FEUILLETTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MARIE BLACHERE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Boulangerie / Boucherie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MARIE BLACHERE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOUCHERIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Boulangerie / Boucherie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOUCHERIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'UBER EATS', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'UBER EATS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DELIVEROO', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DELIVEROO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'JUST EAT', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'JUST EAT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MCDONALD', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MCDONALD');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MC DONALD', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MC DONALD');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MCDO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MCDO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BURGER KING', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BURGER KING');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KFC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KFC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUBWAY', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUBWAY');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'STARBUCKS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'STARBUCKS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DOMINOS PIZZA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DOMINOS PIZZA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DOMINOS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DOMINOS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PIZZERIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PIZZERIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PIZZA', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PIZZA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'RESTAURANT', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'RESTAURANT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BRASSERIE', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BRASSERIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BISTROT', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BISTROT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BISTRO', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BISTRO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUSHI SHOP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUSHI SHOP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUSHI', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUSHI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VAPIANO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VAPIANO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BIG FERNAND', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BIG FERNAND');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BRIOCHE DOREE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BRIOCHE DOREE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COLUMBUS CAFE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COLUMBUS CAFE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EXKI', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EXKI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'HIPPOPOTAMUS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'HIPPOPOTAMUS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BUFFALO GRILL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BUFFALO GRILL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COURTEPAILLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COURTEPAILLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CREPERIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CREPERIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTAL ACCESS', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTAL ACCESS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTAL RELAIS', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTAL RELAIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTAL STATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTAL STATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'STATION TOTAL', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'STATION TOTAL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTALENERGIES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTALENERGIES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ESSO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ESSO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SHELL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SHELL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BP FRANCE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BP FRANCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BP STATION', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BP STATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AVIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AVIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AGIP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AGIP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ENI STATION', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ENI STATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CARBURANT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CARBURANT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'STATION SERVICE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Carburant'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'STATION SERVICE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SNCF', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SNCF');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OUIGO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OUIGO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'RATP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'RATP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'UBER', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'UBER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOLT', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOLT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BLABLACAR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BLABLACAR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BLABLABUS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BLABLABUS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FLIXBUS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FLIXBUS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AIR FRANCE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AIR FRANCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TRANSAVIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TRANSAVIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EASYJET', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EASYJET');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'RYANAIR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'RYANAIR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TISSEO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TISSEO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ILLEVIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ILLEVIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TCL SYTRAL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TCL SYTRAL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'RTM MARSEILLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'RTM MARSEILLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TRANSDEV', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TRANSDEV');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KEOLIS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KEOLIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EUROSTAR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Transports en commun'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EUROSTAR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VINCI AUTOROUTES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VINCI AUTOROUTES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COFIROUTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COFIROUTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'APRR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'APRR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AREA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AREA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SANEF', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SANEF');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SAPN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SAPN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ATMB', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ATMB');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PEAGE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PEAGE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TELEPEAGE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TELEPEAGE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BIP&GO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BIP&GO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BIP AND GO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BIP AND GO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ULYS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ULYS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'INDIGO PARK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'INDIGO PARK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PARKING INDIGO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PARKING INDIGO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PARKING', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PARKING');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'STATIONNEMENT', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'STATIONNEMENT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EFFIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EFFIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'Q-PARK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'Q-PARK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FLOWBIRD', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FLOWBIRD');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EASYPARK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EASYPARK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PAYBYPHONE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Péage & Stationnement'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PAYBYPHONE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CARGLASS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CARGLASS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NORAUTO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NORAUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FEU VERT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FEU VERT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MIDAS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MIDAS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'POINT S', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'POINT S');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SPEEDY', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SPEEDY');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CONTROLE TECHNIQUE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CONTROLE TECHNIQUE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AUTOSUR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AUTOSUR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DEKRA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DEKRA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SECURITEST', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SECURITEST');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ELEPHANT BLEU', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ELEPHANT BLEU');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LAVAGE AUTO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Entretien véhicule'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LAVAGE AUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MACIF AUTO', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance auto'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MACIF AUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MAIF AUTO', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance auto'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MAIF AUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DIRECT ASSURANCE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Assurance auto'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DIRECT ASSURANCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PACIFICA AUTO', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance auto'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PACIFICA AUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ASSURANCE AUTO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Assurance auto'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ASSURANCE AUTO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ELECTRICITE DE FRANCE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ELECTRICITE DE FRANCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EDF', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EDF');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ENGIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ENGIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ENEDIS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ENEDIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GRDF', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GRDF');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTAL DIRECT ENERGIE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTAL DIRECT ENERGIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTALENERGIES ELEC', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTALENERGIES ELEC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TOTALENERGIES GAZ', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TOTALENERGIES GAZ');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ILEK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ILEK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ENERCOOP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ENERCOOP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VATTENFALL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VATTENFALL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VEOLIA EAU', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VEOLIA EAU');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VEOLIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VEOLIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUEZ EAU', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUEZ EAU');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SUEZ', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SUEZ');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SAUR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SAUR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'EAU DE PARIS', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Énergie & Eau'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'EAU DE PARIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ECHEANCE PRET', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ECHEANCE PRET');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ECHEANCE EMPRUNT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ECHEANCE EMPRUNT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRET IMMOBILIER', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRET IMMOBILIER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CREDIT IMMOBILIER', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CREDIT IMMOBILIER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AMORTISSEMENT PRET', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AMORTISSEMENT PRET');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LOYER', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LOYER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'QUITTANCE LOYER', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Loyer / Crédit immo'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'QUITTANCE LOYER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CHARGES COPRO', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CHARGES COPRO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SYNDIC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SYNDIC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FONCIA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FONCIA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CITYA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CITYA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NEXITY', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NEXITY');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SERGIC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Charges & Copro'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SERGIC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PACIFICA HABITATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance habitation'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PACIFICA HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MACIF HABITATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance habitation'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MACIF HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MAIF HABITATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance habitation'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MAIF HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MATMUT HABITATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Assurance habitation'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MATMUT HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ASSURANCE HABITATION', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Assurance habitation'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ASSURANCE HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FREE MOBILE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FREE MOBILE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FREE TELECOM', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FREE TELECOM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FREEBOX', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FREEBOX');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ORANGE', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ORANGE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SOSH', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SOSH');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SFR', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SFR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'RED BY SFR', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'RED BY SFR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOUYGUES TELECOM', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOUYGUES TELECOM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOUYGTEL', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOUYGTEL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CORIOLIS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CORIOLIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRIXTEL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRIXTEL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AMAZON PRIME', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AMAZON PRIME');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRIME VIDEO', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRIME VIDEO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'YOUTUBE PREMIUM', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'YOUTUBE PREMIUM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NETFLIX', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NETFLIX');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SPOTIFY', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SPOTIFY');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DEEZER', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DEEZER');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'APPLE.COM/BILL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'APPLE.COM/BILL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ITUNES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ITUNES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CANAL+', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CANAL+');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CANAL PLUS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CANAL PLUS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CANALSAT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CANALSAT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DISNEY PLUS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DISNEY PLUS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DISNEY+', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DISNEY+');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PLAYSTATION NETWORK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PLAYSTATION NETWORK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PLAYSTATION', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PLAYSTATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'XBOX', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'XBOX');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'NINTENDO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'NINTENDO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'STEAM', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'STEAM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COTISATION CARTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COTISATION CARTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COTISATION MENSUELLE', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COTISATION MENSUELLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FRAIS DE TENUE DE COMPTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FRAIS DE TENUE DE COMPTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COMMISSION INTERVENTION', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COMMISSION INTERVENTION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FRAIS BANCAIRES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FRAIS BANCAIRES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AGIOS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AGIOS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'INTERETS DEBITEURS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'INTERETS DEBITEURS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'COTISATION PACK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Frais bancaires'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'COTISATION PACK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PHARMACIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PHARMACIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DOCTOLIB', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DOCTOLIB');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LABORATOIRE', 'CONTAINS', 8, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LABORATOIRE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LABO D ANALYSES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LABO D ANALYSES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BIOGROUP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BIOGROUP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CERBALLIANCE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CERBALLIANCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DENTISTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DENTISTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CHIRURGIEN DENTISTE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CHIRURGIEN DENTISTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KINESITHERAPEUTE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KINESITHERAPEUTE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OPTICIEN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OPTICIEN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OPTIC 2000', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OPTIC 2000');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KRYS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KRYS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AFFLELOU', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AFFLELOU');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CPAM', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CPAM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AMELI', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AMELI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CAISSE PRIMAIRE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CAISSE PRIMAIRE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MUTUELLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MUTUELLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MGEN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MGEN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ALAN MUTUELLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ALAN MUTUELLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'HARMONIE MUTUELLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'HARMONIE MUTUELLE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MALAKOFF HUMANIS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MALAKOFF HUMANIS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRO BTP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRO BTP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MUTUELLE GENERALE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MUTUELLE GENERALE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SWISSLIFE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SWISSLIFE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'APICIL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Mutuelle'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'APICIL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'AMAZON', 'CONTAINS', 6, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'AMAZON');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FNAC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FNAC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DARTY', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DARTY');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CDISCOUNT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CDISCOUNT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'APPLE STORE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'APPLE STORE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LDLC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LDLC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOULANGER ELEC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'High-Tech & Électronique'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOULANGER ELEC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ZALANDO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ZALANDO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ASOS', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ASOS');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SHEIN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SHEIN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VINTED', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VINTED');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ZARA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ZARA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'H&M', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'H&M');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KIABI', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KIABI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CELIO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CELIO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRIMARK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRIMARK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'UNIQLO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'UNIQLO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ETAM', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ETAM');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'LEROY MERLIN', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'LEROY MERLIN');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CASTORAMA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CASTORAMA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BRICO DEPOT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BRICO DEPOT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MANOMANO', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MANOMANO');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BRICOMARCHE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BRICOMARCHE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'IKEA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'IKEA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MAISONS DU MONDE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MAISONS DU MONDE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CONFORAMA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CONFORAMA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TRUFFAUT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TRUFFAUT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BOTANIC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BOTANIC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'JARDILAND', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Maison & Bricolage'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'JARDILAND');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DECATHLON', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sport & Fitness'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DECATHLON');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'INTERSPORT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sport & Fitness'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'INTERSPORT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BASIC FIT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sport & Fitness'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BASIC FIT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FITNESS PARK', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sport & Fitness'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FITNESS PARK');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'KEEP COOL', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sport & Fitness'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'KEEP COOL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CINEMA', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CINEMA');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PATHE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PATHE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GAUMONT', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GAUMONT');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'UGC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'UGC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CGR', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CGR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MUSEE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MUSEE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'THEATRE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Sorties culturelles'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'THEATRE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DGFIP', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DGFIP');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FINANCES PUBLIQUES', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FINANCES PUBLIQUES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TRESOR PUBLIC', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TRESOR PUBLIC');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TAXE FONCIERE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TAXE FONCIERE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TAXE D HABITATION', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TAXE D HABITATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'IMPOT SUR LE REVENU', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'IMPOT SUR LE REVENU');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PRELEVEMENT A LA SOURCE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PRELEVEMENT A LA SOURCE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DOUANES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Impôts & Taxes'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DOUANES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'SALAIRE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'SALAIRE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'REMUNERATION', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'REMUNERATION');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VIREMENT EMPLOYEUR', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VIREMENT EMPLOYEUR');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BULLETIN DE PAIE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BULLETIN DE PAIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FICHE DE PAIE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FICHE DE PAIE');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FRANCE TRAVAIL', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FRANCE TRAVAIL');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'POLE EMPLOI', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'POLE EMPLOI');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ALLOCATIONS FAMILIALES', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ALLOCATIONS FAMILIALES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CAISSE D ALLOCATIONS FAMILIALES', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CAISSE D ALLOCATIONS FAMILIALES');
INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'ALLOCATION CAF', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Salaire & Rémunération'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'ALLOCATION CAF');
