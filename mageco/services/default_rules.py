"""Règles de catégorisation automatique par défaut (France).

Fournit un dictionnaire complet des enseignes, services et prélèvements français
les plus courants pour catégoriser immédiatement les opérations bancaires.
"""
from __future__ import annotations

import sqlite3

from mageco.models.category import MatchType

# Liste des règles par défaut : (pattern, category_name, match_type, priority)
DEFAULT_RULES: list[tuple[str, str, MatchType, int]] = [
    # -------------------------------------------------------------
    # 1. Courses & Alimentation — Supermarché
    # -------------------------------------------------------------
    ("CARREFOUR DRIVE", "Supermarché", MatchType.CONTAINS, 15),
    ("AUCHAN DRIVE", "Supermarché", MatchType.CONTAINS, 15),
    ("LECLERC DRIVE", "Supermarché", MatchType.CONTAINS, 15),
    ("CHRONODRIVE", "Supermarché", MatchType.CONTAINS, 15),
    ("E.LECLERC", "Supermarché", MatchType.CONTAINS, 12),
    ("LECLERC", "Supermarché", MatchType.CONTAINS, 10),
    ("CARREFOUR", "Supermarché", MatchType.CONTAINS, 10),
    ("AUCHAN", "Supermarché", MatchType.CONTAINS, 10),
    ("LIDL", "Supermarché", MatchType.CONTAINS, 10),
    ("INTERMARCHE", "Supermarché", MatchType.CONTAINS, 10),
    ("MONOPRIX", "Supermarché", MatchType.CONTAINS, 10),
    ("ALDI", "Supermarché", MatchType.CONTAINS, 10),
    ("BIOCOOP", "Supermarché", MatchType.CONTAINS, 10),
    ("SYSTEME U", "Supermarché", MatchType.CONTAINS, 10),
    ("SUPER U", "Supermarché", MatchType.CONTAINS, 10),
    ("HYPER U", "Supermarché", MatchType.CONTAINS, 10),
    ("GEANT CASINO", "Supermarché", MatchType.CONTAINS, 10),
    ("SUPERMARCHE CASINO", "Supermarché", MatchType.CONTAINS, 10),
    ("CASINO SUPERMARCHE", "Supermarché", MatchType.CONTAINS, 10),
    ("CASINO SHOP", "Supermarché", MatchType.CONTAINS, 10),
    ("FRANPRIX", "Supermarché", MatchType.CONTAINS, 10),
    ("CORA", "Supermarché", MatchType.CONTAINS, 10),
    ("PICARD", "Supermarché", MatchType.CONTAINS, 10),
    ("GRAND FRAIS", "Supermarché", MatchType.CONTAINS, 10),
    ("NATURALIA", "Supermarché", MatchType.CONTAINS, 10),
    ("NOZ", "Supermarché", MatchType.CONTAINS, 10),
    ("SUPERMARCHE MATCH", "Supermarché", MatchType.CONTAINS, 10),
    ("COSTCO", "Supermarché", MatchType.CONTAINS, 10),
    ("HELLOFRESH", "Supermarché", MatchType.CONTAINS, 15),

    # -------------------------------------------------------------
    # 2. Courses & Alimentation — Boulangerie / Boucherie
    # -------------------------------------------------------------
    ("BOULANGERIE", "Boulangerie / Boucherie", MatchType.CONTAINS, 10),
    ("BOULANGERIE PAUL", "Boulangerie / Boucherie", MatchType.CONTAINS, 12),
    ("FEUILLETTE", "Boulangerie / Boucherie", MatchType.CONTAINS, 10),
    ("MARIE BLACHERE", "Boulangerie / Boucherie", MatchType.CONTAINS, 10),
    ("BOUCHERIE", "Boulangerie / Boucherie", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 3. Courses & Alimentation — Restaurants & Cafés
    # -------------------------------------------------------------
    ("UBER EATS", "Restaurants & Cafés", MatchType.CONTAINS, 15),
    ("DELIVEROO", "Restaurants & Cafés", MatchType.CONTAINS, 15),
    ("DELIVERO", "Restaurants & Cafés", MatchType.CONTAINS, 15),
    ("JUST EAT", "Restaurants & Cafés", MatchType.CONTAINS, 15),
    ("MCDONALD", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("MC DONALD", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("MCDO", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("BURGER KING", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("KFC", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("SUBWAY", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("STARBUCKS", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("DOMINOS PIZZA", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("DOMINOS", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("PIZZERIA", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("PIZZA", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("RESTAURANT", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("BRASSERIE", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("BISTROT", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("BISTRO", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("SUSHI SHOP", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("SUSHI", "Restaurants & Cafés", MatchType.CONTAINS, 8),
    ("VAPIANO", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("BIG FERNAND", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("BRIOCHE DOREE", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("COLUMBUS CAFE", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("EXKI", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("HIPPOPOTAMUS", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("BUFFALO GRILL", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("COURTEPAILLE", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("CREPERIE", "Restaurants & Cafés", MatchType.CONTAINS, 10),
    ("TONY PIZZA", "Restaurants & Cafés", MatchType.CONTAINS, 15),

    # -------------------------------------------------------------
    # 4. Transport — Carburant
    # -------------------------------------------------------------
    ("TOTAL ACCESS", "Carburant", MatchType.CONTAINS, 12),
    ("TOTAL RELAIS", "Carburant", MatchType.CONTAINS, 12),
    ("TOTAL STATION", "Carburant", MatchType.CONTAINS, 12),
    ("STATION TOTAL", "Carburant", MatchType.CONTAINS, 12),
    ("TOTALENERGIES", "Carburant", MatchType.CONTAINS, 10),
    ("ESSO", "Carburant", MatchType.CONTAINS, 10),
    ("SHELL", "Carburant", MatchType.CONTAINS, 10),
    ("BP FRANCE", "Carburant", MatchType.CONTAINS, 10),
    ("BP STATION", "Carburant", MatchType.CONTAINS, 10),
    ("AVIA", "Carburant", MatchType.CONTAINS, 10),
    ("AGIP", "Carburant", MatchType.CONTAINS, 10),
    ("ENI STATION", "Carburant", MatchType.CONTAINS, 10),
    ("CARBURANT", "Carburant", MatchType.CONTAINS, 10),
    ("STATION SERVICE", "Carburant", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 5. Transport — Transports en commun & Voyages
    # -------------------------------------------------------------
    ("SNCF", "Transports en commun", MatchType.CONTAINS, 10),
    ("OUIGO", "Transports en commun", MatchType.CONTAINS, 10),
    ("RATP", "Transports en commun", MatchType.CONTAINS, 10),
    ("UBER", "Transports en commun", MatchType.CONTAINS, 8),  # UBER EATS a priorité 15
    ("BOLT", "Transports en commun", MatchType.CONTAINS, 8),
    ("BLABLACAR", "Transports en commun", MatchType.CONTAINS, 10),
    ("BLABLABUS", "Transports en commun", MatchType.CONTAINS, 10),
    ("FLIXBUS", "Transports en commun", MatchType.CONTAINS, 10),
    ("AIR FRANCE", "Transports en commun", MatchType.CONTAINS, 10),
    ("TRANSAVIA", "Transports en commun", MatchType.CONTAINS, 10),
    ("EASYJET", "Transports en commun", MatchType.CONTAINS, 10),
    ("RYANAIR", "Transports en commun", MatchType.CONTAINS, 10),
    ("TISSEO", "Transports en commun", MatchType.CONTAINS, 10),
    ("ILLEVIA", "Transports en commun", MatchType.CONTAINS, 10),
    ("TCL SYTRAL", "Transports en commun", MatchType.CONTAINS, 10),
    ("RTM MARSEILLE", "Transports en commun", MatchType.CONTAINS, 10),
    ("TRANSDEV", "Transports en commun", MatchType.CONTAINS, 10),
    ("KEOLIS", "Transports en commun", MatchType.CONTAINS, 10),
    ("EUROSTAR", "Transports en commun", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 6. Transport — Péage & Stationnement
    # -------------------------------------------------------------
    ("VINCI AUTOROUTES", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("COFIROUTE", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("APRR", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("AREA", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("SANEF", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("SAPN", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("ATMB", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("PEAGE", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("TELEPEAGE", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("BIP&GO", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("BIP AND GO", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("ULYS", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("INDIGO PARK", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("PARKING INDIGO", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("PARKING", "Péage & Stationnement", MatchType.CONTAINS, 8),
    ("STATIONNEMENT", "Péage & Stationnement", MatchType.CONTAINS, 8),
    ("EFFIA", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("Q-PARK", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("FLOWBIRD", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("EASYPARK", "Péage & Stationnement", MatchType.CONTAINS, 10),
    ("PAYBYPHONE", "Péage & Stationnement", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 7. Transport — Entretien & Assurance véhicule
    # -------------------------------------------------------------
    ("CARGLASS", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("NORAUTO", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("FEU VERT", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("MIDAS", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("POINT S", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("SPEEDY", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("CONTROLE TECHNIQUE", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("AUTOSUR", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("DEKRA", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("SECURITEST", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("ELEPHANT BLEU", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("LAVAGE AUTO", "Entretien véhicule", MatchType.CONTAINS, 10),
    ("MACIF AUTO", "Assurance auto", MatchType.CONTAINS, 12),
    ("MAIF AUTO", "Assurance auto", MatchType.CONTAINS, 12),
    ("DIRECT ASSURANCE", "Assurance auto", MatchType.CONTAINS, 10),
    ("PACIFICA AUTO", "Assurance auto", MatchType.CONTAINS, 12),
    ("ASSURANCE AUTO", "Assurance auto", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 8. Logement — Énergie & Eau
    # -------------------------------------------------------------
    ("ELECTRICITE DE FRANCE", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("EDF", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("ENGIE", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("ENEDIS", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("GRDF", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("TOTAL DIRECT ENERGIE", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("TOTALENERGIES ELEC", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("TOTALENERGIES GAZ", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("ILEK", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("ENERCOOP", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("VATTENFALL", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("VEOLIA EAU", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("VEOLIA", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("SUEZ EAU", "Énergie & Eau", MatchType.CONTAINS, 12),
    ("SUEZ", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("SAUR", "Énergie & Eau", MatchType.CONTAINS, 10),
    ("EAU DE PARIS", "Énergie & Eau", MatchType.CONTAINS, 12),

    # -------------------------------------------------------------
    # 9. Logement — Loyer, Crédit & Copro
    # -------------------------------------------------------------
    ("ECHEANCE PRET", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("ECHEANCE EMPRUNT", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("PRET IMMOBILIER", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("CREDIT IMMOBILIER", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("AMORTISSEMENT PRET", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("LOYER", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("QUITTANCE LOYER", "Loyer / Crédit immo", MatchType.CONTAINS, 10),
    ("CHARGES COPRO", "Charges & Copro", MatchType.CONTAINS, 12),
    ("SYNDIC", "Charges & Copro", MatchType.CONTAINS, 10),
    ("FONCIA", "Charges & Copro", MatchType.CONTAINS, 10),
    ("CITYA", "Charges & Copro", MatchType.CONTAINS, 10),
    ("NEXITY", "Charges & Copro", MatchType.CONTAINS, 10),
    ("SERGIC", "Charges & Copro", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 10. Logement — Assurance habitation
    # -------------------------------------------------------------
    ("PACIFICA HABITATION", "Assurance habitation", MatchType.CONTAINS, 12),
    ("MACIF HABITATION", "Assurance habitation", MatchType.CONTAINS, 12),
    ("MAIF HABITATION", "Assurance habitation", MatchType.CONTAINS, 12),
    ("MATMUT HABITATION", "Assurance habitation", MatchType.CONTAINS, 12),
    ("ASSURANCE HABITATION", "Assurance habitation", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 11. Abonnements & Services — Téléphone & Internet
    # -------------------------------------------------------------
    ("FREE MOBILE", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("FREE TELECOM", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("FREE SAS", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("FREEBOX", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("ORANGE", "Téléphone & Internet", MatchType.CONTAINS, 8),
    ("SOSH", "Téléphone & Internet", MatchType.CONTAINS, 10),
    ("SFR", "Téléphone & Internet", MatchType.CONTAINS, 8),
    ("RED BY SFR", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("BOUYGUES TELECOM", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("BOUYGTEL", "Téléphone & Internet", MatchType.CONTAINS, 12),
    ("CORIOLIS", "Téléphone & Internet", MatchType.CONTAINS, 10),
    ("PRIXTEL", "Téléphone & Internet", MatchType.CONTAINS, 10),
    ("OVH", "Téléphone & Internet", MatchType.CONTAINS, 15),

    # -------------------------------------------------------------
    # 12. Abonnements & Services — Streaming & Loisirs numériques
    # -------------------------------------------------------------
    ("AMAZON PRIME", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 15),
    ("PRIME VIDEO", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 15),
    ("YOUTUBE PREMIUM", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 15),
    ("GOOGLE PLAY", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 15),
    ("NETFLIX", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("SPOTIFY", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("DEEZER", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("APPLE.COM/BILL", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("ITUNES", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("CANAL+", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("CANAL PLUS", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("CANALSAT", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("DISNEY PLUS", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("DISNEY+", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("PLAYSTATION NETWORK", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("PLAYSTATION", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 8),
    ("XBOX", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 8),
    ("NINTENDO", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 10),
    ("STEAM", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 12),
    ("VALVE", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 12),
    ("BATTLE.NET", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 12),
    ("BATTLE.N", "Streaming (Netflix, Spotify...)", MatchType.CONTAINS, 12),

    # -------------------------------------------------------------
    # 12b. Abonnements & Services — Outils en ligne & Cloud
    # -------------------------------------------------------------
    ("GOOGLE", "Abonnements & Services", MatchType.CONTAINS, 10),
    ("GITHUB", "Abonnements & Services", MatchType.CONTAINS, 15),
    ("OPENAI", "Abonnements & Services", MatchType.CONTAINS, 15),
    ("CHATGPT", "Abonnements & Services", MatchType.CONTAINS, 15),
    ("OPENROUTER", "Abonnements & Services", MatchType.CONTAINS, 15),
    ("MICROSOFT", "Abonnements & Services", MatchType.CONTAINS, 12),

    # -------------------------------------------------------------
    # 13. Abonnements & Services — Frais bancaires
    # -------------------------------------------------------------
    ("COTISATION CARTE", "Frais bancaires", MatchType.CONTAINS, 10),
    ("COTISATION MENSUELLE", "Frais bancaires", MatchType.CONTAINS, 8),
    ("FRAIS DE TENUE DE COMPTE", "Frais bancaires", MatchType.CONTAINS, 10),
    ("COMMISSION INTERVENTION", "Frais bancaires", MatchType.CONTAINS, 10),
    ("FRAIS BANCAIRES", "Frais bancaires", MatchType.CONTAINS, 10),
    ("AGIOS", "Frais bancaires", MatchType.CONTAINS, 10),
    ("INTERETS DEBITEURS", "Frais bancaires", MatchType.CONTAINS, 10),
    ("COTISATION PACK", "Frais bancaires", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 14. Santé — Médecin & Pharmacie / Mutuelle
    # -------------------------------------------------------------
    ("PHARMACIE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("PHCIE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("DOCTOLIB", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("PLANITY", "Médecin & Pharmacie", MatchType.CONTAINS, 12),
    ("LABORATOIRE", "Médecin & Pharmacie", MatchType.CONTAINS, 8),
    ("LABO D ANALYSES", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("BIOGROUP", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("CERBALLIANCE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("DENTISTE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("CHIRURGIEN DENTISTE", "Médecin & Pharmacie", MatchType.CONTAINS, 12),
    ("KINESITHERAPEUTE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("OPTICIEN", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("OPTIC 2000", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("KRYS", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("AFFLELOU", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("CPAM", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("AMELI", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("CAISSE PRIMAIRE", "Médecin & Pharmacie", MatchType.CONTAINS, 10),
    ("MUTUELLE", "Mutuelle", MatchType.CONTAINS, 10),
    ("MGEN", "Mutuelle", MatchType.CONTAINS, 10),
    ("ALAN MUTUELLE", "Mutuelle", MatchType.CONTAINS, 10),
    ("HARMONIE MUTUELLE", "Mutuelle", MatchType.CONTAINS, 10),
    ("MALAKOFF HUMANIS", "Mutuelle", MatchType.CONTAINS, 10),
    ("PRO BTP", "Mutuelle", MatchType.CONTAINS, 10),
    ("MUTUELLE GENERALE", "Mutuelle", MatchType.CONTAINS, 10),
    ("SWISSLIFE", "Mutuelle", MatchType.CONTAINS, 10),
    ("APICIL", "Mutuelle", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 15. Shopping — Vêtements & High-Tech
    # -------------------------------------------------------------
    ("AMAZON", "High-Tech & Électronique", MatchType.CONTAINS, 6),  # Priorité 6 (Prime a 15)
    ("FNAC", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("DARTY", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("CDISCOUNT", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("APPLE STORE", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("LDLC", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("BOULANGER ELEC", "High-Tech & Électronique", MatchType.CONTAINS, 10),
    ("ZALANDO", "Vêtements", MatchType.CONTAINS, 10),
    ("ASOS", "Vêtements", MatchType.CONTAINS, 10),
    ("SHEIN", "Vêtements", MatchType.CONTAINS, 10),
    ("VINTED", "Vêtements", MatchType.CONTAINS, 10),
    ("JISOO STORE", "Vêtements", MatchType.CONTAINS, 15),
    ("JISOO", "Vêtements", MatchType.CONTAINS, 12),
    ("ZARA", "Vêtements", MatchType.CONTAINS, 10),
    ("H&M", "Vêtements", MatchType.CONTAINS, 10),
    ("KIABI", "Vêtements", MatchType.CONTAINS, 10),
    ("CELIO", "Vêtements", MatchType.CONTAINS, 10),
    ("PRIMARK", "Vêtements", MatchType.CONTAINS, 10),
    ("UNIQLO", "Vêtements", MatchType.CONTAINS, 10),
    ("ETAM", "Vêtements", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 16. Shopping — Maison & Bricolage
    # -------------------------------------------------------------
    ("LEROY MERLIN", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("CASTORAMA", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("BRICO DEPOT", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("MANOMANO", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("BRICOMARCHE", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("IKEA", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("MAISONS DU MONDE", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("CONFORAMA", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("TRUFFAUT", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("BOTANIC", "Maison & Bricolage", MatchType.CONTAINS, 10),
    ("JARDILAND", "Maison & Bricolage", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 17. Loisirs & Sorties — Sport, Culture & Cinéma
    # -------------------------------------------------------------
    ("DECATHLON", "Sport & Fitness", MatchType.CONTAINS, 10),
    ("INTERSPORT", "Sport & Fitness", MatchType.CONTAINS, 10),
    ("BASIC FIT", "Sport & Fitness", MatchType.CONTAINS, 10),
    ("FITNESS PARK", "Sport & Fitness", MatchType.CONTAINS, 10),
    ("KEEP COOL", "Sport & Fitness", MatchType.CONTAINS, 10),
    ("CINEMA", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("PATHE", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("GAUMONT", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("UGC", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("CGR", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("MUSEE", "Sorties culturelles", MatchType.CONTAINS, 10),
    ("THEATRE", "Sorties culturelles", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 18. Impôts & Taxes
    # -------------------------------------------------------------
    ("DGFIP", "Impôts & Taxes", MatchType.CONTAINS, 10),
    ("FINANCES PUBLIQUES", "Impôts & Taxes", MatchType.CONTAINS, 12),
    ("TRESOR PUBLIC", "Impôts & Taxes", MatchType.CONTAINS, 10),
    ("TAXE FONCIERE", "Impôts & Taxes", MatchType.CONTAINS, 12),
    ("TAXE D HABITATION", "Impôts & Taxes", MatchType.CONTAINS, 12),
    ("IMPOT SUR LE REVENU", "Impôts & Taxes", MatchType.CONTAINS, 12),
    ("PRELEVEMENT A LA SOURCE", "Impôts & Taxes", MatchType.CONTAINS, 12),
    ("DOUANES", "Impôts & Taxes", MatchType.CONTAINS, 10),

    # -------------------------------------------------------------
    # 19. Revenus — Salaire & Allocations
    # -------------------------------------------------------------
    ("SALAIRE", "Salaire & Rémunération", MatchType.CONTAINS, 10),
    ("REMUNERATION", "Salaire & Rémunération", MatchType.CONTAINS, 10),
    ("VIREMENT EMPLOYEUR", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("BULLETIN DE PAIE", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("FICHE DE PAIE", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("FRANCE TRAVAIL", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("POLE EMPLOI", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("ALLOCATIONS FAMILIALES", "Salaire & Rémunération", MatchType.CONTAINS, 10),
    ("CAISSE D ALLOCATIONS FAMILIALES", "Salaire & Rémunération", MatchType.CONTAINS, 12),
    ("ALLOCATION CAF", "Salaire & Rémunération", MatchType.CONTAINS, 10),
]


def ensure_default_subcategories(conn: sqlite3.Connection) -> None:
    """Crée les sous-catégories utiles si elles n'existent pas encore."""
    # 1. Frais bancaires sous Abonnements & Services
    conn.execute(
        """INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
           SELECT 'Frais bancaires', id, 'EXPENSE', '💳', color, 10
           FROM categories
           WHERE name = 'Abonnements & Services' AND parent_id IS NULL
             AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'frais bancaires')"""
    )
    # 2. Péage & Stationnement sous Transport
    conn.execute(
        """INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
           SELECT 'Péage & Stationnement', id, 'EXPENSE', '🛣️', color, 10
           FROM categories
           WHERE name = 'Transport' AND parent_id IS NULL
             AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'péage & stationnement')"""
    )
    # 3. Maison & Bricolage sous Shopping
    conn.execute(
        """INSERT OR IGNORE INTO categories (name, parent_id, type, icon, color, sort_order)
           SELECT 'Maison & Bricolage', id, 'EXPENSE', '🔨', color, 10
           FROM categories
           WHERE name = 'Shopping' AND parent_id IS NULL
             AND NOT EXISTS (SELECT 1 FROM categories WHERE LOWER(TRIM(name)) = 'maison & bricolage')"""
    )
    conn.commit()


def load_default_category_rules(conn: sqlite3.Connection) -> int:
    """
    Charge les règles de catégorisation par défaut dans la base.
    N'écrase pas les règles existantes (ignore les doublons).
    Retourne le nombre de règles nouvellement insérées.
    """
    ensure_default_subcategories(conn)

    # Dictionnaire des catégories existantes {nom: id}
    rows = conn.execute("SELECT id, name FROM categories").fetchall()
    categories_by_name = {row["name"]: row["id"] for row in rows}

    existing_patterns = {
        row["pattern"].upper()
        for row in conn.execute("SELECT pattern FROM category_rules").fetchall()
    }

    to_insert: list[tuple[int, str, str, int]] = []
    for pattern, cat_name, match_type, priority in DEFAULT_RULES:
        cat_id = categories_by_name.get(cat_name)
        if not cat_id:
            continue
        pat_upper = pattern.upper()
        if pat_upper not in existing_patterns:
            to_insert.append((cat_id, pat_upper, match_type.value, priority))
            existing_patterns.add(pat_upper)

    if to_insert:
        conn.executemany(
            """INSERT INTO category_rules (category_id, pattern, match_type, priority, is_active)
               VALUES (?, ?, ?, ?, 1)""",
            to_insert,
        )
        conn.commit()
    return len(to_insert)
