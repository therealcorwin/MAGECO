"""Tests unitaires et d'interface pour les sauvegardes locales et serveurs Cloud distants."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.settings_repo import SettingsRepository
from mageco.models.account import Account, AccountType
from mageco.providers.cloud import (
    CLOUD_PROVIDERS_BY_ID,
    CLOUD_PROVIDERS_CATALOG,
    CloudDestinationConfig,
    DropboxAPIProvider,
    GoogleDriveAPIProvider,
    OneDriveAPIProvider,
    PCloudAPIProvider,
    RemoteBackupEntry,
    S3CompatibleProvider,
    WebDAVCloudProvider,
    build_cloud_provider,
    build_oauth_authorization_url,
    default_pcloud_endpoint,
    exchange_oauth_code,
    generate_pkce_pair,
)
from mageco.services.backup_service import (
    SETTING_BACKUP_CLOUDS,
    ZSTD_AVAILABLE,
    BackupService,
    inspect_backup_file,
)
from mageco.ui.dialogs.backup_dialog import BackupCloudDialog
from mageco.ui.views.settings_view import SettingsView
from mageco.utils.vault import VaultManager, is_encrypted_value


@pytest.fixture(autouse=True)
def _clean_vault():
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


def _mock_response(
    *,
    status_code: int = 200,
    json_data: dict | None = None,
    content: bytes = b"",
    chunks: list[bytes] | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = content
    resp.json.return_value = json_data if json_data is not None else {}
    resp.raise_for_status.return_value = None
    resp.iter_content.return_value = iter(chunks if chunks is not None else [content])
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_remote_cloud_catalog_includes_major_clouds_and_pcloud():
    ids = {spec.id for spec in CLOUD_PROVIDERS_CATALOG}
    expected = {
        "pcloud",
        "google_drive",
        "onedrive",
        "dropbox",
        "kdrive",
        "nextcloud_webdav",
        "s3",
    }
    assert ids == expected
    pcloud = CLOUD_PROVIDERS_BY_ID["pcloud"]
    assert pcloud.protocols == ("api", "webdav")
    assert pcloud.supports_oauth2 is True
    assert pcloud.supports_region is True
    assert default_pcloud_endpoint("api", "eu") == "https://eapi.pcloud.com"
    assert default_pcloud_endpoint("api", "us") == "https://api.pcloud.com"
    assert default_pcloud_endpoint("webdav", "eu") == "https://ewebdav.pcloud.com"
    assert default_pcloud_endpoint("webdav", "us") == "https://webdav.pcloud.com"


def test_local_backup_compression_formats_and_restore(tmp_path: Path, subtests):
    db = _fresh_db()
    conn = db.connection
    try:
        repo = AccountRepository(conn)
        acc_id = repo.create(
            Account(
                name="Compte Principal",
                bank_name="Crédit Mutuel",
                account_type=AccountType.CHECKING,
                balance=1500.0,
            )
        )
        svc = BackupService(conn)
        settings = svc.get_settings()
        settings.local_dir = str(tmp_path / "backups")
        svc.save_settings(settings)

        formats = ["gzip", "none"]
        if ZSTD_AVAILABLE:
            formats.insert(0, "zstd")

        for fmt in formats:
            with subtests.test(compression=fmt):
                info = svc.create_local_backup(compression=fmt, apply_retention=False)
                assert info.path.is_file()
                assert info.compression == fmt
                assert not info.encrypted

                conn.execute("UPDATE accounts SET name = 'MODIFIE' WHERE id = ?", (acc_id,))
                conn.commit()
                assert repo.get_by_id(acc_id).name == "MODIFIE"

                safety_path = svc.restore_backup(info.path, create_safety_backup=True)
                assert safety_path is not None and safety_path.is_file()
                assert "mageco_pre_restore_" in safety_path.name
                assert repo.get_by_id(acc_id).name == "Compte Principal"
    finally:
        db.close()


def test_encrypted_backup_argon2id_aesgcm_and_tamper_detection(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        repo = AccountRepository(conn)
        acc_id = repo.create(
            Account(
                name="Livret Secret",
                bank_name="N26",
                account_type=AccountType.SAVINGS,
                balance=4200.0,
            )
        )
        svc = BackupService(conn)
        settings = svc.get_settings()
        settings.local_dir = str(tmp_path / "enc_backups")
        svc.save_settings(settings)

        with pytest.raises(ValueError, match="12 caractères"):
            svc.create_local_backup(encrypt_password="court")

        info = svc.create_local_backup(
            encrypt_password="MotDePasseBackup!2026",
            argon2_iterations=1,
            argon2_memory_kib=16_384,
            argon2_lanes=2,
        )
        assert info.encrypted is True
        assert info.filename.endswith(".mageco.bak")
        meta = inspect_backup_file(info.path)
        assert meta["encrypted"] is True
        assert meta["kdf"] == "argon2id"

        with pytest.raises(ValueError, match="déchiffrement"):
            svc.restore_backup(info.path, password="MauvaisPassword!99", create_safety_backup=False)

        tampered = tmp_path / "tampered.mageco.bak"
        raw = bytearray(info.path.read_bytes())
        raw[-1] ^= 0xFF
        tampered.write_bytes(bytes(raw))
        with pytest.raises(ValueError, match="déchiffrement"):
            svc.restore_backup(tampered, password="MotDePasseBackup!2026", create_safety_backup=False)

        conn.execute("UPDATE accounts SET name = 'EFFACE' WHERE id = ?", (acc_id,))
        conn.commit()
        svc.restore_backup(info.path, password="MotDePasseBackup!2026", create_safety_backup=False)
        assert repo.get_by_id(acc_id).name == "Livret Secret"
    finally:
        db.close()


def test_restore_rejects_invalid_or_non_mageco_files(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        svc = BackupService(conn)
        bad_file = tmp_path / "fake.db"
        bad_file.write_bytes(b"not a sqlite database at all")
        with pytest.raises(ValueError, match="SQLite"):
            svc.restore_backup(bad_file, create_safety_backup=False)

        import sqlite3

        other_db = tmp_path / "other.db"
        c = sqlite3.connect(str(other_db))
        c.execute("CREATE TABLE foo (id INTEGER)")
        c.commit()
        c.close()
        with pytest.raises(ValueError, match="tables manquantes"):
            svc.restore_backup(other_db, create_safety_backup=False)
    finally:
        db.close()


def test_retention_policy_preserves_pre_restore_backups(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        svc = BackupService(conn)
        bdir = tmp_path / "ret"
        settings = svc.get_settings()
        settings.local_dir = str(bdir)
        settings.retention_count = 2
        svc.save_settings(settings)

        svc.create_local_backup(prefix="mageco_pre_restore", apply_retention=False)
        for _ in range(4):
            svc.create_local_backup(apply_retention=True)

        all_files = svc.list_local_backups(bdir)
        regular = [b for b in all_files if b.filename.startswith("mageco_backup_")]
        pre_restore = [b for b in all_files if b.filename.startswith("mageco_pre_restore_")]
        assert len(regular) == 2
        assert len(pre_restore) == 1
    finally:
        db.close()


def test_all_remote_cloud_secrets_encrypted_by_vault():
    db = _fresh_db()
    conn = db.connection
    try:
        VaultManager.initialize_vault(conn, "CoffreCloud!2026", iterations=2_000)
        svc = BackupService(conn)
        svc.save_cloud_config(
            CloudDestinationConfig(
                provider_id="google_drive",
                enabled=True,
                protocol="api",
                client_id="gd-client-id",
                client_secret="gd-super-client-secret",
                secret="gd-access-token-xyz",
                refresh_token="gd-refresh-token-abc",
            )
        )
        raw_json = SettingsRepository(conn).get(SETTING_BACKUP_CLOUDS) or ""
        assert "gd-super-client-secret" not in raw_json
        assert "gd-access-token-xyz" not in raw_json
        assert "gd-refresh-token-abc" not in raw_json

        stored = json.loads(raw_json)["google_drive"]
        assert is_encrypted_value(stored["client_secret"])
        assert is_encrypted_value(stored["secret"])
        assert is_encrypted_value(stored["refresh_token"])

        loaded = svc.get_settings().clouds["google_drive"]
        assert loaded.client_id == "gd-client-id"
        assert loaded.client_secret == "gd-super-client-secret"
        assert loaded.secret == "gd-access-token-xyz"
        assert loaded.refresh_token == "gd-refresh-token-abc"

        VaultManager.lock()
        with pytest.raises(PermissionError):
            svc.save_cloud_config(
                CloudDestinationConfig(
                    provider_id="pcloud",
                    enabled=True,
                    protocol="webdav",
                    username="alice@pcloud.eu",
                    secret="plaintext-attempt",
                )
            )
    finally:
        db.close()


def test_oauth2_url_pkce_code_exchange_and_auto_refresh(subtests):
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43 and len(challenge) >= 43

    for pid in ("pcloud", "google_drive", "onedrive", "dropbox"):
        with subtests.test(oauth_url=pid):
            cfg = CloudDestinationConfig(
                provider_id=pid,
                protocol="api",
                client_id="app-123",
                client_secret="sec-456",
                region="eu",
            )
            url = build_oauth_authorization_url(cfg, state="st-xyz", code_challenge=challenge)
            assert url.startswith("https://")
            assert "client_id=app-123" in url
            assert "state=st-xyz" in url

    # Test code exchange pCloud EU
    mock_sess = MagicMock()
    mock_sess.post.return_value = _mock_response(
        json_data={"result": 0, "access_token": "pcloud_new_tok"}
    )
    res = exchange_oauth_code(
        CloudDestinationConfig(provider_id="pcloud", client_id="cid", client_secret="csec", region="eu"),
        "CODE_123",
        session=mock_sess,
    )
    assert res["access_token"] == "pcloud_new_tok"

    # Test renouvellement automatique sur HTTP 401 (Google Drive)
    refreshed_calls: list[tuple[str, str]] = []
    gd_cfg = CloudDestinationConfig(
        provider_id="google_drive",
        protocol="api",
        client_id="cid",
        client_secret="csec",
        secret="expired_tok",
        refresh_token="valid_refresh_tok",
    )
    provider = build_cloud_provider(
        gd_cfg, on_token_refreshed=lambda a, r: refreshed_calls.append((a, r))
    )
    provider._session = MagicMock()
    provider._session.get.side_effect = [
        _mock_response(status_code=401),
        _mock_response(status_code=200, json_data={"user": {"emailAddress": "alice@gmail.com"}}),
    ]
    provider._session.post.return_value = _mock_response(
        json_data={"access_token": "fresh_tok_999", "refresh_token": "valid_refresh_tok"}
    )
    ok, msg = provider.test_connection()
    assert ok is True and "alice@gmail.com" in msg
    assert refreshed_calls == [("fresh_tok_999", "valid_refresh_tok")]


def test_pcloud_remote_api_and_webdav_modes(tmp_path: Path):
    # 1. Mode API REST pCloud EU & US
    cfg_eu = CloudDestinationConfig(
        provider_id="pcloud",
        enabled=True,
        protocol="api",
        region="eu",
        remote_folder="MAGECO_Backups",
        secret="tok_pcloud_123",
    )
    provider = build_cloud_provider(cfg_eu)
    assert isinstance(provider, PCloudAPIProvider)
    assert provider.base_url == "https://eapi.pcloud.com"

    cfg_us = CloudDestinationConfig(provider_id="pcloud", protocol="api", region="us", secret="tok")
    assert build_cloud_provider(cfg_us).base_url == "https://api.pcloud.com"

    sample = tmp_path / "mageco_backup_20261208_120000.db.zst"
    sample.write_bytes(b"zstd-payload")

    provider._session = MagicMock()
    provider._session.get.side_effect = [
        _mock_response(json_data={"result": 0, "email": "alice@pcloud.eu", "quota": 10 * 1024**3, "usedquota": 2 * 1024**3}),
        _mock_response(json_data={"result": 0, "metadata": {"folderid": 777}}),
        _mock_response(json_data={"result": 0, "metadata": {"folderid": 777}}),
        _mock_response(
            json_data={
                "result": 0,
                "metadata": {
                    "contents": [
                        {"isfolder": False, "fileid": 9001, "name": sample.name, "size": 12, "modified": "2026-12-08"},
                        {"isfolder": False, "fileid": 9002, "name": "notes.txt", "size": 5},
                    ]
                },
            }
        ),
        _mock_response(json_data={"result": 0, "hosts": ["e-dl.pcloud.com"], "path": "/dl/backup.db.zst"}),
        _mock_response(chunks=[b"zstd-", b"payload"]),
        _mock_response(json_data={"result": 0}),
    ]
    provider._session.post.return_value = _mock_response(
        json_data={"result": 0, "metadata": [{"fileid": 9001, "name": sample.name, "size": 12, "modified": "2026-12-08"}]}
    )

    ok, msg = provider.test_connection()
    assert ok is True and "alice@pcloud.eu" in msg
    assert provider.upload(sample).remote_id == "9001"
    assert len(provider.list_backups()) == 1
    assert provider.download("9001", tmp_path / "downloaded.db.zst").read_bytes() == b"zstd-payload"
    assert provider.delete("9001") is True

    # 2. Mode WebDAV HTTPS pCloud EU
    cfg_dav = CloudDestinationConfig(
        provider_id="pcloud",
        protocol="webdav",
        region="eu",
        username="alice@pcloud.eu",
        secret="pcloud-webdav-pass",
    )
    dav_provider = build_cloud_provider(cfg_dav)
    assert isinstance(dav_provider, WebDAVCloudProvider)
    assert dav_provider._base_url() == "https://ewebdav.pcloud.com"


def test_dropbox_gdrive_onedrive_webdav_and_s3_sigv4_providers(tmp_path: Path, subtests):
    sample = tmp_path / "mageco_backup_20261208_120000.db.zst"
    sample.write_bytes(b"backup-bytes")

    with subtests.test("dropbox_api"):
        p = build_cloud_provider(CloudDestinationConfig(provider_id="dropbox", protocol="api", secret="dbx_tok"))
        assert isinstance(p, DropboxAPIProvider)
        p._session = MagicMock()
        p._session.post.side_effect = [
            _mock_response(json_data={"email": "user@dropbox.com"}),
            _mock_response(json_data={"path_lower": "/mageco_backups/a.db.zst", "name": sample.name, "size": 12}),
            _mock_response(json_data={"entries": [{".tag": "file", "name": sample.name, "path_lower": "/mageco_backups/a.db.zst", "size": 12}]}),
            _mock_response(chunks=[b"backup-bytes"]),
            _mock_response(json_data={"metadata": {}}),
        ]
        ok, msg = p.test_connection()
        assert ok and "dropbox" in msg.lower()
        assert p.upload(sample).name == sample.name
        assert len(p.list_backups()) == 1
        assert p.download("/mageco_backups/a.db.zst", tmp_path / "dbx.db.zst").read_bytes() == b"backup-bytes"
        assert p.delete("/mageco_backups/a.db.zst") is True

    with subtests.test("google_drive_api"):
        p = build_cloud_provider(CloudDestinationConfig(provider_id="google_drive", protocol="api", secret="gd_tok"))
        assert isinstance(p, GoogleDriveAPIProvider)
        p._session = MagicMock()
        p._session.get.side_effect = [
            _mock_response(json_data={"user": {"emailAddress": "user@gmail.com"}}),
            _mock_response(json_data={"files": [{"id": "folder_1"}]}),
            _mock_response(json_data={"files": [{"id": "folder_1"}]}),
            _mock_response(json_data={"files": [{"id": "file_1", "name": sample.name, "size": "12"}]}),
            _mock_response(chunks=[b"backup-bytes"]),
        ]
        p._session.post.return_value = _mock_response(json_data={"id": "file_1", "name": sample.name, "size": "12"})
        p._session.delete.return_value = _mock_response()
        ok, msg = p.test_connection()
        assert ok and "user@gmail.com" in msg
        assert p.upload(sample).remote_id == "file_1"
        assert len(p.list_backups()) == 1
        assert p.download("file_1", tmp_path / "gd.db.zst").read_bytes() == b"backup-bytes"
        assert p.delete("file_1") is True

    with subtests.test("onedrive_api"):
        p = build_cloud_provider(CloudDestinationConfig(provider_id="onedrive", protocol="api", secret="od_tok"))
        assert isinstance(p, OneDriveAPIProvider)
        p._session = MagicMock()
        p._session.get.side_effect = [
            _mock_response(json_data={"owner": {"user": {"displayName": "Jean Dupont"}}}),
            _mock_response(json_data={"value": [{"id": "item_1", "name": sample.name, "size": 12}]}),
            _mock_response(chunks=[b"backup-bytes"]),
        ]
        p._session.put.return_value = _mock_response(json_data={"id": "item_1", "name": sample.name, "size": 12})
        p._session.delete.return_value = _mock_response()
        ok, msg = p.test_connection()
        assert ok and "Jean Dupont" in msg
        assert p.upload(sample).remote_id == "item_1"
        assert len(p.list_backups()) == 1
        assert p.download("item_1", tmp_path / "od.db.zst").read_bytes() == b"backup-bytes"
        assert p.delete("item_1") is True

    with subtests.test("webdav_https_only_and_xml_list"):
        bad = build_cloud_provider(
            CloudDestinationConfig(
                provider_id="nextcloud_webdav",
                protocol="webdav",
                endpoint_url="http://insecure.local/dav",
                username="u",
                secret="p",
            )
        )
        assert bad.test_connection()[0] is False

        p = build_cloud_provider(
            CloudDestinationConfig(
                provider_id="kdrive",
                protocol="webdav",
                endpoint_url="https://connect.drive.infomaniak.com",
                username="alice",
                secret="app-pass",
            )
        )
        assert isinstance(p, WebDAVCloudProvider)
        xml_body = f"""<?xml version="1.0"?>
        <d:multistatus xmlns:d="DAV:">
          <d:response>
            <d:href>/MAGECO_Backups/{sample.name}</d:href>
            <d:propstat><d:prop><d:getcontentlength>12</d:getcontentlength><d:getlastmodified>Tue, 08 Dec 2026 12:00:00 GMT</d:getlastmodified></d:prop></d:propstat>
          </d:response>
        </d:multistatus>""".encode("utf-8")
        p._session = MagicMock()
        p._session.request.side_effect = [
            _mock_response(status_code=207),
            _mock_response(status_code=201),
            _mock_response(status_code=207, content=xml_body),
        ]
        p._session.put.return_value = _mock_response(status_code=201)
        p._session.get.return_value = _mock_response(chunks=[b"backup-bytes"])
        p._session.delete.return_value = _mock_response(status_code=204)

        assert p.test_connection()[0] is True
        assert p.upload(sample).name == sample.name
        assert len(p.list_backups()) == 1
        assert p.download(sample.name, tmp_path / "dav.db.zst").read_bytes() == b"backup-bytes"
        assert p.delete(sample.name) is True

    with subtests.test("s3_sigv4_remote"):
        bad_s3 = build_cloud_provider(
            CloudDestinationConfig(
                provider_id="s3",
                protocol="s3",
                endpoint_url="http://s3.local",
                bucket="b",
                username="ak",
                secret="sk",
            )
        )
        assert bad_s3.test_connection()[0] is False

        p = build_cloud_provider(
            CloudDestinationConfig(
                provider_id="s3",
                protocol="s3",
                endpoint_url="https://s3.fr-par.scw.cloud",
                region="fr-par",
                bucket="mageco-prod",
                username="SCWACCESSKEY",
                secret="SCWSECRETKEY",
            )
        )
        assert isinstance(p, S3CompatibleProvider)
        s3_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
          <Contents>
            <Key>MAGECO_Backups/{sample.name}</Key>
            <LastModified>2026-12-08T12:00:00.000Z</LastModified>
            <Size>12</Size>
          </Contents>
        </ListBucketResult>""".encode("utf-8")
        p._session = MagicMock()
        p._session.get.side_effect = [
            _mock_response(status_code=200, content=s3_xml),
            _mock_response(status_code=200, content=s3_xml),
            _mock_response(chunks=[b"backup-bytes"]),
        ]
        p._session.put.return_value = _mock_response(status_code=200)
        p._session.delete.return_value = _mock_response(status_code=204)

        ok, msg = p.test_connection()
        assert ok is True and "mageco-prod" in msg
        # Vérifier la présence de l'en-tête AWS SigV4
        auth_hdr = p._session.get.call_args_list[0].kwargs["headers"]["Authorization"]
        assert auth_hdr.startswith("AWS4-HMAC-SHA256 Credential=SCWACCESSKEY/")

        up = p.upload(sample)
        assert up.path_display == f"s3://mageco-prod/MAGECO_Backups/{sample.name}"
        assert len(p.list_backups()) == 1
        assert p.download(f"MAGECO_Backups/{sample.name}", tmp_path / "s3.db.zst").read_bytes() == b"backup-bytes"
        assert p.delete(f"MAGECO_Backups/{sample.name}") is True


def test_backup_sync_and_restore_via_remote_cloud_service(tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        repo = AccountRepository(conn)
        acc_id = repo.create(
            Account(
                name="Compte Distant pCloud",
                bank_name="Société Générale",
                account_type=AccountType.CHECKING,
                balance=990.0,
            )
        )
        svc = BackupService(conn)
        settings = svc.get_settings()
        settings.local_dir = str(tmp_path / "local_bkp")
        settings.clouds["pcloud"] = CloudDestinationConfig(
            provider_id="pcloud",
            enabled=True,
            protocol="api",
            region="eu",
            secret="tok_pcloud_remote",
        )
        svc.save_settings(settings)

        # Simuler un serveur distant en mémoire via un mock de provider
        remote_storage: dict[str, bytes] = {}
        fake_provider = MagicMock()

        def _fake_upload(local_file: Path, remote_name: str | None = None):
            name = remote_name or local_file.name
            remote_storage[name] = local_file.read_bytes()
            return RemoteBackupEntry(
                provider_id="pcloud",
                remote_id=name,
                name=name,
                size_bytes=len(remote_storage[name]),
                path_display=f"/MAGECO_Backups/{name}",
            )

        def _fake_download(remote_id: str, dest_path: Path):
            dest_path.write_bytes(remote_storage[remote_id])
            return dest_path

        fake_provider.upload.side_effect = _fake_upload
        fake_provider.download.side_effect = _fake_download
        fake_provider.prune_old_backups.return_value = 0

        with patch.object(BackupService, "_make_provider", return_value=fake_provider):
            res = svc.create_backup_and_sync_clouds()
            assert res.cloud_results["pcloud"][0] is True
            assert res.local_backup.filename in remote_storage

            conn.execute("UPDATE accounts SET name = 'PERDU' WHERE id = ?", (acc_id,))
            conn.commit()
            svc.restore_from_cloud("pcloud", res.local_backup.filename, create_safety_backup=False)
            assert repo.get_by_id(acc_id).name == "Compte Distant pCloud"
    finally:
        db.close()


def test_backup_cloud_ui_remote_server_configuration(qtbot, tmp_path: Path):
    db = _fresh_db()
    conn = db.connection
    try:
        settings_view = SettingsView(conn)
        qtbot.addWidget(settings_view)
        assert "pCloud" in settings_view.lbl_backup_status.text()
        assert "S3" in settings_view.lbl_backup_status.text()

        dlg = BackupCloudDialog(conn)
        qtbot.addWidget(dlg)
        assert dlg.cloud_list.count() == len(CLOUD_PROVIDERS_CATALOG)

        # 1. pCloud (index 0) : bascule API <-> WebDAV et région EU <-> US met à jour l'URL serveur
        dlg._select_cloud_row(0)
        assert "pCloud" in dlg.lbl_cloud_title.text()
        assert dlg.input_cloud_endpoint.text() == "https://eapi.pcloud.com"

        us_idx = dlg.combo_pcloud_region.findData("us")
        dlg.combo_pcloud_region.setCurrentIndex(us_idx)
        assert dlg.input_cloud_endpoint.text() == "https://api.pcloud.com"

        webdav_idx = dlg.combo_cloud_protocol.findData("webdav")
        dlg.combo_cloud_protocol.setCurrentIndex(webdav_idx)
        assert dlg.input_cloud_endpoint.text() == "https://webdav.pcloud.com"
        assert not dlg.input_cloud_client_id.isVisible()

        eu_idx = dlg.combo_pcloud_region.findData("eu")
        dlg.combo_pcloud_region.setCurrentIndex(eu_idx)
        assert dlg.input_cloud_endpoint.text() == "https://ewebdav.pcloud.com"

        dlg.chk_cloud_enabled.setChecked(True)
        dlg.input_cloud_username.setText("alice@pcloud.eu")
        dlg.input_cloud_secret.setText("pcloud-pass")
        assert dlg._save_current_cloud() is True

        # 2. S3 (dernier item) : champs région + bucket configurables
        dlg._select_cloud_row(dlg.cloud_list.count() - 1)
        assert "S3" in dlg.lbl_cloud_title.text()
        dlg.input_s3_bucket.setText("mageco-s3")
        dlg.input_s3_region.setText("fr-par")
        dlg.input_cloud_endpoint.setText("https://s3.fr-par.scw.cloud")
        dlg.input_cloud_username.setText("SCWKEY")
        dlg.input_cloud_secret.setText("SCWSEC")
        assert dlg._save_current_cloud() is True

        saved = BackupService(conn).get_settings()
        assert saved.clouds["pcloud"].enabled is True
        assert saved.clouds["pcloud"].protocol == "webdav"
        assert saved.clouds["pcloud"].endpoint_url == "https://ewebdav.pcloud.com"
        assert saved.clouds["s3"].bucket == "mageco-s3"
        assert saved.clouds["s3"].region == "fr-par"

        # 3. Sauvegarde locale
        dlg.input_local_dir.setText(str(tmp_path / "ui_local"))
        assert dlg._save_local_options() is True
        BackupService(conn).create_local_backup()
        dlg._refresh_local_backups_table()
        assert dlg.table_local_backups.rowCount() == 1

        dlg.close()
        settings_view.close()
    finally:
        db.close()
