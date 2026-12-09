"""Utilitaires de formatage monétaire et gestion du Mode Discret (Privacy Mode)."""
from __future__ import annotations

_PRIVACY_MODE: bool = False

CURRENCY_SYMBOLS: dict[str, str] = {
    "EUR": "€",
    "USD": "$",
    "GBP": "£",
    "CHF": "CHF",
    "CAD": "CA$",
    "JPY": "¥",
}


def set_privacy_mode(enabled: bool) -> None:
    """Active ou désactive le masquage des montants sensibles dans toute l'application."""
    global _PRIVACY_MODE
    _PRIVACY_MODE = bool(enabled)


def is_privacy_mode() -> bool:
    """Retourne True si le Mode Discret est actif."""
    return _PRIVACY_MODE


def toggle_privacy_mode() -> bool:
    """Inverse l'état du Mode Discret et retourne le nouvel état."""
    global _PRIVACY_MODE
    _PRIVACY_MODE = not _PRIVACY_MODE
    return _PRIVACY_MODE


def format_amount(amount: float, currency: str = "EUR", force_visible: bool = False) -> str:
    """Formate un montant selon les conventions françaises (espace séparateur, virgule décimale)."""
    symbol = CURRENCY_SYMBOLS.get(currency, currency)
    if _PRIVACY_MODE and not force_visible:
        return f"•••• {symbol}"
    formatted = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    return f"{formatted} {symbol}".replace("-", "- ")
