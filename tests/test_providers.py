"""Tests des parseurs de relevés bancaires (Crédit Mutuel, Société Générale, CCF, N26, OFX)."""
from pathlib import Path
from mageco.models.account import Account, AccountType
from mageco.providers import (
    CreditMutuelCSVProvider,
    SocieteGeneraleCSVProvider,
    CCFCSVProvider,
    N26CSVProvider,
    OFXProvider,
    detect_provider,
)

DATA_DIR = Path(__file__).parent / "test_data"
DUMMY_ACCOUNT = Account(id=1, name="Test Account", bank_name="Banque", account_type=AccountType.CHECKING)


def test_credit_mutuel_provider():
    p = CreditMutuelCSVProvider()
    file_path = DATA_DIR / "sample_credit_mutuel.csv"

    assert p.detect_format(file_path) is True
    txs = p.import_transactions(file_path, DUMMY_ACCOUNT)

    assert len(txs) == 4
    # Première opération : CARREFOUR CONTACT (-45.20)
    assert txs[0].amount == -45.20
    assert "CARREFOUR" in txs[0].label_raw
    # Virement salaire : (+2450.00)
    assert txs[2].amount == 2450.00
    assert "SALAIRE" in txs[2].label_raw


def test_societe_generale_provider():
    p = SocieteGeneraleCSVProvider()
    file_path = DATA_DIR / "sample_societe_generale.csv"

    assert p.detect_format(file_path) is True
    txs = p.import_transactions(file_path, DUMMY_ACCOUNT)

    assert len(txs) == 4
    assert txs[0].amount == -82.50
    assert "AUCHAN" in txs[0].label_raw
    assert txs[2].amount == 45.00


def test_ccf_provider():
    p = CCFCSVProvider()
    file_path = DATA_DIR / "sample_ccf.csv"

    assert p.detect_format(file_path) is True
    txs = p.import_transactions(file_path, DUMMY_ACCOUNT)

    assert len(txs) == 3
    assert txs[0].amount == -38.40
    assert "MONOPRIX" in txs[0].label_raw
    assert txs[0].reference == "REF987654"


def test_n26_provider():
    p = N26CSVProvider()
    file_path = DATA_DIR / "sample_n26.csv"

    assert p.detect_format(file_path) is True
    txs = p.import_transactions(file_path, DUMMY_ACCOUNT)

    assert len(txs) == 3
    assert txs[0].amount == -9.99
    assert txs[0].label_raw == "SPOTIFY"
    assert txs[2].amount == 25.00
    assert txs[2].label_raw == "PAUL MARTIN"


def test_ofx_provider():
    p = OFXProvider()
    file_path = DATA_DIR / "sample.ofx"

    assert p.detect_format(file_path) is True
    txs = p.import_transactions(file_path, DUMMY_ACCOUNT)

    assert len(txs) == 2
    assert txs[0].amount == -42.50
    assert "PHARMACIE" in txs[0].label_raw
    assert txs[1].amount == 500.00


def test_auto_detection():
    cm = detect_provider(DATA_DIR / "sample_credit_mutuel.csv")
    assert isinstance(cm, CreditMutuelCSVProvider)

    sg = detect_provider(DATA_DIR / "sample_societe_generale.csv")
    assert isinstance(sg, SocieteGeneraleCSVProvider)

    ccf = detect_provider(DATA_DIR / "sample_ccf.csv")
    assert isinstance(ccf, CCFCSVProvider)

    n26 = detect_provider(DATA_DIR / "sample_n26.csv")
    assert isinstance(n26, N26CSVProvider)

    ofx = detect_provider(DATA_DIR / "sample.ofx")
    assert isinstance(ofx, OFXProvider)


def test_chardet7_cp1252_euro_and_binary_rejection(tmp_path: Path, subtests):
    """Vérifie la détection Windows-1252 (symbole €) et le rejet de fichiers binaires via chardet 7+."""
    import pytest
    from mageco.providers.csv.base_csv import detect_csv_encoding

    with subtests.test("cp1252_with_euro"):
        csv_file = tmp_path / "releve_cp1252.csv"
        csv_text = "Date;Libellé;Montant\r\n01/12/2026;Boulangerie Étoile 12,50 €;-12,50\r\n"
        csv_file.write_bytes(csv_text.encode("cp1252"))
        enc = detect_csv_encoding(csv_file)
        decoded = csv_file.read_text(encoding=enc)
        assert "Étoile" in decoded
        assert "€" in decoded

    with subtests.test("reject_binary_pdf"):
        pdf_file = tmp_path / "faux_releve.csv"
        pdf_file.write_bytes(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n")
        with pytest.raises(ValueError, match="application/pdf"):
            detect_csv_encoding(pdf_file)


