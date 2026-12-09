"""Parseur CSV pour N26."""
from __future__ import annotations

from pathlib import Path

from mageco.providers.csv.base_csv import BaseCSVProvider


class N26CSVProvider(BaseCSVProvider):
    """
    Format standard N26 :
    Date,Payee,Account number,Transaction type,Payment reference,Amount (EUR),...
    Séparateur: , | Encodage: utf-8 | Format date: YYYY-MM-DD
    """

    SEPARATOR = ","
    ENCODING = "utf-8"
    DATE_FORMAT = "%Y-%m-%d"

    COL_DATE = "Date"
    COL_LABEL = "Payee"
    COL_AMOUNT = "Amount (EUR)"
    COL_REFERENCE = "Payment reference"

    @property
    def name(self) -> str:
        return "N26 CSV"

    def detect_format(self, source: Path) -> bool:
        try:
            with open(source, encoding="utf-8") as f:
                header = f.readline().lower()
                return "payee" in header and ("amount (eur)" in header or "amount" in header)
        except Exception:
            return False

    def _parse_row(self, row: dict, account):
        # Fallback pour le libellé si Payee est vide : utiliser Payment reference
        tx = super()._parse_row(row, account)
        if tx and not tx.label_raw.strip() and tx.reference:
            tx.label_raw = tx.reference
            tx.label_clean = tx.reference
        return tx

