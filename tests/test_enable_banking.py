"""Tests unitaires pour l'intégration Enable Banking (Open Banking)."""
import json
import sqlite3
import time
from datetime import date
from unittest.mock import MagicMock, patch

import jwt
import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mageco.db.database import Database
from mageco.models.account import Account, AccountType
from mageco.models.bank_connection import BankConnection
from mageco.models.transaction import TransactionType
from mageco.providers.api.enable_banking import (
    EnableBankingClient,
    EnableBankingProvider,
)
from mageco.providers.api.oauth_server import (
    OAuthCallbackServer,
    ensure_self_signed_cert,
    extract_oauth_params,
)
from mageco.services.enable_banking_service import EnableBankingService


@pytest.fixture
def rsa_key_pem():
    """Génère une clé RSA 2048-bit temporaire au format PEM."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem.decode("utf-8")


@pytest.fixture
def db():
    database = Database(":memory:")
    database.run_migrations()
    yield database
    database.close()


# ----------------------------------------------------------------------
# 1. Tests JWT et Client
# ----------------------------------------------------------------------

def test_jwt_generation(rsa_key_pem):
    app_id = "test-application-uuid-1234"
    client = EnableBankingClient(application_id=app_id, private_key=rsa_key_pem)

    token = client.generate_jwt(expiry_seconds=1800)
    assert isinstance(token, str)

    # Vérification des headers non vérifiés
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256"
    assert header["kid"] == app_id

    # Décodage du payload
    # Pour vérifier avec la clé publique correspondante
    payload = jwt.decode(token, options={"verify_signature": False})
    assert payload["iss"] == "enablebanking.com"
    assert payload["aud"] == "api.enablebanking.com"
    assert "jti" in payload
    assert payload["exp"] > payload["iat"]


def test_client_get_aspsps(rsa_key_pem):
    client = EnableBankingClient(application_id="app-123", private_key=rsa_key_pem)

    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "aspsps": [
            {"name": "Crédit Mutuel", "country": "FR"},
            {"name": "Société Générale", "country": "FR"},
            {"name": "Mock ASPSP", "country": "FI"},
        ]
    }

    with patch("requests.request", return_value=mock_response) as mock_req:
        banks = client.get_aspsps(country="FR", sandbox=True)
        assert len(banks) == 3
        assert banks[0]["name"] == "Crédit Mutuel"

        mock_req.assert_called_once()
        args, kwargs = mock_req.call_args
        assert kwargs["params"] == {"country": "FR", "sandbox": "true"}


def test_client_start_auth(rsa_key_pem):
    client = EnableBankingClient(application_id="app-123", private_key=rsa_key_pem)

    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "url": "https://auth.enablebanking.com/bank/login?auth=xyz",
        "authorization_id": "auth-789",
    }

    with patch("requests.request", return_value=mock_response):
        auth_data = client.start_auth("Société Générale", "FR")
        assert "url" in auth_data
        assert auth_data["url"].startswith("https://")
        assert "state" in auth_data


def test_client_create_session(rsa_key_pem):
    client = EnableBankingClient(application_id="app-123", private_key=rsa_key_pem)

    mock_response = MagicMock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "session_id": "sess-456",
        "accounts": [
            {
                "account_id": "acc-uuid-1",
                "name": "Compte Courant",
                "currency": "EUR",
                "identifications": [{"schemeName": "IBAN", "identification": "FR76123456789"}],
            }
        ],
    }

    with patch("requests.request", return_value=mock_response):
        session = client.create_session("code-xyz")
        assert session["session_id"] == "sess-456"
        assert len(session["accounts"]) == 1


# ----------------------------------------------------------------------
# 2. Tests Serveur OAuth Loopback
# ----------------------------------------------------------------------

def test_oauth_loopback_server():
    server = OAuthCallbackServer(redirect_url="http://127.0.0.1:8899/callback")
    server.start_listening()

    # Effectuer une requête GET simulant la redirection de la banque
    callback_url = "http://127.0.0.1:8899/callback?code=AUTH_TEST_CODE_123&state=STATE_XYZ"
    resp = requests.get(callback_url)
    assert resp.status_code == 200
    assert "Connexion bancaire validée" in resp.text

    code, state, err = server.wait_for_callback(timeout=5.0)
    assert code == "AUTH_TEST_CODE_123"
    assert state == "STATE_XYZ"
    assert err is None


def test_extract_oauth_params():
    # 1. URL complète avec code et state
    url1 = "https://localhost:8080/callback?code=CODE_123&state=STATE_456"
    p1 = extract_oauth_params(url1)
    assert p1["code"] == "CODE_123"
    assert p1["state"] == "STATE_456"
    assert p1["error"] is None

    # 2. URL avec erreur
    url2 = "https://localhost:8080/callback?error=access_denied&error_description=Refuse+par+l+utilisateur"
    p2 = extract_oauth_params(url2)
    assert p2["code"] is None
    assert p2["error"] == "access_denied"
    assert p2["error_description"] == "Refuse par l utilisateur"

    # 3. Query string seule
    qs = "code=ONLY_CODE&state=ONLY_STATE"
    p3 = extract_oauth_params(qs)
    assert p3["code"] == "ONLY_CODE"
    assert p3["state"] == "ONLY_STATE"

    # 4. Code brut
    p4 = extract_oauth_params("  MY_RAW_TOKEN_999  ")
    assert p4["code"] == "MY_RAW_TOKEN_999"

    # 5. Vide
    p5 = extract_oauth_params("")
    assert p5["code"] is None


def test_ensure_self_signed_cert(tmp_path):
    cert_path, key_path = ensure_self_signed_cert(cert_dir=tmp_path)
    assert cert_path.is_file()
    assert key_path.is_file()
    assert cert_path.stat().st_size > 0
    assert key_path.stat().st_size > 0

    # Vérification que le rechargement réutilise les mêmes fichiers
    cert_path2, key_path2 = ensure_self_signed_cert(cert_dir=tmp_path)
    assert cert_path2 == cert_path
    assert key_path2 == key_path


def test_oauth_loopback_server_https(tmp_path):
    cert_path, key_path = ensure_self_signed_cert(cert_dir=tmp_path)
    server = OAuthCallbackServer(
        redirect_url="https://127.0.0.1:8901/callback",
        cert_path=cert_path,
        key_path=key_path,
    )
    server.start_listening()

    callback_url = "https://127.0.0.1:8901/callback?code=HTTPS_CODE_ABC&state=HTTPS_STATE_DEF"
    # Effectuer la requête HTTPS en fournissant le certificat auto-signé pour validation
    resp = requests.get(callback_url, verify=str(cert_path))
    assert resp.status_code == 200
    assert "Connexion bancaire validée" in resp.text

    code, state, err = server.wait_for_callback(timeout=5.0)
    assert code == "HTTPS_CODE_ABC"
    assert state == "HTTPS_STATE_DEF"
    assert err is None


# ----------------------------------------------------------------------
# 3. Tests Parsing EnableBankingProvider
# ----------------------------------------------------------------------

def test_provider_parse_transactions():
    provider = EnableBankingProvider()
    account = Account(id=1, name="Compte Test", bank_name="TestBank", account_type=AccountType.CHECKING)

    raw_items = [
        {
            "bookingDate": "2026-10-10",
            "transactionAmount": {"amount": "45.50", "currency": "EUR"},
            "creditDebitIndicator": "DBIT",
            "remittanceInformation": ["PAIEMENT CB CARREFOUR MARKET"],
            "entryReference": "REF-001",
        },
        {
            "valueDate": "2026-10-12",
            "amount": "2500.00",
            "creditDebitIndicator": "CRDT",
            "creditorName": "ENTREPRISE ACME",
            "remittanceInformation": ["VIREMENT SALAIRE OCTOBRE"],
            "transaction_id": "REF-002",
        },
    ]

    txs = provider.parse_transactions(raw_items, account)
    assert len(txs) == 2

    # Première opération (Débit)
    tx1 = txs[0]
    assert tx1.date == date(2026, 10, 10)
    assert tx1.amount == -45.50
    assert tx1.type == TransactionType.DEBIT
    assert "CARREFOUR" in tx1.label_raw
    assert tx1.reference == "REF-001"
    assert tx1.hash is not None

    # Deuxième opération (Crédit)
    tx2 = txs[1]
    assert tx2.date == date(2026, 10, 12)
    assert tx2.amount == 2500.00
    assert tx2.type == TransactionType.CREDIT
    assert "SALAIRE" in tx2.label_raw
    assert tx2.reference == "REF-002"


def test_provider_parse_transactions_snake_case():
    provider = EnableBankingProvider()
    account = Account(id=1, name="Compte Test", bank_name="Crédit Mutuel", account_type=AccountType.CHECKING)

    raw_items = [
        {
            "booking_date": "2026-10-15",
            "value_date": "2026-10-15",
            "transaction_amount": {"amount": "71.99", "currency": "EUR"},
            "credit_debit_indicator": "DBIT",
            "remittance_information": ["PAIEMENT CB 1410 PARIS HELLOFRESH"],
            "entry_reference": "REF-SNAKE-001",
        },
        {
            "booking_date": "2026-10-13",
            "transaction_amount": {"amount": "1156.28", "currency": "EUR"},
            "credit_debit_indicator": "CRDT",
            "remittance_information": ["VIR ASSURANCE REF0000000001"],
            "entry_reference": "REF-SNAKE-002",
        },
    ]

    txs = provider.parse_transactions(raw_items, account)
    assert len(txs) == 2

    assert txs[0].amount == -71.99
    assert txs[0].type == TransactionType.DEBIT
    assert "HELLOFRESH" in txs[0].label_raw
    assert txs[0].currency == "EUR"

    assert txs[1].amount == 1156.28
    assert txs[1].type == TransactionType.CREDIT
    assert "ASSURANCE" in txs[1].label_raw



# ----------------------------------------------------------------------
# 4. Tests Service EnableBankingService
# ----------------------------------------------------------------------

def test_service_configuration_and_complete_flow(db, rsa_key_pem):
    service = EnableBankingService(db.connection)

    # 1. Sauvegarde des paramètres
    service.save_settings(
        app_id="app-test-uuid",
        key_path=rsa_key_pem,
        env="sandbox",
        redirect_url="http://localhost:8080/callback",
    )
    assert service.is_configured()

    # 2. Test connexion (mocké)
    mock_resp = MagicMock()
    mock_resp.ok = True
    mock_resp.json.return_value = {
        "aspsps": [{"name": "Mock ASPSP", "country": "FI"}]
    }
    with patch("requests.request", return_value=mock_resp):
        ok, msg = service.test_connection()
        assert ok is True
        assert "1 banques détectées" in msg

    # 3. Finalisation d'autorisation (création session & compte)
    mock_session_resp = MagicMock()
    mock_session_resp.ok = True
    mock_session_resp.json.return_value = {
        "session_id": "session-real-123",
        "accounts": [
            {
                "account_id": "ext-acc-uuid-99",
                "name": "Compte Principal Test",
                "currency": "EUR",
                "cashAccountType": "CACC",
                "identifications": [{"schemeName": "IBAN", "identification": "FR763000400001"}],
            }
        ],
    }

    with patch("requests.request", return_value=mock_session_resp):
        conn = service.complete_authorization("auth-code-123", "Société Générale", "FR")
        assert conn.session_id == "session-real-123"
        assert conn.aspsp_name == "Société Générale"

    # Vérification que le compte a bien été créé en base SQLite
    acc = service.account_repo.get_by_external_id("ext-acc-uuid-99")
    assert acc is not None
    assert acc.name == "Compte Principal Test"
    assert acc.account_number == "FR763000400001"
    assert acc.connection_id == conn.id

    # 4. Synchronisation du compte (solde + transactions)
    mock_balances_resp = MagicMock()
    mock_balances_resp.ok = True
    mock_balances_resp.json.return_value = {
        "balances": [
            {
                "balanceAmount": {"amount": "1450.75", "currency": "EUR"},
                "creditDebitIndicator": "CRDT",
                "balanceType": "CLBD",
            }
        ]
    }

    mock_txs_resp = MagicMock()
    mock_txs_resp.ok = True
    mock_txs_resp.json.return_value = {
        "transactions": [
            {
                "bookingDate": "2026-10-14",
                "transactionAmount": {"amount": "32.00", "currency": "EUR"},
                "creditDebitIndicator": "DBIT",
                "remittanceInformation": ["COURSES MONOPRIX"],
                "entryReference": "OP-001",
            }
        ],
        "continuation_key": None,
    }

    def custom_request(method, url, **kwargs):
        if "balances" in url:
            return mock_balances_resp
        if "transactions" in url:
            return mock_txs_resp
        return mock_resp

    with patch("requests.request", side_effect=custom_request):
        res = service.sync_connection(conn.id)
        assert res["inserted_count"] == 1
        assert res["total_found"] == 1

    # Vérification que le solde et la transaction sont à jour en base
    updated_acc = service.account_repo.get_by_id(acc.id)
    assert updated_acc.balance == 1450.75
    assert updated_acc.last_sync is not None

    txs_in_db = service.tx_repo.find_by_account(acc.id)
    assert len(txs_in_db) == 1
    assert txs_in_db[0].amount == -32.00
    assert "MONOPRIX" in txs_in_db[0].label_raw


def test_service_complete_authorization_with_dict_account_id(db, rsa_key_pem):
    service = EnableBankingService(db.connection)
    service.save_settings(
        app_id="app-test-uuid",
        key_path=rsa_key_pem,
        env="production",
        redirect_url="https://localhost:8080/callback",
    )

    # Cas 1 : Production avec account_id sous forme de dict {"iban": "..."} et uid fourni
    mock_session_resp = MagicMock()
    mock_session_resp.ok = True
    mock_session_resp.json.return_value = {
        "session_id": "session-cm-prod-456",
        "accounts": [
            {
                "account_id": {"iban": "FR76100000000000012345601"},
                "uid": "cm-account-uuid-777",
                "name": "Compte Eurocompte Confort",
                "currency": "EUR",
                "cash_account_type": "CACC",
            }
        ],
    }

    with patch("requests.request", return_value=mock_session_resp):
        conn = service.complete_authorization("auth-code-cm", "Crédit Mutuel", "FR")
        assert conn.session_id == "session-cm-prod-456"

    # Vérification que le compte a bien été créé sans erreur 'type dict not supported'
    acc = service.account_repo.get_by_external_id("cm-account-uuid-777")
    assert acc is not None
    assert acc.name == "Compte Eurocompte Confort"
    assert acc.account_number == "FR76100000000000012345601"
    assert isinstance(acc.external_id, str)

    # Cas 2 : Production avec account_id sous forme de dict seul sans uid
    mock_session_resp_no_uid = MagicMock()
    mock_session_resp_no_uid.ok = True
    mock_session_resp_no_uid.json.return_value = {
        "session_id": "session-cm-prod-789",
        "accounts": [
            {
                "account_id": {"iban": "FR76100000000000099999901"},
                "name": "Livret Bleu",
                "currency": "EUR",
                "cash_account_type": "SVGS",
            }
        ],
    }

    with patch("requests.request", return_value=mock_session_resp_no_uid):
        conn2 = service.complete_authorization("auth-code-cm2", "Crédit Mutuel", "FR")
        acc2 = service.account_repo.get_by_account_number("FR76100000000000099999901")
        assert acc2 is not None
        assert acc2.account_type == AccountType.SAVINGS
        assert isinstance(acc2.external_id, str)
        assert not isinstance(acc2.external_id, dict)


def test_delete_bank_connection_keep_data(db):
    service = EnableBankingService(db.connection)
    
    # Créer connexion 1 avec un compte et une transaction
    conn1_id = service.conn_repo.create(BankConnection(
        aspsp_name="Banque 1", aspsp_country="FR", session_id="sess-1", status="ACTIVE"
    ))
    acc1_id = service.account_repo.create(Account(
        name="Compte B1", bank_name="Banque 1", account_type=AccountType.CHECKING, connection_id=conn1_id
    ))
    db.connection.execute(
        "INSERT INTO transactions (account_id, date, label_raw, amount, type) VALUES (?, ?, ?, ?, ?)",
        (acc1_id, "2026-10-10", "TX B1", -15.0, "DEBIT")
    )
    
    # Créer connexion 2 (ou compte manuel) avec un compte et une transaction
    conn2_id = service.conn_repo.create(BankConnection(
        aspsp_name="Banque 2", aspsp_country="FR", session_id="sess-2", status="ACTIVE"
    ))
    acc2_id = service.account_repo.create(Account(
        name="Compte B2", bank_name="Banque 2", account_type=AccountType.CHECKING, connection_id=conn2_id
    ))
    db.connection.execute(
        "INSERT INTO transactions (account_id, date, label_raw, amount, type) VALUES (?, ?, ?, ?, ?)",
        (acc2_id, "2026-10-10", "TX B2", -50.0, "DEBIT")
    )
    db.connection.commit()

    # Supprimer Banque 1 en conservant les données (delete_data=False)
    service.delete_connection(conn1_id, delete_data=False)

    # 1. Connexion 1 supprimée
    assert service.conn_repo.get_by_id(conn1_id) is None
    # 2. Compte 1 conservé avec connection_id=None
    acc1 = service.account_repo.get_by_id(acc1_id)
    assert acc1 is not None
    assert acc1.connection_id is None
    # 3. Transactions du compte 1 conservées
    txs_b1 = db.connection.execute("SELECT * FROM transactions WHERE account_id = ?", (acc1_id,)).fetchall()
    assert len(txs_b1) == 1

    # 4. Aucun effet de bord sur Banque 2
    assert service.conn_repo.get_by_id(conn2_id) is not None
    acc2 = service.account_repo.get_by_id(acc2_id)
    assert acc2 is not None
    assert acc2.connection_id == conn2_id
    txs_b2 = db.connection.execute("SELECT * FROM transactions WHERE account_id = ?", (acc2_id,)).fetchall()
    assert len(txs_b2) == 1


def test_delete_bank_connection_delete_data_no_side_effects(db):
    service = EnableBankingService(db.connection)
    
    # Créer connexion 1 avec un compte et deux transactions
    conn1_id = service.conn_repo.create(BankConnection(
        aspsp_name="Banque À Supprimer", aspsp_country="FR", session_id="sess-del-all", status="ACTIVE"
    ))
    acc1_id = service.account_repo.create(Account(
        name="Compte Déco", bank_name="Banque À Supprimer", account_type=AccountType.CHECKING, connection_id=conn1_id
    ))
    db.connection.execute(
        "INSERT INTO transactions (account_id, date, label_raw, amount, type) VALUES (?, ?, ?, ?, ?)",
        (acc1_id, "2026-10-10", "TX 1", -10.0, "DEBIT")
    )
    db.connection.execute(
        "INSERT INTO transactions (account_id, date, label_raw, amount, type) VALUES (?, ?, ?, ?, ?)",
        (acc1_id, "2026-10-11", "TX 2", -20.0, "DEBIT")
    )
    
    # Créer connexion 2 (autre banque) avec son compte et sa transaction
    conn2_id = service.conn_repo.create(BankConnection(
        aspsp_name="Autre Banque", aspsp_country="FR", session_id="sess-other", status="ACTIVE"
    ))
    acc2_id = service.account_repo.create(Account(
        name="Compte Autre", bank_name="Autre Banque", account_type=AccountType.CHECKING, connection_id=conn2_id
    ))
    db.connection.execute(
        "INSERT INTO transactions (account_id, date, label_raw, amount, type) VALUES (?, ?, ?, ?, ?)",
        (acc2_id, "2026-10-10", "TX Autre", 1500.0, "CREDIT")
    )
    db.connection.commit()

    # Supprimer Banque 1 avec toutes ses données (delete_data=True)
    service.delete_connection(conn1_id, delete_data=True)

    # 1. Connexion 1 supprimée
    assert service.conn_repo.get_by_id(conn1_id) is None
    # 2. Compte 1 supprimé
    assert service.account_repo.get_by_id(acc1_id) is None
    # 3. Opérations du compte 1 supprimées
    txs1 = db.connection.execute("SELECT * FROM transactions WHERE account_id = ?", (acc1_id,)).fetchall()
    assert len(txs1) == 0

    # 4. AUCUN EFFET DE BORD : Autre Banque et ses données restent intactes !
    assert service.conn_repo.get_by_id(conn2_id) is not None
    acc2 = service.account_repo.get_by_id(acc2_id)
    assert acc2 is not None
    assert acc2.connection_id == conn2_id
    txs2 = db.connection.execute("SELECT * FROM transactions WHERE account_id = ?", (acc2_id,)).fetchall()
    assert len(txs2) == 1
    assert txs2[0]["amount"] == 1500.0



