"""Assistant d'importation CSV personnalisé avec mapping de colonnes et export CSV sécurisé."""
from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from collections.abc import Sequence

from mageco.models.account import Account
from mageco.models.transaction import Transaction, TransactionType
from mageco.providers.base import AbstractProvider
from mageco.providers.csv.base_csv import detect_csv_encoding, parse_localized_amount
from mageco.utils.security import check_import_file_size, sanitize_csv_cell


@dataclass
class CSVImportProfile:
    name: str
    delimiter: str = ";"
    date_col: int = 0
    label_col: int = 1
    amount_col: int = 2
    debit_col: int = -1
    credit_col: int = -1
    date_format: str = "%d/%m/%Y"
    skip_rows: int = 1
    invert_amount: bool = False
    id: int | None = None


class CustomCSVMapperProvider(AbstractProvider):
    """Provider CSV configurable selon le mapping de colonnes choisi par l'utilisateur."""

    def __init__(self, profile: CSVImportProfile):
        self.profile = profile

    @property
    def name(self) -> str:
        return f"CSV Personnalisé ({self.profile.name})"

    def detect_format(self, source: Path) -> bool:
        return source.suffix.lower() == ".csv"

    @staticmethod
    def preview_file(file_path: Path | str, delimiter: str = ";", max_rows: int = 6) -> tuple[list[str], list[list[str]]]:
        """Lit uniquement le début d'un fichier CSV en streaming pour afficher un aperçu interactif."""
        path = Path(file_path)
        check_import_file_size(path)
        encoding = detect_csv_encoding(path)

        rows: list[list[str]] = []
        with path.open("r", encoding=encoding, errors="replace", newline="") as f:
            reader = csv.reader(f, delimiter=delimiter)
            for row in reader:
                if len(rows) >= max_rows:
                    break
                if any(cell.strip() for cell in row):
                    rows.append(row)

        if not rows:
            return [], []
        headers = [f"Col {i + 1} ({h.strip()[:22]})" for i, h in enumerate(rows[0])]
        return headers, rows[1:]

    def import_transactions(self, file_path: Path | str, account: Account) -> list[Transaction]:
        path = Path(file_path)
        check_import_file_size(path)
        encoding = detect_csv_encoding(path)

        transactions: list[Transaction] = []
        seen_counts: dict[str, int] = {}

        with path.open("r", encoding=encoding, errors="replace", newline="") as f:
            reader = csv.reader(f, delimiter=self.profile.delimiter)
            for idx, row in enumerate(reader):
                if idx < self.profile.skip_rows or not row:
                    continue
                try:
                    used_cols = [self.profile.date_col, self.profile.label_col]
                    if self.profile.debit_col >= 0 and self.profile.credit_col >= 0:
                        used_cols.extend([self.profile.debit_col, self.profile.credit_col])
                    elif self.profile.amount_col >= 0:
                        used_cols.append(self.profile.amount_col)
                    max_idx = max(used_cols)
                    if len(row) <= max_idx and max_idx >= 0:
                        continue

                    raw_date = row[self.profile.date_col].strip()
                    tx_date = None
                    for fmt in (self.profile.date_format, "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
                        try:
                            tx_date = datetime.strptime(raw_date, fmt).date()
                            break
                        except ValueError:
                            continue
                    if not tx_date:
                        continue

                    label = row[self.profile.label_col].strip()
                    if not label:
                        continue

                    if self.profile.debit_col >= 0 and self.profile.credit_col >= 0:
                        debit_val = abs(parse_localized_amount(row[self.profile.debit_col]))
                        credit_val = abs(parse_localized_amount(row[self.profile.credit_col]))
                        amount = credit_val - debit_val
                    else:
                        amount = parse_localized_amount(row[self.profile.amount_col])

                    if self.profile.invert_amount:
                        amount = -amount

                    if amount == 0.0:
                        continue

                    tx_type = TransactionType.CREDIT if amount >= 0 else TransactionType.DEBIT
                    tx = Transaction(
                        account_id=account.id or 0,
                        date=tx_date,
                        label_raw=label,
                        label_clean=label,
                        amount=amount,
                        type=tx_type,
                        currency=account.currency,
                        import_source=f"custom_csv:{self.profile.name}",
                    )
                    base_key = f"{tx.account_id}|{tx.date.isoformat()}|{tx.label_raw.strip()}|{tx.amount:.2f}|"
                    occ = seen_counts.get(base_key, 0) + 1
                    seen_counts[base_key] = occ
                    tx.compute_hash(occurrence=occ)
                    transactions.append(tx)
                except Exception:
                    continue

        return transactions


def save_csv_profile(conn: sqlite3.Connection, profile: CSVImportProfile) -> int:
    cursor = conn.execute(
        """INSERT INTO csv_import_profiles
           (name, delimiter, date_col, label_col, amount_col, debit_col, credit_col, date_format, skip_rows, invert_amount)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(name) DO UPDATE SET
               delimiter = excluded.delimiter,
               date_col = excluded.date_col,
               label_col = excluded.label_col,
               amount_col = excluded.amount_col,
               debit_col = excluded.debit_col,
               credit_col = excluded.credit_col,
               date_format = excluded.date_format,
               skip_rows = excluded.skip_rows,
               invert_amount = excluded.invert_amount""",
        (
            profile.name.strip(),
            profile.delimiter,
            profile.date_col,
            profile.label_col,
            profile.amount_col,
            profile.debit_col,
            profile.credit_col,
            profile.date_format,
            profile.skip_rows,
            int(bool(profile.invert_amount)),
        ),
    )
    conn.commit()
    return cursor.lastrowid or 0


def list_csv_profiles(conn: sqlite3.Connection) -> list[CSVImportProfile]:
    rows = conn.execute("SELECT * FROM csv_import_profiles ORDER BY name ASC").fetchall()
    result: list[CSVImportProfile] = []
    for r in rows:
        keys = r.keys()
        result.append(
            CSVImportProfile(
                id=r["id"],
                name=r["name"],
                delimiter=r["delimiter"],
                date_col=r["date_col"],
                label_col=r["label_col"],
                amount_col=r["amount_col"],
                debit_col=r["debit_col"],
                credit_col=r["credit_col"],
                date_format=r["date_format"],
                skip_rows=r["skip_rows"],
                invert_amount=bool(r["invert_amount"]) if "invert_amount" in keys else False,
            )
        )
    return result


def export_transactions_to_csv(
    file_path: Path | str,
    transactions: Sequence[Transaction],
    accounts_map: dict[int, str],
    categories_map: dict[int, str],
) -> int:
    """Exporte une liste d'opérations au format CSV UTF-8 avec BOM (protégé contre l'injection de formules Excel)."""
    path = Path(file_path)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Date", "Compte", "Libellé", "Catégorie", "Montant", "Devise", "Statut", "Tags", "Notes"])
        for tx in transactions:
            acc_name = accounts_map.get(tx.account_id, str(tx.account_id))
            cat_name = categories_map.get(tx.category_id or 0, "Non catégorisé")
            tags_str = ", ".join(f"#{t.name}" for t in tx.tags)
            writer.writerow(
                [
                    tx.date.isoformat(),
                    sanitize_csv_cell(acc_name),
                    sanitize_csv_cell(tx.label_clean or tx.label_raw),
                    sanitize_csv_cell(cat_name),
                    f"{tx.amount:.2f}".replace(".", ","),
                    sanitize_csv_cell(tx.currency),
                    sanitize_csv_cell(tx.status.label),
                    sanitize_csv_cell(tags_str),
                    sanitize_csv_cell(tx.notes or ""),
                ]
            )
    return len(transactions)
