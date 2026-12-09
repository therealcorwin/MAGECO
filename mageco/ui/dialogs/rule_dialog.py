"""Dialogue d'ajout et d'édition des règles de catégorisation."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from mageco.models.category import Category, CategoryRule, MatchType
from mageco.services.categorization_service import CategorizationService, strip_accents
from mageco.utils.security import validate_regex_pattern


class RuleEditDialog(QDialog):
    """Dialogue de création ou d'édition d'une règle de catégorisation avec testeur intégré."""

    def __init__(
        self,
        categories: list[Category],
        rule: CategoryRule | None = None,
        default_pattern: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.categories = categories
        self.rule = rule
        self.default_pattern = default_pattern

        is_edit = rule is not None
        title = "Modifier la règle de catégorisation" if is_edit else "Nouvelle règle de catégorisation"
        self.setWindowTitle(title)
        self.setMinimumWidth(500)
        self.resize(540, 480)

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        # 1. Motif / Mot-clé
        layout.addWidget(QLabel("<b>Mot-clé ou motif recherché :</b>"))
        self.pattern_input = QLineEdit()
        self.pattern_input.setPlaceholderText("ex: AU P'TIT PAIN, TOTAL ACCESS, CARREFOUR...")
        if self.rule:
            self.pattern_input.setText(self.rule.pattern)
        elif self.default_pattern:
            self.pattern_input.setText(self.default_pattern)
        self.pattern_input.textChanged.connect(self._run_mini_test)
        layout.addWidget(self.pattern_input)

        # 2. Type de correspondance et Priorité
        row_type_prio = QHBoxLayout()
        row_type_prio.setSpacing(14)

        vbox_type = QVBoxLayout()
        vbox_type.addWidget(QLabel("<b>Type de correspondance :</b>"))
        self.match_combo = QComboBox()
        self.match_combo.addItem("Contient le mot-clé (CONTAINS)", MatchType.CONTAINS)
        self.match_combo.addItem("Correspondance exacte (EXACT)", MatchType.EXACT)
        self.match_combo.addItem("Expression régulière (REGEX)", MatchType.REGEX)
        if self.rule:
            idx = self.match_combo.findData(self.rule.match_type)
            if idx >= 0:
                self.match_combo.setCurrentIndex(idx)
        self.match_combo.currentIndexChanged.connect(self._run_mini_test)
        vbox_type.addWidget(self.match_combo)
        row_type_prio.addLayout(vbox_type, stretch=2)

        vbox_prio = QVBoxLayout()
        vbox_prio.addWidget(QLabel("<b>Priorité (1-100) :</b>"))
        self.spin_priority = QSpinBox()
        self.spin_priority.setRange(1, 100)
        self.spin_priority.setValue(self.rule.priority if self.rule else 10)
        self.spin_priority.setToolTip(
            "Les règles avec la priorité la plus élevée (ex: 20) s'exécutent avant les règles générales (ex: 5)."
        )
        vbox_prio.addWidget(self.spin_priority)
        row_type_prio.addLayout(vbox_prio, stretch=1)

        layout.addLayout(row_type_prio)

        # 3. Catégorie cible
        layout.addWidget(QLabel("<b>Catégorie associée :</b>"))
        self.cat_combo = QComboBox()
        # Organiser les catégories
        for cat in self.categories:
            icon = cat.icon or "📁"
            indent = "    " if cat.parent_id is not None else ""
            self.cat_combo.addItem(f"{indent}{icon} {cat.name}", cat.id)

        if self.rule:
            idx = self.cat_combo.findData(self.rule.category_id)
            if idx >= 0:
                self.cat_combo.setCurrentIndex(idx)
        layout.addWidget(self.cat_combo)

        # 4. Règle active
        self.check_active = QCheckBox("Règle active (prise en compte lors des importations et analyses)")
        self.check_active.setChecked(self.rule.is_active if self.rule else True)
        layout.addWidget(self.check_active)

        # 5. Encart Mini-Testeur en temps réel
        test_frame = QFrame()
        test_frame.setStyleSheet("""
            QFrame {
                background-color: #1E293B;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        test_layout = QVBoxLayout(test_frame)
        test_layout.setSpacing(6)

        lbl_test_title = QLabel("⚡ <b>Testeur de libellé en direct</b>")
        lbl_test_title.setStyleSheet("color: #38BDF8; font-size: 12px;")
        test_layout.addWidget(lbl_test_title)

        self.input_test_sample = QLineEdit()
        self.input_test_sample.setPlaceholderText("Tapez un libellé bancaire d'exemple pour tester...")
        self.input_test_sample.textChanged.connect(self._run_mini_test)
        test_layout.addWidget(self.input_test_sample)

        self.lbl_test_result = QLabel("Saisissez un exemple ci-dessus pour vérifier la règle.")
        self.lbl_test_result.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_test_result.setStyleSheet("color: #94A3B8; font-size: 11px;")
        test_layout.addWidget(self.lbl_test_result)

        layout.addWidget(test_frame)

        layout.addStretch()

        # 6. Boutons
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        btn_box.button(QDialogButtonBox.StandardButton.Save).setStyleSheet(
            "background-color: #3B82F6; color: white; padding: 6px 16px; font-weight: bold;"
        )
        btn_box.accepted.connect(self._validate_and_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        # Premier test à vide
        self._run_mini_test()

    def _run_mini_test(self):
        pattern = self.pattern_input.text().strip()
        sample = self.input_test_sample.text().strip()
        m_type: MatchType = self.match_combo.currentData()

        if not sample:
            self.lbl_test_result.setText("Saisissez un exemple ci-dessus pour vérifier la règle.")
            self.lbl_test_result.setStyleSheet("color: #94A3B8; font-size: 11px;")
            return

        if not pattern:
            self.lbl_test_result.setText("⚠️ Veuillez saisir un mot-clé ou motif.")
            self.lbl_test_result.setStyleSheet("color: #FBBF24; font-size: 11px;")
            return

        # Tester la correspondance
        norm_sample = strip_accents(sample.upper())
        norm_pat = strip_accents(pattern.upper())

        matched = False
        try:
            matched = CategorizationService._matches_prebuilt(
                sample.upper(), norm_sample, pattern.upper(), norm_pat, m_type
            )
        except Exception as e:
            self.lbl_test_result.setText(f"❌ Erreur regex : {e}")
            self.lbl_test_result.setStyleSheet("color: #EF4444; font-size: 11px;")
            return

        if matched:
            self.lbl_test_result.setText(f"✅ Correspondance réussie avec le motif '{pattern}' !")
            self.lbl_test_result.setStyleSheet("color: #10B981; font-weight: bold; font-size: 11px;")
        else:
            self.lbl_test_result.setText(f"❌ Aucune correspondance avec le motif '{pattern}'.")
            self.lbl_test_result.setStyleSheet("color: #EF4444; font-size: 11px;")

    def _validate_and_accept(self):
        pattern = self.pattern_input.text().strip()
        if not pattern:
            QMessageBox.warning(self, "Motif requis", "Veuillez saisir un mot-clé ou un motif.")
            self.pattern_input.setFocus()
            return

        m_type: MatchType = self.match_combo.currentData()
        if m_type == MatchType.REGEX:
            try:
                validate_regex_pattern(pattern)
            except (re.error, ValueError) as e:
                QMessageBox.critical(self, "Regex invalide ou dangereuse", f"L'expression régulière est refusée :\n{e}")
                self.pattern_input.setFocus()
                return

        if self.cat_combo.currentData() is None:
            QMessageBox.warning(self, "Catégorie requise", "Veuillez sélectionner une catégorie associée.")
            return

        self.accept()

    def get_rule(self) -> CategoryRule:
        rule_id = self.rule.id if self.rule else None
        return CategoryRule(
            id=rule_id,
            category_id=self.cat_combo.currentData(),
            pattern=self.pattern_input.text().strip().upper(),
            match_type=self.match_combo.currentData(),
            priority=self.spin_priority.value(),
            is_active=self.check_active.isChecked(),
        )
