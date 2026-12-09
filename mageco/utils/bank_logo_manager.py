"""Gestionnaire de logos et d'icônes bancaires pour MAGECO.
Permet d'associer automatiquement chaque compte à l'icône officielle de sa banque
(Crédit Mutuel, Société Générale, CCF, N26, BNP Paribas, BoursoBank, etc.).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap

_BANK_KEYWORD_MAP: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("credit_mutuel", ("credit mutuel", "mutuel", "arkea")),
    ("societe_generale", ("societe generale", "generale", "socgen", "sg")),
    ("ccf", ("ccf", "credit commercial")),
    ("n26", ("n26",)),
    ("bnp_paribas", ("bnp", "paribas")),
    ("boursorama", ("boursorama", "bourso")),
    ("credit_agricole", ("credit agricole", "agricole")),
    ("caisse_epargne", ("caisse d epargne", "caisse epargne", "ecureuil")),
    ("la_banque_postale", ("banque postale", "postale", "la poste")),
    ("lcl", ("lcl", "credit lyonnais")),
    ("cic", ("cic",)),
    ("revolut", ("revolut",)),
    ("fortuneo", ("fortuneo",)),
    ("banque_populaire", ("banque populaire", "populaire")),
    ("trade_republic", ("trade republic",)),
)


def _normalize(text: str | None) -> str:
    """Normalise une chaîne (minuscules, sans accents, espaces condensés)."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    cleaned = no_accents.lower().replace("-", " ").replace("'", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


class BankLogoManager:
    """Fournit les icônes vectorielles et pixmaps des banques avec mise en cache."""

    _icons_cache: dict[str, QIcon] = {}
    _banks_dir: Path | None = None

    @classmethod
    def _get_banks_dir(cls) -> Path:
        if cls._banks_dir is None:
            cls._banks_dir = Path(__file__).resolve().parent.parent / "resources" / "banks"
        return cls._banks_dir

    @classmethod
    def get_bank_logo_path(cls, bank_name: str | None) -> Path:
        """Retourne le chemin du logo officiel (.png ou .svg) correspondant au nom de la banque."""
        banks_dir = cls._get_banks_dir()
        norm = _normalize(bank_name)

        bank_key = "generic_bank"
        for key, keywords in _BANK_KEYWORD_MAP:
            if any(k in norm for k in keywords):
                bank_key = key
                break

        # Préférer le logo officiel PNG haute définition, puis SVG, puis fallback générique
        for ext in (".png", ".svg"):
            target_file = banks_dir / f"{bank_key}{ext}"
            if target_file.exists():
                return target_file
        return banks_dir / "generic_bank.svg"

    @classmethod
    def get_bank_icon(cls, bank_name: str | None, size: int = 24) -> QIcon:
        """Retourne un QIcon pour la banque demandée (avec cache)."""
        norm_key = f"{_normalize(bank_name)}_{size}"
        if norm_key in cls._icons_cache:
            return cls._icons_cache[norm_key]

        logo_path = cls.get_bank_logo_path(bank_name)
        if logo_path.exists():
            icon = QIcon(str(logo_path))
        else:
            icon = QIcon()

        cls._icons_cache[norm_key] = icon
        return icon

    @classmethod
    def get_bank_pixmap(cls, bank_name: str | None, size: int = 24) -> QPixmap:
        """Retourne un QPixmap de taille définie."""
        icon = cls.get_bank_icon(bank_name, size)
        return icon.pixmap(QSize(size, size))
