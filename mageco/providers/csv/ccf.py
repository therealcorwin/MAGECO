"""Parseur CSV pour le CCF (ex-HSBC France)."""
from __future__ import annotations

from pathlib import Path

from mageco.providers.csv.base_csv import BaseCSVProvider


class CCFCSVProvider(BaseCSVProvider):
    """
    Format standard CCF (ex-HSBC France) :
    Date;Date de valeur;Libellé;Référence;Débit;Crédit;Solde
    Séparateur: ; | Encodage: utf-8 / windows-1252 | Décimales: virgule
    """

    SEPARATOR = ";"
    DATE_FORMAT = "%d/%m/%Y"

    COL_DATE = "Date"
    COL_VALUE_DATE = "Date de valeur"
    COL_LABEL = "Libellé"
    COL_DEBIT = "Débit"
    COL_CREDIT = "Crédit"
    COL_REFERENCE = "Référence"

    @property
    def name(self) -> str:
        return "CCF CSV"

    def detect_format(self, source: Path) -> bool:
        for enc in ("utf-8", "windows-1252", "iso-8859-15"):
            try:
                with open(source, encoding=enc) as f:
                    header = f.readline().lower()
                    if ("ccf" in header or "hsbc" in header) or (
                        "référence" in header and ("débit" in header or "debit" in header)
                    ):
                        self.ENCODING = enc
                        return True
            except UnicodeDecodeError:
                continue
            except Exception:
                break
        return False

