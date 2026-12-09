"""Widgets et utilitaires partagés pour les dialogues de sécurité du coffre-fort MAGECO."""
from __future__ import annotations

import html
import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mageco.db.database import get_connection_db_file
from mageco.utils.paths import get_default_db_path, get_project_root
from mageco.utils.vault import (
    MIN_MASTER_PASSWORD_LENGTH,
    PasswordStrengthResult,
    evaluate_password_strength,
)

LAST_RESORT_SQL = (
    "DELETE FROM app_settings\n"
    "WHERE key LIKE 'vault_%'\n"
    "   OR key IN ('enable_banking_key_encrypted', 'enable_banking_key_path');\n\n"
    "DELETE FROM bank_connections;"
)

_VAULT_DIALOG_STYLE = """
QDialog {
    background-color: #0F172A;
    color: #E2E8F0;
}
QFrame#VaultCard {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 12px;
}
QFrame#StrengthBox {
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 8px;
}
QFrame#RecoveryCodeBox {
    background-color: #090E1A;
    border: 1.5px solid #10B981;
    border-radius: 10px;
}
QLabel {
    color: #E2E8F0;
}
QLineEdit {
    background-color: #0F172A;
    color: #F8FAFC;
    border: 1px solid #475569;
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13px;
}
QLineEdit:focus {
    border: 1.5px solid #38BDF8;
}
QCheckBox {
    color: #94A3B8;
    font-size: 12px;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 9px 18px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #1E3A8A;
    color: #94A3B8;
}
QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 9px 18px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#SuccessBtn:hover {
    background-color: #047857;
}
QPushButton#SuccessBtn:disabled {
    background-color: #1E293B;
    color: #64748B;
    border: 1px solid #334155;
}
QPushButton#SecondaryBtn {
    background-color: #334155;
    color: #E2E8F0;
    border: 1px solid #475569;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SecondaryBtn:hover {
    background-color: #475569;
}
QPushButton#LinkBtn {
    background: transparent;
    color: #38BDF8;
    border: none;
    padding: 2px 4px;
    font-size: 12px;
    font-weight: 600;
    text-align: right;
}
QPushButton#LinkBtn:hover {
    color: #7DD3FC;
    text-decoration: underline;
}
QPushButton#WarnLinkBtn {
    background: transparent;
    color: #FBBF24;
    border: none;
    padding: 2px 4px;
    font-size: 11px;
    font-weight: 600;
    text-align: right;
}
QPushButton#WarnLinkBtn:hover {
    color: #FDE68A;
    text-decoration: underline;
}
QFrame#DangerAlertBox {
    background-color: #3B0A0A;
    border: 1.5px solid #EF4444;
    border-radius: 10px;
}
QFrame#SqlCodeBox {
    background-color: #090E1A;
    border: 1px solid #475569;
    border-radius: 8px;
}
"""


class PasswordStrengthWidget(QFrame):
    """Jauge visuelle temps réel d'entropie (bits) et de conformité aux 4 critères obligatoires."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StrengthBox")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.last_result: PasswordStrengthResult = evaluate_password_strength("")
        self._init_ui()
        self.update_strength("")

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        lbl_caption = QLabel("Robustesse du mot de passe :")
        lbl_caption.setMinimumHeight(18)
        lbl_caption.setStyleSheet("font-size: 11px; color: #94A3B8; font-weight: 600;")
        top_row.addWidget(lbl_caption)
        top_row.addStretch()

        self.lbl_level = QLabel("En attente")
        self.lbl_level.setMinimumHeight(18)
        self.lbl_level.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B;")
        top_row.addWidget(self.lbl_level)
        layout.addLayout(top_row)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        layout.addWidget(self.bar)

        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)

        self.crit_len = QLabel()
        self.crit_let = QLabel()
        self.crit_dig = QLabel()
        self.crit_spe = QLabel()
        for crit_lbl in (self.crit_len, self.crit_let, self.crit_dig, self.crit_spe):
            crit_lbl.setMinimumHeight(19)
            crit_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        grid.addWidget(self.crit_len, 0, 0)
        grid.addWidget(self.crit_let, 0, 1)
        grid.addWidget(self.crit_dig, 1, 0)
        grid.addWidget(self.crit_spe, 1, 1)
        layout.addLayout(grid)

        # Toujours visible avec hauteur minimale garantie pour éviter tout tassement vertical à la frappe
        self.lbl_warning = QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setMinimumHeight(20)
        self.lbl_warning.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout.addWidget(self.lbl_warning)

    @staticmethod
    def _set_criterion(lbl: QLabel, ok: bool, text: str) -> None:
        mark = "✓" if ok else "○"
        color = "#34D399" if ok else "#64748B"
        weight = "600" if ok else "400"
        lbl.setText(f"{mark} {text}")
        lbl.setStyleSheet(f"font-size: 11px; color: {color}; font-weight: {weight};")

    def update_strength(self, password: str) -> PasswordStrengthResult:
        res = evaluate_password_strength(password)
        self.last_result = res

        self.bar.setValue(res.percent)
        self.bar.setStyleSheet(
            f"""
            QProgressBar {{
                background-color: #1E293B;
                border: none;
                border-radius: 3px;
            }}
            QProgressBar::chunk {{
                background-color: {res.color};
                border-radius: 3px;
            }}
            """
        )

        if res.score == 0:
            self.lbl_level.setText("En attente de saisie")
            self.lbl_level.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748B;")
        else:
            self.lbl_level.setText(f"{res.label} (~{res.entropy_bits:.0f} bits)")
            self.lbl_level.setStyleSheet(
                f"font-size: 11px; font-weight: 700; color: {res.color};"
            )

        self._set_criterion(
            self.crit_len, res.has_min_length, f"{MIN_MASTER_PASSWORD_LENGTH} caractères min."
        )
        self._set_criterion(self.crit_let, res.has_letter, "Lettres (a-z, A-Z)")
        self._set_criterion(self.crit_dig, res.has_digit, "1 chiffre min. (0-9)")
        self._set_criterion(self.crit_spe, res.has_special, "1 caractère spécial (!@#...)")

        if res.warnings:
            self.lbl_warning.setText(f"💡 {res.warnings[0]}")
            self.lbl_warning.setStyleSheet("font-size: 11px; color: #FBBF24;")
        else:
            self.lbl_warning.setText(
                "ℹ️ Conseil : privilégiez une phrase secrète longue sans mot prévisible."
            )
            self.lbl_warning.setStyleSheet("font-size: 11px; color: #64748B;")

        self.updateGeometry()
        win = self.window()
        if isinstance(win, QDialog) and win.isVisible():
            needed_h = win.sizeHint().height()
            if needed_h > win.height():
                win.resize(win.width(), needed_h)

        return res


class LastResortHelpDialog(QDialog):
    """
    Dialogue d'aide de dernier recours affiché lorsque l'utilisateur a perdu
    à la fois son mot de passe maître ET son code de secours.
    Avertit expressément de la perte définitive des données concernées.
    """

    def __init__(self, conn: sqlite3.Connection, parent: QWidget | None = None):
        super().__init__(parent)
        self.conn = conn
        self.setWindowTitle("MAGECO — Déblocage de dernier recours")
        self.setMinimumWidth(540)
        self.setModal(True)
        self.setStyleSheet(_VAULT_DIALOG_STYLE)
        self._init_ui()

    def _resolve_db_display_path(self) -> str:
        db_file = get_connection_db_file(self.conn)
        if db_file and db_file != ":memory:":
            return str(db_file)
        return str(get_default_db_path())

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        title = QLabel("🚨 Déblocage de dernier recours")
        title.setStyleSheet("font-size: 17px; font-weight: 800; color: #F87171;")
        root.addWidget(title)

        # Bandeau d'avertissement explicite sur la perte définitive de données
        danger_box = QFrame()
        danger_box.setObjectName("DangerAlertBox")
        d_layout = QVBoxLayout(danger_box)
        d_layout.setContentsMargins(16, 14, 16, 14)
        d_layout.setSpacing(6)

        self.lbl_danger_warning = QLabel(
            "⚠️ <b>AVERTISSEMENT EXPLICITE — PERTE DÉFINITIVE DE DONNÉES :</b><br>"
            "Sans votre mot de passe maître ni votre Code de secours, il est mathématiquement impossible "
            "de déchiffrer le coffre <code>AES-256-GCM</code>. En utilisant le déblocage de dernier recours :<br>"
            "• <b>Option A (Requête SQL)</b> : vos <b>données chiffrées (clé privée <code>.pem</code> et connexions "
            "bancaires enregistrées) seront définitivement et irréversiblement perdues</b>.<br>"
            "• <b>Option B (Suppression du fichier <code>mageco.db</code>)</b> : <b>l'intégralité de vos données "
            "(comptes, opérations, budgets, prêts et patrimoine) sera définitivement perdue</b>."
        )
        self.lbl_danger_warning.setWordWrap(True)
        self.lbl_danger_warning.setStyleSheet("font-size: 12px; color: #FECACA;")
        d_layout.addWidget(self.lbl_danger_warning)
        root.addWidget(danger_box)

        # Carte d'instructions SQLite & fichier
        card = QFrame()
        card.setObjectName("VaultCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(16, 14, 16, 14)
        c_layout.setSpacing(10)

        safe_db_path = html.escape(self._resolve_db_display_path())
        opt_a_lbl = QLabel(
            "<b>Option A — Réinitialiser uniquement le coffre via SQLite</b> "
            "<i>(perte définitive des clés/connexions chiffrées, conserve les comptes et opérations)</i> :<br>"
            f"1. Fermez MAGECO et ouvrez le fichier <code>{safe_db_path}</code> dans un éditeur SQLite "
            "(ex. <i>DB Browser for SQLite</i>).<br>"
            "2. Exécutez la requête suivante puis enregistrez la base :"
        )
        opt_a_lbl.setWordWrap(True)
        opt_a_lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        c_layout.addWidget(opt_a_lbl)

        sql_box = QFrame()
        sql_box.setObjectName("SqlCodeBox")
        sql_layout = QVBoxLayout(sql_box)
        sql_layout.setContentsMargins(12, 10, 12, 10)
        self.lbl_sql = QLabel(LAST_RESORT_SQL)
        self.lbl_sql.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_sql.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_sql.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace; font-size: 11.5px; color: #38BDF8;"
        )
        sql_layout.addWidget(self.lbl_sql)
        c_layout.addWidget(sql_box)

        copy_row = QHBoxLayout()
        self.btn_copy_sql = QPushButton("📋 Copier la requête SQL")
        self.btn_copy_sql.setObjectName("SecondaryBtn")
        self.btn_copy_sql.clicked.connect(self._copy_sql)
        copy_row.addWidget(self.btn_copy_sql)
        copy_row.addStretch()
        c_layout.addLayout(copy_row)

        opt_b_lbl = QLabel(
            "<b>Option B — Remise à zéro complète de l'application</b> "
            "<span style='color:#F87171;'>(<b>perte définitive de TOUTES vos données</b>)</span> :<br>"
            f"Fermez MAGECO et supprimez le fichier <code>{safe_db_path}</code>. "
            "Une base vierge sera recréée au prochain démarrage."
        )
        opt_b_lbl.setWordWrap(True)
        opt_b_lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
        c_layout.addWidget(opt_b_lbl)

        root.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_close = QPushButton("J'ai compris — Fermer")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)
        btns.addWidget(btn_close)
        root.addLayout(btns)

    def _copy_sql(self) -> None:
        QApplication.clipboard().setText(LAST_RESORT_SQL)
        self.btn_copy_sql.setText("✓ Requête SQL copiée !")
        QTimer.singleShot(2000, lambda: self.btn_copy_sql.setText("📋 Copier la requête SQL"))


def _sync_stack_active_page(
    dlg: QDialog, stack: QStackedWidget, active_index: int, content_width: int
) -> None:
    """Ajuste dynamiquement le QStackedWidget à la seule page visible (sans subir la hauteur des pages masquées)."""
    for idx in range(stack.count()):
        page = stack.widget(idx)
        if idx == active_index:
            page.setMinimumWidth(content_width)
            page.setMaximumWidth(content_width)
            page.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
        else:
            page.setMinimumSize(0, 0)
            page.setMaximumSize(16777215, 16777215)
            page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    stack.setFixedWidth(content_width)
    stack.setCurrentIndex(active_index)
    stack.updateGeometry()
    if dlg.layout() is not None:
        dlg.layout().activate()
    dlg.adjustSize()


def _save_recovery_key_to_file(parent: QWidget, recovery_key: str) -> bool:
    """Enregistre le code de secours dans un fichier texte choisi par l'utilisateur."""
    default_name = str(get_project_root() / "mageco-code-secours.txt")
    path, _ = QFileDialog.getSaveFileName(
        parent,
        "Enregistrer votre code de secours MAGECO",
        default_name,
        "Fichier texte (*.txt)",
    )
    if not path:
        return False
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    content = (
        "============================================================\n"
        "  MAGECO — CODE DE SECOURS DU COFFRE-FORT LOCAL\n"
        "============================================================\n\n"
        f"Date de génération : {stamp}\n\n"
        f"Code de secours :\n\n    {recovery_key}\n\n"
        "IMPORTANT :\n"
        "- Déplacez et conservez ce fichier sur un support séparé (clé USB externe,\n"
        "  coffre de mots de passe comme Bitwarden / KeePassXC, ou impression papier).\n"
        "- Ne le laissez pas à côté du dossier data/db/mageco.db sur le même disque.\n"
        "- En cas d'oubli de votre mot de passe maître, cliquez sur « Mot de passe oublié ? »\n"
        "  au démarrage de MAGECO et saisissez ce code : vos comptes, opérations, clé .pem\n"
        "  et connexions bancaires seront intégralement préservés.\n"
    )
    Path(path).write_text(content, encoding="utf-8")
    return True


def _build_recovery_display_panel(
    parent_dlg: QDialog,
    recovery_key_getter,
    on_done,
    done_label: str = "🚀 Terminer et ouvrir MAGECO",
) -> tuple[QWidget, QLabel, QCheckBox, QPushButton]:
    """Construit le panneau réutilisable d'affichage, copie et sauvegarde du code de secours."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)

    card = QFrame()
    card.setObjectName("VaultCard")
    c_layout = QVBoxLayout(card)
    c_layout.setContentsMargins(18, 16, 18, 16)
    c_layout.setSpacing(12)

    explain = QLabel(
        "✅ <b>Votre coffre-fort est créé !</b> Voici votre <b>Code de secours personnel</b>.<br>"
        "Si vous oubliez votre mot de passe maître, ce code vous permettra d'en choisir un nouveau "
        "directement au démarrage <b>sans perdre ni vos comptes ni votre clé <code>.pem</code></b>."
    )
    explain.setWordWrap(True)
    explain.setStyleSheet("font-size: 12px; color: #CBD5E1;")
    c_layout.addWidget(explain)

    code_box = QFrame()
    code_box.setObjectName("RecoveryCodeBox")
    code_box_layout = QVBoxLayout(code_box)
    code_box_layout.setContentsMargins(14, 14, 14, 14)

    code_lbl = QLabel("")
    code_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    code_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    code_lbl.setStyleSheet(
        "font-family: Consolas, 'Courier New', monospace; font-size: 16px; "
        "font-weight: 800; color: #34D399; letter-spacing: 1.2px;"
    )
    code_box_layout.addWidget(code_lbl)
    c_layout.addWidget(code_box)

    actions_row = QHBoxLayout()
    btn_copy = QPushButton("📋 Copier le code")
    btn_copy.setObjectName("SecondaryBtn")
    btn_save_txt = QPushButton("💾 Enregistrer en .txt")
    btn_save_txt.setObjectName("SecondaryBtn")
    actions_row.addWidget(btn_copy)
    actions_row.addWidget(btn_save_txt)
    c_layout.addLayout(actions_row)

    warn = QLabel(
        "⚠️ Conservez-le sur un support séparé (gestionnaire de mots de passe, clé USB ou papier). "
        "Il ne pourra plus être ré-affiché ensuite (mais vous pourrez en générer un nouveau dans Paramètres)."
    )
    warn.setWordWrap(True)
    warn.setStyleSheet("font-size: 11px; color: #FBBF24;")
    c_layout.addWidget(warn)

    chk_saved = QCheckBox("J'ai bien copié ou enregistré mon code de secours en lieu sûr")
    c_layout.addWidget(chk_saved)
    layout.addWidget(card)

    footer = QHBoxLayout()
    footer.addStretch()
    btn_done = QPushButton(done_label)
    btn_done.setObjectName("SuccessBtn")
    btn_done.setEnabled(False)
    btn_done.clicked.connect(on_done)
    footer.addWidget(btn_done)
    layout.addLayout(footer)

    chk_saved.toggled.connect(btn_done.setEnabled)

    def _do_copy() -> None:
        code = recovery_key_getter()
        if code:
            QApplication.clipboard().setText(code)
            btn_copy.setText("✓ Code copié !")
            chk_saved.setChecked(True)
            QTimer.singleShot(2000, lambda: btn_copy.setText("📋 Copier le code"))

    def _do_save() -> None:
        code = recovery_key_getter()
        if code and _save_recovery_key_to_file(parent_dlg, code):
            btn_save_txt.setText("✓ Fichier enregistré !")
            chk_saved.setChecked(True)

    btn_copy.clicked.connect(_do_copy)
    btn_save_txt.clicked.connect(_do_save)

    return page, code_lbl, chk_saved, btn_done
