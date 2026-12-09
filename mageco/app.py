"""Point d'entrée principal de l'application MAGECO."""
from __future__ import annotations

import signal
import sys
from pathlib import Path

_ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from PySide6.QtCore import Qt, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.models.account import Account, AccountType
from mageco.ui.dialogs.vault_dialog import ensure_vault_unlocked_at_startup
from mageco.ui.main_window import MainWindow
from mageco.utils.vault import VaultManager


def seed_default_accounts(db: Database) -> None:
    """Crée les comptes par défaut si la base de données est vierge."""
    repo = AccountRepository(db.connection)
    existing = repo.list_all()
    if not existing:
        default_accounts = [
            Account(
                name="Compte Courant",
                bank_name="Crédit Mutuel",
                account_type=AccountType.CHECKING,
                is_on_budget=True,
                color="#E74C3C",
            ),
            Account(
                name="Compte Courant",
                bank_name="Société Générale",
                account_type=AccountType.CHECKING,
                is_on_budget=True,
                color="#EF4444",
            ),
            Account(
                name="Compte Principal",
                bank_name="CCF",
                account_type=AccountType.CHECKING,
                is_on_budget=True,
                color="#3B82F6",
            ),
            Account(
                name="Compte N26",
                bank_name="N26",
                account_type=AccountType.CHECKING,
                is_on_budget=True,
                color="#00D0B5",
            ),
            Account(
                name="Livret A",
                bank_name="Crédit Mutuel",
                account_type=AccountType.SAVINGS,
                is_on_budget=False,
                color="#10B981",
            ),
            Account(
                name="PEA Investissement",
                bank_name="Société Générale",
                account_type=AccountType.INVESTMENT,
                is_on_budget=False,
                color="#8B5CF6",
            ),
        ]
        for acc in default_accounts:
            repo.create(acc)


def _qt_message_handler(mode: QtMsgType, context: object, message: str) -> None:
    # Filtrer les avertissements bénins internes de Qt sur les tailles de police (-1 lors de l'héritage)
    if "QFont::setPointSize" in message and "(-1)" in message:
        return
    if mode == QtMsgType.QtFatalMsg:
        sys.stderr.write(f"Fatal: {message}\n")
        sys.exit(1)
    elif mode == QtMsgType.QtCriticalMsg:
        sys.stderr.write(f"Critical: {message}\n")
    elif mode == QtMsgType.QtWarningMsg:
        sys.stderr.write(f"Warning: {message}\n")


def main() -> int:
    qInstallMessageHandler(_qt_message_handler)

    # 1. Initialisation de la base de données SQLite
    db = Database()
    db.connect()
    db.run_migrations()

    # 2. Démarrage de l'interface graphique Qt
    app = QApplication(sys.argv)
    app.setApplicationName("MAGECO")
    app.setOrganizationName("MAGECO")
    app.setFont(QFont("Segoe UI", 10))

    # Thème sombre natif Qt 6.8+ (barre de titre sombre Windows 11 / DWM)
    if app.style().name().lower() == "windowsvista":
        app.setStyle("Fusion")
    if hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)

    # Définition de l'icône officielle de l'application
    icon_path = Path(__file__).resolve().parent / "resources" / "app_icon.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Windows AppUserModelID pour que l'icône apparaisse distinctement dans la barre des tâches
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mageco.patrimoine.gestion")
        except Exception:
            pass

    # Fermeture propre sans traceback sur Ctrl+C / arrêt du terminal ou de l'IDE
    signal.signal(signal.SIGINT, lambda *_: app.quit())

    try:
        # 3. Verrouillage au démarrage : création (1re ouverture) ou saisie du mot de passe maître
        if not ensure_vault_unlocked_at_startup(db.connection):
            return 0

        seed_default_accounts(db)

        window = MainWindow(db.connection)
        if icon_path.exists():
            window.setWindowIcon(QIcon(str(icon_path)))
        window.show()

        return app.exec()
    except KeyboardInterrupt:
        return 0
    finally:
        VaultManager.lock()
        db.close()


if __name__ == "__main__":
    sys.exit(main())

