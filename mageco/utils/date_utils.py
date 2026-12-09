"""Utilitaires de gestion des dates et calendriers."""
from __future__ import annotations

from datetime import date

FRENCH_MONTHS = [
    "",
    "Janvier",
    "Février",
    "Mars",
    "Avril",
    "Mai",
    "Juin",
    "Juillet",
    "Août",
    "Septembre",
    "Octobre",
    "Novembre",
    "Décembre",
]


def format_month_year(year: int, month: int) -> str:
    """Retourne 'Octobre 2026' pour year=2026, month=10."""
    if 1 <= month <= 12:
        return f"{FRENCH_MONTHS[month]} {year}"
    return f"{year}"


def format_date_fr(d: date) -> str:
    """Formate une date en JJ/MM/AAAA."""
    return d.strftime("%d/%m/%Y")


def shift_months(year: int, month: int, steps: int = 1) -> tuple[int, int]:
    """Décale une année/mois d'un nombre donné de mois (positif ou négatif)."""
    total = year * 12 + (month - 1) + steps
    return total // 12, (total % 12) + 1


def prev_month(year: int, month: int) -> tuple[int, int]:
    """Retourne l'année et le mois précédent (year, month - 1)."""
    return shift_months(year, month, -1)


def next_month(year: int, month: int) -> tuple[int, int]:
    """Retourne l'année et le mois suivant (year, month + 1)."""
    return shift_months(year, month, 1)

