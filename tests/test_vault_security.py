"""Tests unitaires et d'interface pour le coffre-fort local Option B + Code de secours (Key Wrapping AES-256-GCM)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from PySide6.QtWidgets import QDialog, QMessageBox

from mageco.db.database import Database
from mageco.db.repositories.bank_connection_repo import BankConnectionRepository
from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.models.bank_connection import BankConnection
from mageco.services.enable_banking_service import EnableBankingService
from mageco.ui.dialogs.vault_dialog import (
    LAST_RESORT_SQL,
    ChangeMasterPasswordDialog,
    LastResortHelpDialog,
    MasterPasswordSetupDialog,
    MasterPasswordUnlockDialog,
    RegenerateRecoveryKeyDialog,
    ensure_vault_unlocked_at_startup,
)
from mageco.ui.views.settings_view import SettingsView
from mageco.utils.vault import (
    BACKOFF_SCHEDULE_SECONDS,
    ENCRYPTED_EB_KEY_SETTING,
    ENCRYPTED_KEY_PLACEHOLDER,
    KDF_ARGON2ID,
    KDF_PBKDF2,
    MAX_BACKOFF_SECONDS,
    MIN_MASTER_PASSWORD_LENGTH,
    VAULT_KDF_KEY,
    VAULT_KDF_PARAMS_KEY,
    VAULT_VERIFIER_KEY,
    VAULT_WRAPPED_DEK_PWD_KEY,
    VaultLockoutError,
    VaultManager,
    compute_backoff_seconds,
    evaluate_password_strength,
    format_backoff_duration,
    is_encrypted_value,
    validate_master_password,
)

FAST_ITERATIONS = 2_000


@pytest.fixture(autouse=True)
def _ensure_vault_locked():
    VaultManager.lock()
    try:
        yield
    finally:
        VaultManager.lock()


def _fresh_db() -> Database:
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    return db


def _generate_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_vault_init_lock_unlock_and_gcm_tamper_detection():
    db = _fresh_db()
    conn = db.connection
    try:
        assert not VaultManager.is_initialized(conn)
        assert not VaultManager.is_unlocked()
        assert MIN_MASTER_PASSWORD_LENGTH == 12

        # Vérification stricte de la politique (12 caractères, lettre, chiffre, spécial)
        with pytest.raises(ValueError, match="12 caractères"):
            VaultManager.initialize_vault(conn, "Abcdef1!99", iterations=FAST_ITERATIONS)
        with pytest.raises(ValueError, match="1 chiffre"):
            validate_master_password("MotDePasseSansChiffre!")
        with pytest.raises(ValueError, match="1 caractère spécial"):
            validate_master_password("MotDePasse2026SansSpec")
        with pytest.raises(ValueError, match="1 lettre"):
            validate_master_password("123456789012!@#")

        # Vérification du moteur d'évaluation d'entropie
        weak_seq = evaluate_password_strength("azerty12345!")
        strong_pwd = evaluate_password_strength("K9#mP4$xQ7!vR2&tL8")
        assert weak_seq.meets_policy
        assert len(weak_seq.warnings) >= 1
        assert strong_pwd.meets_policy
        assert strong_pwd.score == 4
        assert strong_pwd.entropy_bits > weak_seq.entropy_bits + 30

        rec_code = VaultManager.initialize_vault(
            conn, "MonSecretRobuste!2026", iterations=FAST_ITERATIONS
        )
        assert isinstance(rec_code, str) and len(rec_code) == 29
        assert VaultManager.is_initialized(conn)
        assert VaultManager.has_recovery_key(conn)
        assert VaultManager.is_unlocked()

        ct1 = VaultManager.encrypt_text("secret-iban-session-123")
        ct2 = VaultManager.encrypt_text("secret-iban-session-123")
        assert is_encrypted_value(ct1)
        assert ct1 != ct2
        assert VaultManager.decrypt_text(ct1) == "secret-iban-session-123"
        assert VaultManager.decrypt_text(ct2) == "secret-iban-session-123"

        last_char = "A" if ct1[-1] != "A" else "B"
        tampered = ct1[:-1] + last_char
        with pytest.raises(ValueError, match="AES-256-GCM"):
            VaultManager.decrypt_text(tampered)

        VaultManager.lock()
        assert not VaultManager.is_unlocked()
        with pytest.raises(PermissionError):
            VaultManager.decrypt_text(ct1)
        with pytest.raises(PermissionError):
            VaultManager.encrypt_text("nouveau-secret")

        assert not VaultManager.unlock(conn, "MauvaisMotDePasse123")
        assert not VaultManager.is_unlocked()

        assert VaultManager.unlock(conn, "MonSecretRobuste!2026")
        assert VaultManager.is_unlocked()
        assert VaultManager.decrypt_text(ct1) == "secret-iban-session-123"
    finally:
        db.close()


def test_enable_banking_pem_encrypted_in_db_and_file_deletable(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        VaultManager.initialize_vault(conn, "CoffreFortMageco!99", iterations=FAST_ITERATIONS)
        pem_str = _generate_rsa_pem()
        pem_path = tmp_path / "eb_prod_private.pem"
        pem_path.write_text(pem_str, encoding="utf-8")

        eb_service = EnableBankingService(conn)
        eb_service.save_settings(
            app_id="11111111-2222-3333-4444-555555555555",
            key_path=str(pem_path),
            env="sandbox",
            redirect_url="http://localhost:8080/callback",
        )

        pem_path.unlink()
        assert not pem_path.exists()

        raw_settings = SettingsRepository(conn).get_all()
        assert raw_settings.get("enable_banking_key_path") == ENCRYPTED_KEY_PLACEHOLDER
        enc_blob = raw_settings.get(ENCRYPTED_EB_KEY_SETTING, "")
        assert is_encrypted_value(enc_blob)
        for v in raw_settings.values():
            assert "PRIVATE KEY" not in (v or "")

        assert eb_service.has_encrypted_key()
        assert eb_service.is_configured()
        token = eb_service.get_client().generate_jwt()
        assert isinstance(token, str) and token.count(".") == 2

        VaultManager.lock()
        with pytest.raises(PermissionError):
            eb_service.get_client()

        assert VaultManager.unlock(conn, "CoffreFortMageco!99")
        eb_service.clear_private_key()
        assert not eb_service.has_encrypted_key()
        assert not eb_service.is_configured()
    finally:
        db.close()


def test_forgot_password_recovery_preserves_pem_and_bank_connections(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        recovery_code = VaultManager.initialize_vault(
            conn, "MotDePasseQuiSeraOublie!1", iterations=FAST_ITERATIONS
        )

        pem_file = tmp_path / "temp_eb.pem"
        pem_file.write_text(_generate_rsa_pem(), encoding="utf-8")
        eb_service = EnableBankingService(conn)
        eb_service.save_settings("rec-app-uuid", str(pem_file), "sandbox")
        pem_file.unlink()

        conn_repo = BankConnectionRepository(conn)
        bc = BankConnection(
            aspsp_name="Crédit Mutuel",
            aspsp_country="FR",
            session_id="cm-session-secret-777",
            status="ACTIVE",
            accounts_metadata=[{"uid": "cm-1", "iban": "FR7610278000019988776655443"}],
        )
        conn_repo.create(bc)

        VaultManager.lock()
        assert not VaultManager.is_unlocked()

        with pytest.raises(ValueError, match="incorrect"):
            VaultManager.recover_with_recovery_key(
                conn,
                "AAAA-BBBB-CCCC-DDDD-EEEE-FFFF",
                "NouveauMdpApresOubli!2",
                iterations=FAST_ITERATIONS,
            )
        assert not VaultManager.is_unlocked()

        messy_input = recovery_code.lower().replace("-", "  ")
        VaultManager.recover_with_recovery_key(
            conn, messy_input, "NouveauMdpApresOubli!2", iterations=FAST_ITERATIONS
        )

        assert VaultManager.is_unlocked()
        assert eb_service.get_client().generate_jwt().count(".") == 2
        recovered_bc = conn_repo.get_by_id(bc.id)
        assert recovered_bc is not None
        assert recovered_bc.session_id == "cm-session-secret-777"
        assert recovered_bc.accounts_metadata[0]["iban"] == "FR7610278000019988776655443"

        VaultManager.lock()
        assert not VaultManager.unlock(conn, "MotDePasseQuiSeraOublie!1")
        assert VaultManager.unlock(conn, "NouveauMdpApresOubli!2")

        new_recovery_code = VaultManager.regenerate_recovery_key(
            conn, "NouveauMdpApresOubli!2", iterations=FAST_ITERATIONS
        )
        assert new_recovery_code != recovery_code
        VaultManager.lock()
        with pytest.raises(ValueError, match="incorrect"):
            VaultManager.recover_with_recovery_key(
                conn, recovery_code, "AutreMotDePasse!3", iterations=FAST_ITERATIONS
            )
        VaultManager.recover_with_recovery_key(
            conn, new_recovery_code, "AutreMotDePasse!3", iterations=FAST_ITERATIONS
        )
        assert VaultManager.is_unlocked()
    finally:
        db.close()


def test_legacy_migration_and_master_password_rotation(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        legacy_pem_file = tmp_path / "legacy_key.pem"
        legacy_pem_file.write_text(_generate_rsa_pem(), encoding="utf-8")

        settings_repo = SettingsRepository(conn)
        settings_repo.set("enable_banking_app_id", "legacy-app-id")
        settings_repo.set("enable_banking_key_path", str(legacy_pem_file))

        conn_repo = BankConnectionRepository(conn)
        legacy_conn = BankConnection(
            aspsp_name="Société Générale",
            aspsp_country="FR",
            session_id="plain-session-legacy-001",
            status="ACTIVE",
            accounts_metadata=[{"uid": "acc-1", "iban": "FR7630003000509876543210123"}],
        )
        conn_repo.create(legacy_conn)

        rec_code = VaultManager.initialize_vault(
            conn, "AncienMotDePasse!1", iterations=FAST_ITERATIONS
        )
        legacy_pem_file.unlink()

        old_wrapped_pwd = settings_repo.get(VAULT_WRAPPED_DEK_PWD_KEY)
        old_verifier = settings_repo.get(VAULT_VERIFIER_KEY)

        with pytest.raises(ValueError, match="incorrect"):
            VaultManager.change_master_password(
                conn, "FauxAncien!1", "NouveauMotDePasse!2", iterations=FAST_ITERATIONS
            )

        VaultManager.change_master_password(
            conn, "AncienMotDePasse!1", "NouveauMotDePasse!2", iterations=FAST_ITERATIONS
        )

        assert settings_repo.get(VAULT_WRAPPED_DEK_PWD_KEY) != old_wrapped_pwd
        assert settings_repo.get(VAULT_VERIFIER_KEY) != old_verifier

        VaultManager.lock()
        assert not VaultManager.unlock(conn, "AncienMotDePasse!1")
        assert VaultManager.unlock(conn, "NouveauMotDePasse!2")
        assert EnableBankingService(conn).get_client().generate_jwt().count(".") == 2

        VaultManager.lock()
        VaultManager.recover_with_recovery_key(
            conn, rec_code, "TroisiemeMotDePasse!3", iterations=FAST_ITERATIONS
        )
        assert VaultManager.is_unlocked()
        found = conn_repo.get_by_session_id("plain-session-legacy-001")
        assert found is not None
        assert found.accounts_metadata[0]["iban"] == "FR7630003000509876543210123"
    finally:
        db.close()


def test_vault_qt_dialogs_and_recovery_ui(qtbot):
    db = _fresh_db()
    conn = db.connection
    try:
        setup_dlg = MasterPasswordSetupDialog(conn, iterations=FAST_ITERATIONS)
        qtbot.addWidget(setup_dlg)
        setup_dlg.show()
        qtbot.waitExposed(setup_dlg)

        # Régression d'affichage : un mot courant prévisible ne doit jamais écraser la hauteur des 4 critères
        setup_dlg.password_input.setText("mageco99!Test")
        assert len(setup_dlg.strength_widget.last_result.warnings) >= 1
        assert setup_dlg.strength_widget.crit_len.height() >= 18
        assert setup_dlg.strength_widget.crit_dig.height() >= 18

        setup_dlg.password_input.setText("court")
        setup_dlg.confirm_input.setText("court")
        assert setup_dlg.strength_widget.last_result.score == 1
        assert not setup_dlg.strength_widget.last_result.meets_policy
        setup_dlg._on_submit()
        assert not setup_dlg.error_lbl.isHidden()
        assert not VaultManager.is_initialized(conn)

        setup_dlg.password_input.setText("SuperMasterKey!2026")
        assert setup_dlg.strength_widget.last_result.meets_policy
        assert setup_dlg.strength_widget.last_result.score >= 3
        setup_dlg.confirm_input.setText("SuperMasterKey!2026")
        setup_dlg._on_submit()
        assert setup_dlg.stack.currentIndex() == 1
        rec_code = setup_dlg.generated_recovery_key
        assert rec_code and rec_code in setup_dlg.recovery_code_lbl.text()
        assert not setup_dlg.btn_finish.isEnabled()
        setup_dlg.saved_chk.setChecked(True)
        assert setup_dlg.btn_finish.isEnabled()
        setup_dlg.btn_finish.click()
        assert setup_dlg.result() == QDialog.DialogCode.Accepted
        assert VaultManager.is_unlocked()

        VaultManager.lock()
        unlock_dlg = MasterPasswordUnlockDialog(conn, iterations=FAST_ITERATIONS)
        qtbot.addWidget(unlock_dlg)
        unlock_dlg.show()
        qtbot.waitExposed(unlock_dlg)

        # Vérification des proportions compactes à l'ouverture (non étirée par la page cachée)
        initial_w, initial_h = unlock_dlg.width(), unlock_dlg.height()
        assert 380 <= initial_w <= 430
        assert 200 <= initial_h <= 275

        unlock_dlg.password_input.setText("MauvaisEssai1")
        unlock_dlg._on_unlock()
        assert unlock_dlg.failed_attempts == 1

        unlock_dlg.btn_forgot.click()
        assert unlock_dlg.stack.currentIndex() == 1
        assert unlock_dlg.height() > initial_h + 120
        assert hasattr(unlock_dlg, "btn_last_resort")

        # Retour vers l'écran de connexion -> retrouve ses dimensions compactes
        unlock_dlg.btn_back_login.click()
        assert unlock_dlg.stack.currentIndex() == 0
        assert unlock_dlg.height() <= 275
        unlock_dlg.btn_forgot.click()

        # Vérification du dialogue de dernier recours et de son avertissement explicite de perte définitive
        help_dlg = LastResortHelpDialog(conn, parent=unlock_dlg)
        qtbot.addWidget(help_dlg)
        assert "PERTE DÉFINITIVE" in help_dlg.lbl_danger_warning.text()
        assert "DELETE FROM app_settings" in help_dlg.lbl_sql.text()
        assert LAST_RESORT_SQL == help_dlg.lbl_sql.text()
        help_dlg._copy_sql()

        unlock_dlg.recovery_code_input.setText("AAAA-BBBB-CCCC-DDDD-EEEE-FFFF")
        unlock_dlg.rec_new_pwd_input.setText("MdpRecupereViaUI!2026")
        assert unlock_dlg.rec_strength_widget.last_result.meets_policy
        assert unlock_dlg.rec_strength_widget.last_result.score >= 3
        unlock_dlg.rec_confirm_pwd_input.setText("MdpRecupereViaUI!2026")
        unlock_dlg._on_recover()
        assert unlock_dlg.failed_attempts == 2
        assert "3 essai(s)" in unlock_dlg.rec_error_lbl.text()

        unlock_dlg.recovery_code_input.setText(rec_code)
        unlock_dlg._on_recover()
        assert unlock_dlg.result() == QDialog.DialogCode.Accepted
        assert VaultManager.is_unlocked()

        VaultManager.lock()
        fake_clock = [1_700_000_000.0]
        with patch("mageco.utils.vault._now", side_effect=lambda: fake_clock[0]):
            lockout_dlg = MasterPasswordUnlockDialog(conn, iterations=FAST_ITERATIONS)
            qtbot.addWidget(lockout_dlg)
            with patch.object(QMessageBox, "critical") as mock_crit:
                for attempt in range(MasterPasswordUnlockDialog.MAX_ATTEMPTS):
                    lockout_dlg.password_input.setText("ToujoursFaux!")
                    lockout_dlg._on_unlock()
                    # Après le 3e et 4e échec, un délai progressif s'active -> avancer l'horloge simulée
                    if attempt in (2, 3):
                        assert not lockout_dlg.btn_unlock.isEnabled()
                        fake_clock[0] += 60.0
                        lockout_dlg._on_cooldown_tick()
                        assert lockout_dlg.btn_unlock.isEnabled()
                assert mock_crit.called
                assert lockout_dlg.result() == QDialog.DialogCode.Rejected

            # Encore bloqué immédiatement après le 5e échec (délai de 30 s persisté)
            with pytest.raises(VaultLockoutError):
                VaultManager.unlock(conn, "MdpRecupereViaUI!2026")

            # Une fois le délai de 30 s écoulé, le déverrouillage réussit et remet le compteur à 0
            fake_clock[0] += 31.0
            assert VaultManager.unlock(conn, "MdpRecupereViaUI!2026")
            assert VaultManager.get_backoff_state(conn) == (0, 0.0)
        regen_dlg = RegenerateRecoveryKeyDialog(conn, iterations=FAST_ITERATIONS)
        qtbot.addWidget(regen_dlg)
        regen_dlg.current_input.setText("MdpRecupereViaUI!2026")
        regen_dlg._on_generate()
        assert regen_dlg.stack.currentIndex() == 1
        assert regen_dlg.generated_recovery_key != rec_code
        regen_dlg.saved_chk.setChecked(True)
        regen_dlg.btn_done.click()
        assert regen_dlg.result() == QDialog.DialogCode.Accepted

        change_dlg = ChangeMasterPasswordDialog(conn, iterations=FAST_ITERATIONS)
        qtbot.addWidget(change_dlg)
        change_dlg.current_input.setText("MdpRecupereViaUI!2026")
        change_dlg.new_input.setText("NouvelleCleMaitre!2027")
        change_dlg.confirm_input.setText("NouvelleCleMaitre!2027")
        change_dlg._on_save()
        assert change_dlg.result() == QDialog.DialogCode.Accepted

        eb_service = EnableBankingService(conn)
        eb_service.save_settings("ui-app-id", _generate_rsa_pem(), "sandbox")

        settings_view = SettingsView(conn)
        qtbot.addWidget(settings_view)
        assert "Code de secours actif" in settings_view.lbl_vault_status.text()
        assert settings_view.input_eb_key_path.text() == ENCRYPTED_KEY_PLACEHOLDER

        with patch.object(QMessageBox, "information"):
            settings_view._clear_eb_key()
        assert not eb_service.has_encrypted_key()

        # Fermeture sans mot de passe (croix X / Quitter / Ctrl+C) -> sortie propre False sans exception
        VaultManager.lock()
        with patch.object(MasterPasswordUnlockDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            assert ensure_vault_unlocked_at_startup(conn) is False
        with patch.object(MasterPasswordUnlockDialog, "exec", side_effect=KeyboardInterrupt):
            assert ensure_vault_unlocked_at_startup(conn) is False
    finally:
        db.close()


def test_vault_progressive_backoff_and_ui_countdown(qtbot):
    """Vérifie le barème du délai progressif, sa persistance en base et le compte à rebours UI."""
    # 1. Barème exact et formatage lisible
    assert [compute_backoff_seconds(i) for i in range(1, 10)] == [0, 0, 5, 15, 30, 60, 120, 300, 300]
    assert compute_backoff_seconds(0) == 0
    assert BACKOFF_SCHEDULE_SECONDS[-1] == MAX_BACKOFF_SECONDS == 300
    assert format_backoff_duration(4.2) == "5 s"
    assert format_backoff_duration(60.0) == "1 min"
    assert format_backoff_duration(90.0) == "1 min 30 s"

    db = _fresh_db()
    conn = db.connection
    try:
        fake_clock = [1_750_000_000.0]
        with patch("mageco.utils.vault._now", side_effect=lambda: fake_clock[0]):
            VaultManager.initialize_vault(
                conn, "CoffreBackoff!2026", iterations=FAST_ITERATIONS
            )
            VaultManager.lock()

            # Essais 1 et 2 : 0 s de délai (tolérance faute de frappe)
            assert not VaultManager.unlock(conn, "Mauvais1")
            assert VaultManager.get_backoff_state(conn) == (1, 0.0)
            assert not VaultManager.unlock(conn, "Mauvais2")
            assert VaultManager.get_backoff_state(conn) == (2, 0.0)

            # Essai 3 : déclenche un délai de 5 s
            assert not VaultManager.unlock(conn, "Mauvais3")
            attempts, rem = VaultManager.get_backoff_state(conn)
            assert attempts == 3
            assert 4.5 <= rem <= 5.0

            # Pendant le délai actif, même le bon mot de passe est bloqué par VaultLockoutError
            with pytest.raises(VaultLockoutError) as exc_info:
                VaultManager.unlock(conn, "CoffreBackoff!2026")
            assert exc_info.value.remaining_seconds > 0

            # Persistance : ouvrir un nouveau dialogue de déverrouillage restaure immédiatement le compte à rebours
            dlg = MasterPasswordUnlockDialog(conn, iterations=FAST_ITERATIONS)
            qtbot.addWidget(dlg)
            assert not dlg.btn_unlock.isEnabled()
            assert not dlg.password_input.isEnabled()
            assert "Patienter" in dlg.btn_unlock.text()
            assert "5 s" in dlg.error_lbl.text()

            # 2 s plus tard -> 3 s restantes affichées
            fake_clock[0] += 2.0
            dlg._on_cooldown_tick()
            assert not dlg.btn_unlock.isEnabled()
            assert "3 s" in dlg.btn_unlock.text()

            # Expiration du délai -> boutons et champs réactivés
            fake_clock[0] += 3.5
            dlg._on_cooldown_tick()
            assert dlg.btn_unlock.isEnabled()
            assert dlg.password_input.isEnabled()
            assert dlg.btn_unlock.text() == "🔓 Déverrouiller"

            # 4e échec via UI -> 15 s
            dlg.password_input.setText("Mauvais4")
            dlg._on_unlock()
            assert not dlg.btn_unlock.isEnabled()
            assert "15 s" in dlg.error_lbl.text()

            # Sécurité dérive d'horloge arrière : la durée restante reste bornée à MAX_BACKOFF_SECONDS
            fake_clock[0] -= 10_000.0
            _, clamped = VaultManager.get_backoff_state(conn)
            assert clamped == float(MAX_BACKOFF_SECONDS)

            # Déverrouillage réussi après expiration -> réinitialise le compteur et le verrouillage
            fake_clock[0] += 10_020.0
            dlg._on_cooldown_tick()
            dlg.password_input.setText("CoffreBackoff!2026")
            dlg._on_unlock()
            assert dlg.result() == QDialog.DialogCode.Accepted
            assert VaultManager.is_unlocked()
            assert VaultManager.get_backoff_state(conn) == (0, 0.0)
            dlg.close()
    finally:
        db.close()


def test_vault_argon2id_default_and_transparent_pbkdf2_migration():
    """Vérifie Argon2id par défaut (cryptography 50+) et la migration transparente depuis PBKDF2."""
    # 1. Nouveau coffre-fort -> Argon2id par défaut
    db1 = _fresh_db()
    conn1 = db1.connection
    try:
        rec_code = VaultManager.initialize_vault(conn1, "Argon2idRobuste!2026")
        assert VaultManager.get_kdf_algorithm(conn1) == KDF_ARGON2ID
        assert VaultManager.get_kdf_label(conn1) == "Argon2id"
        settings1 = SettingsRepository(conn1)
        assert settings1.get(VAULT_KDF_KEY) == KDF_ARGON2ID
        assert "m=65536" in (settings1.get(VAULT_KDF_PARAMS_KEY) or "")

        token = VaultManager.encrypt_text("secret-argon2id-check")
        VaultManager.lock()
        assert not VaultManager.unlock(conn1, "MauvaisMotDePasse!99")
        assert VaultManager.unlock(conn1, "Argon2idRobuste!2026")
        assert VaultManager.decrypt_text(token) == "secret-argon2id-check"

        # Récupération via code de secours Argon2id
        VaultManager.lock()
        VaultManager.recover_with_recovery_key(conn1, rec_code, "NouveauArgon2id!2026")
        assert VaultManager.get_kdf_algorithm(conn1) == KDF_ARGON2ID
        assert VaultManager.decrypt_text(token) == "secret-argon2id-check"
    finally:
        db1.close()

    # 2. Base historique PBKDF2 (sans clé vault_kdf) -> migration transparente vers Argon2id au déverrouillage
    db2 = _fresh_db()
    conn2 = db2.connection
    try:
        rec_legacy = VaultManager.initialize_vault(
            conn2, "AncienPbkdf2!2026", iterations=FAST_ITERATIONS
        )
        # Simuler une ancienne base créée avant l'introduction de vault_kdf
        conn2.execute(
            "DELETE FROM app_settings WHERE key IN (?, ?)",
            (VAULT_KDF_KEY, VAULT_KDF_PARAMS_KEY),
        )
        conn2.commit()
        assert VaultManager.get_kdf_algorithm(conn2) == KDF_PBKDF2

        legacy_secret = VaultManager.encrypt_text("session-bancaire-legacy")
        VaultManager.lock()

        # Déverrouillage : lit via PBKDF2 et migre atomiquement l'enveloppe mot de passe vers Argon2id
        assert VaultManager.unlock(conn2, "AncienPbkdf2!2026")
        assert VaultManager.get_kdf_algorithm(conn2) == KDF_ARGON2ID
        assert VaultManager.decrypt_text(legacy_secret) == "session-bancaire-legacy"

        # Un second déverrouillage utilise directement Argon2id
        VaultManager.lock()
        assert VaultManager.unlock(conn2, "AncienPbkdf2!2026")
        assert VaultManager.decrypt_text(legacy_secret) == "session-bancaire-legacy"

        # L'ancien code de secours PBKDF2 reste fonctionnel et ré-enveloppe le nouveau mot de passe en Argon2id
        VaultManager.lock()
        VaultManager.recover_with_recovery_key(conn2, rec_legacy, "PostMigration!2026")
        assert VaultManager.get_kdf_algorithm(conn2) == KDF_ARGON2ID
        assert VaultManager.decrypt_text(legacy_secret) == "session-bancaire-legacy"
    finally:
        db2.close()
