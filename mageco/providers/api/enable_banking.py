"""Fournisseur d'accès Open Banking via l'API Enable Banking."""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, UTC
from pathlib import Path
from typing import Any
from collections.abc import Sequence
from urllib.parse import quote

import jwt
import requests

from mageco.models.account import Account
from mageco.models.transaction import Transaction, TransactionType
from mageco.providers.base import AbstractProvider
from mageco.utils.security import is_safe_https_url, validate_finite_amount

logger = logging.getLogger(__name__)


class EnableBankingClient:
    """Client HTTP pour l'API Enable Banking avec signature JWT RS256."""

    DEFAULT_BASE_URL = "https://api.enablebanking.com"
    MAX_PAGINATION_PAGES = 200

    def __init__(
        self,
        application_id: str,
        private_key: str | bytes | Path,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
    ):
        self.application_id = application_id.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.private_key_bytes = self._load_private_key(private_key)

    @staticmethod
    def _load_private_key(key_input: str | bytes | Path) -> bytes:
        """Charge la clé privée RSA depuis un chemin de fichier ou une chaîne PEM."""
        if isinstance(key_input, Path):
            return key_input.read_bytes()

        if isinstance(key_input, bytes):
            return key_input

        key_str = key_input.strip()
        # Si c'est un chemin existant sur le disque (hors bloc PEM / chaîne multiligne)
        if "PRIVATE KEY" not in key_str and "\n" not in key_str:
            potential_path = Path(key_str)
            try:
                if potential_path.is_file():
                    return potential_path.read_bytes()
            except OSError:
                pass

        return key_str.encode("utf-8")

    def generate_jwt(self, expiry_seconds: int = 3600) -> str:
        """Génère un JWT signé RS256 pour l'en-tête Authorization."""
        now = int(time.time())
        payload = {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": now,
            "exp": now + expiry_seconds,
            "jti": str(uuid.uuid4()),
        }
        headers = {
            "kid": self.application_id,
            "alg": "RS256",
        }
        return jwt.encode(
            payload,
            self.private_key_bytes,
            algorithm="RS256",
            headers=headers,
        )

    def _request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
    ) -> requests.Response:
        """Effectue un appel API authentifié par JWT."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        token = self.generate_jwt()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json_data,
            timeout=self.timeout,
        )

        if not response.ok:
            error_msg = f"Erreur API Enable Banking ({response.status_code}) sur {endpoint}"
            try:
                data = response.json()
                if "message" in data:
                    error_msg += f" : {data['message']}"
                elif "error" in data:
                    error_msg += f" : {data['error']}"
            except Exception:
                error_msg += f" : {response.text[:200]}"
            raise RuntimeError(error_msg)

        return response

    def get_aspsps(
        self, country: str | None = None, sandbox: bool = False
    ) -> list[dict[str, Any]]:
        """
        Récupère la liste des banques (ASPSPs) disponibles.

        Args:
            country: Code ISO pays à 2 lettres (ex: 'FR').
            sandbox: Si True, filtre ou demande les environnements de test / sandbox.
        """
        params: dict[str, Any] = {}
        if country:
            params["country"] = country.upper()
        if sandbox:
            params["sandbox"] = "true"

        resp = self._request("GET", "/aspsps", params=params)
        data = resp.json()
        return data.get("aspsps", [])

    def start_auth(
        self,
        aspsp_name: str,
        aspsp_country: str,
        redirect_url: str = "http://localhost:8080/callback",
        state: str | None = None,
        psu_type: str = "personal",
        valid_days: int = 90,
    ) -> dict[str, Any]:
        """
        Initie une demande d'autorisation d'accès aux comptes (AISP).

        Returns:
            Dict contenant 'url' (redirection bancaire), 'authorization_id', etc.
        """
        state_val = state or secrets.token_urlsafe(32)
        valid_until = (
            datetime.now(UTC) + timedelta(days=valid_days)
        ).strftime("%Y-%m-%dT%H:%M:%S.000Z")

        payload = {
            "access": {
                "valid_until": valid_until,
            },
            "aspsp": {
                "name": aspsp_name,
                "country": aspsp_country.upper(),
            },
            "psu_type": psu_type,
            "redirect_url": redirect_url,
            "state": state_val,
        }

        resp = self._request("POST", "/auth", json_data=payload)
        data = resp.json()
        auth_url = data.get("url", "")
        if not is_safe_https_url(auth_url):
            raise RuntimeError("URL d'autorisation bancaire invalide ou non sécurisée (HTTPS requis).")
        if "state" not in data:
            data["state"] = state_val
        return data

    def create_session(self, code: str) -> dict[str, Any]:
        """
        Échange le code d'autorisation contre une session et la liste des comptes autorisés.

        Returns:
            Dict avec 'session_id' et 'accounts'.
        """
        payload = {"code": code}
        resp = self._request("POST", "/sessions", json_data=payload)
        return resp.json()

    def delete_session(self, session_id: str) -> bool:
        """Supprime / révoque une session auprès d'Enable Banking."""
        try:
            safe_sid = quote(str(session_id).strip(), safe="")
            resp = self._request("DELETE", f"/sessions/{safe_sid}")
            return resp.status_code in (200, 204)
        except Exception as e:
            masked_sid = f"{str(session_id)[:6]}…" if session_id else "?"
            logger.warning("Impossible de révoquer la session %s sur l'API : %s", masked_sid, e)
            return False

    def _sanitize_account_id(self, account_id: Any) -> str:
        """Extrait et encode un identifiant de compte sûr pour un segment d'URL API."""
        if isinstance(account_id, dict):
            raw_val = str(
                account_id.get("uid")
                or account_id.get("iban")
                or account_id.get("bban")
                or account_id.get("other")
                or ""
            ).strip()
        else:
            raw_val = str(account_id or "").strip()
            if raw_val.startswith("{"):
                try:
                    d = json.loads(raw_val.replace("'", '"'))
                    if isinstance(d, dict):
                        raw_val = str(d.get("uid") or d.get("iban") or d.get("bban") or raw_val).strip()
                except Exception:
                    pass
        if not raw_val or ".." in raw_val or "/" in raw_val or "\\" in raw_val:
            raise ValueError("Identifiant de compte externe invalide.")
        return quote(raw_val, safe="")

    def get_account_balances(self, account_id: Any) -> list[dict[str, Any]]:
        """Récupère les soldes d'un compte."""
        acc_id_clean = self._sanitize_account_id(account_id)
        resp = self._request("GET", f"/accounts/{acc_id_clean}/balances")
        data = resp.json()
        return data.get("balances", [])

    def get_account_transactions(
        self,
        account_id: Any,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Récupère toutes les opérations d'un compte avec pagination automatique.

        Args:
            account_id: Identifiant UUID ou IBAN du compte Enable Banking.
            date_from: Date de début format YYYY-MM-DD (optionnelle).
            date_to: Date de fin format YYYY-MM-DD (optionnelle).
        """
        acc_id_clean = self._sanitize_account_id(account_id)
        all_transactions: list[dict[str, Any]] = []
        continuation_key: str | None = None
        seen_keys: set[str] = set()

        for _ in range(self.MAX_PAGINATION_PAGES):
            params: dict[str, Any] = {}
            if date_from:
                params["date_from"] = date_from
            if date_to:
                params["date_to"] = date_to
            if continuation_key:
                params["continuation_key"] = continuation_key

            resp = self._request("GET", f"/accounts/{acc_id_clean}/transactions", params=params)
            data = resp.json()
            tx_batch = data.get("transactions", [])
            all_transactions.extend(tx_batch)

            continuation_key = data.get("continuation_key")
            if not continuation_key or continuation_key in seen_keys:
                break
            seen_keys.add(continuation_key)
        else:
            logger.warning(
                "Pagination Enable Banking interrompue après %d pages.", self.MAX_PAGINATION_PAGES
            )

        return all_transactions


class EnableBankingProvider(AbstractProvider):
    """Provider convertissant les données brutes de l'API Enable Banking en modèles MAGECO."""

    @property
    def name(self) -> str:
        return "Enable Banking"

    def detect_format(self, source: Path) -> bool:
        # Provider API, pas un format de fichier standard
        return False

    def import_transactions(
        self, source: Path | str | list[dict[str, Any]], account: Account
    ) -> Sequence[Transaction]:
        """
        Parse et convertit les opérations reçues via Enable Banking.
        `source` peut être une liste de dicts ou un chemin vers un fichier JSON.
        """
        if isinstance(source, list):
            raw_txs = source
        else:
            src_str = str(source)
            is_existing_file = False
            if "\n" not in src_str and not src_str.lstrip().startswith(("{", "[")):
                p = Path(source)
                try:
                    is_existing_file = p.is_file()
                except OSError:
                    is_existing_file = False
            if is_existing_file:
                content = Path(source).read_text(encoding="utf-8")
                data = json.loads(content)
                raw_txs = data.get("transactions", data) if isinstance(data, dict) else data
            else:
                data = json.loads(src_str)
                raw_txs = data.get("transactions", data) if isinstance(data, dict) else data

        return self.parse_transactions(raw_txs, account)

    def parse_transactions(
        self, raw_transactions: list[dict[str, Any]], account: Account
    ) -> list[Transaction]:
        """Convertit une liste de transactions Enable Banking en objets Transaction MAGECO."""
        transactions: list[Transaction] = []
        seen_counts: dict[str, int] = {}

        for item in raw_transactions:
            try:
                tx = self._parse_single_transaction(item, account)
                if tx:
                    validate_finite_amount(tx.amount)
                    base_key = f"{tx.account_id}|{tx.date.isoformat()}|{tx.label_raw.strip()}|{tx.amount:.2f}|{tx.reference or ''}"
                    occ = seen_counts.get(base_key, 0) + 1
                    seen_counts[base_key] = occ
                    tx.compute_hash(occurrence=occ)
                    transactions.append(tx)
            except Exception as e:
                logger.warning(f"Erreur lors de la conversion de la transaction Enable Banking: {e}")
                continue

        return transactions

    def _parse_single_transaction(
        self, item: dict[str, Any], account: Account
    ) -> Transaction | None:
        # 1. Date
        date_str = (
            item.get("bookingDate")
            or item.get("booking_date")
            or item.get("valueDate")
            or item.get("value_date")
        )
        if not date_str:
            return None

        # Gérer YYYY-MM-DD ou datetime ISO
        clean_date_str = str(date_str).split("T")[0]
        tx_date = date.fromisoformat(clean_date_str)

        value_date = None
        val_date_str = item.get("valueDate") or item.get("value_date")
        if val_date_str:
            clean_val = str(val_date_str).split("T")[0]
            value_date = date.fromisoformat(clean_val)

        # 2. Montant et sens (CRDT / DBIT)
        amt_data = (
            item.get("transactionAmount")
            or item.get("transaction_amount")
            or item.get("amount")
            or {}
        )
        if isinstance(amt_data, dict):
            raw_amount = float(amt_data.get("amount", 0.0))
            currency = amt_data.get("currency") or account.currency
        else:
            raw_amount = float(amt_data)
            currency = account.currency

        indicator = str(
            item.get("creditDebitIndicator")
            or item.get("credit_debit_indicator")
            or ""
        ).upper()

        if indicator == "DBIT":
            amount = -abs(raw_amount)
        elif indicator == "CRDT":
            amount = abs(raw_amount)
        else:
            amount = raw_amount

        tx_type = TransactionType.DEBIT if amount < 0 else TransactionType.CREDIT

        # 3. Libellé brut et nettoyé
        label = self._extract_label(item)
        if not label:
            label = "Opération bancaire"

        clean_label = self._clean_label(label)

        # 4. Référence
        reference = (
            item.get("entryReference")
            or item.get("entry_reference")
            or item.get("transaction_id")
            or item.get("transactionId")
            or item.get("referenceNumber")
        )

        return Transaction(
            account_id=account.id or 0,
            date=tx_date,
            value_date=value_date,
            label_raw=label,
            label_clean=clean_label,
            amount=amount,
            currency=currency,
            type=tx_type,
            reference=str(reference) if reference else None,
            import_source="Enable Banking",
        )

    @staticmethod
    def _extract_label(item: dict[str, Any]) -> str:
        parts: list[str] = []

        # Remittance information
        rem = item.get("remittanceInformation") or item.get("remittance_information")
        if isinstance(rem, list):
            parts.extend([str(r).strip() for r in rem if r])
        elif isinstance(rem, dict):
            if rem.get("unstructured"):
                parts.append(str(rem["unstructured"]).strip())
        elif isinstance(rem, str) and rem.strip():
            parts.append(rem.strip())

        # Creditor / Debtor names
        creditor = item.get("creditorName") or item.get("creditor_name")
        if creditor and str(creditor).strip():
            parts.append(str(creditor).strip())

        debtor = item.get("debtorName") or item.get("debtor_name")
        if debtor and str(debtor).strip():
            parts.append(str(debtor).strip())

        if not parts:
            # Fallback bankTransactionCode ou description
            code = item.get("bankTransactionCode") or item.get("bank_transaction_code")
            if code:
                parts.append(str(code))

        # Éviter les répétitions exactes
        unique_parts: list[str] = []
        for p in parts:
            if p not in unique_parts:
                unique_parts.append(p)

        return " — ".join(unique_parts) if unique_parts else ""

    @staticmethod
    def _clean_label(label: str) -> str:
        cleaned = re.sub(r"\s+", " ", label).strip()
        return cleaned

