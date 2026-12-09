"""Tests pour le dictionnaire de règles de catégorisation par défaut (France)."""
from datetime import date
from mageco.db.database import Database
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.db.repositories.account_repo import AccountRepository
from mageco.models.account import Account, AccountType
from mageco.models.transaction import Transaction, TransactionType
from mageco.services.categorization_service import CategorizationService


def setup_fresh_db():
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    acc_repo = AccountRepository(db.connection)
    acc_repo.create(Account(id=1, name="Compte Test", bank_name="Banque", account_type=AccountType.CHECKING))
    return db


def test_default_rules_migration_and_subcategories():
    db = setup_fresh_db()
    cat_repo = CategoryRepository(db.connection)

    # 1. Vérification des nouvelles sous-catégories
    categories = {c.name: c for c in cat_repo.list_all()}
    assert "Frais bancaires" in categories
    assert "Péage & Stationnement" in categories
    assert "Maison & Bricolage" in categories

    # 2. Vérification que les règles sont chargées
    rules = cat_repo.list_rules()
    assert len(rules) >= 200

    db.close()


def test_categorize_common_french_transactions():
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.id: c.name for c in cat_repo.list_all()}

    test_cases = [
        # Courses
        ("PAIEMENT CB 1210 CARREFOUR CITY", "Supermarché"),
        ("CB LECLERC DRIVE 35", "Supermarché"),
        ("E.LECLERC NANTES", "Supermarché"),
        ("AUCHAN HYPERMARCHE", "Supermarché"),
        ("INTERMARCHE CONTACT", "Supermarché"),
        ("LIDL STRASBOURG", "Supermarché"),
        ("MONOPRIX MONTPARNASSE", "Supermarché"),
        ("BOULANGERIE DE LA MAIRIE", "Boulangerie / Boucherie"),
        ("BOUCHERIE DU MARCHE", "Boulangerie / Boucherie"),
        # Restaurants
        ("MCDONALD'S TOULOUSE", "Restaurants & Cafés"),
        ("BURGER KING RENNES", "Restaurants & Cafés"),
        ("PIZZERIA BELLA NOTTE", "Restaurants & Cafés"),
        ("UBER EATS COMMANDE", "Restaurants & Cafés"),
        # Transport
        ("TOTAL ACCESS STATION", "Carburant"),
        ("STATION SERVICE ESSO", "Carburant"),
        ("SNCF CONNECT TGV INOUI", "Transports en commun"),
        ("OUIGO BILLET", "Transports en commun"),
        ("RATP RECHARGE NAVIGO", "Transports en commun"),
        ("UBER TRIP HELP.UBER.COM", "Transports en commun"),
        ("PEAGE APRR AUTOROUTES", "Péage & Stationnement"),
        ("VINCI AUTOROUTES TEL", "Péage & Stationnement"),
        ("PARKING INDIGO GARE", "Péage & Stationnement"),
        ("CARGLASS REPARATION", "Entretien véhicule"),
        ("NORAUTO VIDANGE", "Entretien véhicule"),
        # Logement & Énergie
        ("ELECTRICITE DE FRANCE EDF", "Énergie & Eau"),
        ("PRLV SEPA ENGIE GAZ", "Énergie & Eau"),
        ("VEOLIA EAU MENSUEL", "Énergie & Eau"),
        ("ECHEANCE PRET IMMOBILIER", "Loyer / Crédit immo"),
        ("LOYER OCTOBRE 2026", "Loyer / Crédit immo"),
        ("SYNDIC COPRO MENSUEL", "Charges & Copro"),
        # Abonnements
        ("PRLV SEPA FREE MOBILE", "Téléphone & Internet"),
        ("ORANGE TELECOM FACTURE", "Téléphone & Internet"),
        ("BOUYGUES TELECOM FORFAIT", "Téléphone & Internet"),
        ("NETFLIX.COM MENSUEL", "Streaming (Netflix, Spotify...)"),
        ("SPOTIFY PREMIUM", "Streaming (Netflix, Spotify...)"),
        ("AMAZON PRIME MENSUEL", "Streaming (Netflix, Spotify...)"),
        # Frais bancaires
        ("COTISATION MENSUELLE CARTE", "Frais bancaires"),
        ("FRAIS DE TENUE DE COMPTE", "Frais bancaires"),
        # Santé
        ("PHARMACIE CENTRALE", "Médecin & Pharmacie"),
        ("DOCTOLIB CONSULTATION", "Médecin & Pharmacie"),
        ("CPAM REMBOURSEMENT SOINS", "Médecin & Pharmacie"),
        ("HARMONIE MUTUELLE COTIS", "Mutuelle"),
        # Shopping
        ("ZALANDO COMMANDE FR", "Vêtements"),
        ("FNAC.COM LIVRES", "High-Tech & Électronique"),
        ("LEROY MERLIN OUTILLAGE", "Maison & Bricolage"),
        ("IKEA MEUBLES", "Maison & Bricolage"),
        ("DECATHLON SPORTS", "Sport & Fitness"),
        # Impôts & Revenus
        ("PRLV DGFIP IMPOT SUR LE REVENU", "Impôts & Taxes"),
        ("VIR SEPA SALAIRE OCTOBRE 2026", "Salaire & Rémunération"),
    ]

    for label, expected_cat_name in test_cases:
        tx = Transaction(
            account_id=1,
            date=date(2026, 10, 15),
            label_raw=label,
            amount=-20.0,
            type=TransactionType.DEBIT,
        )
        cat_id = cat_service.categorize_transaction(tx)
        actual_name = cats.get(cat_id)
        assert actual_name == expected_cat_name, (
            f"Échec pour '{label}': attendu '{expected_cat_name}', obtenu '{actual_name}'"
        )

    db.close()


def test_priority_overrides():
    """Vérifie que les règles plus spécifiques priment sur les règles génériques."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.id: c.name for c in cat_repo.list_all()}

    # 1. UBER EATS (Restaurants & Cafés) doit primer sur UBER (Transports)
    tx_uber_eats = Transaction(
        account_id=1,
        date=date(2026, 10, 15),
        label_raw="PAIEMENT CB UBER EATS REPAS",
        amount=-25.0,
        type=TransactionType.DEBIT,
    )
    cat_id = cat_service.categorize_transaction(tx_uber_eats)
    assert cats.get(cat_id) == "Restaurants & Cafés"

    # 2. AMAZON PRIME (Streaming) doit primer sur AMAZON (High-Tech & Électronique)
    tx_prime = Transaction(
        account_id=1,
        date=date(2026, 10, 15),
        label_raw="PRLV SEPA AMAZON PRIME MENSUEL",
        amount=-6.99,
        type=TransactionType.DEBIT,
    )
    cat_id = cat_service.categorize_transaction(tx_prime)
    assert cats.get(cat_id) == "Streaming (Netflix, Spotify...)"

    # 3. AMAZON général va dans High-Tech & Électronique
    tx_amazon = Transaction(
        account_id=1,
        date=date(2026, 10, 15),
        label_raw="PAIEMENT CB AMAZON EU SARL",
        amount=-49.99,
        type=TransactionType.DEBIT,
    )
    cat_id = cat_service.categorize_transaction(tx_amazon)
    assert cats.get(cat_id) == "High-Tech & Électronique"

    db.close()


def test_accent_insensitivity():
    """Vérifie que les libellés avec ou sans accents sont tous reconnus."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.id: c.name for c in cat_repo.list_all()}

    # ÉNERGIE / ENERGIE
    tx1 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="TOTALENERGIES ELEC", amount=-50.0, type=TransactionType.DEBIT)
    tx2 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="TOTALÉNERGIES ÉLEC", amount=-50.0, type=TransactionType.DEBIT)
    assert cats.get(cat_service.categorize_transaction(tx1)) == "Énergie & Eau"
    assert cats.get(cat_service.categorize_transaction(tx2)) == "Énergie & Eau"

    # INTERMARCHÉ / INTERMARCHE
    tx3 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="INTERMARCHE SUPER", amount=-30.0, type=TransactionType.DEBIT)
    tx4 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="INTERMARCHÉ SUPER", amount=-30.0, type=TransactionType.DEBIT)
    assert cats.get(cat_service.categorize_transaction(tx3)) == "Supermarché"
    assert cats.get(cat_service.categorize_transaction(tx4)) == "Supermarché"

    # PÉAGE / PEAGE
    tx5 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="PEAGE DE ST ARNOULT", amount=-10.0, type=TransactionType.DEBIT)
    tx6 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="PÉAGE DE ST ARNOULT", amount=-10.0, type=TransactionType.DEBIT)
    assert cats.get(cat_service.categorize_transaction(tx5)) == "Péage & Stationnement"
    assert cats.get(cat_service.categorize_transaction(tx6)) == "Péage & Stationnement"

    db.close()


def test_auto_categorize_uncategorized_batch():
    """Vérifie l'exécution d'auto_categorize_uncategorized sur un lot d'opérations."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    tx_repo = TransactionRepository(db.connection)

    labels = [
        "CARREFOUR MARKET",
        "AUCHAN HYPER",
        "TOTAL ACCESS NANTES",
        "SNCF CONNECT PARIS",
        "FREE MOBILE FACTURE",
        "NETFLIX.COM",
        "DOCTOLIB RENDEZ-VOUS",
        "PHARMACIE CENTRALE",
        "LEROY MERLIN BRICO",
        "SALAIRE MENSUEL",
    ]
    for lbl in labels:
        tx = Transaction(
            account_id=1,
            date=date(2026, 10, 1),
            label_raw=lbl,
            amount=-10.0,
            type=TransactionType.DEBIT,
        )
        tx_repo.insert(tx)

    uncat_before = tx_repo.find_uncategorized()
    assert len(uncat_before) == 10

    # Lancement de l'auto-catégorisation
    count = cat_service.auto_categorize_uncategorized()
    assert count == 10

    uncat_after = tx_repo.find_uncategorized()
    assert len(uncat_after) == 0

    db.close()


def test_load_default_category_rules_idempotent():
    """Vérifie que le rechargement des règles ne produit pas de doublons."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)

    count_init = len(cat_repo.list_rules())
    assert count_init >= 200

    # Second rechargement
    inserted_again = cat_service.load_default_rules()
    assert inserted_again == 0

    count_after = len(cat_repo.list_rules())
    assert count_after == count_init

    db.close()


def test_clean_bank_label_and_debruitage():
    """Vérifie le débruitage des libellés bancaires complexes."""
    from mageco.services.categorization_service import clean_bank_label

    # Cas 1 : Préfixe CB, date, astérisque et code postal
    res1 = clean_bank_label("PAIEMENT PAR CARTE 12/05/26 CB*MONOPRIX 75014 PARIS FACTURE 8912")
    assert "MONOPRIX" in res1
    assert "12/05/26" not in res1
    assert "75014" not in res1
    assert "PAIEMENT" not in res1

    # Cas 2 : Prélèvement SEPA avec référence
    res2 = clean_bank_label("PRLV SEPA FREE TELECOM REF 9988223")
    assert "FREE TELECOM" in res2
    assert "PRLV" not in res2

    # Cas 3 : Carte masquée et heure
    res3 = clean_bank_label("CARTE X1234 14H32 TOTAL ACCESS NANTES")
    assert "TOTAL ACCESS NANTES" in res3
    assert "X1234" not in res3
    assert "14H32" not in res3


def test_categorization_payee_memory_and_fuzzy():
    """Vérifie la priorité du bénéficiaire (Payee) mémorisé et le fuzzy matching."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    from mageco.db.repositories.payee_repo import PayeeRepository
    payee_repo = PayeeRepository(db.connection)

    cats = {c.name: c.id for c in cat_repo.list_all()}
    cat_supermarche = cats["Supermarché"]

    # Création d'un Payee avec catégorie par défaut
    payee = payee_repo.get_or_create("Épicerie Bio Locale", default_category_id=cat_supermarche)

    tx_with_payee = Transaction(
        account_id=1,
        date=date(2026, 11, 1),
        label_raw="PAIEMENT CB 0111 EPICERIE BIO",
        amount=-15.0,
        type=TransactionType.DEBIT,
        payee_id=payee.id,
    )
    cat_id, conf, reason = cat_service.predict_category_with_details(tx_with_payee)
    assert cat_id == cat_supermarche
    assert conf >= 0.98
    assert "Bénéficiaire mémorisé" in reason

    # Test fuzzy matching avec un libellé légèrement tronqué
    tx_fuzzy = Transaction(
        account_id=1,
        date=date(2026, 11, 2),
        label_raw="PAIEMENT CARTE CARREFOUR",
        amount=-30.0,
        type=TransactionType.DEBIT,
    )
    f_cat, f_conf, f_reason = cat_service.predict_category_with_details(tx_fuzzy)
    assert f_cat == cat_supermarche
    assert f_conf >= 0.85

    db.close()


def test_find_and_propagate_similar_transactions():
    """Vérifie la détection et la propagation en masse de catégories sur opérations similaires."""
    db = setup_fresh_db()
    tx_repo = TransactionRepository(db.connection)
    cat_repo = CategoryRepository(db.connection)
    from mageco.services.transaction_service import TransactionService
    tx_service = TransactionService(db.connection)

    cats = {c.name: c.id for c in cat_repo.list_all()}
    cat_resto = cats["Restaurants & Cafés"]

    # Créer 4 transactions avec le même marchand (ex: "BISTROT DU PORT") non catégorisées
    tx1 = Transaction(account_id=1, date=date(2026, 10, 1), label_raw="CB BISTROT DU PORT PARIS", amount=-22.0, type=TransactionType.DEBIT)
    tx2 = Transaction(account_id=1, date=date(2026, 10, 5), label_raw="CB BISTROT DU PORT PARIS", amount=-31.5, type=TransactionType.DEBIT)
    tx3 = Transaction(account_id=1, date=date(2026, 10, 8), label_raw="CB BISTROT DU PORT PARIS", amount=-18.0, type=TransactionType.DEBIT)
    tx4 = Transaction(account_id=1, date=date(2026, 10, 12), label_raw="AUTRE OPERATION TOTAL", amount=-50.0, type=TransactionType.DEBIT)

    id1 = tx_repo.insert(tx1)
    id2 = tx_repo.insert(tx2)
    id3 = tx_repo.insert(tx3)
    id4 = tx_repo.insert(tx4)

    # 1. Recherche des similaires à tx1
    similar = tx_service.find_similar_uncategorized(id1)
    similar_ids = {t.id for t in similar}
    assert id2 in similar_ids
    assert id3 in similar_ids
    assert id4 not in similar_ids

    # 2. Catégorisation de tx1 et propagation
    tx_service.set_transaction_category(id1, cat_resto)
    propagated_count = tx_service.propagate_category_to_similar(id1, cat_resto)
    assert propagated_count == 2

    # Vérification que tx2 et tx3 ont bien reçu la catégorie
    assert tx_repo.get_by_id(id2).category_id == cat_resto
    assert tx_repo.get_by_id(id3).category_id == cat_resto
    assert tx_repo.get_by_id(id4).category_id is None

    db.close()


def test_propagation_precision_bank_payment_labels():
    """
    Test spécifique pour vérifier que les préfixes bancaires (PAIEMENT MOB, PSC, CB, CARTE 7146)
    ne polluent pas la détection d'opérations similaires, et que seul le véritable commerçant est isolé.
    """
    db = setup_fresh_db()
    tx_repo = TransactionRepository(db.connection)
    cat_repo = CategoryRepository(db.connection)
    from mageco.services.transaction_service import TransactionService
    tx_service = TransactionService(db.connection)

    cats = {c.name: c.id for c in cat_repo.list_all()}
    cat_boulangerie = cats.get("Boulangerie / Boucherie", list(cats.values())[0])

    # 4 opérations réelles provenant du même relevé avec le même numéro de carte 7146
    lbl_pain_1 = "PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146"
    lbl_pain_2 = "PAIEMENT MOB 2211 TILLIERES SUR — AU P'TIT PAIN CARTE 7146"
    lbl_maxime = "PAIEMENT PSC 1211 FR BREZOLLES — SUMUP *MAXIME D CARTE 7146"
    lbl_kodree = "PAIEMENT CB 1511 1065 NICOSIA — KODREE (KNOWELY) CARTE 7146"
    lbl_pizza = "PAIEMENT MOB 1311 MARVILLE MOUT — TONY PIZZA CARTE 7146"

    id_pain_1 = tx_repo.insert(Transaction(account_id=1, date=date(2026, 11, 15), label_raw=lbl_pain_1, amount=-4.20, type=TransactionType.DEBIT))
    id_pain_2 = tx_repo.insert(Transaction(account_id=1, date=date(2026, 11, 22), label_raw=lbl_pain_2, amount=-3.80, type=TransactionType.DEBIT))
    id_maxime = tx_repo.insert(Transaction(account_id=1, date=date(2026, 11, 12), label_raw=lbl_maxime, amount=-25.0, type=TransactionType.DEBIT))
    id_kodree = tx_repo.insert(Transaction(account_id=1, date=date(2026, 11, 15), label_raw=lbl_kodree, amount=-9.99, type=TransactionType.DEBIT))
    id_pizza = tx_repo.insert(Transaction(account_id=1, date=date(2026, 11, 13), label_raw=lbl_pizza, amount=-18.0, type=TransactionType.DEBIT))

    # Recherche des similaires à AU P'TIT PAIN
    similar = tx_service.find_similar_uncategorized(id_pain_1)
    similar_ids = [t.id for t in similar]

    # DOIT UNIQUEMENT trouver le deuxième achat à AU P'TIT PAIN
    assert id_pain_2 in similar_ids
    assert len(similar_ids) == 1

    # NE DOIT SURTOUT PAS trouver Maxime, Kodree ou Tony Pizza !
    assert id_maxime not in similar_ids
    assert id_kodree not in similar_ids
    assert id_pizza not in similar_ids

    # Propagation
    tx_service.propagate_category_to_similar(id_pain_1, cat_boulangerie)
    assert tx_repo.get_by_id(id_pain_2).category_id == cat_boulangerie
    assert tx_repo.get_by_id(id_maxime).category_id is None
    assert tx_repo.get_by_id(id_kodree).category_id is None
    assert tx_repo.get_by_id(id_pizza).category_id is None

    db.close()


def test_online_services_and_gateway_categorization():
    """Vérifie que les services en ligne avec passerelles (Google, GitHub, Jisoo...) sont bien catégorisés."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.id: c.name for c in cat_repo.list_all()}

    cases = [
        ("2  PAIEMENTS 1611 LUXEMBOURG — PAYPAL *GOOGLE P CARTE 7146", "Abonnements & Services"),
        ("PAIEMENT CB GOOGLE PLAY APPS", "Streaming (Netflix, Spotify...)"),
        ("SP JISOO STORE", "Vêtements"),
        ("PAYPAL *GITHUB", "Abonnements & Services"),
        ("PRLV SEPA OVH SAS", "Téléphone & Internet"),
        ("CB STEAM GAMES 75001", "Streaming (Netflix, Spotify...)"),
        ("PAIEMENT MOB 1311 MARVILLE MOUT — TONY PIZZA CARTE 7146", "Restaurants & Cafés"),
        ("PRLV HELLOFRESH MENSUEL", "Supermarché"),
        ("PLANITY RDV MEDICAL", "Médecin & Pharmacie"),
    ]

    for raw, expected_cat in cases:
        tx = Transaction(
            account_id=1,
            date=date(2026, 11, 15),
            label_raw=raw,
            amount=-15.0,
            type=TransactionType.DEBIT,
        )
        cat_id = cat_service.categorize_transaction(tx)
        actual = cats.get(cat_id)
        assert actual == expected_cat, f"Pour '{raw}', attendu '{expected_cat}', obtenu '{actual}'"
        assert actual != "Boulangerie / Boucherie", f"'{raw}' ne doit JAMAIS être classé en Boulangerie !"

    db.close()


def test_blacklist_noise_words_and_learning_guards():
    """Vérifie que les mots-bruits (PAIEMENT, PAYPAL...) ne peuvent jamais déclencher de règle ni être appris."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.name: c.id for c in cat_repo.list_all()}
    cat_boulangerie = cats["Boulangerie / Boucherie"]

    # 1. Vérification que l'apprentissage refuse les mots bruits et chiffres purs
    assert cat_service.learn_from_manual_assignment("PAIEMENT", cat_boulangerie) is None
    assert cat_service.learn_from_manual_assignment("PAIEMENTS", cat_boulangerie) is None
    assert cat_service.learn_from_manual_assignment("PAYPAL", cat_boulangerie) is None
    assert cat_service.learn_from_manual_assignment("LUXEMBOURG", cat_boulangerie) is None
    assert cat_service.learn_from_manual_assignment("CARTE 7146", cat_boulangerie) is None
    assert cat_service.learn_from_manual_assignment("12345", cat_boulangerie) is None

    # 2. Si par accident une règle corrompue existe en base (ex: pattern = "PAIEMENT")
    from mageco.models.category import CategoryRule, MatchType
    toxic_rule = CategoryRule(
        category_id=cat_boulangerie,
        pattern="PAIEMENT",
        match_type=MatchType.CONTAINS,
        priority=99,
        is_active=True,
    )
    cat_repo.add_rule(toxic_rule)

    # 3. L'évaluation de transaction NE DOIT PAS matcher cette règle toxique
    tx = Transaction(
        account_id=1,
        date=date(2026, 11, 16),
        label_raw="PAIEMENT CB 1611 LUXEMBOURG UNKNOWN STORE",
        amount=-20.0,
        type=TransactionType.DEBIT,
    )
    cat_id = cat_service.categorize_transaction(tx)
    assert cat_id != cat_boulangerie, "Une règle basée sur un mot-bruit blacklisté doit être ignorée par _matches_prebuilt"

    db.close()


def test_word_boundary_avoids_subword_false_positives():
    """Vérifie que les règles ne matchent pas à l'intérieur d'autres mots (ex: AMELI dans HAMELIN)."""
    db = setup_fresh_db()
    cat_service = CategorizationService(db.connection)
    cat_repo = CategoryRepository(db.connection)
    cats = {c.id: c.name for c in cat_repo.list_all()}
    cat_sante = [c.id for c in cat_repo.list_all() if c.name == "Médecin & Pharmacie"][0]

    # 1. HAMELIN FRUITS contient "AMELI" mais ne doit PAS être classé en Médecin & Pharmacie
    tx_hamelin = Transaction(
        account_id=1,
        date=date(2026, 11, 17),
        label_raw="PAIEMENT MOB 1711 CHATEAU SUR E — HAMELIN FRUITS CARTE 7146",
        amount=-12.50,
        type=TransactionType.DEBIT,
    )
    cat_id_hamelin = cat_service.categorize_transaction(tx_hamelin)
    assert cat_id_hamelin != cat_sante, "HAMELIN ne doit pas matcher la règle AMELI !"

    # 2. En revanche, un vrai libellé AMELI doit bien être reconnu
    tx_ameli = Transaction(
        account_id=1,
        date=date(2026, 11, 17),
        label_raw="VIR SEPA AMELI REMBOURSEMENT SOINS",
        amount=25.0,
        type=TransactionType.CREDIT,
    )
    cat_id_ameli = cat_service.categorize_transaction(tx_ameli)
    assert cat_id_ameli == cat_sante, "Un vrai libellé AMELI doit être catégorisé en Médecin & Pharmacie"

    db.close()

