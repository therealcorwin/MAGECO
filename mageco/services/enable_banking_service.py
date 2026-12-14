"""Service d'orchestration pour l'intégration Open Banking via Enable Banking."""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.bank_connection_repo import BankConnectionRepository
from mageco.db.repositories.payee_repo import PayeeRepository
from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.models.account import Account, AccountType
from mageco.models.bank_connection import BankConnection
from mageco.providers.api.enable_banking import (
    EnableBankingClient,
    EnableBankingProvider,
)
from mageco.providers.api.oauth_server import OAuthCallbackServer
from mageco.services.categorization_service import CategorizationService
from mageco.utils.security import is_loopback_host, is_safe_https_url
from mageco.utils.vault import (
    ENCRYPTED_EB_KEY_SETTING,
    ENCRYPTED_KEY_PLACEHOLDER,
    VaultManager,
)

logger = logging.getLogger(__name__)

SETTING_APP_ID = "enable_banking_app_id"
SETTING_KEY_PATH = "enable_banking_key_path"
SETTING_ENV = "enable_banking_env"  # "sandbox" ou "production"
SETTING_REDIRECT_URL = "enable_banking_redirect_url"
DEFAULT_REDIRECT_URL = "http://localhost:8080/callback"


class EnableBankingService:
    """Service gérant la configuration, l'autorisation et la synchronisation Enable Banking."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.settings_repo = SettingsRepository(conn)
        self.conn_repo = BankConnectionRepository(conn)
        self.account_repo = AccountRepository(conn)
        self.payee_repo = PayeeRepository(conn)
        self.tx_repo = TransactionRepository(conn)
        self.categorization_service = CategorizationService(conn)
        self.provider = EnableBankingProvider()
        self._pending_oauth_state: str | None = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def has_encrypted_key(self) -> bool:
        """Indique si une clé privée RSA chiffrée (AES-256-GCM) est présente dans le coffre SQLite."""
        return bool(self.settings_repo.get(ENCRYPTED_EB_KEY_SETTING))

    def clear_private_key(self) -> None:
        """Supprime définitivement la clé privée RSA stockée en base SQLite."""
        self.settings_repo.delete(ENCRYPTED_EB_KEY_SETTING)
        self.settings_repo.set(SETTING_KEY_PATH, "")

    def get_settings(self) -> dict[str, str]:
        raw_path = self.settings_repo.get(SETTING_KEY_PATH, "") or ""
        if self.has_encrypted_key():
            raw_path = ENCRYPTED_KEY_PLACEHOLDER
        return {
            "app_id": self.settings_repo.get(SETTING_APP_ID, "") or "",
            "key_path": raw_path,
            "env": self.settings_repo.get(SETTING_ENV, "sandbox") or "sandbox",
            "redirect_url": (
                self.settings_repo.get(SETTING_REDIRECT_URL, DEFAULT_REDIRECT_URL)
                or DEFAULT_REDIRECT_URL
            ),
        }

    def save_settings(
        self,
        app_id: str,
        key_path: str,
        env: str = "sandbox",
        redirect_url: str = DEFAULT_REDIRECT_URL,
    ) -> None:
        clean_redirect = redirect_url.strip() or DEFAULT_REDIRECT_URL
        parsed_redir = urlparse(clean_redirect)
        if parsed_redir.scheme.lower() not in ("http", "https") or not is_loopback_host(parsed_redir.hostname):
            raise ValueError(
                "L'URL de redirection OAuth doit utiliser http/https sur localhost ou 127.0.0.1."
            )
        self.settings_repo.set(SETTING_APP_ID, app_id.strip())
        self.settings_repo.set(SETTING_ENV, env.strip().lower())
        self.settings_repo.set(SETTING_REDIRECT_URL, clean_redirect)

        clean_key = key_path.strip()
        if clean_key == ENCRYPTED_KEY_PLACEHOLDER and self.has_encrypted_key():
            # Conserver la clé déjà chiffrée dans le coffre
            self.settings_repo.set(SETTING_KEY_PATH, ENCRYPTED_KEY_PLACEHOLDER)
            return

        if not clean_key:
            self.clear_private_key()
            return

        vault_active = VaultManager.is_unlocked() or VaultManager.is_initialized(self.conn)
        pem_content: str | None = None
        if "PRIVATE KEY" in clean_key or "\n" in clean_key:
            pem_content = clean_key if "PRIVATE KEY" in clean_key else None
        else:
            key_file = Path(clean_key)
            try:
                if key_file.is_file():
                    pem_content = key_file.read_text(encoding="utf-8").strip()
            except OSError:
                pem_content = None

        if vault_active and pem_content:
            encrypted_pem = VaultManager.encrypt_text(pem_content)
            self.settings_repo.set(ENCRYPTED_EB_KEY_SETTING, encrypted_pem)
            self.settings_repo.set(SETTING_KEY_PATH, ENCRYPTED_KEY_PLACEHOLDER)
        else:
            self.settings_repo.delete(ENCRYPTED_EB_KEY_SETTING)
            self.settings_repo.set(SETTING_KEY_PATH, clean_key)

    def is_configured(self) -> bool:
        settings = self.get_settings()
        app_id = settings["app_id"]
        key_path = settings["key_path"]
        if not app_id:
            return False
        if self.has_encrypted_key():
            return True
        if not key_path:
            return False
        if "BEGIN RSA PRIVATE KEY" in key_path or "BEGIN PRIVATE KEY" in key_path:
            return True
        if "\n" in key_path:
            return False
        try:
            return Path(key_path).is_file()
        except OSError:
            return False

    def _resolve_private_key(self) -> str:
        enc_key = self.settings_repo.get(ENCRYPTED_EB_KEY_SETTING)
        if enc_key:
            return VaultManager.decrypt_text(enc_key)
        return self.settings_repo.get(SETTING_KEY_PATH, "") or ""

    def get_client(self) -> EnableBankingClient:
        settings = self.get_settings()
        if not self.is_configured():
            raise RuntimeError(
                "Enable Banking n'est pas configuré. Veuillez renseigner votre Application ID et clé privée dans Paramètres."
            )
        return EnableBankingClient(
            application_id=settings["app_id"],
            private_key=self._resolve_private_key(),
        )

    def test_connection(self) -> tuple[bool, str]:
        """Vérifie que la clé privée et l'Application ID permettent d'appeler l'API."""
        try:
            client = self.get_client()
            is_sandbox = self.get_settings()["env"] == "sandbox"
            aspsps = client.get_aspsps(country="FR", sandbox=is_sandbox)
            count = len(aspsps)
            mode = "Sandbox" if is_sandbox else "Production"
            return (
                True,
                f"Connexion réussie à l'API Enable Banking ({mode}) ! {count} banques détectées.",
            )
        except Exception as e:
            return False, f"Échec de connexion : {str(e)}"

    # ------------------------------------------------------------------
    # Banques & Autorisation
    # ------------------------------------------------------------------

    def get_banks(self, country: str | None = "FR") -> list[dict[str, Any]]:
        """Récupère les banques supportées (avec gestion du mode Sandbox)."""
        client = self.get_client()
        is_sandbox = self.get_settings()["env"] == "sandbox"
        banks = client.get_aspsps(country=country, sandbox=is_sandbox)

        # En mode sandbox, s'assurer que les banques de test / mock sont bien visibles
        if is_sandbox:
            has_mock = any(
                "mock" in b.get("name", "").lower() or "sandbox" in b.get("name", "").lower()
                for b in banks
            )
            if not has_mock:
                # Récupérer sans filtre pays pour trouver le mock ASPSP de test
                all_sandbox = client.get_aspsps(country=None, sandbox=True)
                for sb in all_sandbox:
                    if sb not in banks:
                        banks.insert(0, sb)

        return banks

    def start_authorization(
        self, aspsp_name: str, aspsp_country: str = "FR"
    ) -> tuple[str, OAuthCallbackServer]:
        """
        Démarre le serveur local de callback avec protection CSRF (state) et génère l'URL d'authentification.

        Returns:
            (auth_url, server_instance)
        """
        client = self.get_client()
        redirect_url = self.get_settings()["redirect_url"]
        oauth_state = secrets.token_urlsafe(32)
        self._pending_oauth_state = oauth_state

        server = OAuthCallbackServer(redirect_url=redirect_url, expected_state=oauth_state)
        server.start_listening()

        try:
            auth_data = client.start_auth(
                aspsp_name=aspsp_name,
                aspsp_country=aspsp_country,
                redirect_url=redirect_url,
                state=oauth_state,
            )
            auth_url = auth_data["url"]
            if not is_safe_https_url(auth_url):
                raise RuntimeError("L'URL d'autorisation bancaire retournée n'est pas en HTTPS.")
            returned_state = auth_data.get("state") or oauth_state
            self._pending_oauth_state = returned_state
            server.expected_state = returned_state
            return auth_url, server
        except Exception:
            self._pending_oauth_state = None
            server.stop()
            raise

    def complete_authorization(
        self,
        code: str,
        aspsp_name: str,
        aspsp_country: str = "FR",
        state: str | None = None,
        expected_state: str | None = None,
    ) -> BankConnection:
        """
        Vérifie le jeton CSRF `state` (si une autorisation a été initiée) puis échange le code contre une session.
        """
        ref_state = expected_state if expected_state is not None else self._pending_oauth_state
        if ref_state is not None:
            if not state or not hmac.compare_digest(state, ref_state):
                raise ValueError(
                    "Échec de validation CSRF OAuth : le paramètre 'state' est manquant ou ne correspond pas à la demande initiée."
                )
            self._pending_oauth_state = None

        client = self.get_client()
        session_data = client.create_session(code)

        session_id = session_data.get("session_id")
        if not session_id:
            raise RuntimeError(
                f"Réponse inattendue de /sessions : session_id manquant ({session_data})"
            )

        accounts_data = session_data.get("accounts", [])

        # Enregistrer ou mettre à jour la connexion dans SQLite
        existing_conn = self.conn_repo.get_by_session_id(session_id)
        if existing_conn:
            existing_conn.accounts_metadata = accounts_data
            existing_conn.status = "ACTIVE"
            self.conn_repo.update(existing_conn)
            bank_conn = existing_conn
        else:
            bank_conn = BankConnection(
                aspsp_name=aspsp_name,
                aspsp_country=aspsp_country,
                session_id=session_id,
                status="ACTIVE",
                accounts_metadata=accounts_data,
            )
            self.conn_repo.create(bank_conn)

        # Créer ou lier les comptes découverts
        self._link_or_create_accounts(bank_conn, accounts_data)
        return bank_conn

    @staticmethod
    def _extract_account_identifiers(acc_info: dict[str, Any]) -> tuple[str | None, str | None]:
        """
        Extrait de manière sûre (external_id, iban).
        Garantit que external_id et iban sont toujours des str ou None, jamais des dicts.
        """
        iban: str | None = None
        acc_id = acc_info.get("account_id")

        # 1. Extraction de l'IBAN
        if isinstance(acc_id, dict):
            iban = acc_id.get("iban") or acc_id.get("bban") or acc_id.get("other")
        elif isinstance(acc_id, str) and (acc_id.startswith("FR") or len(acc_id) > 15):
            iban = acc_id

        if not iban and acc_info.get("iban"):
            iban = str(acc_info["iban"])

        if not iban:
            for ident in acc_info.get("identifications", []):
                scheme = str(ident.get("schemeName") or ident.get("scheme_name") or "").upper()
                if "IBAN" in scheme or not scheme:
                    val = ident.get("identification")
                    if val:
                        iban = str(val)
                        break

        # 2. Extraction de l'external_id (clé d'appel API Enable Banking)
        ext_id: str | None = None
        # Priorité à l'UID d'Enable Banking s'il est fourni (format UUID string pour les endpoints /balances et /transactions)
        if acc_info.get("uid") and isinstance(acc_info["uid"], (str, int)):
            ext_id = str(acc_info["uid"]).strip()
        elif isinstance(acc_id, (str, int)):
            ext_id = str(acc_id).strip()
        elif iban:
            ext_id = str(iban).strip()
        elif acc_info.get("identification_hash"):
            ext_id = str(acc_info["identification_hash"]).strip()
        elif isinstance(acc_id, dict):
            ext_id = json.dumps(acc_id, sort_keys=True)

        return ext_id, (str(iban).strip() if iban else None)

    def _link_or_create_accounts(
        self, connection: BankConnection, accounts_data: list[dict[str, Any]]
    ) -> list[Account]:
        """Associe ou crée les comptes bancaires dans la base MAGECO."""
        created_or_linked: list[Account] = []

        for acc_info in accounts_data:
            ext_id, iban = self._extract_account_identifiers(acc_info)
            if not ext_id and not iban:
                continue

            # Chercher si le compte existe déjà par external_id ou IBAN
            account = None
            if ext_id:
                account = self.account_repo.get_by_external_id(ext_id)
            if not account and iban:
                account = self.account_repo.get_by_account_number(iban)

            # Nom du compte
            raw_name = acc_info.get("name") or acc_info.get("product") or acc_info.get("details")
            if isinstance(raw_name, dict):
                raw_name = raw_name.get("name") or raw_name.get("details")
            account_name = str(raw_name) if raw_name else f"{connection.aspsp_name} — Compte courant"
            currency = str(acc_info.get("currency") or "EUR")

            # Type de compte
            cash_type = str(
                acc_info.get("cashAccountType")
                or acc_info.get("cash_account_type")
                or ""
            ).upper()
            if "SVGS" in cash_type or "SAVING" in cash_type:
                acc_type = AccountType.SAVINGS
            elif "CARD" in cash_type:
                acc_type = AccountType.CREDIT_CARD
            else:
                acc_type = AccountType.CHECKING

            if account:
                # Mise à jour de la liaison
                if ext_id:
                    account.external_id = ext_id
                account.connection_id = connection.id
                if iban and not account.account_number:
                    account.account_number = iban
                self.account_repo.update(account)
            else:
                # Création automatique du compte
                account = Account(
                    name=account_name,
                    bank_name=connection.aspsp_name,
                    account_type=acc_type,
                    account_number=iban,
                    currency=currency,
                    balance=0.0,
                    external_id=ext_id,
                    connection_id=connection.id,
                )
                self.account_repo.create(account)

            created_or_linked.append(account)

        return created_or_linked

    # ------------------------------------------------------------------
    # Synchronisation des soldes et transactions
    # ------------------------------------------------------------------

    def _fetch_and_update_account_balance(
        self,
        client: EnableBankingClient,
        acc: Account,
    ) -> float | None:
        """Récupère et persiste le solde bancaire réel d'un compte via l'API Enable Banking."""
        try:
            balances = client.get_account_balances(acc.external_id)
            if not balances:
                return None
            bal_item = next(
                (
                    b
                    for b in balances
                    if str(b.get("balanceType") or b.get("balance_type") or "").upper()
                    in ("CLBD", "ITBD", "XPCD")
                ),
                balances[0],
            )
            amt_obj = bal_item.get("balanceAmount") or bal_item.get("balance_amount") or {}
            amount = float(amt_obj.get("amount", acc.balance)) if isinstance(amt_obj, dict) else float(amt_obj)
            indicator = str(
                bal_item.get("creditDebitIndicator")
                or bal_item.get("credit_debit_indicator")
                or ""
            ).upper()
            if indicator == "DBIT":
                amount = -abs(amount)
            elif indicator == "CRDT":
                amount = abs(amount)

            api_balance = round(amount, 2)
            if acc.id is None:
                return None
            self.account_repo.update_balance(acc.id, api_balance)
            acc.balance = api_balance
            return api_balance
        except Exception as e:
            logger.warning(f"Impossible de mettre à jour le solde pour le compte {acc.name}: {e}")
            return None

    def _sync_account_transactions(
        self,
        client: EnableBankingClient,
        acc: Account,
        *,
        date_from: str | None,
        api_balance: float | None,
        acc_header: str,
        now: datetime,
        on_progress: Any = None,
    ) -> tuple[int, int, int, int]:
        """Télécharge, catégorise et insère les opérations d'un compte synchronisé."""
        if callable(on_progress):
            on_progress(f"{acc_header}\n📥 Téléchargement des opérations bancaires...")

        raw_txs = client.get_account_transactions(acc.external_id, date_from=date_from)
        txs = self.provider.parse_transactions(raw_txs, acc)

        if callable(on_progress) and txs:
            on_progress(
                f"{acc_header}\n🏷️ Catégorisation et enregistrement de {len(txs)} opération(s)..."
            )

        # Purger uniquement les éventuels artefacts techniques à 0€ non annotés ni ventilés
        self.conn.execute(
            """DELETE FROM transactions
               WHERE account_id = ? AND amount = 0.0
                 AND import_source = 'Enable Banking'
                 AND notes IS NULL AND COALESCE(is_split, 0) = 0""",
            (acc.id,),
        )
        self.conn.commit()

        active_rules = self.categorization_service.category_repo.list_rules(only_active=True)
        categorized_count = 0
        for tx in txs:
            cat_id = self.categorization_service.categorize_transaction(tx, rules=active_rules)
            if cat_id is not None:
                tx.category_id = cat_id
                categorized_count += 1
            clean_kw = self.categorization_service.extract_stable_keyword(tx.label_raw)
            if clean_kw and len(clean_kw) >= 3:
                payee = self.payee_repo.get_or_create(clean_kw.title(), default_category_id=tx.category_id)
                tx.payee_id = payee.id
                if not tx.label_clean:
                    tx.label_clean = payee.name

        ins, dup = self.tx_repo.insert_batch(txs)

        # Ajuster initial_balance pour que recalculate_balance() préserve toujours le vrai solde bancaire
        if api_balance is not None and acc.id is not None:
            sum_row = self.conn.execute(
                "SELECT COALESCE(SUM(amount), 0.0) as tx_sum FROM transactions WHERE account_id = ?",
                (acc.id,),
            ).fetchone()
            tx_sum = float(sum_row["tx_sum"]) if sum_row else 0.0
            acc.initial_balance = round(api_balance - tx_sum, 2)
            acc.balance = api_balance

        acc.last_sync = now
        self.account_repo.update(acc)
        return len(raw_txs), ins, dup, categorized_count

    def sync_connection(
        self,
        connection_id: int,
        date_from: str | None = None,
        on_progress: Any = None,
    ) -> dict[str, Any]:
        """
        Synchronise une connexion bancaire : met à jour soldes et importe les nouvelles opérations.
        """
        connection = self.conn_repo.get_by_id(connection_id)
        if not connection:
            raise ValueError(f"Connexion bancaire ID {connection_id} introuvable.")

        if callable(on_progress):
            on_progress(
                f"🏦 Banque : {connection.aspsp_name}\n"
                "Connexion sécurisée au serveur Open Banking..."
            )

        client = self.get_client()
        accounts = self.account_repo.list_by_connection_id(connection_id)
        if not accounts and connection.accounts_metadata:
            accounts = self._link_or_create_accounts(connection, connection.accounts_metadata)

        total_found = 0
        inserted_count = 0
        duplicates_count = 0
        categorized_count = 0
        now = datetime.now()

        for idx, acc in enumerate(accounts, start=1):
            if not acc.external_id:
                continue

            acc_display = (acc.name or "Compte bancaire").strip()
            if acc.account_number and len(acc.account_number) >= 4 and acc.account_number[-4:] not in acc_display:
                acc_display = f"{acc_display} (•••{acc.account_number[-4:]})"
            acc_header = f"💳 Compte {idx}/{len(accounts)} : {acc_display}"

            if callable(on_progress):
                on_progress(f"{acc_header}\n⏳ Récupération du solde ({connection.aspsp_name})...")

            api_balance = self._fetch_and_update_account_balance(client, acc)
            try:
                found, ins, dup, cat = self._sync_account_transactions(
                    client,
                    acc,
                    date_from=date_from,
                    api_balance=api_balance,
                    acc_header=acc_header,
                    now=now,
                    on_progress=on_progress,
                )
                total_found += found
                inserted_count += ins
                duplicates_count += dup
                categorized_count += cat
            except Exception as e:
                logger.error(f"Erreur lors de la synchronisation des opérations pour {acc.name}: {e}")

        connection.last_sync = now
        self.conn_repo.update_last_sync(connection_id, now)

        return {
            "connection_id": connection_id,
            "aspsp_name": connection.aspsp_name,
            "accounts_synced": len(accounts),
            "total_found": total_found,
            "inserted_count": inserted_count,
            "duplicates_count": duplicates_count,
            "categorized_count": categorized_count,
        }

    def sync_all_active_connections(self, on_progress: Any = None) -> list[dict[str, Any]]:
        """Synchronise l'ensemble des banques connectées."""
        results = []
        active_conns = [
            c for c in self.conn_repo.list_all() if c.status == "ACTIVE" and c.id
        ]
        for idx, conn in enumerate(active_conns, start=1):
            if callable(on_progress):
                on_progress(
                    f"🏦 Banque {idx}/{len(active_conns)} : {conn.aspsp_name}\n"
                    "Initialisation de la synchronisation..."
                )
            try:
                if conn.id is None:
                    continue
                res = self.sync_connection(conn.id, on_progress=on_progress)
                results.append(res)
            except Exception as e:
                logger.error(f"Erreur lors de la synchronisation de {conn.aspsp_name}: {e}")
                results.append({
                    "connection_id": conn.id,
                    "aspsp_name": conn.aspsp_name,
                    "error": str(e),
                })
        return results

    def delete_connection(self, connection_id: int, delete_data: bool = False) -> None:
        """
        Supprime une connexion bancaire.

        Args:
            connection_id: Identifiant de la connexion.
            delete_data: Si True, supprime également tous les comptes associés à cette connexion
                         et leurs opérations relatives (uniquement celles de cette banque).
                         Si False, conserve les comptes et les opérations en rompant la liaison.
        """
        conn = self.conn_repo.get_by_id(connection_id)
        if not conn:
            return

        # Tentative de révocation auprès de l'API Enable Banking (best-effort)
        if conn.session_id and self.is_configured():
            try:
                client = self.get_client()
                client.delete_session(conn.session_id)
            except Exception as e:
                logger.warning(f"Échec de révocation de la session {conn.session_id} : {e}")

        # Suppression en base (avec ou sans les données de cette banque)
        self.conn_repo.delete(connection_id, delete_data=delete_data)


