"""Tests dédiés aux correctifs de sécurité (SEC-01..08) et d'intégrité comptable (BUG-01..07)."""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.transaction_repo import TransactionRepository
from mageco.mcp.server import MagecoMCPServer
from mageco.models.account import Account, AccountType
from mageco.models.category import Category, CategoryType
from mageco.models.loan import LoanDetail
from mageco.models.transaction import (
    ScheduledTransaction,
    ScheduleFrequency,
    TransactionSplit,
)
from mageco.providers.api.enable_banking import EnableBankingClient
from mageco.providers.api.oauth_server import OAuthCallbackServer
from mageco.providers.csv.base_csv import parse_localized_amount
from mageco.providers.csv.custom_mapper import (
    CSVImportProfile,
    CustomCSVMapperProvider,
    export_transactions_to_csv,
    list_csv_profiles,
    save_csv_profile,
)
from mageco.providers.ofx.ofx_provider import OFXProvider
from mageco.services.analytics_service import AnalyticsService
from mageco.services.currency_service import CurrencyService
from mageco.services.enable_banking_service import EnableBankingService
from mageco.services.loan_service import LoanService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.services.transaction_service import TransactionService
from mageco.utils.security import (
    is_safe_https_url,
    sanitize_csv_cell,
    validate_finite_amount,
    validate_regex_pattern,
)


def _fresh_db() -> Database:
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    return db


def _make_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_oauth_server_csrf_state_path_and_loopback_hardening():
    # Refus de l'écoute sur toutes les interfaces (0.0.0.0)
    with pytest.raises(ValueError, match="localhost"):
        OAuthCallbackServer(redirect_url="http://0.0.0.0:8911/callback")

    server = OAuthCallbackServer(
        redirect_url="http://127.0.0.1:8912/callback",
        expected_state="EXPECTED_SECRET_STATE",
    )
    server.start_listening()

    # 1. Une requête parasite (/favicon.ico) renvoie 404 sans interrompre le serveur
    fav_resp = requests.get("http://127.0.0.1:8912/favicon.ico", timeout=5)
    assert fav_resp.status_code == 404
    assert not server.event.is_set()

    # 2. Un callback avec un mauvais state CSRF est rejeté en 400
    bad_resp = requests.get("http://127.0.0.1:8912/callback?code=CODE_X&state=WRONG_STATE", timeout=5)
    assert bad_resp.status_code == 400
    code, _, err = server.wait_for_callback(timeout=3.0)
    assert code is None
    assert err is not None and "state" in err.lower()


def test_enable_banking_csrf_state_and_url_validation():
    db = _fresh_db()
    pem = _make_rsa_pem()
    service = EnableBankingService(db.connection)

    with pytest.raises(ValueError):
        service.save_settings("app-id", pem, "sandbox", "http://192.168.1.50:8080/callback")

    service.save_settings("app-id", pem, "sandbox", "http://127.0.0.1:8913/callback")
    assert service.is_configured() is True

    # Régression Linux ENAMETOOLONG : une clé PEM brute sans '/' sur > 255 caractères ne doit jamais planter os.stat()
    long_no_slash_pem = "-----BEGIN PRIVATE KEY-----\n" + ("A" * 400) + "\n-----END PRIVATE KEY-----"
    service.save_settings("app-id", long_no_slash_pem, "sandbox", "http://127.0.0.1:8913/callback")
    assert service.is_configured() is True
    assert EnableBankingClient._load_private_key(long_no_slash_pem) == long_no_slash_pem.encode("utf-8")

    service.save_settings("app-id", pem, "sandbox", "http://127.0.0.1:8913/callback")
    service._pending_oauth_state = "STATE_TOKEN_123"
    with pytest.raises(ValueError, match="CSRF"):
        service.complete_authorization("code-abc", "Banque", "FR", state="TAMPERED")

    # Vérifie que les schémas dangereux sont rejetés
    assert is_safe_https_url("https://auth.enablebanking.com/login") is True
    assert is_safe_https_url("file:///C:/Windows/System32/calc.exe") is False
    assert is_safe_https_url("javascript:alert(1)") is False
    assert is_safe_https_url("http://insecure.example.com/auth") is False

    # Vérifie la protection contre l'injection de chemin dans EnableBankingClient
    client = EnableBankingClient(application_id="app-1", private_key=pem)
    with pytest.raises(ValueError):
        client._sanitize_account_id("../../sessions/other")

    db.close()


def test_mcp_read_only_default_write_token_and_bounds():
    db = _fresh_db()
    conn = db.connection
    acc_id = AccountRepository(conn).create(
        Account(name="Courant", bank_name="SG", account_type=AccountType.CHECKING, initial_balance=500.0)
    )

    # 1. Par défaut : lecture seule (les écritures retournent -32001)
    mcp_ro = MagecoMCPServer(conn)
    resp_denied = mcp_ro.handle_jsonrpc({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "create_transaction",
            "arguments": {"account_id": acc_id, "label": "Test", "amount": -10.0},
        },
    })
    assert resp_denied["error"]["code"] == -32001

    # 2. Avec allow_write + write_token : jeton requis et rejet des montants NaN/Inf
    mcp_rw = MagecoMCPServer(conn, allow_write=True, write_token="SECRET_MCP_TOKEN")
    resp_bad_tok = mcp_rw.handle_jsonrpc({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "create_transaction",
            "arguments": {"account_id": acc_id, "label": "Test", "amount": -10.0, "write_token": "WRONG"},
        },
    })
    assert resp_bad_tok["error"]["code"] == -32001

    resp_nan = mcp_rw.handle_jsonrpc({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "create_transaction",
            "arguments": {
                "account_id": acc_id,
                "label": "Test NaN",
                "amount": float("inf"),
                "write_token": "SECRET_MCP_TOKEN",
            },
        },
    })
    assert "error" in resp_nan

    resp_ok = mcp_rw.handle_jsonrpc({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "create_transaction",
            "arguments": {
                "account_id": acc_id,
                "label": "Café",
                "amount": -2.50,
                "write_token": "SECRET_MCP_TOKEN",
            },
        },
    })
    assert "result" in resp_ok
    assert AccountRepository(conn).get_by_id(acc_id).balance == 497.50

    db.close()


def test_csv_formula_sanitization_and_localized_amounts(tmp_path):
    # Protection CWE-1236 sur l'export CSV
    assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'=")
    assert sanitize_csv_cell("+SUM(A1:A2)").startswith("'+")
    assert sanitize_csv_cell("@SUM(1+1)").startswith("'@")
    assert sanitize_csv_cell("CARREFOUR MARKET") == "CARREFOUR MARKET"

    # Parsing fiable des séparateurs de milliers FR vs EN
    assert parse_localized_amount("1.234,56 €") == 1234.56
    assert parse_localized_amount("-1,234.56") == -1234.56
    assert parse_localized_amount("-45,20") == -45.20
    assert parse_localized_amount("2500.00") == 2500.00
    with pytest.raises(ValueError):
        validate_finite_amount(float("nan"))

    # Inversion de signe CSV personnalisé + conservation de 2 achats identiques le même jour
    db = _fresh_db()
    conn = db.connection
    acc_id = AccountRepository(conn).create(
        Account(name="Courant", bank_name="Test", account_type=AccountType.CHECKING, initial_balance=1000.0)
    )
    csv_path = tmp_path / "same_day_and_invert.csv"
    csv_path.write_text(
        "Date;Libellé;Montant\n"
        "20/11/2026;TICKET METRO;2,15\n"
        "20/11/2026;TICKET METRO;2,15\n"
        "21/11/2026;LOYER;1.200,00\n",
        encoding="utf-8",
    )
    profile = CSVImportProfile(
        name="Profil Inversé",
        delimiter=";",
        date_col=0,
        label_col=1,
        amount_col=2,
        invert_amount=True,
    )
    save_csv_profile(conn, profile)
    loaded_prof = list_csv_profiles(conn)[0]
    assert loaded_prof.invert_amount is True

    tx_service = TransactionService(conn)
    res1 = tx_service.import_file(csv_path, acc_id, provider=CustomCSVMapperProvider(loaded_prof))
    assert res1.inserted_count == 3  # Les 2 tickets de métro du même jour sont bien conservés !
    # Solde : 1000.00 - 2.15 - 2.15 - 1200.00 = -204.30
    assert AccountRepository(conn).get_by_id(acc_id).balance == -204.30

    # Un ré-import du même fichier ignore bien les 3 lignes comme doublons
    res2 = tx_service.import_file(csv_path, acc_id, provider=CustomCSVMapperProvider(loaded_prof))
    assert res2.inserted_count == 0
    assert res2.duplicates_count == 3

    # Export CSV neutralise les formules
    tx_service.create_manual_transaction(acc_id, date(2026, 11, 22), "=HYPERLINK(\"http://x\")", -1.0)
    exp_file = tmp_path / "safe_export.csv"
    export_transactions_to_csv(exp_file, tx_service.tx_repo.find(account_id=acc_id), {acc_id: "Courant"}, {})
    exported_text = exp_file.read_text(encoding="utf-8-sig")
    assert "'=HYPERLINK" in exported_text

    db.close()


def test_initial_balance_bulk_delete_transfers_loans_and_multicurrency():
    db = _fresh_db()
    conn = db.connection
    acc_repo = AccountRepository(conn)
    tx_service = TransactionService(conn)
    fx_service = CurrencyService(conn)
    loan_service = LoanService(conn)
    pat_service = PatrimoineService(conn)
    analytics = AnalyticsService(conn)

    fx_service.set_rate("USD", "EUR", 0.90)

    eur_id = acc_repo.create(
        Account(name="Courant EUR", bank_name="SG", account_type=AccountType.CHECKING, initial_balance=2000.0)
    )
    acc_repo.create(
        Account(name="Compte USD", bank_name="Revolut", account_type=AccountType.SAVINGS, balance=1000.0, currency="USD")
    )
    loan_acc_id = acc_repo.create(
        Account(name="Prêt Immo", bank_name="CM", account_type=AccountType.LOAN, balance=-100000.0)
    )
    assert acc_repo.get_by_id(loan_acc_id).is_on_budget is False

    # 1. Salaire +3000€, Courses -200€, et Virement interne (catégorie 70 = Virement interne) -500€
    tx_service.create_manual_transaction(eur_id, date(2026, 11, 5), "Salaire", 3000.0, category_id=50)
    tx2 = tx_service.create_manual_transaction(eur_id, date(2026, 11, 6), "Courses", -200.0, category_id=2)
    tx3 = tx_service.create_manual_transaction(eur_id, date(2026, 11, 7), "Virement épargne", -500.0, category_id=70)

    # Solde du compte EUR = 2000 (initial) + 3000 - 200 - 500 = 4300 €
    assert acc_repo.get_by_id(eur_id).balance == 4300.0

    # 2. Pointage d'une échéance de prêt : l'amortissement sur le compte LOAN ne doit PAS gonfler les revenus
    loan = loan_service.create_or_update_loan(
        LoanDetail(
            account_id=loan_acc_id,
            initial_amount=120000.0,
            remaining_amount=100000.0,
            interest_rate=3.0,
            duration_months=180,
            start_date=date(2025, 1, 1),
        )
    )
    loan_service.record_payment(loan.id, payment_date=date(2026, 11, 10))

    monthly = TransactionRepository(conn).get_monthly_summary(2026, 11)
    assert monthly["income"] == 3000.0   # Pas de faux revenu issu du prêt !
    assert monthly["expense"] == 200.0   # Le virement interne de -500€ est exclu des dépenses !

    sankey = analytics.get_sankey_flows(year=2026, month=11)
    assert sankey["total_income"] == 3000.0
    assert sankey["total_expense"] == 200.0

    # 3. Patrimoine multi-devises : 1000 USD convertis à 0.90 = 900 EUR
    pat = pat_service.get_summary()
    assert pat.checking_total == 4300.0
    assert pat.savings_total == 900.0

    # 4. Suppression groupée recalcule bien le solde du compte
    tx_service.bulk_delete_transactions([tx2.id, tx3.id])
    assert acc_repo.get_by_id(eur_id).balance == 5000.0  # 2000 + 3000

    # 5. Suppression de catégorie avec réaffectation transfère aussi les splits et échéances
    cat_repo = CategoryRepository(conn)
    c_src = cat_repo.create(Category(name="Cat Source", type=CategoryType.EXPENSE))
    c_dst = cat_repo.create(Category(name="Cat Cible", type=CategoryType.EXPENSE))
    tx_sp = tx_service.create_manual_transaction(eur_id, date(2026, 11, 12), "Achat mixte", -60.0)
    tx_service.split_transaction(
        tx_sp.id,
        [TransactionSplit(category_id=c_src, amount=-40.0), TransactionSplit(category_id=2, amount=-20.0)],
    )
    from mageco.db.repositories.schedule_repo import ScheduleRepository
    sched_repo = ScheduleRepository(conn)
    sc_id = sched_repo.create(
        ScheduledTransaction(
            account_id=eur_id,
            label="Abonnement",
            amount=-10.0,
            next_date=date(2026, 12, 1),
            frequency=ScheduleFrequency.MONTHLY,
            category_id=c_src,
        )
    )
    cat_repo.delete(c_src, reassign_to_id=c_dst)
    splits_after = tx_service.tx_repo.get_splits(tx_sp.id)
    assert any(s.category_id == c_dst for s in splits_after)
    assert sched_repo.get_by_id(sc_id).category_id == c_dst

    db.close()


def test_redos_and_ofx_xxe_guards(tmp_path):
    for dangerous in (r"(a+)+$", r"((a)+)+$", r"(a|a)+$", r"(a|aa)+$"):
        with pytest.raises(ValueError, match="ReDoS"):
            validate_regex_pattern(dangerous)

    # Un motif regex sain reste accepté
    validate_regex_pattern(r"^CARREFOUR\s+(CITY|MARKET)$")

    bad_ofx = tmp_path / "xxe.ofx"
    bad_ofx.write_text(
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><OFX>&xxe;</OFX>',
        encoding="utf-8",
    )
    acc = Account(id=1, name="Test", bank_name="B", account_type=AccountType.CHECKING)
    with pytest.raises(ValueError, match="entités XML"):
        OFXProvider().import_transactions(bad_ofx, acc)

    # Contournement par padding > 8 Ko également bloqué
    padded_ofx = tmp_path / "padded_xxe.ofx"
    padded_ofx.write_bytes(b" " * 12_000 + b"<!DOCTYPE x [<!ENTITY e 'a'>]><OFX></OFX>")
    with pytest.raises(ValueError, match="entités XML"):
        OFXProvider().import_transactions(padded_ofx, acc)


def test_audit_security_fixes_vault_backup_cloud_and_mcp(tmp_path):
    import base64
    import gzip
    import json
    import struct

    from mageco.models.category import CategoryRule, MatchType
    from mageco.providers.cloud.cloud_providers import (
        CloudDestinationConfig,
        DropboxAPIProvider,
        S3CompatibleProvider,
    )
    from mageco.services.backup_service import (
        BACKUP_MAGIC,
        SETTING_BACKUP_CLOUDS,
        BackupService,
        _decompress_bytes,
        _decrypt_backup_bytes,
    )
    from mageco.utils.icon_manager import import_custom_icon
    from mageco.utils.security import validate_xml_no_dtd
    from mageco.utils.vault import VaultLockoutError, VaultManager, is_encrypted_value

    db = _fresh_db()
    conn = db.connection
    try:
        # 1. Migration des secrets Cloud en clair lors de l'initialisation du coffre-fort
        svc = BackupService(conn)
        cfg = CloudDestinationConfig(
            provider_id="s3",
            enabled=True,
            protocol="s3",
            endpoint_url="https://s3.eu-west-3.amazonaws.com",
            bucket="my-bucket",
            username="AKIA_TEST",
            secret="SUPER_SECRET_S3_KEY",
            client_secret="CLIENT_SECRET_PLAIN",
            refresh_token="REFRESH_TOKEN_PLAIN",
        )
        svc.save_cloud_config(cfg)
        raw_before = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (SETTING_BACKUP_CLOUDS,)
        ).fetchone()[0]
        assert "SUPER_SECRET_S3_KEY" in raw_before

        VaultManager.initialize_vault(conn, "MasterVault!2026", iterations=10_000)
        raw_after = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (SETTING_BACKUP_CLOUDS,)
        ).fetchone()[0]
        assert "SUPER_SECRET_S3_KEY" not in raw_after
        assert "CLIENT_SECRET_PLAIN" not in raw_after
        assert "REFRESH_TOKEN_PLAIN" not in raw_after
        parsed_after = json.loads(raw_after)
        assert is_encrypted_value(parsed_after["s3"]["secret"])
        assert is_encrypted_value(parsed_after["s3"]["client_secret"])
        assert is_encrypted_value(parsed_after["s3"]["refresh_token"])
        loaded = svc.get_settings().clouds["s3"]
        assert loaded.secret == "SUPER_SECRET_S3_KEY"

        # 2. Backoff appliqué aussi sur change_master_password et regenerate_recovery_key
        for _ in range(3):
            with pytest.raises(ValueError, match="incorrect"):
                VaultManager.change_master_password(conn, "WrongPass!9999", "NewMaster!2026", iterations=10_000)
        with pytest.raises(VaultLockoutError):
            VaultManager.regenerate_recovery_key(conn, "WrongPass!9999", iterations=10_000)

        # 3. Protection anti-DoS Argon2id (m excessif rejeté avant dérivation)
        bad_hdr = json.dumps({
            "v": 1,
            "kdf": "argon2id",
            "salt": base64.urlsafe_b64encode(b"0123456789abcdef").decode("ascii"),
            "t": 3,
            "m": 99_999_999,
            "p": 4,
            "compression": "none",
            "sha256": "",
        }).encode("utf-8")
        forged_blob = BACKUP_MAGIC + struct.pack(">I", len(bad_hdr)) + bad_hdr + (b"\x00" * 40)
        with pytest.raises(ValueError, match="hors limites"):
            _decrypt_backup_bytes(forged_blob, "MasterVault!2026")

        # 4. Protection anti-bombe de décompression gzip
        bomb_gz = gzip.compress(b"A" * 2048)
        with pytest.raises(ValueError, match="anti-bombe"):
            _decompress_bytes(bomb_gz, "gzip", max_bytes=512)

        # 5. Verrouillage du VaultManager après restauration d'une base utilisant un coffre différent
        other_db = _fresh_db()
        try:
            other_svc = BackupService(other_db.connection)
            other_settings = other_svc.get_settings()
            other_settings.local_dir = str(tmp_path / "other_bkp")
            other_svc.save_settings(other_settings)
            bkp = other_svc.create_local_backup(compression="gzip", apply_retention=False)
        finally:
            other_db.close()

        assert VaultManager.is_unlocked()
        svc.restore_backup(bkp.path, create_safety_backup=False)
        assert not VaultManager.is_unlocked()

        # 6. Confinement de préfixe S3 & Dropbox + rejet DTD XML
        s3 = S3CompatibleProvider(cfg)
        with pytest.raises(ValueError, match="préfixe"):
            s3._resolve_object_key("autre_dossier/secret.db")
        with pytest.raises(ValueError, match="préfixe"):
            s3._resolve_object_key("MAGECO_Backups/../secret.db")

        dbx = DropboxAPIProvider(CloudDestinationConfig(provider_id="dropbox", secret="tok"))
        with pytest.raises(ValueError, match="hors du dossier"):
            dbx._resolve_remote_path("/autres/secret.db")
        with pytest.raises(ValueError, match="DTD"):
            validate_xml_no_dtd(b"<!DOCTYPE a><root/>", context="WebDAV")

        # 7. Validation ReDoS au niveau CategoryRepository.add_rule
        cat_repo = CategoryRepository(conn)
        cat_id = cat_repo.list_all()[0].id
        with pytest.raises(ValueError, match="ReDoS"):
            cat_repo.add_rule(CategoryRule(category_id=cat_id, pattern=r"((a)+)+", match_type=MatchType.REGEX))

        # 8. Rejet SVG contenant <script> lors de l'import d'icône personnalisée
        bad_svg = tmp_path / "evil.svg"
        bad_svg.write_text("<svg><script>alert(1)</script></svg>", encoding="utf-8")
        with pytest.raises(ValueError, match="script"):
            import_custom_icon(str(bad_svg))

        # 9. Rejet params JSON-RPC non-objet dans MagecoMCPServer
        mcp = MagecoMCPServer(conn)
        resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": ["not-a-dict"]})
        assert resp["error"]["code"] == -32602
    finally:
        VaultManager.lock()
        db.close()


def test_point2_and_point3_hardening_and_refactorings(qtbot, tmp_path):
    """Couvre HTTPSOnlyRedirectSession, decrypt_text strict, validation raster, TransactionFilter et workers OAuth2."""
    from mageco.models.transaction import TransactionFilter
    from mageco.providers.cloud.base import HTTPSOnlyRedirectSession
    from mageco.providers.cloud.models import CloudDestinationConfig
    from mageco.services.backup_service import BackupService
    from mageco.ui.dialogs.backup_dialog import BackupCloudDialog
    from mageco.ui.dialogs.backup_workers import CloudTestWorker
    from mageco.utils.icon_manager import import_custom_icon
    from mageco.utils.vault import VaultManager

    # 1. HTTPSOnlyRedirectSession : bloque downgrade HTTP & SSRF public->loopback/privé, autorise HTTPS sûr & même LAN
    sess = HTTPSOnlyRedirectSession()

    def _fake_resp(src_url: str, location: str) -> requests.Response:
        r = requests.Response()
        r.status_code = 302
        r.url = src_url
        r.headers["location"] = location
        return r

    # HTTPS -> HTTPS public autorisé
    assert (
        sess.get_redirect_target(_fake_resp("https://api.example.com/a", "https://cdn.example.com/b"))
        == "https://cdn.example.com/b"
    )
    # Même LAN HTTPS -> HTTPS autorisé (ex. NAS Nextcloud/WebDAV local)
    assert (
        sess.get_redirect_target(_fake_resp("https://192.168.1.20/dav/", "https://192.168.1.20/dav/sub"))
        == "https://192.168.1.20/dav/sub"
    )
    # Downgrade HTTPS -> HTTP bloqué
    with pytest.raises(ValueError, match="HTTPS"):
        sess.get_redirect_target(_fake_resp("https://api.example.com/a", "http://api.example.com/b"))
    # SSRF public -> loopback / réseau privé bloqué
    with pytest.raises(ValueError, match="privée"):
        sess.get_redirect_target(_fake_resp("https://api.example.com/a", "https://127.0.0.1/secret"))
    with pytest.raises(ValueError, match="privée"):
        sess.get_redirect_target(_fake_resp("https://api.example.com/a", "https://169.254.169.254/meta"))

    # 2. Validation stricte QImageReader pour les icônes raster corrompues
    fake_png = tmp_path / "not_an_image.png"
    fake_png.write_bytes(b"THIS IS NOT A PNG FILE")
    with pytest.raises(ValueError, match="invalide ou corrompu"):
        import_custom_icon(str(fake_png))

    db = _fresh_db()
    conn = db.connection
    try:
        # 3. VaultManager.decrypt_text(require_encrypted=True)
        VaultManager.initialize_vault(conn, "StrictVault!2026", iterations=2_000)
        assert VaultManager.decrypt_text("legacy-plain") == "legacy-plain"
        with pytest.raises(ValueError, match="non chiffré"):
            VaultManager.decrypt_text("legacy-plain", require_encrypted=True)
        enc = VaultManager.encrypt_text("secret-strict")
        assert VaultManager.decrypt_text(enc, require_encrypted=True) == "secret-strict"

        # 4. TransactionFilter avec TransactionRepository.find()
        acc_id = AccountRepository(conn).create(
            Account(name="Courant", bank_name="SG", account_type=AccountType.CHECKING)
        )
        tx_svc = TransactionService(conn)
        tx_svc.create_manual_transaction(acc_id, date(2026, 11, 1), "CARREFOUR BIO", -42.50)
        tx_svc.create_manual_transaction(acc_id, date(2026, 11, 2), "BOULANGERIE PAUL", -6.20)
        found = TransactionRepository(conn).find(
            filters=TransactionFilter(account_id=acc_id, search_query="CARREFOUR", limit=10)
        )
        assert len(found) == 1
        assert found[0].label_raw == "CARREFOUR BIO"

        # 5. Persistance thread-safe des tokens OAuth2 rafraîchis depuis un worker Qt
        bkp_svc = BackupService(conn)
        cfg = CloudDestinationConfig(
            provider_id="google_drive",
            enabled=True,
            protocol="api",
            client_id="cid",
            client_secret="csec",
            secret="old_tok",
            refresh_token="old_ref",
        )
        bkp_svc.save_cloud_config(cfg)

        dlg = BackupCloudDialog(conn)
        qtbot.addWidget(dlg)
        dlg._on_worker_tokens_refreshed("google_drive", "new_access_tok", "new_refresh_tok")
        reloaded = bkp_svc.get_settings().clouds["google_drive"]
        assert reloaded.secret == "new_access_tok"
        assert reloaded.refresh_token == "new_refresh_tok"
        dlg.close()

        # Vérifier aussi l'émission du signal tokens_refreshed par CloudTestWorker
        emitted: list[tuple[str, str, str]] = []
        worker = CloudTestWorker(cfg)
        worker.tokens_refreshed.connect(lambda pid, acc, ref: emitted.append((pid, acc, ref)))

        def _fake_build(_cfg, on_token_refreshed=None):
            prov = MagicMock()

            def _test():
                if on_token_refreshed:
                    on_token_refreshed("fresh_a", "fresh_r")
                return True, "OK"

            prov.test_connection.side_effect = _test
            return prov

        with patch("mageco.ui.dialogs.backup_workers.build_cloud_provider", side_effect=_fake_build):
            worker.run()
        assert emitted == [("google_drive", "fresh_a", "fresh_r")]
    finally:
        VaultManager.lock()
        db.close()
