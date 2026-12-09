"""Fournisseurs d'import au format CSV."""

from mageco.providers.csv.base_csv import BaseCSVProvider
from mageco.providers.csv.ccf import CCFCSVProvider
from mageco.providers.csv.credit_mutuel import CreditMutuelCSVProvider
from mageco.providers.csv.generic import GenericCSVProvider
from mageco.providers.csv.n26 import N26CSVProvider
from mageco.providers.csv.societe_generale import SocieteGeneraleCSVProvider

__all__ = [
    "BaseCSVProvider",
    "CCFCSVProvider",
    "CreditMutuelCSVProvider",
    "GenericCSVProvider",
    "N26CSVProvider",
    "SocieteGeneraleCSVProvider",
]

