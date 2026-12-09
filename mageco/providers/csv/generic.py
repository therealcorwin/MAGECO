"""Parseur CSV générique et configurable pour toute autre banque."""
from __future__ import annotations

from pathlib import Path

from mageco.providers.csv.base_csv import BaseCSVProvider


class GenericCSVProvider(BaseCSVProvider):
    """
    Parseur CSV dont les paramètres peuvent être personnalisés
    depuis l'interface utilisateur ou via programmation.
    """

    def __init__(
        self,
        separator: str = ";",
        date_format: str = "%d/%m/%Y",
        col_date: str | int = "Date",
        col_label: str | int = "Libellé",
        col_amount: str | int | None = "Montant",
        col_debit: str | int | None = None,
        col_credit: str | int | None = None,
        col_value_date: str | int | None = None,
        encoding: str | None = None,
        skip_rows: int = 0,
    ):
        self.SEPARATOR = separator
        self.DATE_FORMAT = date_format
        self.COL_DATE = col_date
        self.COL_LABEL = col_label
        self.COL_AMOUNT = col_amount
        self.COL_DEBIT = col_debit
        self.COL_CREDIT = col_credit
        self.COL_VALUE_DATE = col_value_date
        self.ENCODING = encoding
        self.SKIP_ROWS = skip_rows

    @property
    def name(self) -> str:
        return "CSV Générique"

    def detect_format(self, source: Path) -> bool:
        return source.suffix.lower() == ".csv"

