"""Classe de base pour tous les parseurs CSV de relevés bancaires."""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from collections.abc import Sequence

import chardet

from mageco.models.account import Account
from mageco.models.transaction import Transaction, TransactionType
from mageco.providers.base import AbstractProvider
from mageco.utils.security import check_import_file_size, validate_finite_amount


def detect_csv_encoding(filepath: Path, sample_bytes: int = 65536) -> str:
    """
    Détecte de façon fiable l'encodage d'un relevé CSV via chardet 7+ :
    - Restreint aux encodages web/modernes (`EncodingEra.MODERN_WEB`) pour éviter les faux positifs hérités.
    - Promeut automatiquement vers les sur-ensembles (`prefer_superset=True`, ex. ISO-8859-1 -> Windows-1252 pour '€').
    - Rejette explicitement les fichiers binaires (PDF, ZIP/XLSX, images) détectés via `mime_type`.
    """
    with open(filepath, "rb") as f:
        raw = f.read(sample_bytes)
    if not raw:
        return "utf-8"

    detected = chardet.detect(
        raw,
        encoding_era=chardet.EncodingEra.MODERN_WEB,
        prefer_superset=True,
    )
    enc = detected.get("encoding")
    if not enc:
        mime_type = detected.get("mime_type")
        if mime_type and not str(mime_type).startswith("text/"):
            raise ValueError(
                f"Le fichier '{filepath.name}' n'est pas un fichier CSV texte valide (format détecté : {mime_type})."
            )
        return "utf-8"
    return enc


def parse_localized_amount(value: str) -> float:
    """
    Parse de façon fiable un montant monétaire européen ('1.234,56', '-45,20')
    ou international ('-1,234.56', '25.00') sans inverser séparateurs de milliers et décimales.
    """
    if not value or not value.strip():
        return 0.0
    cleaned = (
        value.strip()
        .replace(" ", "")
        .replace("\u00a0", "")
        .replace("\u202f", "")
        .replace("\xa0", "")
        .replace('"', "")
        .replace("'", "")
    )
    cleaned = re.sub(r"[A-Za-z€$£¥CHF]+", "", cleaned).strip()
    if not cleaned or cleaned in ("+", "-"):
        return 0.0

    has_comma = "," in cleaned
    has_dot = "." in cleaned
    if has_comma and has_dot:
        # Le dernier séparateur rencontré est le séparateur décimal
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif has_comma:
        # Si plusieurs virgules (ex: 1,234,567), ce sont des milliers ; sinon virgule décimale
        if cleaned.count(",") > 1:
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    elif has_dot and cleaned.count(".") > 1:
        cleaned = cleaned.replace(".", "")

    return validate_finite_amount(float(cleaned))


class BaseCSVProvider(AbstractProvider):
    """Parseur CSV adaptable pour les spécificités des différentes banques."""

    SEPARATOR: str = ";"
    ENCODING: str | None = None
    DATE_FORMAT: str = "%d/%m/%Y"
    SKIP_ROWS: int = 0

    COL_DATE: str | int = "date"
    COL_LABEL: str | int = "label"
    COL_AMOUNT: str | int | None = "amount"
    COL_DEBIT: str | int | None = None
    COL_CREDIT: str | int | None = None
    COL_VALUE_DATE: str | int | None = None
    COL_REFERENCE: str | int | None = None

    def _detect_encoding(self, filepath: Path) -> str:
        return detect_csv_encoding(filepath)

    def import_transactions(
        self, source: Path | str, account: Account
    ) -> Sequence[Transaction]:
        filepath = Path(source)
        check_import_file_size(filepath)
        encoding = self.ENCODING or self._detect_encoding(filepath)

        transactions: list[Transaction] = []
        seen_counts: dict[str, int] = {}

        with open(filepath, encoding=encoding, errors="replace", newline="") as f:
            for _ in range(self.SKIP_ROWS):
                try:
                    next(f)
                except StopIteration:
                    break

            reader = csv.DictReader(f, delimiter=self.SEPARATOR)
            for row in reader:
                if not row:
                    continue
                try:
                    tx = self._parse_row(row, account)
                    if tx:
                        base_key = f"{tx.account_id}|{tx.date.isoformat()}|{tx.label_raw.strip()}|{tx.amount:.2f}|{tx.reference or ''}"
                        occ = seen_counts.get(base_key, 0) + 1
                        seen_counts[base_key] = occ
                        tx.compute_hash(occurrence=occ)
                        transactions.append(tx)
                except Exception:
                    continue

        return transactions

    def _parse_row(self, row: dict, account: Account) -> Transaction | None:
        # Date
        date_val = self._get_field(row, self.COL_DATE).strip()
        if not date_val:
            return None
        tx_date = datetime.strptime(date_val, self.DATE_FORMAT).date()

        # Libellé
        label = self._get_field(row, self.COL_LABEL).strip()
        if not label:
            return None

        # Montant
        if self.COL_DEBIT is not None and self.COL_CREDIT is not None:
            debit_str = self._get_field(row, self.COL_DEBIT).strip()
            credit_str = self._get_field(row, self.COL_CREDIT).strip()

            debit = self._parse_amount(debit_str) if debit_str else 0.0
            credit = self._parse_amount(credit_str) if credit_str else 0.0

            # Si le débit est déjà signé négatif, on le rend positif avant de soustraire
            debit_abs = abs(debit)
            credit_abs = abs(credit)

            if credit_abs > 0:
                amount = credit_abs
            else:
                amount = -debit_abs
        else:
            if self.COL_AMOUNT is None:
                return None
            amount = self._parse_amount(self._get_field(row, self.COL_AMOUNT))

        tx_type = TransactionType.CREDIT if amount >= 0 else TransactionType.DEBIT

        # Date de valeur
        value_date = None
        if self.COL_VALUE_DATE:
            vd_str = self._get_field(row, self.COL_VALUE_DATE).strip()
            if vd_str:
                try:
                    value_date = datetime.strptime(vd_str, self.DATE_FORMAT).date()
                except ValueError:
                    pass

        # Référence
        reference = None
        if self.COL_REFERENCE:
            ref_str = self._get_field(row, self.COL_REFERENCE).strip()
            if ref_str:
                reference = ref_str

        return Transaction(
            account_id=account.id or 0,
            date=tx_date,
            value_date=value_date,
            label_raw=label,
            label_clean=self._clean_label(label),
            amount=amount,
            currency=account.currency,
            type=tx_type,
            reference=reference,
            import_source=self.name,
        )

    def _get_field(self, row: dict, key: str | int | None) -> str:
        if key is None:
            return ""
        if isinstance(key, int):
            values = list(row.values())
            return str(values[key]) if key < len(values) and values[key] is not None else ""

        # Recherche insensible à la casse et sans espaces superflus dans les en-têtes
        normalized_key = key.strip().lower()
        for k, v in row.items():
            if k and k.strip().lower() == normalized_key:
                return str(v) if v is not None else ""
        return ""

    @staticmethod
    def _parse_amount(value: str) -> float:
        return parse_localized_amount(value)

    @staticmethod
    def _clean_label(label: str) -> str:
        label = label.strip().strip('"').strip("'")
        label = re.sub(r"\s+", " ", label)
        return label

