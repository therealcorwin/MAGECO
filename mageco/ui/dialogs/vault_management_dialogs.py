"""Dialogues de gestion post-initialisation du coffre-fort (rotation mot de passe & code de secours)."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mageco.ui.dialogs.vault_widgets import (
    _VAULT_DIALOG_STYLE,
    PasswordStrengthWidget,
    _build_recovery_display_panel,
)
from mageco.utils.vault import (
    MIN_MASTER_PASSWORD_LENGTH,
    VaultManager,
    validate_master_password,
)


class ChangeMasterPasswordDialog(QDialog):
    """Dialogue permettant de modifier le mot de passe maître (avec jauge de robustesse)."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        iterations: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.iterations = iterations
        self.setWindowTitle("Modifier le mot de passe maître")
        self.setMinimumWidth(480)
        self.setModal(True)
        self.setStyleSheet(_VAULT_DIALOG_STYLE)

        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(14)

        title = QLabel("🔑 Modifier le mot de passe maître")
        title.setStyleSheet("font-size: 17px; font-weight: 800; color: #38BDF8;")
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("VaultCard")
        form = QVBoxLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(8)

        form.addWidget(QLabel("Mot de passe actuel :"))
        self.current_input = QLineEdit()
        self.current_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addWidget(self.current_input)

        form.addWidget(
            QLabel(
                f"Nouveau mot de passe ({MIN_MASTER_PASSWORD_LENGTH} caract. min., chiffre + spécial) :"
            )
        )
        self.new_input = QLineEdit()
        self.new_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addWidget(self.new_input)

        self.strength_widget = PasswordStrengthWidget()
        self.new_input.textChanged.connect(self.strength_widget.update_strength)
        form.addWidget(self.strength_widget)

        form.addWidget(QLabel("Confirmer le nouveau mot de passe :"))
        self.confirm_input = QLineEdit()
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.returnPressed.connect(self._on_save)
        form.addWidget(self.confirm_input)

        self.error_lbl = QLabel("")
        self.error_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.error_lbl.setWordWrap(True)
        self.error_lbl.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
        self.error_lbl.setVisible(False)
        form.addWidget(self.error_lbl)

        root.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Annuler")
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton("💾 Mettre à jour le mot de passe")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.clicked.connect(self._on_save)

        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        root.addLayout(btns)

    def _on_save(self) -> None:
        cur = self.current_input.text()
        new = self.new_input.text()
        conf = self.confirm_input.text()
        try:
            validate_master_password(new, "Le nouveau mot de passe")
        except ValueError as err:
            self.error_lbl.setText(str(err))
            self.error_lbl.setVisible(True)
            return
        if new != conf:
            self.error_lbl.setText("La confirmation ne correspond pas au nouveau mot de passe.")
            self.error_lbl.setVisible(True)
            return

        try:
            if self.iterations is not None:
                VaultManager.change_master_password(
                    self.conn, cur, new, iterations=self.iterations
                )
            else:
                VaultManager.change_master_password(self.conn, cur, new)
            self.accept()
        except Exception as e:
            self.error_lbl.setText(str(e))
            self.error_lbl.setVisible(True)


class RegenerateRecoveryKeyDialog(QDialog):
    """Dialogue permettant de générer un nouveau Code de secours (et d'invalider l'ancien)."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        iterations: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.conn = conn
        self.iterations = iterations
        self.generated_recovery_key: str | None = None
        self.setWindowTitle("Régénérer le code de secours")
        self.setMinimumWidth(480)
        self.setModal(True)
        self.setStyleSheet(_VAULT_DIALOG_STYLE)

        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(14)

        self.title_lbl = QLabel("🛟 Générer un nouveau code de secours")
        self.title_lbl.setStyleSheet("font-size: 17px; font-weight: 800; color: #38BDF8;")
        root.addWidget(self.title_lbl)

        self.stack = QStackedWidget()

        p0 = QWidget()
        p0_layout = QVBoxLayout(p0)
        p0_layout.setContentsMargins(0, 0, 0, 0)
        p0_layout.setSpacing(14)

        card = QFrame()
        card.setObjectName("VaultCard")
        form = QVBoxLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(10)

        desc = QLabel(
            "Confirmez votre mot de passe maître actuel pour générer un nouveau code de secours. "
            "<b>L'ancien code de secours sera immédiatement désactivé.</b>"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        form.addWidget(desc)

        form.addWidget(QLabel("Mot de passe maître actuel :"))
        self.current_input = QLineEdit()
        self.current_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.current_input.returnPressed.connect(self._on_generate)
        form.addWidget(self.current_input)

        self.error_lbl = QLabel("")
        self.error_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.error_lbl.setWordWrap(True)
        self.error_lbl.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 600;")
        self.error_lbl.setVisible(False)
        form.addWidget(self.error_lbl)

        p0_layout.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Annuler")
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        btn_gen = QPushButton("🔄 Générer un nouveau code")
        btn_gen.setObjectName("PrimaryBtn")
        btn_gen.clicked.connect(self._on_generate)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_gen)
        p0_layout.addLayout(btns)

        p1, self.recovery_code_lbl, self.saved_chk, self.btn_done = _build_recovery_display_panel(
            self,
            lambda: self.generated_recovery_key,
            self.accept,
            done_label="✓ Fermer",
        )

        self.stack.addWidget(p0)
        self.stack.addWidget(p1)
        root.addWidget(self.stack)

    def reject(self) -> None:
        if self.generated_recovery_key is not None:
            self.accept()
            return
        super().reject()

    def _on_generate(self) -> None:
        pwd = self.current_input.text()
        if not pwd:
            self.error_lbl.setText("Veuillez saisir votre mot de passe maître actuel.")
            self.error_lbl.setVisible(True)
            return
        try:
            if self.iterations is not None:
                code = VaultManager.regenerate_recovery_key(
                    self.conn, pwd, iterations=self.iterations
                )
            else:
                code = VaultManager.regenerate_recovery_key(self.conn, pwd)
            self.generated_recovery_key = code
            self.recovery_code_lbl.setText(code)
            self.stack.setCurrentIndex(1)
            self.adjustSize()
        except Exception as e:
            self.error_lbl.setText(str(e))
            self.error_lbl.setVisible(True)
