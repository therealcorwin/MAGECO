"""Dialogues Qt de sécurité pour le coffre-fort MAGECO (création, jauge d'entropie, code de secours, déverrouillage et rotation)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mageco.ui.dialogs.vault_management_dialogs import (
    ChangeMasterPasswordDialog,
    RegenerateRecoveryKeyDialog,
)
from mageco.ui.dialogs.vault_widgets import (
    LAST_RESORT_SQL,
    _VAULT_DIALOG_STYLE,
    LastResortHelpDialog,
    PasswordStrengthWidget,
    _build_recovery_display_panel,
    _save_recovery_key_to_file,
    _sync_stack_active_page,
)
from mageco.utils.vault import (
    MIN_MASTER_PASSWORD_LENGTH,
    VaultLockoutError,
    VaultManager,
    format_backoff_duration,
    validate_master_password,
)

__all__ = [
    "LAST_RESORT_SQL",
    "_VAULT_DIALOG_STYLE",
    "_build_recovery_display_panel",
    "_save_recovery_key_to_file",
    "_sync_stack_active_page",
    "ChangeMasterPasswordDialog",
    "LastResortHelpDialog",
    "MasterPasswordSetupDialog",
    "MasterPasswordUnlockDialog",
    "PasswordStrengthWidget",
    "RegenerateRecoveryKeyDialog",
    "ensure_vault_unlocked_at_startup",
]


class MasterPasswordSetupDialog(QDialog):
    """Dialogue affiché au tout premier démarrage : création du mot de passe maître + jauge + code de secours."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        iterations: int | None = None,
        show_recovery_step: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.iterations = iterations
        self.show_recovery_step = show_recovery_step
        self.generated_recovery_key: str | None = None

        self.setWindowTitle("MAGECO — Initialisation du coffre sécurisé")
        self.setModal(True)
        self.setStyleSheet(_VAULT_DIALOG_STYLE)

        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        logo_lbl = QLabel()
        logo_path = Path(__file__).resolve().parent.parent.parent / "resources" / "logo_icon.svg"
        if logo_path.exists():
            logo_lbl.setPixmap(QIcon(str(logo_path)).pixmap(QSize(38, 38)))
        else:
            logo_lbl.setText("🔐")
            logo_lbl.setStyleSheet("font-size: 28px;")
        header.addWidget(logo_lbl)

        title_box = QVBoxLayout()
        self.title_lbl = QLabel("Créer votre mot de passe maître")
        self.title_lbl.setStyleSheet("font-size: 18px; font-weight: 800; color: #38BDF8;")
        self.sub_lbl = QLabel("Protection au démarrage & chiffrement AES-256-GCM en base locale")
        self.sub_lbl.setStyleSheet("font-size: 12px; color: #94A3B8;")
        title_box.addWidget(self.title_lbl)
        title_box.addWidget(self.sub_lbl)
        header.addLayout(title_box, stretch=1)
        root.addLayout(header)

        self.stack = QStackedWidget()

        # --- Étape 1 : Saisie du mot de passe maître + indicateur de robustesse ---
        step1 = QWidget()
        s1_layout = QVBoxLayout(step1)
        s1_layout.setContentsMargins(0, 0, 0, 0)
        s1_layout.setSpacing(14)

        card = QFrame()
        card.setObjectName("VaultCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(9)

        info = QLabel(
            "Ce mot de passe verrouille MAGECO et chiffre dans <b>mageco.db</b> votre clé privée "
            "Open Banking (<code>.pem</code>) ainsi que vos sessions bancaires. Un <b>Code de secours</b> "
            "vous sera remis à l'étape suivante."
        )
        info.setWordWrap(True)
        info.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        card_layout.addWidget(info)

        card_layout.addWidget(
            QLabel(
                f"Nouveau mot de passe maître ({MIN_MASTER_PASSWORD_LENGTH} caract. min., chiffre + spécial) :"
            )
        )
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText("Ex: Cafetiere#Velours94!Horizon...")
        card_layout.addWidget(self.password_input)

        self.strength_widget = PasswordStrengthWidget()
        self.password_input.textChanged.connect(self.strength_widget.update_strength)
        card_layout.addWidget(self.strength_widget)

        card_layout.addWidget(QLabel("Confirmer le mot de passe :"))
        self.confirm_input = QLineEdit()
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.setPlaceholderText("Répétez le mot de passe...")
        self.confirm_input.returnPressed.connect(self._on_submit)
        card_layout.addWidget(self.confirm_input)

        self.show_chk = QCheckBox("Afficher les mots de passe")
        self.show_chk.toggled.connect(self._toggle_visibility)
        card_layout.addWidget(self.show_chk)

        self.error_lbl = QLabel("")
        self.error_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.error_lbl.setWordWrap(True)
        self.error_lbl.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
        self.error_lbl.setVisible(False)
        card_layout.addWidget(self.error_lbl)

        s1_layout.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_quit = QPushButton("Quitter")
        self.btn_quit.setObjectName("SecondaryBtn")
        self.btn_quit.clicked.connect(self.reject)

        self.btn_create = QPushButton("🔐 Continuer et générer mon code de secours")
        self.btn_create.setObjectName("PrimaryBtn")
        self.btn_create.clicked.connect(self._on_submit)

        btns.addWidget(self.btn_quit)
        btns.addWidget(self.btn_create)
        s1_layout.addLayout(btns)

        # --- Étape 2 : Affichage du code de secours ---
        step2, self.recovery_code_lbl, self.saved_chk, self.btn_finish = _build_recovery_display_panel(
            self,
            lambda: self.generated_recovery_key,
            self.accept,
            done_label="🚀 Terminer et ouvrir MAGECO",
        )

        self.stack.addWidget(step1)
        self.stack.addWidget(step2)
        root.addWidget(self.stack)
        _sync_stack_active_page(self, self.stack, 0, content_width=450)

        self.password_input.setFocus()

    def _toggle_visibility(self, checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(mode)
        self.confirm_input.setEchoMode(mode)

    def _show_error(self, msg: str) -> None:
        self.error_lbl.setText(msg)
        self.error_lbl.setVisible(True)

    def reject(self) -> None:
        if self.generated_recovery_key is not None:
            self.accept()
            return
        super().reject()

    def _on_submit(self) -> None:
        pwd = self.password_input.text()
        conf = self.confirm_input.text()
        try:
            validate_master_password(pwd, "Le mot de passe maître")
        except ValueError as err:
            self._show_error(str(err))
            return

        if pwd != conf:
            self._show_error("La confirmation ne correspond pas au mot de passe saisi.")
            return

        try:
            if self.iterations is not None:
                code = VaultManager.initialize_vault(self.conn, pwd, iterations=self.iterations)
            else:
                code = VaultManager.initialize_vault(self.conn, pwd)
            self.generated_recovery_key = code

            if not self.show_recovery_step:
                self.accept()
                return

            self.title_lbl.setText("Votre code de secours personnel")
            self.sub_lbl.setText("Conservez ce code pour pouvoir réinitialiser un mot de passe oublié")
            self.recovery_code_lbl.setText(code)
            _sync_stack_active_page(self, self.stack, 1, content_width=450)
        except Exception as e:
            self._show_error(str(e))


class MasterPasswordUnlockDialog(QDialog):
    """Dialogue de verrouillage au démarrage (avec mode « Mot de passe oublié ? » + jauge de robustesse)."""

    MAX_ATTEMPTS = 5

    def __init__(
        self,
        conn: sqlite3.Connection,
        iterations: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.iterations = iterations
        self.failed_attempts = 0
        self._cooldown_prefix = ""
        self._cooldown_timer = QTimer(self)
        self._cooldown_timer.setInterval(250)
        self._cooldown_timer.timeout.connect(self._on_cooldown_tick)
        self.setWindowTitle("MAGECO — Déverrouillage")
        self.setModal(True)
        self.setStyleSheet(_VAULT_DIALOG_STYLE)

        self._init_ui()
        self._sync_persisted_backoff()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        logo_lbl = QLabel()
        logo_path = Path(__file__).resolve().parent.parent.parent / "resources" / "logo_icon.svg"
        if logo_path.exists():
            logo_lbl.setPixmap(QIcon(str(logo_path)).pixmap(QSize(32, 32)))
        else:
            logo_lbl.setText("🔒")
            logo_lbl.setStyleSheet("font-size: 22px;")
        header.addWidget(logo_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        self.title_lbl = QLabel("MAGECO est verrouillé")
        self.title_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #38BDF8;")
        self.sub_lbl = QLabel("Saisissez votre mot de passe maître")
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setStyleSheet("font-size: 11.5px; color: #94A3B8;")
        title_box.addWidget(self.title_lbl)
        title_box.addWidget(self.sub_lbl)
        header.addLayout(title_box, stretch=1)
        root.addLayout(header)

        self.stack = QStackedWidget()

        # --- Page 0 : Connexion normale (compacte) ---
        page_login = QWidget()
        login_layout = QVBoxLayout(page_login)
        login_layout.setContentsMargins(0, 0, 0, 0)
        login_layout.setSpacing(10)

        card = QFrame()
        card.setObjectName("VaultCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(7)

        lbl_pwd = QLabel("Mot de passe maître :")
        lbl_pwd.setStyleSheet("font-size: 12px; font-weight: 600;")
        card_layout.addWidget(lbl_pwd)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText("Votre mot de passe maître...")
        self.password_input.setStyleSheet("padding: 7px 10px; font-size: 13px;")
        self.password_input.returnPressed.connect(self._on_unlock)
        card_layout.addWidget(self.password_input)

        opts_row = QHBoxLayout()
        self.show_chk = QCheckBox("Afficher le mot de passe")
        self.show_chk.toggled.connect(
            lambda chk: self.password_input.setEchoMode(
                QLineEdit.EchoMode.Normal if chk else QLineEdit.EchoMode.Password
            )
        )
        opts_row.addWidget(self.show_chk)
        opts_row.addStretch()

        self.btn_forgot = QPushButton("Mot de passe oublié ?")
        self.btn_forgot.setObjectName("LinkBtn")
        self.btn_forgot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_forgot.clicked.connect(self.switch_to_recovery)
        opts_row.addWidget(self.btn_forgot)
        card_layout.addLayout(opts_row)

        self.error_lbl = QLabel("")
        self.error_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.error_lbl.setWordWrap(True)
        self.error_lbl.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
        self.error_lbl.setVisible(False)
        card_layout.addWidget(self.error_lbl)

        login_layout.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_quit = QPushButton("Quitter")
        self.btn_quit.setObjectName("SecondaryBtn")
        self.btn_quit.clicked.connect(self.reject)

        self.btn_unlock = QPushButton("🔓 Déverrouiller")
        self.btn_unlock.setObjectName("PrimaryBtn")
        self.btn_unlock.clicked.connect(self._on_unlock)

        btns.addWidget(self.btn_quit)
        btns.addWidget(self.btn_unlock)
        login_layout.addLayout(btns)

        # --- Page 1 : Réinitialisation via Code de secours + indicateur de robustesse ---
        page_rec = QWidget()
        rec_layout = QVBoxLayout(page_rec)
        rec_layout.setContentsMargins(0, 0, 0, 0)
        rec_layout.setSpacing(14)

        rec_card = QFrame()
        rec_card.setObjectName("VaultCard")
        rc_form = QVBoxLayout(rec_card)
        rc_form.setContentsMargins(18, 16, 18, 16)
        rc_form.setSpacing(8)

        rec_info = QLabel(
            "Saisissez le <b>Code de secours</b> remis lors de l'activation du coffre pour définir un nouveau "
            "mot de passe maître. Vos comptes, votre clé <code>.pem</code> et vos banques restent intacts."
        )
        rec_info.setWordWrap(True)
        rec_info.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        rc_form.addWidget(rec_info)

        rc_form.addWidget(QLabel("Code de secours :"))
        self.recovery_code_input = QLineEdit()
        self.recovery_code_input.setPlaceholderText("XXXX-XXXX-XXXX-XXXX-XXXX-XXXX")
        self.recovery_code_input.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace; letter-spacing: 1px;"
        )
        rc_form.addWidget(self.recovery_code_input)

        rc_form.addWidget(
            QLabel(
                f"Nouveau mot de passe maître ({MIN_MASTER_PASSWORD_LENGTH} caract. min., chiffre + spécial) :"
            )
        )
        self.rec_new_pwd_input = QLineEdit()
        self.rec_new_pwd_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.rec_new_pwd_input.setPlaceholderText("Choisissez un nouveau mot de passe robuste...")
        rc_form.addWidget(self.rec_new_pwd_input)

        self.rec_strength_widget = PasswordStrengthWidget()
        self.rec_new_pwd_input.textChanged.connect(self.rec_strength_widget.update_strength)
        rc_form.addWidget(self.rec_strength_widget)

        rc_form.addWidget(QLabel("Confirmer le nouveau mot de passe :"))
        self.rec_confirm_pwd_input = QLineEdit()
        self.rec_confirm_pwd_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.rec_confirm_pwd_input.setPlaceholderText("Répétez le nouveau mot de passe...")
        self.rec_confirm_pwd_input.returnPressed.connect(self._on_recover)
        rc_form.addWidget(self.rec_confirm_pwd_input)

        rec_opts_row = QHBoxLayout()
        self.rec_show_chk = QCheckBox("Afficher les mots de passe")
        self.rec_show_chk.toggled.connect(self._toggle_rec_pwd_visibility)
        rec_opts_row.addWidget(self.rec_show_chk)
        rec_opts_row.addStretch()

        self.btn_last_resort = QPushButton("Code de secours perdu ? (Dernier recours)")
        self.btn_last_resort.setObjectName("WarnLinkBtn")
        self.btn_last_resort.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_last_resort.clicked.connect(self.open_last_resort_help)
        rec_opts_row.addWidget(self.btn_last_resort)
        rc_form.addLayout(rec_opts_row)

        self.rec_error_lbl = QLabel("")
        self.rec_error_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.rec_error_lbl.setWordWrap(True)
        self.rec_error_lbl.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
        self.rec_error_lbl.setVisible(False)
        rc_form.addWidget(self.rec_error_lbl)

        rec_layout.addWidget(rec_card)

        rec_btns = QHBoxLayout()
        self.btn_back_login = QPushButton("← Retour")
        self.btn_back_login.setObjectName("SecondaryBtn")
        self.btn_back_login.clicked.connect(self.switch_to_login)
        rec_btns.addWidget(self.btn_back_login)
        rec_btns.addStretch()

        self.btn_recover = QPushButton("🔄 Réinitialiser et déverrouiller")
        self.btn_recover.setObjectName("PrimaryBtn")
        self.btn_recover.clicked.connect(self._on_recover)
        rec_btns.addWidget(self.btn_recover)
        rec_layout.addLayout(rec_btns)

        self.stack.addWidget(page_login)
        self.stack.addWidget(page_rec)
        root.addWidget(self.stack)
        _sync_stack_active_page(self, self.stack, 0, content_width=365)

        self.password_input.setFocus()

    def _toggle_rec_pwd_visibility(self, checked: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.rec_new_pwd_input.setEchoMode(mode)
        self.rec_confirm_pwd_input.setEchoMode(mode)

    def open_last_resort_help(self) -> None:
        dlg = LastResortHelpDialog(self.conn, parent=self)
        dlg.exec()

    def switch_to_recovery(self) -> None:
        if not VaultManager.has_recovery_key(self.conn):
            self.open_last_resort_help()
            return
        self.title_lbl.setText("Réinitialiser le mot de passe")
        self.sub_lbl.setText("Déverrouillage via votre code de secours personnel")
        if not self._cooldown_timer.isActive():
            self.rec_error_lbl.setVisible(False)
        _sync_stack_active_page(self, self.stack, 1, content_width=445)
        if self.recovery_code_input.isEnabled():
            self.recovery_code_input.setFocus()

    def switch_to_login(self) -> None:
        self.title_lbl.setText("MAGECO est verrouillé")
        self.sub_lbl.setText("Saisissez votre mot de passe maître")
        if not self._cooldown_timer.isActive():
            self.error_lbl.setVisible(False)
        _sync_stack_active_page(self, self.stack, 0, content_width=365)
        if self.password_input.isEnabled():
            self.password_input.setFocus()

    def done(self, result: int) -> None:
        self._cooldown_timer.stop()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cooldown_timer.stop()
        super().closeEvent(event)

    def _set_inputs_locked(self, locked: bool) -> None:
        enabled = not locked
        self.password_input.setEnabled(enabled)
        self.btn_unlock.setEnabled(enabled)
        self.recovery_code_input.setEnabled(enabled)
        self.btn_recover.setEnabled(enabled)
        if enabled:
            self.btn_unlock.setText("🔓 Déverrouiller")
            self.btn_recover.setText("🔄 Réinitialiser et déverrouiller")

    def _update_cooldown_display(self, remaining_seconds: float) -> None:
        dur = format_backoff_duration(remaining_seconds)
        remaining_tries = max(0, self.MAX_ATTEMPTS - self.failed_attempts)
        if self._cooldown_prefix and self.failed_attempts > 0:
            msg = (
                f"{self._cooldown_prefix} ({remaining_tries} essai(s) restant(s)). "
                f"Patientez {dur} avant de réessayer."
            )
        else:
            msg = f"Trop de tentatives précédentes. Patientez {dur} avant de réessayer."

        self.error_lbl.setText(msg)
        self.error_lbl.setVisible(True)
        self.rec_error_lbl.setText(msg)
        self.rec_error_lbl.setVisible(True)
        self.btn_unlock.setText(f"⏳ Patienter ({dur})")
        self.btn_recover.setText(f"⏳ Patienter ({dur})")

    def _start_cooldown(self, remaining_seconds: float, prefix: str = "") -> None:
        self._cooldown_prefix = prefix
        self._set_inputs_locked(True)
        self._update_cooldown_display(remaining_seconds)
        if not self._cooldown_timer.isActive():
            self._cooldown_timer.start()

    def _sync_persisted_backoff(self) -> None:
        """Restaure un délai progressif encore actif en base dès l'ouverture du dialogue."""
        try:
            _, remaining = VaultManager.get_backoff_state(self.conn)
        except sqlite3.Error:
            return
        if remaining > 0.0:
            self._start_cooldown(remaining, prefix="")

    def _on_cooldown_tick(self) -> None:
        try:
            _, remaining = VaultManager.get_backoff_state(self.conn)
        except sqlite3.Error:
            self._cooldown_timer.stop()
            return

        if remaining <= 0.0:
            self._cooldown_timer.stop()
            self._set_inputs_locked(False)
            remaining_tries = max(0, self.MAX_ATTEMPTS - self.failed_attempts)
            if self.failed_attempts > 0:
                msg = f"Délai écoulé — vous pouvez réessayer ({remaining_tries} essai(s) restant(s))."
            else:
                msg = "Délai écoulé — vous pouvez réessayer."
            self.error_lbl.setText(msg)
            self.rec_error_lbl.setText(msg)
            if self.stack.currentIndex() == 0:
                self.password_input.setFocus()
            else:
                self.recovery_code_input.setFocus()
            return

        self._update_cooldown_display(remaining)

    def _register_failed_attempt(self, target_lbl: QLabel, prefix: str) -> None:
        self.failed_attempts += 1
        remaining_tries = self.MAX_ATTEMPTS - self.failed_attempts
        _, cooldown = VaultManager.get_backoff_state(self.conn)

        if remaining_tries <= 0:
            self._cooldown_timer.stop()
            extra = (
                f"\n\nUn délai progressif de {format_backoff_duration(cooldown)} reste actif "
                "avant le prochain essai."
                if cooldown > 0.0
                else ""
            )
            QMessageBox.critical(
                self,
                "Nombre maximal d'essais atteint",
                "Trop de tentatives infructueuses. MAGECO va se fermer par mesure de sécurité."
                + extra,
            )
            self.reject()
            return

        if cooldown > 0.0:
            self._start_cooldown(cooldown, prefix=prefix)
            return

        target_lbl.setText(f"{prefix} ({remaining_tries} essai(s) restant(s)).")
        target_lbl.setVisible(True)

    def _on_unlock(self) -> None:
        pwd = self.password_input.text()
        if not pwd:
            self.error_lbl.setText("Veuillez saisir votre mot de passe maître.")
            self.error_lbl.setVisible(True)
            return

        try:
            unlocked = VaultManager.unlock(self.conn, pwd)
        except VaultLockoutError as err:
            self._start_cooldown(err.remaining_seconds, prefix=self._cooldown_prefix)
            return

        if unlocked:
            self._cooldown_timer.stop()
            self.accept()
            return

        self.password_input.clear()
        self._register_failed_attempt(self.error_lbl, "Mot de passe incorrect")
        if self.password_input.isEnabled():
            self.password_input.setFocus()

    def _on_recover(self) -> None:
        rec_code = self.recovery_code_input.text().strip()
        new_pwd = self.rec_new_pwd_input.text()
        conf_pwd = self.rec_confirm_pwd_input.text()

        if not rec_code:
            self.rec_error_lbl.setText("Veuillez saisir votre code de secours.")
            self.rec_error_lbl.setVisible(True)
            return
        try:
            validate_master_password(new_pwd, "Le nouveau mot de passe")
        except ValueError as err:
            self.rec_error_lbl.setText(str(err))
            self.rec_error_lbl.setVisible(True)
            return
        if new_pwd != conf_pwd:
            self.rec_error_lbl.setText(
                "La confirmation ne correspond pas au nouveau mot de passe."
            )
            self.rec_error_lbl.setVisible(True)
            return

        try:
            if self.iterations is not None:
                VaultManager.recover_with_recovery_key(
                    self.conn, rec_code, new_pwd, iterations=self.iterations
                )
            else:
                VaultManager.recover_with_recovery_key(self.conn, rec_code, new_pwd)
            self._cooldown_timer.stop()
            self.accept()
        except VaultLockoutError as err:
            self._start_cooldown(err.remaining_seconds, prefix=self._cooldown_prefix)
        except ValueError:
            self.recovery_code_input.selectAll()
            self._register_failed_attempt(self.rec_error_lbl, "Code de secours invalide")
            if self.recovery_code_input.isEnabled():
                self.recovery_code_input.setFocus()
        except Exception as e:
            self.rec_error_lbl.setText(str(e))
            self.rec_error_lbl.setVisible(True)


def ensure_vault_unlocked_at_startup(conn: sqlite3.Connection) -> bool:
    """
    Exécute le verrouillage au démarrage :
    - 1er lancement : invite l'utilisateur à définir son mot de passe maître et lui remet son code de secours.
    - Lancements suivants : exige le déverrouillage (ou récupération via code de secours) avant toute ouverture.
    Retourne False proprement si l'utilisateur ferme la fenêtre ou interrompt l'application.
    """
    dlg: QDialog | None = None
    try:
        if VaultManager.is_initialized(conn):
            dlg = MasterPasswordUnlockDialog(conn)
        else:
            dlg = MasterPasswordSetupDialog(conn)
        return dlg.exec() == QDialog.DialogCode.Accepted
    except KeyboardInterrupt:
        return False
    finally:
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
