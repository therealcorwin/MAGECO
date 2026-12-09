-- mageco/db/migrations/008_additional_default_rules.sql
-- Règles de catégorisation par défaut complémentaires (Services en ligne, Cloud, Vêtements, Restauration)

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GOOGLE PLAY', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GOOGLE PLAY');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GOOGLE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GOOGLE');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'GITHUB', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'GITHUB');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OPENAI', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OPENAI');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'CHATGPT', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'CHATGPT');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OPENROUTER', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OPENROUTER');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'MICROSOFT', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Abonnements & Services'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'MICROSOFT');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'FREE SAS', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'FREE SAS');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'OVH', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Téléphone & Internet'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'OVH');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'VALVE', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'VALVE');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BATTLE.NET', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BATTLE.NET');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'BATTLE.N', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Streaming (Netflix, Spotify...)'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'BATTLE.N');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'JISOO STORE', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'JISOO STORE');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'JISOO', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Vêtements'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'JISOO');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'HELLOFRESH', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Supermarché'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'HELLOFRESH');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'TONY PIZZA', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'TONY PIZZA');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'DELIVERO', 'CONTAINS', 15, 1
FROM categories WHERE name = 'Restaurants & Cafés'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'DELIVERO');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PLANITY', 'CONTAINS', 12, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PLANITY');

INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
SELECT id, 'PHCIE', 'CONTAINS', 10, 1
FROM categories WHERE name = 'Médecin & Pharmacie'
AND NOT EXISTS (SELECT 1 FROM category_rules WHERE pattern = 'PHCIE');
