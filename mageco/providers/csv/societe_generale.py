"""Parseur CSV pour la Société Générale."""
from __future__ import annotations

from pathlib import Path

from mageco.providers.csv.base_csv import BaseCSVProvider


class SocieteGeneraleCSVProvider(BaseCSVProvider):
    """
    Format standard Société Générale :
    Date;Libellé;Montant;Devise (avec éventuelles lignes de titre au sommet)
    Séparateur: ; | Encodage: iso-8859-1 | Décimales: virgule
    """

    SEPARATOR = ";"
    ENCODING = "iso-8859-1"
    DATE_FORMAT = "%d/%m/%Y"

    COL_DATE = "Date"
    COL_LABEL = "Libellé"
    COL_AMOUNT = "Montant"

    @property
    def name(self) -> str:
        return "Société Générale CSV"

    def _detect_skip_rows(self, filepath: Path) -> int:
        enc = self.ENCODING or "utf-8"
        with open(filepath, encoding=enc, errors="replace") as f:
            for i, line in enumerate(f):
                line_lower = line.strip().lower()
                if line_lower.startswith("date") and "montant" in line_lower:
                    return i
                if i > 15:
                    break
        return 0

    def detect_format(self, source: Path) -> bool:
        for enc in ("iso-8859-1", "utf-8", "windows-1252"):
            try:
                with open(source, encoding=enc, errors="replace") as f:
                    for i, line in enumerate(f):
                        lower = line.strip().lower()
                        if lower.startswith("date") and "montant" in lower and ("libellé" in lower or "libelle" in lower):
                            self.ENCODING = enc
                            return True
                        if i > 15:
                            break
            except Exception:
                continue
        return False

    def import_transactions(self, source, account):
        filepath = Path(source)
        self.SKIP_ROWS = self._detect_skip_rows(filepath)
        return super().import_transactions(source, account)
