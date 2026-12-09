"""Parseur CSV pour les exports de compte du Crédit Mutuel."""
from __future__ import annotations

from pathlib import Path

from mageco.providers.csv.base_csv import BaseCSVProvider


class CreditMutuelCSVProvider(BaseCSVProvider):
    """
    Format standard Crédit Mutuel :
    Date;Date de valeur;Débit;Crédit;Libellé;Solde
    Séparateur: ; | Encodage: iso-8859-15 | Décimales: virgule
    """

    SEPARATOR = ";"
    ENCODING = "iso-8859-15"
    DATE_FORMAT = "%d/%m/%Y"

    COL_DATE = "Date"
    COL_VALUE_DATE = "Date de valeur"
    COL_LABEL = "Libellé"
    COL_AMOUNT = None
    COL_DEBIT = "Débit"
    COL_CREDIT = "Crédit"

    @property
    def name(self) -> str:
        return "Crédit Mutuel CSV"

    def detect_format(self, source: Path) -> bool:
        for enc in ("iso-8859-15", "utf-8", "windows-1252"):
            try:
                with open(source, encoding=enc, errors="replace") as f:
                    header = f.readline().lower()
                    if (
                        ("débit" in header or "debit" in header)
                        and ("crédit" in header or "credit" in header)
                        and ("libellé" in header or "libelle" in header)
                        and ("référence" not in header and "reference" not in header)
                    ):
                        self.ENCODING = enc
                        return True
            except Exception:
                continue
        return False
