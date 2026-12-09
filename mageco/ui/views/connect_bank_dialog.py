"""Dialogue de connexion et d'autorisation Open Banking (Enable Banking)."""
from __future__ import annotations

import html
import logging
from typing import Any

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mageco.db.database import Database, get_connection_db_file
from mageco.providers.api.oauth_server import OAuthCallbackServer, extract_oauth_params
from mageco.services.enable_banking_service import EnableBankingService
from mageco.utils.security import is_safe_https_url

logger = logging.getLogger(__name__)


class OAuthWaitWorker(QThread):
    """Thread d'écoute pour la redirection de callback bancaire sans bloquer l'UI Qt."""

    finished_callback = Signal(str, str, str)  # code, state, error

    def __init__(self, server: OAuthCallbackServer, timeout: float = 180.0):
        super().__init__()
        self.server = server
        self.timeout = timeout

    def run(self):
        code, state, err = self.server.wait_for_callback(timeout=self.timeout)
        self.finished_callback.emit(code or "", state or "", err or "")

    def stop(self):
        self.server.stop()


class OAuthExchangeWorker(QThread):
    """Thread d'arrière-plan pour échanger le code OAuth et effectuer la première synchronisation sans bloquer l'UI."""

    progress_changed = Signal(str)
    exchange_finished = Signal(int, str, dict)  # connection_id, aspsp_name, sync_res
    exchange_failed = Signal(str)

    def __init__(
        self,
        service: EnableBankingService,
        code: str,
        aspsp_name: str,
        aspsp_country: str,
        state: str | None = None,
        expected_state: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.code = code
        self.aspsp_name = aspsp_name
        self.aspsp_country = aspsp_country
        self.state = state
        self.expected_state = expected_state

    def run(self):
        worker_db: Database | None = None
        try:
            db_file = get_connection_db_file(self.service.conn)
            has_monkeypatch = (
                "complete_authorization" in vars(self.service)
                or "sync_connection" in vars(self.service)
            )
            if db_file and not has_monkeypatch:
                worker_db = Database(db_file)
                target_service = EnableBankingService(worker_db.connect())
            else:
                target_service = self.service

            self.progress_changed.emit("Échange du code d'autorisation et création de la session...")
            bank_conn = target_service.complete_authorization(
                code=self.code,
                aspsp_name=self.aspsp_name,
                aspsp_country=self.aspsp_country,
                state=self.state,
                expected_state=self.expected_state,
            )
            self.service._pending_oauth_state = None
            try:
                sync_res = target_service.sync_connection(
                    bank_conn.id, on_progress=self.progress_changed.emit
                )
            except TypeError:
                sync_res = target_service.sync_connection(bank_conn.id)
            self.exchange_finished.emit(bank_conn.id, self.aspsp_name, sync_res)
        except Exception as e:
            self.exchange_failed.emit(str(e))
        finally:
            if worker_db is not None:
                worker_db.close()


class ConnectBankDialog(QDialog):
    """Dialogue guidant l'utilisateur à travers la connexion Open Banking."""

    connection_successful = Signal(int)  # Émet le connection_id

    def __init__(self, service: EnableBankingService, parent=None):
        super().__init__(parent)
        self.service = service
        self.server: OAuthCallbackServer | None = None
        self.worker: OAuthWaitWorker | None = None
        self.exchange_worker: OAuthExchangeWorker | None = None
        self.banks: list[dict[str, Any]] = []

        self.setWindowTitle("Connecter une banque — Enable Banking")
        self.setMinimumSize(520, 360)
        self.resize(560, 480)
        self.setModal(True)

        self._init_ui()
        self._load_banks()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # En-tête
        title_box = QVBoxLayout()
        self.title_label = QLabel("Connexion Open Banking sécurisée")
        self.title_label.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        title_box.addWidget(self.title_label)

        self.subtitle_label = QLabel(
            "Sélectionnez votre banque. Une page sécurisée s'ouvrira dans votre navigateur pour autoriser MAGECO à récupérer vos relevés."
        )
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet("color: #94A3B8; font-size: 13px;")
        title_box.addWidget(self.subtitle_label)
        layout.addLayout(title_box)

        # Zone défilante pour s'adapter proprement aux écrans haute résolution / High DPI
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(scroll_content)
        content_layout.setContentsMargins(0, 4, 0, 4)
        content_layout.setSpacing(14)

        # Carte de sélection
        self.selection_card = QFrame()
        self.selection_card.setProperty("class", "Card")
        card_layout = QVBoxLayout(self.selection_card)
        card_layout.setSpacing(12)

        # Pays
        country_layout = QHBoxLayout()
        country_layout.addWidget(QLabel("Pays :"))
        self.country_combo = QComboBox()
        self.country_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.country_combo.setMinimumContentsLength(15)
        self.country_combo.addItem("🇫🇷 France", "FR")
        self.country_combo.addItem("🌐 Tous les pays (Sandbox / Europe)", "")
        self.country_combo.currentIndexChanged.connect(self._on_country_changed)
        country_layout.addWidget(self.country_combo, stretch=1)
        card_layout.addLayout(country_layout)

        # Banque
        bank_layout = QHBoxLayout()
        bank_layout.addWidget(QLabel("Banque :"))
        self.bank_combo = QComboBox()
        self.bank_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.bank_combo.setMinimumContentsLength(20)
        bank_layout.addWidget(self.bank_combo, stretch=1)
        card_layout.addLayout(bank_layout)

        content_layout.addWidget(self.selection_card)

        # État / Progression
        self.status_card = QFrame()
        self.status_card.setProperty("class", "Card")
        status_layout = QVBoxLayout(self.status_card)
        status_layout.setSpacing(10)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600; color: #F1F5F9;")
        status_layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # Mode indéterminé
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #334155;
                border-radius: 3px;
                border: none;
            }
            QProgressBar::chunk {
                background-color: #38BDF8;
                border-radius: 3px;
            }
        """)
        status_layout.addWidget(self.progress_bar)

        self.details_label = QLabel("")
        self.details_label.setWordWrap(True)
        self.details_label.setStyleSheet("color: #94A3B8; font-size: 12px;")
        status_layout.addWidget(self.details_label)

        # Section de secours / saisie manuelle (style CPTCOPRO)
        self.manual_card = QFrame()
        self.manual_card.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border: 1px dashed #475569;
                border-radius: 8px;
            }
        """)
        manual_card_layout = QVBoxLayout(self.manual_card)
        manual_card_layout.setContentsMargins(12, 10, 12, 10)
        manual_card_layout.setSpacing(6)

        lbl_manual = QLabel(
            "<b>💡 Option de secours (si la redirection automatique échoue) :</b><br>"
            "Copiez l'URL complète affichée dans votre navigateur ou le code reçu, puis collez-le ici :"
        )
        lbl_manual.setWordWrap(True)
        lbl_manual.setStyleSheet("color: #94A3B8; font-size: 11px;")
        manual_card_layout.addWidget(lbl_manual)

        manual_row = QHBoxLayout()
        self.input_manual_code = QLineEdit()
        self.input_manual_code.setPlaceholderText("https://localhost:8080/callback?code=... ou code direct")
        self.input_manual_code.returnPressed.connect(self._on_manual_code_submitted)
        manual_row.addWidget(self.input_manual_code, stretch=1)

        self.btn_submit_manual = QPushButton("Valider le code")
        self.btn_submit_manual.setProperty("class", "Secondary")
        self.btn_submit_manual.clicked.connect(self._on_manual_code_submitted)
        manual_row.addWidget(self.btn_submit_manual)

        manual_card_layout.addLayout(manual_row)
        status_layout.addWidget(self.manual_card)

        content_layout.addWidget(self.status_card)
        self.status_card.setVisible(False)

        content_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll, stretch=1)

        # Boutons d'action
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Annuler")
        self.btn_cancel.setProperty("class", "Secondary")
        self.btn_cancel.clicked.connect(self._on_cancel)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_start = QPushButton("🚀 Démarrer l'autorisation")
        self.btn_start.clicked.connect(self._start_authorization)
        btn_layout.addWidget(self.btn_start)

        layout.addLayout(btn_layout)

    def _load_banks(self):
        self.bank_combo.clear()
        country = self.country_combo.currentData()
        try:
            self.banks = self.service.get_banks(country=country)
            if not self.banks:
                self.bank_combo.addItem("Aucune banque trouvée", None)
                self.btn_start.setEnabled(False)
                return

            for b in self.banks:
                name = b.get("name", "Inconnue")
                c_code = b.get("country", "")
                display_name = f"{name} ({c_code})" if c_code else name
                self.bank_combo.addItem(display_name, b)

            self.btn_start.setEnabled(True)
        except Exception as e:
            self.bank_combo.addItem(f"Erreur: {str(e)}", None)
            self.btn_start.setEnabled(False)

    def _on_country_changed(self):
        self._load_banks()

    def _start_authorization(self):
        selected_bank = self.bank_combo.currentData()
        if not selected_bank:
            return

        aspsp_name = selected_bank.get("name")
        aspsp_country = selected_bank.get("country", "FR")

        self.btn_start.setEnabled(False)
        self.selection_card.setEnabled(False)
        self.status_card.setVisible(True)
        self.manual_card.setVisible(True)
        self.input_manual_code.clear()
        self.status_label.setText("⏳ Connexion en cours avec votre banque...")
        self.details_label.setText(
            "MAGECO initialise le serveur d'écoute sécurisé et prépare la redirection..."
        )

        try:
            auth_url, server = self.service.start_authorization(
                aspsp_name=aspsp_name, aspsp_country=aspsp_country
            )
            self.server = server

            if not is_safe_https_url(auth_url):
                server.stop()
                raise ValueError("URL d'autorisation refusée : seul le protocole HTTPS est autorisé.")

            # Ouvrir le navigateur uniquement vers une URL HTTPS validée
            QDesktopServices.openUrl(QUrl(auth_url))

            self.status_label.setText("🌐 En attente de votre autorisation dans le navigateur...")
            self.details_label.setTextFormat(Qt.TextFormat.RichText)
            self.details_label.setText(
                "1. Connectez-vous à votre banque dans l'onglet ouvert.<br>"
                "2. Confirmez l'accès aux comptes.<br>"
                "3. Après redirection, MAGECO finalisera automatiquement la synchronisation."
            )

            # Lancer le thread d'écoute en arrière-plan
            self.worker = OAuthWaitWorker(server=server, timeout=180.0)
            self.worker.finished_callback.connect(
                lambda code, state, err: self._on_oauth_completed(
                    code, state, err, aspsp_name, aspsp_country
                )
            )
            self.worker.start()

        except Exception as e:
            self.status_label.setText("❌ Erreur lors du lancement de l'autorisation")
            self.details_label.setTextFormat(Qt.TextFormat.PlainText)
            self.details_label.setText(str(e))
            self.progress_bar.setVisible(False)
            self.btn_cancel.setText("Fermer")

    def _on_manual_code_submitted(self):
        text = self.input_manual_code.text().strip()
        if not text:
            return

        params = extract_oauth_params(text)
        code = params.get("code")
        err = params.get("error_description") or params.get("error")

        if err:
            self.status_label.setText("❌ Erreur reçue de la banque")
            self.details_label.setTextFormat(Qt.TextFormat.PlainText)
            self.details_label.setText(err)
            return

        if not code:
            QMessageBox.warning(
                self,
                "Code d'autorisation introuvable",
                "Impossible d'extraire le code d'autorisation depuis le texte collé.\n\n"
                "Veuillez coller l'URL complète affichée dans la barre d'adresse de votre navigateur "
                "(ex: https://localhost:8080/callback?code=...)",
            )
            return

        # Arrêter le worker d'écoute réseau si actif
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(500)

        selected_bank = self.bank_combo.currentData() or {}
        aspsp_name = selected_bank.get("name", "Banque")
        aspsp_country = selected_bank.get("country", "FR")

        self._on_oauth_completed(
            code=code,
            state=params.get("state") or "",
            error="",
            aspsp_name=aspsp_name,
            aspsp_country=aspsp_country,
        )

    def _on_oauth_completed(
        self,
        code: str,
        state: str,
        error: str,
        aspsp_name: str,
        aspsp_country: str,
    ):
        if error or not code:
            self.progress_bar.setVisible(False)
            self.status_label.setText("❌ Échec de l'autorisation bancaire")
            self.details_label.setTextFormat(Qt.TextFormat.PlainText)
            self.details_label.setText(error or "Aucun code d'autorisation reçu.")
            self.btn_cancel.setText("Fermer")
            return

        self.progress_bar.setVisible(True)
        self.manual_card.setVisible(False)
        self.status_label.setText("⚙️ Échange du code et synchronisation initiale...")
        self.details_label.setTextFormat(Qt.TextFormat.RichText)
        self.details_label.setText("Récupération des comptes et des soldes...")

        expected_st = self.server.expected_state if self.server else self.service._pending_oauth_state
        self.exchange_worker = OAuthExchangeWorker(
            service=self.service,
            code=code,
            aspsp_name=aspsp_name,
            aspsp_country=aspsp_country,
            state=state or None,
            expected_state=expected_st,
            parent=self,
        )
        self.exchange_worker.progress_changed.connect(
            lambda msg: self.details_label.setText(html.escape(msg).replace("\n", "<br>"))
        )
        self.exchange_worker.exchange_finished.connect(self._on_exchange_finished)
        self.exchange_worker.exchange_failed.connect(self._on_exchange_failed)
        self.exchange_worker.start()

    def _on_exchange_finished(self, conn_id: int, aspsp_name: str, sync_res: dict):
        self.progress_bar.setVisible(False)
        acc_count = sync_res.get("accounts_synced", 0)
        tx_count = sync_res.get("inserted_count", 0)
        safe_bank = html.escape(str(aspsp_name))

        self.status_label.setText("✅ Connexion réussie !")
        self.status_label.setStyleSheet("font-size: 16px; font-weight: 700; color: #34D399;")
        self.details_label.setTextFormat(Qt.TextFormat.RichText)
        self.details_label.setText(
            f"<b>{safe_bank}</b> a été connecté(e) avec succès.<br>"
            f"• {acc_count} compte(s) associé(s)<br>"
            f"• {tx_count} opération(s) importée(s) immédiatement"
        )

        self.btn_start.setVisible(False)
        self.btn_cancel.setText("Terminer")
        self.btn_cancel.setProperty("class", "Primary")
        self.connection_successful.emit(conn_id)

    def _on_exchange_failed(self, err_msg: str):
        self.progress_bar.setVisible(False)
        self.status_label.setText("❌ Erreur lors de la finalisation")
        self.details_label.setTextFormat(Qt.TextFormat.PlainText)
        self.details_label.setText(err_msg)
        self.btn_cancel.setText("Fermer")

    def _on_cancel(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(1000)
        if self.exchange_worker and self.exchange_worker.isRunning():
            self.exchange_worker.wait(1000)
        self.reject()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(1000)
        if self.exchange_worker and self.exchange_worker.isRunning():
            self.exchange_worker.wait(1000)
        event.accept()

