"""Parseur de relevés bancaires au format OFX / QFX (via ofxtools)."""
from __future__ import annotations

import io
from pathlib import Path
from collections.abc import Sequence

from ofxtools.Parser import OFXTree

from mageco.models.account import Account
from mageco.models.transaction import Transaction, TransactionType
from mageco.providers.base import AbstractProvider
from mageco.utils.security import (
    check_import_file_size,
    validate_finite_amount,
    validate_xml_no_dtd,
)


class OFXProvider(AbstractProvider):
    @property
    def name(self) -> str:
        return "OFX / QFX"

    def detect_format(self, source: Path) -> bool:
        suffix = source.suffix.lower()
        if suffix in (".ofx", ".qfx"):
            return True
        try:
            with open(source, "rb") as f:
                header = f.read(200)
                return b"OFXHEADER" in header or b"<OFX>" in header
        except Exception:
            return False

    def import_transactions(
        self, source: Path | str, account: Account
    ) -> Sequence[Transaction]:
        filepath = Path(source)
        check_import_file_size(filepath)
        raw_bytes = filepath.read_bytes()
        validate_xml_no_dtd(raw_bytes, context="OFX")

        parser = OFXTree()
        parser.parse(io.BytesIO(raw_bytes))
        ofx = parser.convert()

        transactions: list[Transaction] = []
        seen_counts: dict[str, int] = {}
        for statement in getattr(ofx, "statements", ()):
            for ofx_tx in getattr(statement, "transactions", ()) or ():
                raw_amt = getattr(ofx_tx, "trnamt", None)
                if raw_amt is None:
                    continue
                amount = validate_finite_amount(float(raw_amt))
                tx_type = TransactionType.CREDIT if amount >= 0 else TransactionType.DEBIT

                raw_dt = getattr(ofx_tx, "dtposted", None) or getattr(ofx_tx, "dtuser", None)
                if raw_dt is None:
                    continue
                tx_date = raw_dt.date() if hasattr(raw_dt, "date") else raw_dt

                memo = (getattr(ofx_tx, "memo", None) or "").strip()
                name = (getattr(ofx_tx, "name", None) or "").strip()
                payee_obj = getattr(ofx_tx, "payee", None)
                payee_name = (getattr(payee_obj, "name", None) or "").strip() if payee_obj else ""
                label = memo or name or payee_name or "Opération"

                tx = Transaction(
                    account_id=account.id or 0,
                    date=tx_date,
                    label_raw=label,
                    label_clean=label,
                    amount=amount,
                    currency=account.currency,
                    type=tx_type,
                    reference=getattr(ofx_tx, "fitid", None),
                    import_source="OFX",
                )
                base_key = f"{tx.account_id}|{tx.date.isoformat()}|{tx.label_raw.strip()}|{tx.amount:.2f}|{tx.reference or ''}"
                occ = seen_counts.get(base_key, 0) + 1
                seen_counts[base_key] = occ
                tx.compute_hash(occurrence=occ)
                transactions.append(tx)

        return transactions

