"""Service de catégorisation intelligente des opérations bancaires."""
from __future__ import annotations

import difflib
import functools
import re
import sqlite3
import unicodedata

from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.payee_repo import PayeeRepository
from mageco.models.category import Category, CategoryRule, MatchType
from mageco.models.transaction import Transaction
from mageco.utils.security import validate_regex_pattern


@functools.lru_cache(maxsize=512)
def _compile_word_boundary_pattern(norm_pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Z0-9]){re.escape(norm_pattern)}(?![A-Z0-9])")


@functools.lru_cache(maxsize=256)
def _compile_safe_user_regex(pattern: str) -> re.Pattern[str]:
    validate_regex_pattern(pattern)
    return re.compile(pattern, re.IGNORECASE)


BLACKLIST_NOISE_WORDS = {
    "PAIEMENT", "PAIEMENTS", "CARTE", "CARTES", "CB", "MOB", "PSC", "VAD", "DAB", "GAB",
    "RETRAIT", "RETRAITS", "VIREMENT", "VIREMENTS", "VIR", "PRELEVEMENT", "PRELEVEMENTS",
    "PRLV", "SEPA", "COTISATION", "COTIS", "CHEQUE", "CHEQUES", "COMMISSION", "COMMISSIONS",
    "FRAIS", "FACTURE", "REF", "REFERENCE", "ECHEANCE", "COMMANDE", "SUR", "POUR", "AVEC",
    "DANS", "PAR", "DE", "DU", "DES", "LE", "LA", "LES", "AU", "AUX", "EN", "ET", "FR", "FRANCE",
    # Passerelles de paiement / Intermédiaires
    "PAYPAL", "SUMUP", "STRIPE", "PAYPL",
    # Places financières / Pays / Villes récurrentes dans les en-têtes bancaires
    "LUXEMBOURG", "PARIS", "BORDEAUX", "LYON", "MARSEILLE", "LILLE", "TOULOUSE", "NICE",
    "NANTES", "STRASBOURG", "MONTPELLIER", "RENNES", "IRELAND", "IRLANDE", "DUBLIN",
    "LONDON", "LONDRES", "CYPRUS", "CHYPRE", "NICOSIA",
}


def strip_accents(text: str) -> str:
    """Supprime les accents d'une chaîne de caractères (ex: ÉNERGIE -> ENERGIE)."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def normalize_apostrophes(text: str) -> str:
    """Normalise les variantes d'apostrophes (’, `, ´) vers l'apostrophe standard '."""
    return text.replace("’", "'").replace("`", "'").replace("´", "'")


def extract_clean_merchant(label: str) -> str:
    """
    Extrait avec précision le nom du commerçant/bénéficiaire depuis un libellé bancaire :
    1. Si le libellé contient un séparateur tiret cadratin ou entouré d'espaces (' — ', ' – ', ' - ')
       séparant le préfixe bancaire/lieu du marchand, extrait spécifiquement la portion marchand.
       Ex: 'PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146' -> 'AU P'TIT PAIN'
       Ex: '2  PAIEMENTS 1611 LUXEMBOURG — PAYPAL *GOOGLE P CARTE 7146' -> 'GOOGLE P'
    2. Nettoie les passerelles d'encaissement ('PAYPAL *', 'SUMUP *', 'STRIPE *', 'SP ')
    3. Nettoie les métadonnées de carte résiduelles ('CARTE 7146', 'CARTE ****1234')
    4. Supprime les préfixes de paiement (PAIEMENT CB, MOB, PSC, PRLV, VIR...)
    5. Supprime les codes dates (DDMM) ou terminaux isolés
    """
    if not label:
        return ""
    raw = normalize_apostrophes(label.strip())

    # 1. Séparateur tiret cadratin ou tiret entouré d'espaces
    # Ex: 'PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146'
    # Ex: '2  PAIEMENTS 1611 LUXEMBOURG — PAYPAL *GOOGLE P CARTE 7146'
    sep_match = re.search(r"[\s—–-]+[—–][\s—–-]+|\s+—\s+|\s+–\s+|\s+-\s+", raw)
    if sep_match:
        parts = re.split(r"[\s—–-]+[—–][\s—–-]+|\s+—\s+|\s+–\s+|\s+-\s+", raw, maxsplit=1)
        if len(parts) == 2:
            left, right = parts[0].strip(), parts[1].strip()
            if re.search(r"\b(PAIEMENT|PAIEMENTS|RETRAIT|RETRAITS|VIR|PRLV|ACHAT|ACHATS|PRELEVEMENT|PRELEVEMENTS|VIREMENT|VIREMENTS|CARTE|CB)\b", left, re.IGNORECASE):
                candidate = right
                candidate = re.sub(r"\bCARTE\s+[\dX\*]+\b.*$", "", candidate, flags=re.IGNORECASE)
                candidate = re.sub(r"^(PAYPAL\s*\*|SUMUP\s*\*|STRIPE\s*\*|SP\s*\*|SP\s+)", "", candidate, flags=re.IGNORECASE)
                candidate = re.sub(r"\b\d{4,}\b", "", candidate)
                candidate = candidate.strip(" -—–*")
                if len(candidate) >= 3 and candidate.upper() not in BLACKLIST_NOISE_WORDS:
                    return candidate

    text = raw
    text = re.sub(r"\bCARTE\s+[\dX\*]+\s*$", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        r"^\s*(PAIEMENT\s+(PAR\s+)?(CARTE|CB|MOB|PSC|VAD)|PAIEMENT|RETRAIT\s+(DAB|GAB|DISTRIBUTEUR)|RETRAIT|PRELEVEMENT\s+SEPA|PRELEVEMENT|PRLV\s+SEPA|PRLV|VIREMENT\s+SEPA|VIREMENT\s+(DE\s+|EN\s+VOTRE\s+FAVEUR\s+)?|VIR\s+SEPA|VIR|COTISATION\s+(MENSUELLE\s+)?(CARTE)?|COTIS\s+CARTE|COTISATION|COTIS|CHEQUE|CB\b)\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    # Nettoyage des passerelles en début de libellé résiduel (ex: "SP JISOO STORE", "PAYPAL *GITHUB")
    text = re.sub(r"^\s*(PAYPAL\s*\*|SUMUP\s*\*|STRIPE\s*\*|SP\s*\*|SP\s+)", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bCB\s*\*\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b\d{2}[/.\-]\d{2}([/.\-]\d{2,4})?\b", " ", text)
    text = re.sub(r"\b\d{5}\b", " ", text)
    text = re.sub(r"\b\d{4}\b", " ", text)
    text = re.sub(r"\b\d{1,2}H\d{2}\b", " ", text)
    text = re.sub(r"[X\*]+\d{2,4}", " ", text)
    text = re.sub(r"\b(FACTURE|REF|ECHEANCE|COMMANDE|CARTE)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[^\w\s\-\'*]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -—–*")
    return text


def are_merchants_similar(m1: str, m2: str) -> bool:
    """Compare deux noms de marchands pour déterminer s'ils représentent la même entité."""
    if not m1 or not m2:
        return False
    n1 = strip_accents(normalize_apostrophes(m1).upper()).strip()
    n2 = strip_accents(normalize_apostrophes(m2).upper()).strip()
    # Nettoyage des passerelles résiduelles
    n1 = re.sub(r"^(PAYPAL\s*\*|SUMUP\s*\*|STRIPE\s*\*|SP\s*\*|SP\s+)", "", n1, flags=re.IGNORECASE).strip()
    n2 = re.sub(r"^(PAYPAL\s*\*|SUMUP\s*\*|STRIPE\s*\*|SP\s*\*|SP\s+)", "", n2, flags=re.IGNORECASE).strip()
    if n1 in BLACKLIST_NOISE_WORDS or n2 in BLACKLIST_NOISE_WORDS:
        return False
    if len(n1) < 3 or len(n2) < 3:
        return False
    if n1 == n2:
        return True
    if n1 in n2 or n2 in n1:
        shorter = min(len(n1), len(n2))
        longer = max(len(n1), len(n2))
        if shorter >= 4 and shorter / longer >= 0.6:
            return True
    ratio = difflib.SequenceMatcher(None, n1, n2).ratio()
    return ratio >= 0.85


def clean_bank_label(label: str) -> str:
    """Nettoie le libellé bancaire en extrayant le commerçant."""
    return extract_clean_merchant(label)


class CategorizationService:
    """
    Moteur de catégorisation :
    1. Évalue les règles configurées (CONTAINS, EXACT, REGEX) avec priorité.
    2. Insensible aux accents et à la casse.
    3. Débruitage des libellés bancaires et mémoire par bénéficiaire.
    4. Moteur probabiliste / similarité floue pour les marchands tronqués.
    5. Apprentissage automatique : mémorise les associations manuelles répétées.
    """

    LEARNING_THRESHOLD = 2  # Nombre d'associations manuelles avant création automatique d'une règle
    BLACKLIST_NOISE_WORDS = BLACKLIST_NOISE_WORDS

    extract_clean_merchant = staticmethod(extract_clean_merchant)
    are_merchants_similar = staticmethod(are_merchants_similar)
    clean_bank_label = staticmethod(clean_bank_label)

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.category_repo = CategoryRepository(conn)
        self.payee_repo = PayeeRepository(conn)

    def load_default_rules(self) -> int:
        """Charge les règles par défaut (France) dans la base."""
        from mageco.services.default_rules import load_default_category_rules

        return load_default_category_rules(self.conn)

    @staticmethod
    def _normalize_label_variants(
        label_raw: str, label_clean: str = ""
    ) -> tuple[str, str, str, str, str, str]:
        """Prépare les variantes normalisées (brut, nettoyé, marchand extrait) d'un libellé."""
        raw_u = (label_raw or "").upper()
        norm_raw = strip_accents(raw_u)
        clean_u = (label_clean or "").upper()
        norm_clean = strip_accents(clean_u) if clean_u else ""
        cleaned_marchand = clean_bank_label(raw_u)
        norm_cleaned = strip_accents(cleaned_marchand) if cleaned_marchand else ""
        return raw_u, norm_raw, clean_u, norm_clean, cleaned_marchand, norm_cleaned

    @staticmethod
    def _prepare_rules(
        rules: list[CategoryRule], *, filter_noise: bool = False
    ) -> list[tuple[CategoryRule, str, str]]:
        """Pré-calcule les motifs majuscules et sans accents pour les règles actives."""
        prepared: list[tuple[CategoryRule, str, str]] = []
        for rule in rules:
            pat = rule.pattern.upper()
            norm_pat = strip_accents(pat)
            if filter_noise and (pat in BLACKLIST_NOISE_WORDS or norm_pat in BLACKLIST_NOISE_WORDS):
                continue
            prepared.append((rule, pat, norm_pat))
        return prepared

    @staticmethod
    def _find_best_fuzzy_rule(
        norm_cleaned: str,
        prepared_rules: list[tuple[CategoryRule, str, str]],
    ) -> tuple[CategoryRule, float] | None:
        """Recherche la meilleure règle CONTAINS par similarité floue (>= 0.85) sur le marchand."""
        if not norm_cleaned or len(norm_cleaned) < 4 or norm_cleaned in BLACKLIST_NOISE_WORDS:
            return None
        best_rule: CategoryRule | None = None
        best_ratio = 0.0
        for rule, _pat, norm_pat in prepared_rules:
            if rule.match_type != MatchType.CONTAINS or len(norm_pat) < 4:
                continue
            if norm_pat in BLACKLIST_NOISE_WORDS:
                continue
            ratio = difflib.SequenceMatcher(None, norm_pat, norm_cleaned).ratio()
            if ratio > best_ratio and ratio >= 0.85:
                best_ratio = ratio
                best_rule = rule
        if best_rule is None:
            return None
        return best_rule, round(best_ratio, 2)

    def _matches_any_variant(
        self,
        variants: tuple[str, str, str, str, str, str],
        pat: str,
        norm_pat: str,
        match_type: MatchType,
    ) -> bool:
        label_raw, norm_raw, label_clean, norm_clean, cleaned_marchand, norm_cleaned = variants
        return bool(
            self._matches_prebuilt(label_raw, norm_raw, pat, norm_pat, match_type)
            or (label_clean and self._matches_prebuilt(label_clean, norm_clean, pat, norm_pat, match_type))
            or (norm_cleaned and self._matches_prebuilt(cleaned_marchand, norm_cleaned, pat, norm_pat, match_type))
        )

    def predict_category_with_details(
        self, tx: Transaction, rules: list[CategoryRule] | None = None
    ) -> tuple[int | None, float, str]:
        """
        Détermine la catégorie d'une transaction avec indice de confiance et explication :
        - Bénéficiaire mémorisé : confiance 0.99
        - Règle déterministe (CONTAINS / EXACT / REGEX) avec priorité : confiance 1.00
        - Règle déterministe sur le marchand débruité : confiance 0.95
        - Similarité floue (Fuzzy matching) : confiance >= 0.85
        """
        if rules is None:
            rules = self.category_repo.list_rules(only_active=True)

        # 1. Vérification bénéficiaire mémorisé (Payee)
        if tx.payee_id:
            payee = self.payee_repo.get_by_id(tx.payee_id)
            if payee and payee.default_category_id:
                return (payee.default_category_id, 0.99, f"Bénéficiaire mémorisé : {payee.name}")

        variants = self._normalize_label_variants(tx.label_raw, tx.label_clean or "")
        prepared = self._prepare_rules(rules)

        # 2. Évaluation des règles par ordre de priorité
        for rule, pat, norm_pat in prepared:
            if self._matches_any_variant(variants, pat, norm_pat, rule.match_type):
                return (rule.category_id, 1.0, f"Règle : {rule.pattern}")

        # 3. Recherche floue (Fuzzy matching) sur marchand débruité
        fuzzy = self._find_best_fuzzy_rule(variants[5], prepared)
        if fuzzy is not None:
            best_rule, best_ratio = fuzzy
            return (
                best_rule.category_id,
                best_ratio,
                f"Similarité ({int(best_ratio * 100)}%) : {best_rule.pattern}",
            )

        return (None, 0.0, "Non catégorisé")

    def categorize_transaction(
        self, tx: Transaction, rules: list[CategoryRule] | None = None
    ) -> int | None:
        """Détermine la catégorie d'une transaction d'après les règles actives et bénéficiaires."""
        cat_id, _, _ = self.predict_category_with_details(tx, rules)
        return cat_id

    def auto_categorize_uncategorized(self, account_id: int | None = None) -> int:
        """Catégorise toutes les opérations en attente dans la base de données (en batch rapide)."""
        from mageco.db.repositories.transaction_repo import TransactionRepository

        tx_repo = TransactionRepository(self.conn)
        uncategorized = tx_repo.find_uncategorized(account_id=account_id)
        if not uncategorized:
            return 0

        rules = self.category_repo.list_rules(only_active=True)
        if not rules:
            return 0

        prepared_rules = self._prepare_rules(rules, filter_noise=True)
        payee_cat_map = {
            int(r["id"]): int(r["default_category_id"])
            for r in self.conn.execute(
                "SELECT id, default_category_id FROM payees WHERE default_category_id IS NOT NULL"
            ).fetchall()
        }
        updates: list[tuple[int, int]] = []

        for tx in uncategorized:
            if tx.id is None:
                continue

            if tx.payee_id and tx.payee_id in payee_cat_map:
                updates.append((payee_cat_map[tx.payee_id], tx.id))
                continue

            variants = self._normalize_label_variants(tx.label_raw, tx.label_clean or "")
            matched_cat_id: int | None = None
            for rule, pat, norm_pat in prepared_rules:
                if self._matches_any_variant(variants, pat, norm_pat, rule.match_type):
                    matched_cat_id = rule.category_id
                    break

            if matched_cat_id is None:
                fuzzy = self._find_best_fuzzy_rule(variants[5], prepared_rules)
                if fuzzy is not None:
                    matched_cat_id = fuzzy[0].category_id

            if matched_cat_id is not None:
                updates.append((matched_cat_id, tx.id))

        if updates:
            self.conn.executemany(
                "UPDATE transactions SET category_id = ? WHERE id = ?",
                updates,
            )
            self.conn.commit()

        return len(updates)

    def learn_from_manual_assignment(self, label_raw: str, category_id: int) -> CategoryRule | None:
        """
        Analyse l'assignation manuelle d'une catégorie.
        Si ce motif a été catégorisé plusieurs fois vers la même catégorie,
        crée automatiquement une règle pour les futures transactions.
        """
        pattern = self._extract_stable_keyword(label_raw)
        if not pattern or len(pattern) < 3:
            return None
        norm_p = strip_accents(pattern).upper()
        if pattern in BLACKLIST_NOISE_WORDS or norm_p in BLACKLIST_NOISE_WORDS:
            return None
        if not re.search(r"[A-Z]", norm_p):
            return None

        # Compte le nombre d'occurrences de ce motif ayant cette catégorie
        row = self.conn.execute(
            """SELECT COUNT(*) as count FROM transactions
               WHERE label_raw LIKE ? AND category_id = ?""",
            (f"%{pattern}%", category_id),
        ).fetchone()

        count = row["count"] if row else 0

        if count >= self.LEARNING_THRESHOLD:
            # Vérifier si la règle existe déjà
            existing = self.conn.execute(
                "SELECT id FROM category_rules WHERE pattern = ? AND category_id = ?",
                (pattern, category_id),
            ).fetchone()

            if not existing:
                new_rule = CategoryRule(
                    category_id=category_id,
                    pattern=pattern,
                    match_type=MatchType.CONTAINS,
                    priority=5,
                    is_active=True,
                )
                self.category_repo.add_rule(new_rule)
                return new_rule

        return None

    @staticmethod
    def _matches_prebuilt(
        text: str, norm_text: str, pattern: str, norm_pattern: str, match_type: MatchType
    ) -> bool:
        if norm_pattern in BLACKLIST_NOISE_WORDS or pattern in BLACKLIST_NOISE_WORDS:
            return False
        if len(norm_pattern) < 2:
            return False

        if match_type == MatchType.CONTAINS:
            return bool(_compile_word_boundary_pattern(norm_pattern).search(norm_text))
        elif match_type == MatchType.EXACT:
            return norm_pattern == norm_text
        elif match_type == MatchType.REGEX:
            try:
                safe_text = text[:1000]
                safe_norm = norm_text[:1000]
                if _compile_safe_user_regex(pattern).search(safe_text):
                    return True
                return bool(_compile_safe_user_regex(norm_pattern).search(safe_norm))
            except (re.error, ValueError):
                return False
        return False

    @staticmethod
    def extract_stable_keyword(label: str) -> str:
        """Extrait la partie signifiante d'un libellé (retire les dates, CB, références, bruit)."""
        cleaned = extract_clean_merchant(label)
        if not cleaned or len(cleaned) < 3:
            return ""
        norm = strip_accents(cleaned.upper()).strip()
        norm = re.sub(r"^(PAYPAL\s*\*|SUMUP\s*\*|STRIPE\s*\*|SP\s*\*|SP\s+)", "", norm, flags=re.IGNORECASE).strip()
        if len(norm) < 3 or norm in BLACKLIST_NOISE_WORDS or cleaned.upper() in BLACKLIST_NOISE_WORDS:
            return ""
        if not re.search(r"[A-Z]", norm):
            return ""
        return norm

    _extract_stable_keyword = extract_stable_keyword

    def simulate_label(self, label: str) -> dict:
        """
        Simule la catégorisation d'un libellé et retourne le détail complet :
        - primary_rule: la règle gagnante (ou None)
        - primary_category: la catégorie attribuée (ou None)
        - confidence: score de confiance (0.0 à 1.0)
        - explanation: explication du choix
        - cleaned_merchant: marchand extrait après nettoyage
        - all_matches: liste des règles qui matchent [(rule, category, reason)]
        """
        if not label or not label.strip():
            return {
                "primary_rule": None,
                "primary_category": None,
                "confidence": 0.0,
                "explanation": "Libellé vide",
                "cleaned_merchant": "",
                "all_matches": [],
            }

        label_raw, norm_raw, _, _, cleaned_marchand, norm_cleaned = self._normalize_label_variants(
            label.strip()
        )
        rules = self.category_repo.list_rules(only_active=True)
        prepared = self._prepare_rules(rules)
        categories = {c.id: c for c in self.category_repo.list_all()}

        matches: list[tuple[CategoryRule, Category, str]] = []
        for rule, pat, norm_pat in prepared:
            reason = ""
            if self._matches_prebuilt(label_raw, norm_raw, pat, norm_pat, rule.match_type):
                reason = f"Correspondance directe sur libellé ({rule.match_type.value})"
            elif norm_cleaned and self._matches_prebuilt(
                cleaned_marchand, norm_cleaned, pat, norm_pat, rule.match_type
            ):
                reason = f"Correspondance sur marchand extrait '{cleaned_marchand}' ({rule.match_type.value})"
            if reason:
                cat = categories.get(rule.category_id)
                if cat:
                    matches.append((rule, cat, reason))

        if matches:
            primary_rule, primary_cat, primary_reason = matches[0]
            return {
                "primary_rule": primary_rule,
                "primary_category": primary_cat,
                "confidence": 1.0,
                "explanation": primary_reason,
                "cleaned_merchant": cleaned_marchand,
                "all_matches": matches,
            }

        fuzzy = self._find_best_fuzzy_rule(norm_cleaned, prepared)
        if fuzzy is not None:
            f_rule, f_ratio = fuzzy
            f_cat = categories.get(f_rule.category_id)
            if f_cat is not None:
                return {
                    "primary_rule": f_rule,
                    "primary_category": f_cat,
                    "confidence": f_ratio,
                    "explanation": f"Similarité floue à {int(f_ratio * 100)}% avec '{f_rule.pattern}'",
                    "cleaned_merchant": cleaned_marchand,
                    "all_matches": [(f_rule, f_cat, f"Similarité floue ({int(f_ratio * 100)}%)")],
                }

        return {
            "primary_rule": None,
            "primary_category": None,
            "confidence": 0.0,
            "explanation": "Aucune règle ne correspond à ce libellé",
            "cleaned_merchant": cleaned_marchand,
            "all_matches": [],
        }


