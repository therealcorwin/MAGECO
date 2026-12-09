"""Module des fournisseurs d'import bancaire pour MAGECO."""

from mageco.providers.base import AbstractProvider
from mageco.providers.csv import (
    BaseCSVProvider,
    CCFCSVProvider,
    CreditMutuelCSVProvider,
    GenericCSVProvider,
    N26CSVProvider,
    SocieteGeneraleCSVProvider,
)
from mageco.providers.ofx import OFXProvider

ALL_PROVIDERS = [
    CreditMutuelCSVProvider(),
    SocieteGeneraleCSVProvider(),
    CCFCSVProvider(),
    N26CSVProvider(),
    OFXProvider(),
    GenericCSVProvider(),
]


def detect_provider(file_path) -> AbstractProvider | None:
    """Tente de détecter automatiquement le format bancaire d'un fichier."""
    from pathlib import Path

    p = Path(file_path)
    for provider in ALL_PROVIDERS:
        # On ne teste pas GenericCSVProvider en premier car il matcherait n'importe quel .csv
        if isinstance(provider, GenericCSVProvider):
            continue
        if provider.detect_format(p):
            return provider
    return GenericCSVProvider()


__all__ = [
    "ALL_PROVIDERS",
    "AbstractProvider",
    "BaseCSVProvider",
    "CCFCSVProvider",
    "CreditMutuelCSVProvider",
    "GenericCSVProvider",
    "N26CSVProvider",
    "OFXProvider",
    "SocieteGeneraleCSVProvider",
    "detect_provider",
]

