"""Gestionnaire de catalogue d'icônes, d'importation Flaticon/Lordicon et de rendu Qt."""
from __future__ import annotations

import os
import re
import shutil
import unicodedata
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon, QImageReader, QPainter, QPixmap

from mageco.utils.paths import ensure_secure_dir, get_icons_dir
from mageco.utils.security import validate_xml_no_dtd

MAX_CUSTOM_ICON_BYTES = 2 * 1024 * 1024  # 2 Mo max par icône personnalisée


def ensure_icons_dir() -> Path:
    """Crée et retourne le dossier de stockage local des icônes personnalisées (`<projet>/data/icons/`)."""
    return ensure_secure_dir(get_icons_dir())


def strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


# =============================================================================
# Catalogue riche d'icônes colorées & 3D classées par univers financier
# =============================================================================
ICON_CATALOG: list[dict] = [
    # 🛒 Alimentation & Restauration
    {"icon": "🛒", "name": "Supermarché & Courses", "group": "Alimentation", "keywords": "caddie panier supermarche courses epicerie hypermarche auchan carrefour leclerc lidl intermarche"},
    {"icon": "🛍️", "name": "Sacs de courses & Shopping", "group": "Alimentation", "keywords": "courses provisions emplettes marché"},
    {"icon": "🥖", "name": "Boulangerie & Baguette", "group": "Alimentation", "keywords": "pain baguette boulangerie croissant patisserie viennoiserie petit pain"},
    {"icon": "🍽️", "name": "Restaurant & Repas", "group": "Alimentation", "keywords": "restaurant repas dejeuner diner brasserie bistrot couverts table"},
    {"icon": "🍕", "name": "Pizza & Pizzeria", "group": "Alimentation", "keywords": "pizza pizzeria fast food italien traiteur a emporter"},
    {"icon": "🍔", "name": "Fast-Food & Burger", "group": "Alimentation", "keywords": "burger fast food mcdonalds burger king kfc frites tacos kebab sandwich"},
    {"icon": "☕", "name": "Café & Petit-déjeuner", "group": "Alimentation", "keywords": "cafe pause salon de the espresso petit dejeuner starbucks"},
    {"icon": "🍎", "name": "Primeur & Fruits / Légumes", "group": "Alimentation", "keywords": "fruits legumes primeur maraicher pomme salade bio marche"},
    {"icon": "🥩", "name": "Boucherie & Viande", "group": "Alimentation", "keywords": "boucherie viande boucher charcuterie traiteur steack"},
    {"icon": "🐟", "name": "Poissonnerie & Produits de la mer", "group": "Alimentation", "keywords": "poisson poissonnerie crustaces fruits de mer saumon"},
    {"icon": "🍷", "name": "Caviste & Boissons", "group": "Alimentation", "keywords": "vin caviste biere alcool champagne boissons cave spiritueux nicolas"},
    {"icon": "🍰", "name": "Pâtisserie & Desserts", "group": "Alimentation", "keywords": "gateau patisserie dessert glace gourmandise anniversaire chocolat"},

    # 🚗 Transports & Véhicules
    {"icon": "🚗", "name": "Automobile & Véhicule", "group": "Transports", "keywords": "voiture auto vehicule trajet deplacement route voyage"},
    {"icon": "⛽", "name": "Carburant & Essence", "group": "Transports", "keywords": "carburant essence gasoil gazole diesel sp95 sp98 station service total bp esso shell"},
    {"icon": "⚡", "name": "Recharge Véhicule Électrique", "group": "Transports", "keywords": "borne electrique recharge tesla ionity superchargeur batterie kilowatt"},
    {"icon": "🚆", "name": "Train & SNCF", "group": "Transports", "keywords": "train sncf ter tgv ouigo billet voyage gare eurostar"},
    {"icon": "🚇", "name": "Métro & Tramway", "group": "Transports", "keywords": "metro tramway tram ratp transport urbain navigo abonnement pass"},
    {"icon": "🚌", "name": "Bus & Autocar", "group": "Transports", "keywords": "bus car autocar flixbus blablabus ligne reseau"},
    {"icon": "✈️", "name": "Avion & Vol", "group": "Transports", "keywords": "avion vol aeroport air france ryanair easyjet transavia voyage vacances"},
    {"icon": "🚲", "name": "Vélo & Mobilité douce", "group": "Transports", "keywords": "velo velov velib bicyclette cyclisme velotaf piste cyclable trottinette"},
    {"icon": "🛵", "name": "Moto & Deux-roues", "group": "Transports", "keywords": "moto scooter deux roues casque vespa motard"},
    {"icon": "🚕", "name": "Taxi & VTC", "group": "Transports", "keywords": "taxi vtc uber bolt chauffeur course deplacement"},
    {"icon": "🅿️", "name": "Parking & Stationnement", "group": "Transports", "keywords": "parking stationnement horodateur place payant indigo effia"},
    {"icon": "🛣️", "name": "Péage & Autoroute", "group": "Transports", "keywords": "peage autoroute telepeage vinci apnr sanef asf badge trajet"},
    {"icon": "🔧", "name": "Garage & Entretien Auto", "group": "Transports", "keywords": "garage entretien vidange pneu controle technique reparation norauto feu vert"},

    # 🏠 Logement & Énergie
    {"icon": "🏠", "name": "Maison & Loyer", "group": "Logement", "keywords": "maison loyer residence proprietaire credit immo logement habitation"},
    {"icon": "🔑", "name": "Clés, Loyer & Crédit immo", "group": "Logement", "keywords": "cle loyer credit immobilier pret bail locataire proprietaire"},
    {"icon": "🏢", "name": "Appartement & Charges", "group": "Logement", "keywords": "appartement charges copropriete syndic residence bail"},
    {"icon": "💡", "name": "Électricité & Lumière", "group": "Logement", "keywords": "electricite edf engie totalenergies facture energie kwh ampoule"},
    {"icon": "💧", "name": "Eau & Assainissement", "group": "Logement", "keywords": "eau veolia suez facture distribution assainissement compteur"},
    {"icon": "🔥", "name": "Gaz & Chauffage", "group": "Logement", "keywords": "gaz chauffage chaudiere poele granules fioul energie"},
    {"icon": "📡", "name": "Internet & Box Fibre", "group": "Logement", "keywords": "internet box fibre adsl wifi routeur orange sfr bouygues free"},
    {"icon": "📱", "name": "Téléphonie Mobile", "group": "Logement", "keywords": "mobile telephone forfait portable recharge 4g 5g smartphone"},
    {"icon": "🛋️", "name": "Ameublement & Décoration", "group": "Logement", "keywords": "meuble ikea deco canape table lit decoration leroy merlin conforama"},
    {"icon": "🔨", "name": "Bricolage & Travaux", "group": "Logement", "keywords": "bricolage travaux renovation castorama brico depot outillage peinture"},
    {"icon": "🧹", "name": "Entretien & Ménage", "group": "Logement", "keywords": "menage nettoyage produits d'entretien pressing blanchisserie propreté"},
    {"icon": "🛡️", "name": "Assurance Habitation", "group": "Logement", "keywords": "assurance habitation macif maif gmf mma allianz sinistre multirisque"},

    # 💊 Santé & Médical
    {"icon": "💊", "name": "Pharmacie & Médicaments", "group": "Santé", "keywords": "pharmacie medicament ordonnance soins comprime sirop paracetamol"},
    {"icon": "🩺", "name": "Médecin Généraliste & Spécialiste", "group": "Santé", "keywords": "medecin docteur consultation praticien cabinet sante visite"},
    {"icon": "🏥", "name": "Hôpital & Clinique", "group": "Santé", "keywords": "hopital clinique urgences hospitalisation radio scanner soins"},
    {"icon": "🦷", "name": "Dentiste & Soins dentaires", "group": "Santé", "keywords": "dentiste dent cari orthodontie detartrage couronne dentaire"},
    {"icon": "👓", "name": "Optique & Lunettes", "group": "Santé", "keywords": "opticien lunettes lentilles vue ophtalmo monture verres afflelou krys"},
    {"icon": "💉", "name": "Laboratoire & Analyses", "group": "Santé", "keywords": "laboratoire prise de sang analyse vaccin test biologie biopsie"},
    {"icon": "🧘", "name": "Bien-être & Spa", "group": "Santé", "keywords": "spa massage relaxation detente thermes sauna beaute bien etre"},
    {"icon": "🐕", "name": "Vétérinaire & Animaux", "group": "Santé", "keywords": "veterinaire animaux chien chat croquettes animalerie soins vaccin veto"},

    # 🎮 Loisirs, Culture & Sorties
    {"icon": "🎮", "name": "Jeux vidéo & Gaming", "group": "Loisirs", "keywords": "jeux video gaming playstation xbox nintendo steam console manette"},
    {"icon": "🎬", "name": "Cinéma & Séries", "group": "Loisirs", "keywords": "cinema film seance ugc pathe netflix canaltv prime series"},
    {"icon": "🍿", "name": "Streaming & Abonnements TV", "group": "Loisirs", "keywords": "streaming video netflix disney plus apple tv prime vod abonnement"},
    {"icon": "🎵", "name": "Musique & Concerts", "group": "Loisirs", "keywords": "musique spotify deezer concert festival spectacle ecouteurs disque vinyle"},
    {"icon": "📚", "name": "Livres, BD & Presse", "group": "Loisirs", "keywords": "livre fnac lecture roman bd presse journal magazine abonnement librairie"},
    {"icon": "🏨", "name": "Hôtel & Hébergement", "group": "Loisirs", "keywords": "hotel airbnb hebergement gite chambre reservation booking sejour"},
    {"icon": "🏋️", "name": "Sport & Fitness", "group": "Loisirs", "keywords": "sport salle de sport fitness musculation abonnement basic fit piscine club"},
    {"icon": "🎁", "name": "Cadeaux & Événements", "group": "Loisirs", "keywords": "cadeau noel anniversaire fete cadeau surprise carte cadeau"},
    {"icon": "🎭", "name": "Sorties culturelles & Spectacles", "group": "Loisirs", "keywords": "culture theatre musee exposition spectacle concert opera billet"},
    {"icon": "👕", "name": "Vêtements & Mode", "group": "Loisirs", "keywords": "vetements habits mode shopping chaussures zara hm zalando uniqlo"},
    {"icon": "💻", "name": "High-Tech & Électronique", "group": "Loisirs", "keywords": "high tech ordinateur pc informatique electronique apple ldlc fnac amazon"},
    {"icon": "🐾", "name": "Animaux de compagnie", "group": "Loisirs", "keywords": "animaux croquettes litiere accessoires harnais animalier"},

    # 💼 Revenus & Activité
    {"icon": "💼", "name": "Salaire & Revenus d'activité", "group": "Revenus", "keywords": "salaire paie remuneration virement employeur fiche de paie travail job"},
    {"icon": "💰", "name": "Prime & Bonus", "group": "Revenus", "keywords": "prime bonus 13eme mois gratification interessement participation"},
    {"icon": "📈", "name": "Dividendes & Placements", "group": "Revenus", "keywords": "dividendes coupons plus-value actions bourse retour sur investissement"},
    {"icon": "🏷️", "name": "Ventes entre particuliers", "group": "Revenus", "keywords": "vente leboncoin vinted ebay revente occasion cash"},
    {"icon": "💶", "name": "Aides & Allocations", "group": "Revenus", "keywords": "caf apl aide chomage pole emploi allocation rsa prestation"},
    {"icon": "🔄", "name": "Remboursements & Retours", "group": "Revenus", "keywords": "remboursement secu mutuelle retour colis sav compensation"},

    # 🏦 Banque, Finances & Épargne
    {"icon": "💳", "name": "Carte Bancaire", "group": "Finances", "keywords": "carte bleue cb mastercard visa paiement sans contact carte"},
    {"icon": "🏧", "name": "Distributeur & Retrait", "group": "Finances", "keywords": "distributeur retrait especes liquide dab gab cash billets"},
    {"icon": "🏦", "name": "Frais bancaires & Cotisations", "group": "Finances", "keywords": "banque frais bancaires agios tenue de compte cotisation commission virement"},
    {"icon": "🏛️", "name": "Impôts & Taxes", "group": "Finances", "keywords": "impots taxes tresor public finances publiques revenu taxe fonciere taxe d'habitation"},
    {"icon": "🐖", "name": "Épargne & Livrets", "group": "Finances", "keywords": "epargne tirelire livret a lddi lep pel virement epargne economie"},
    {"icon": "📊", "name": "Investissements & Crypto", "group": "Finances", "keywords": "bourse investissement actions crypto etf bitcoin trading compte titre"},
    {"icon": "🔒", "name": "Coffre & Sécurité", "group": "Finances", "keywords": "securite coffre protection contrat precaution"},
]


def search_icons(query: str = "", group_filter: str | None = None) -> list[dict]:
    """Recherche les icônes du catalogue par mot-clé et/ou groupe thématique."""
    norm_q = strip_accents(query.strip().lower())
    results: list[dict] = []

    for item in ICON_CATALOG:
        if group_filter and group_filter != "Toutes" and item["group"] != group_filter:
            continue

        if not norm_q:
            results.append(item)
            continue

        search_corpus = f"{item['name']} {item['keywords']} {item['group']}"
        norm_corpus = strip_accents(search_corpus.lower())

        # Correspondance exacte ou partielle de tous les termes
        terms = norm_q.split()
        if all(term in norm_corpus for term in terms):
            results.append(item)

    return results


def import_custom_icon(source_path: str) -> str:
    """
    Copie une icône personnalisée (SVG, PNG, GIF, WebP) dans le dossier du projet
    `data/icons/` et retourne son chemin absolu.
    """
    storage = ensure_icons_dir()
    src = Path(source_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Fichier d'icône introuvable : {source_path}")

    # Générer un nom propre
    suffix = src.suffix.lower()
    if suffix not in (".svg", ".png", ".gif", ".webp", ".jpg", ".jpeg"):
        raise ValueError(f"Format de fichier non pris en charge ({suffix}). Utilisez SVG, PNG, GIF ou WebP.")

    file_size = src.stat().st_size
    if file_size > MAX_CUSTOM_ICON_BYTES:
        raise ValueError(
            f"Fichier d'icône trop volumineux ({file_size / (1024 * 1024):.1f} Mo > 2 Mo max)."
        )
    if suffix == ".svg":
        raw_svg = src.read_bytes()
        validate_xml_no_dtd(raw_svg, context="SVG")
        lower_svg = raw_svg.lower()
        if b"<script" in lower_svg or b"javascript:" in lower_svg:
            raise ValueError("Fichier SVG refusé : balise de script interdite dans une icône.")
    else:
        reader = QImageReader(str(src))
        if not reader.canRead():
            raise ValueError(
                f"Fichier image invalide ou corrompu ({src.name}) : impossible de décoder l'image."
            )

    safe_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", src.stem)[:32]
    target_name = f"{safe_stem}{suffix}"
    target_path = storage / target_name

    # Si un fichier du même nom existe déjà, ajouter un suffixe numérique
    counter = 1
    while target_path.exists():
        target_path = storage / f"{safe_stem}_{counter}{suffix}"
        counter += 1

    shutil.copy2(src, target_path)
    return str(target_path)


def list_imported_icons() -> list[dict]:
    """Retourne la liste des icônes locales importées par l'utilisateur."""
    storage = ensure_icons_dir()
    icons: list[dict] = []
    valid_exts = {".svg", ".png", ".gif", ".webp", ".jpg", ".jpeg"}

    for p in storage.iterdir():
        if p.is_file() and p.suffix.lower() in valid_exts:
            icons.append({
                "icon": str(p),
                "name": p.stem.replace("_", " ").title(),
                "group": "Importées",
                "keywords": f"custom import personnalise {p.stem}",
                "is_file": True,
            })
    return icons


def get_category_qicon(icon_str: str | None, size: int = 24) -> QIcon | None:
    """
    Génère un objet QIcon à partir d'une chaîne icône :
    - Si c'est un chemin de fichier (SVG, PNG, GIF) -> charge directement le fichier.
    - Si c'est un émoji -> génère un QPixmap avec le texte émoji rendu proprement.
    - Si None ou vide -> retourne une icône par défaut.
    """
    if not icon_str:
        return None

    # 1. Vérifier si c'est un chemin de fichier existant
    if os.path.isabs(icon_str) or icon_str.startswith("~") or "." in icon_str:
        exp_path = os.path.expanduser(icon_str)
        if os.path.exists(exp_path):
            return QIcon(exp_path)

    # 2. Sinon, c'est un émoji textuel (ex: "🛒", "🚗")
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    font = QFont("Segoe UI Emoji", int(size * 0.72))
    painter.setFont(font)
    painter.drawText(0, 0, size, size, Qt.AlignmentFlag.AlignCenter, icon_str)
    painter.end()

    return QIcon(pixmap)
