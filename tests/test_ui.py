"""Tests d'interface graphique (PySide6 / pytest-qt)."""
from mageco.app import seed_default_accounts
from mageco.db.database import Database
from mageco.models.budget import BudgetMode
from mageco.ui.main_window import MainWindow
from mageco.utils.currency import is_privacy_mode, set_privacy_mode

def test_main_window_navigation(qtbot):
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    seed_default_accounts(db)

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations
    window.show()

    # Vérifier que les 8 vues sont bien instanciées dans le stack
    assert window.view_stack.count() == 8

    # Vérification que le menu latéral est dépliable vers la droite / repliable
    assert window.is_sidebar_expanded
    assert window.sidebar_panel.isVisible()
    assert not window.collapsed_sidebar_bar.isVisible()

    # Repli du menu latéral
    window.btn_collapse_sidebar.click()
    assert not window.is_sidebar_expanded
    assert not window.sidebar_panel.isVisible()
    assert window.collapsed_sidebar_bar.isVisible()

    # Déploiement du menu latéral au clic sur le bandeau replié
    window.collapsed_sidebar_bar.clicked.emit()
    assert window.is_sidebar_expanded
    assert window.sidebar_panel.isVisible()
    assert not window.collapsed_sidebar_bar.isVisible()

    # Repli du menu lors d'un double-clic sur un élément du menu
    window.sidebar_list.itemDoubleClicked.emit(window.sidebar_list.item(0))
    assert not window.is_sidebar_expanded
    assert not window.sidebar_panel.isVisible()
    assert window.collapsed_sidebar_bar.isVisible()

    # Redéploiement
    window.toggle_sidebar(True)
    assert window.is_sidebar_expanded

    # Navigation vers "Opérations" (index 1)
    window.sidebar_list.setCurrentRow(1)
    assert window.view_stack.currentIndex() == 1

    # Navigation vers "Budgets" (index 2)
    window.sidebar_list.setCurrentRow(2)
    assert window.view_stack.currentIndex() == 2

    # Navigation vers "Patrimoine" (index 3)
    window.sidebar_list.setCurrentRow(3)
    assert window.view_stack.currentIndex() == 3

    # Navigation vers "Importer" (index 4)
    window.sidebar_list.setCurrentRow(4)
    assert window.view_stack.currentIndex() == 4

    # Navigation vers "Paramètres" (index 5)
    window.sidebar_list.setCurrentRow(5)
    assert window.view_stack.currentIndex() == 5

    # Navigation vers "Analyses & Rapports" (index 6)
    window.sidebar_list.setCurrentRow(6)
    assert window.view_stack.currentIndex() == 6

    # Navigation vers "Catégories & Règles" (index 7)
    window.sidebar_list.setCurrentRow(7)
    assert window.view_stack.currentIndex() == 7

    window.close()
    db.close()


def test_categories_and_rules_repository_operations():
    """Vérifie les opérations CRUD, de comptage et de suppression avec réaffectation sur CategoryRepository."""
    from mageco.db.database import Database
    from mageco.db.repositories.category_repo import CategoryRepository
    from mageco.models.category import Category, CategoryRule, CategoryType, MatchType

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    repo = CategoryRepository(db.connection)

    # 1. Création catégorie parent et sous-catégorie
    parent = Category(name="Maison Test", type=CategoryType.EXPENSE, icon="🏠", color="#10B981")
    p_id = repo.create(parent)
    assert p_id is not None

    child = Category(name="Bricolage Test", type=CategoryType.EXPENSE, parent_id=p_id, icon="🔨", color="#34D399")
    c_id = repo.create(child)
    assert c_id is not None
    assert repo.count_children(p_id) == 1

    # 2. Mise à jour catégorie
    child.name = "Bricolage & Jardin Test"
    repo.update(child)
    updated = repo.get_by_id(c_id)
    assert updated.name == "Bricolage & Jardin Test"

    # 3. Règles associées
    r1 = CategoryRule(category_id=c_id, pattern="LEROY MERLIN", match_type=MatchType.CONTAINS, priority=10)
    r1_id = repo.add_rule(r1)
    assert r1_id is not None
    assert repo.count_rules(c_id) == 1

    # Toggle active
    repo.toggle_rule_active(r1_id, False)
    rule_fetched = repo.get_rule_by_id(r1_id)
    assert not rule_fetched.is_active

    # Update rule
    rule_fetched.pattern = "BRICOMARCHE"
    rule_fetched.is_active = True
    repo.update_rule(rule_fetched)
    rule_fetched2 = repo.get_rule_by_id(r1_id)
    assert rule_fetched2.pattern == "BRICOMARCHE"
    assert rule_fetched2.is_active

    # 4. Suppression avec réaffectation
    target_cat = Category(name="Divers Test", type=CategoryType.EXPENSE)
    target_id = repo.create(target_cat)

    repo.delete(c_id, reassign_to_id=target_id)
    assert repo.get_by_id(c_id) is None
    # La règle a été réaffectée à target_id
    reassigned_rule = repo.get_rule_by_id(r1_id)
    assert reassigned_rule.category_id == target_id

    # 5. Suppression sans réaffectation (détachement)
    repo.delete(target_id, reassign_to_id=None)
    assert repo.get_by_id(target_id) is None
    assert repo.get_rule_by_id(r1_id) is None

    db.close()


def test_categorization_service_simulate_label():
    """Vérifie le simulateur de libellé bancaire en direct de CategorizationService."""
    from mageco.db.database import Database
    from mageco.db.repositories.category_repo import CategoryRepository
    from mageco.models.category import CategoryRule, CategoryType, MatchType
    from mageco.services.categorization_service import CategorizationService

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    cat_repo = CategoryRepository(db.connection)
    cat_id = cat_repo.get_or_create(name="Boulangerie Test", cat_type=CategoryType.EXPENSE).id
    cat_repo.add_rule(CategoryRule(category_id=cat_id, pattern="AU P'TIT PAIN", match_type=MatchType.CONTAINS, priority=10))

    cat_fuel = cat_repo.get_or_create(name="Carburant", cat_type=CategoryType.EXPENSE)
    cat_repo.add_rule(CategoryRule(category_id=cat_fuel.id, pattern="TOTAL ACCESS", match_type=MatchType.CONTAINS, priority=10))

    service = CategorizationService(db.connection)

    # Test libellé vide
    empty_res = service.simulate_label("")
    assert empty_res["primary_category"] is None
    assert empty_res["confidence"] == 0.0

    # Test libellé matching boulangerie
    res_boul = service.simulate_label("PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146")
    assert res_boul["primary_category"] is not None
    assert res_boul["primary_category"].id == cat_id
    assert res_boul["confidence"] == 1.0
    assert len(res_boul["all_matches"]) >= 1

    # Test libellé inconnu
    res_unknown = service.simulate_label("VIR INCONNU XYZ 99999999")
    assert res_unknown["primary_category"] is None
    assert res_unknown["confidence"] == 0.0

    db.close()


def test_categories_rules_view_ui_and_simulator(qtbot):
    """Vérifie le fonctionnement de CategoriesRulesView : arborescence, filtres, tableau et simulateur."""
    from mageco.db.database import Database
    from mageco.ui.views.categories_rules_view import CategoriesRulesView

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    view = CategoriesRulesView(db.connection)
    qtbot.addWidget(view)
    view.show()

    # 1. Vérifier l'arbre des catégories
    assert view.tree_cats.topLevelItemCount() > 0

    # Filtrer par recherche
    view.input_search_cats.setText("Alimentation")
    # Vérifier que le filtre s'applique sans crash
    view.input_search_cats.clear()

    # 2. Vérifier le tableau des règles et les filtres
    view.tabs.setCurrentIndex(1)  # Tab Règles
    initial_count = view.table_rules.rowCount()

    # Recherche dans les règles
    view.input_search_rules.setText("CARREFOUR")
    view._apply_rules_filter()
    assert view.table_rules.rowCount() <= initial_count

    # Réinitialisation filtre
    view.input_search_rules.clear()
    view._apply_rules_filter()

    # Test toggle règle via la case à cocher
    if view.table_rules.rowCount() > 0:
        item = view.table_rules.item(0, 0)
        from PySide6.QtCore import Qt
        prev_state = item.checkState()
        item.setCheckState(Qt.CheckState.Unchecked if prev_state == Qt.CheckState.Checked else Qt.CheckState.Checked)

    # 3. Simulateur en direct
    view.input_sim_label.setText("PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146")
    view._sim_timer.stop()
    view._run_live_simulation()
    assert "Résultat" in view.lbl_sim_result.text() or "Supermarché" in view.lbl_sim_result.text() or "Boulangerie" in view.lbl_sim_result.text() or "Aucune règle" in view.lbl_sim_result.text()

    view.close()
    db.close()


def test_category_and_rule_dialogs(qtbot):
    """Vérifie les dialogues de catégorie et de règle (création et validation)."""
    from mageco.db.database import Database
    from mageco.db.repositories.category_repo import CategoryRepository
    from mageco.models.category import MatchType
    from mageco.ui.dialogs.category_dialog import CategoryDeleteDialog, CategoryDialog
    from mageco.ui.dialogs.rule_dialog import RuleEditDialog

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    repo = CategoryRepository(db.connection)
    all_cats = repo.list_all()

    # 1. CategoryDialog (Création)
    cat_dlg = CategoryDialog(all_cats)
    qtbot.addWidget(cat_dlg)
    cat_dlg.name_input.setText("Sports & Loisirs")
    cat_dlg.icon_input.setText("⚽")
    cat = cat_dlg.get_category()
    assert cat.name == "Sports & Loisirs"
    assert cat.icon == "⚽"
    cat_dlg.close()

    # 2. CategoryDeleteDialog
    cat_to_del = all_cats[0]
    del_dlg = CategoryDeleteDialog(cat_to_del, all_cats[1:], tx_count=5, rule_count=2, child_count=0)
    qtbot.addWidget(del_dlg)
    target_id = del_dlg.get_reassign_target_id()
    assert target_id is not None
    del_dlg.close()

    # 3. RuleEditDialog
    rule_dlg = RuleEditDialog(all_cats, default_pattern="DECATHLON")
    qtbot.addWidget(rule_dlg)
    assert rule_dlg.pattern_input.text() == "DECATHLON"
    rule_dlg.input_test_sample.setText("PAIEMENT CB DECATHLON CARTE")
    rule_dlg._run_mini_test()
    assert "✅" in rule_dlg.lbl_test_result.text()
    rule = rule_dlg.get_rule()
    assert rule.pattern == "DECATHLON"
    assert rule.match_type == MatchType.CONTAINS
    rule_dlg.close()

    db.close()


def test_quick_sync_buttons_and_shortcuts(qtbot, monkeypatch):
    from mageco.db.database import Database
    from mageco.ui.main_window import MainWindow

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()

    # 1. Vérification du bouton dans la barre latérale (Proposition 1)
    assert hasattr(window, "btn_sidebar_sync")
    assert window.btn_sidebar_sync.text() == "🔄  Synchroniser"
    assert hasattr(window, "lbl_last_sync")
    assert "Jamais" in window.lbl_last_sync.text()

    # 2. Mini bouton dans la barre latérale repliée
    assert hasattr(window.collapsed_sidebar_bar, "btn_mini_sync")
    assert window.collapsed_sidebar_bar.btn_mini_sync.text() == "🔄"

    # 3. Vérification du bouton dans la vue Opérations (Proposition 3)
    window.sidebar_list.setCurrentRow(1)
    tx_view = window.transactions_view
    assert hasattr(tx_view, "btn_sync_banks")
    assert "Synchro banques" in tx_view.btn_sync_banks.text()

    # 4. Test du clic sur le bouton quand aucune banque n'est configurée (doit proposer d'aller sur Importer)
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)

    window.btn_sidebar_sync.click()
    assert window.sidebar_list.currentRow() == 4
    assert window.view_stack.currentIndex() == 4

    window.close()
    db.close()


def test_privacy_mode_and_budget_dual_mode_selector(qtbot):
    set_privacy_mode(False)
    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations

    # 1. Test du bouton Mode Discret
    assert not is_privacy_mode()
    window.btn_privacy.click()
    assert is_privacy_mode()
    window.btn_privacy.click()
    assert not is_privacy_mode()

    # 2. Test du sélecteur Dual-Mode dans BudgetView
    budget_view = window.budget_view
    budget_view.btn_mode_simple.click()
    assert budget_view.budget_service.get_budget_mode() == BudgetMode.SIMPLE
    assert "Mode Simple" in budget_view.lbl_cockpit_metrics.text()
    assert budget_view.table.columnCount() == 6

    budget_view.btn_mode_hybrid.click()
    assert budget_view.budget_service.get_budget_mode() == BudgetMode.HYBRID
    assert "Mode Hybride" in budget_view.lbl_cockpit_metrics.text()
    assert budget_view.table.columnCount() == 6

    # 3. Vérification des onglets Patrimoine et Analytics
    assert window.patrimoine_view.tabs.count() == 3
    assert window.analytics_view.tabs.count() == 4

    window.close()
    db.close()


def test_settings_view_enable_banking_ui(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations

    settings_view = window.settings_view
    assert hasattr(settings_view, "input_eb_app_id")
    assert hasattr(settings_view, "input_eb_key_path")
    assert hasattr(settings_view, "btn_save_eb")
    assert hasattr(settings_view, "btn_test_eb")

    # Simulation saisie utilisateur
    settings_view.input_eb_app_id.setText("test-uuid-999")
    settings_view.input_eb_key_path.setText("C:/fake/path/key.pem")
    settings_view.combo_eb_env.setCurrentIndex(0)  # Sandbox

    # Sauvegarde
    settings_view.btn_save_eb.click()

    # Vérification que la configuration a été écrite
    settings = settings_view.eb_service.get_settings()
    assert settings["app_id"] == "test-uuid-999"
    assert settings["key_path"] == "C:/fake/path/key.pem"
    assert settings["env"] == "sandbox"

    window.close()
    db.close()


def test_import_view_open_banking_tab(qtbot):
    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations

    import_view = window.import_view
    assert hasattr(import_view, "tabs")
    assert import_view.tabs.count() == 2
    assert "Fichiers" in import_view.tabs.tabText(0)
    assert "Open Banking" in import_view.tabs.tabText(1)

    # Bascule sur l'onglet Open Banking
    import_view.tabs.setCurrentIndex(1)
    assert import_view.tabs.currentIndex() == 1
    assert hasattr(import_view, "btn_connect_bank")
    assert hasattr(import_view, "btn_sync_all")

    window.close()
    db.close()


def test_connect_bank_dialog_init(qtbot):
    db = Database(":memory:")
    db.run_migrations()
    from mageco.services.enable_banking_service import EnableBankingService
    from mageco.ui.views.connect_bank_dialog import ConnectBankDialog

    service = EnableBankingService(db.connection)
    dialog = ConnectBankDialog(service=service)
    qtbot.addWidget(dialog)

    assert hasattr(dialog, "status_label")
    assert hasattr(dialog, "details_label")
    assert hasattr(dialog, "input_manual_code")
    assert hasattr(dialog, "btn_submit_manual")

    dialog.close()
    db.close()

def test_delete_connection_dialog_options(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from mageco.models.bank_connection import BankConnection
    from mageco.models.account import Account, AccountType

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations
    import_view = window.import_view

    # Créer une connexion avec 1 compte
    conn_id = import_view.eb_service.conn_repo.create(
        BankConnection(aspsp_name="Banque UI", aspsp_country="FR", session_id="sess-ui", status="ACTIVE")
    )
    acc_id = import_view.eb_service.account_repo.create(
        Account(name="Compte UI", bank_name="Banque UI", account_type=AccountType.CHECKING, connection_id=conn_id)
    )

    # Simuler le choix "Supprimer les données"
    captured_box = {}
    def fake_exec(self):
        captured_box["box"] = self
        for btn in self.buttons():
            if "Supprimer" in btn.text():
                self._chosen_btn = btn
                return 0
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_chosen_btn", None))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)

    import_view._delete_connection(conn_id)

    # Vérifier que les boutons de choix étaient bien présents
    box = captured_box.get("box")
    assert box is not None
    button_texts = [b.text() for b in box.buttons()]
    assert any("Conserver les données" in t for t in button_texts)
    assert any("Supprimer les données" in t for t in button_texts)
    assert any("Annuler" in t for t in button_texts)

    # Vérifier que le compte et la connexion ont bien été supprimés
    assert import_view.eb_service.conn_repo.get_by_id(conn_id) is None
    assert import_view.eb_service.account_repo.get_by_id(acc_id) is None

    qtbot.wait(50)
    window.close()
    db.close()


def test_settings_view_load_default_rules(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations
    settings_view = window.settings_view

    assert hasattr(settings_view, "btn_load_defaults")
    # Cliquer sur le bouton charger les règles
    settings_view.btn_load_defaults.click()

    rules = settings_view.category_repo.list_rules()
    assert len(rules) >= 200

    qtbot.wait(50)
    window.close()
    db.close()


def test_transactions_view_auto_categorize_button(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    info_messages = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda parent, title, text: info_messages.append((title, text))
    )

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations
    tx_view = window.transactions_view

    assert hasattr(tx_view, "btn_auto_cat")
    tx_view.btn_auto_cat.click()

    assert len(info_messages) == 1
    assert "Auto-catégorisation" in info_messages[0][0]

    qtbot.wait(50)
    window.close()
    db.close()


def test_navigation_performance_with_large_dataset(qtbot):
    """Vérifie que la navigation entre les menus reste fluide avec des centaines d'opérations."""
    import os
    import time
    from datetime import date, timedelta

    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    seed_default_accounts(db)

    conn = db.connection
    today = date.today()
    rows = [
        (
            1,
            (i % 15) + 1,
            (today - timedelta(days=i % 300)).isoformat(),
            f"PAIEMENT CB {i} CARREFOUR",
            f"Carrefour {i}",
            -float((i % 80) + 5),
            "DEBIT",
            f"perf_hash_{i}",
        )
        for i in range(400)
    ]
    conn.executemany(
        """INSERT INTO transactions (account_id, category_id, date, label_raw, label_clean, amount, type, hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()

    window = MainWindow(conn)
    qtbot.addWidget(window)
    window.show()

    t0 = time.perf_counter()
    for idx in range(window.view_stack.count()):
        window.sidebar_list.setCurrentRow(idx)
    elapsed = time.perf_counter() - t0

    max_elapsed = 5.0 if (os.environ.get("CI") or os.environ.get("QT_QPA_PLATFORM") == "offscreen") else 2.0
    assert elapsed < max_elapsed, f"Navigation trop lente : {elapsed:.2f}s (limite {max_elapsed:.1f}s)"
    assert window.transactions_view.table.rowCount() == 400

    window.close()
    db.close()


def test_patrimoine_view_loan_tracking_and_record_payment_dialog(qtbot):
    """Vérifie l'affichage des montants remboursés et le dialogue de pointage d'échéance."""
    from datetime import date
    from mageco.models.account import Account, AccountType
    from mageco.models.loan import LoanDetail
    from mageco.ui.views.patrimoine_view import AddLoanDialog, RecordLoanPaymentDialog

    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    conn = db.connection

    window = MainWindow(conn)
    qtbot.addWidget(window)
    pat_view = window.patrimoine_view

    loan_acc_id = pat_view.account_repo.create(
        Account(name="Prêt Résidence Principale", bank_name="CM", account_type=AccountType.LOAN, balance=-150000.0)
    )
    chk_acc_id = pat_view.account_repo.create(
        Account(name="Compte Courant CM", bank_name="CM", account_type=AccountType.CHECKING, balance=4000.0)
    )

    loan = pat_view.loan_service.create_or_update_loan(
        LoanDetail(
            account_id=loan_acc_id,
            initial_amount=200000.0,
            remaining_amount=150000.0,
            interest_rate=3.20,
            insurance_rate=0.30,
            duration_months=200,
            start_date=date(2024, 1, 1),
        )
    )
    pat_view.refresh()

    # Vérifier les 8 colonnes du tableau des prêts
    assert pat_view.table_loans.columnCount() == 8
    assert pat_view.table_loans.rowCount() == 1
    assert "50" in pat_view.table_loans.item(0, 2).text()  # +50 000,00 € remboursés
    assert "Capital déjà remboursé" in pat_view.lbl_sim_results.text()

    # Vérifier le dialogue de pointage d'échéance
    accounts = pat_view.account_repo.list_all()
    pmt_dlg = RecordLoanPaymentDialog(loan, "Prêt Résidence Principale", accounts)
    qtbot.addWidget(pmt_dlg)
    pmt_dlg.extra_spin.setValue(250.0)
    pmt_dlg.chk_debit_checking.setChecked(True)
    data = pmt_dlg.get_data()
    assert data["extra_principal"] == 250.0
    assert data["include_regular_installment"] is True
    assert data["checking_account_id"] == chk_acc_id
    pmt_dlg.close()

    # Vérifier le dialogue d'édition d'un prêt existant
    edit_dlg = AddLoanDialog(accounts, existing_loan=loan)
    qtbot.addWidget(edit_dlg)
    edited = edit_dlg.get_loan()
    assert edited.id == loan.id
    assert edited.initial_amount == 200000.0
    edit_dlg.close()

    window.close()
    db.close()


def test_import_view_async_sync_and_progress_dialog(qtbot, monkeypatch):
    """Vérifie que 'Synchro' et 'Tout synchroniser' utilisent un QThread et une pop-up animée non bloquante."""
    from mageco.models.bank_connection import BankConnection
    from mageco.ui.views.import_view import SyncProgressDialog

    db = Database(":memory:")
    db.connect()
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations
    import_view = window.import_view

    conn_id = import_view.eb_service.conn_repo.create(
        BankConnection(aspsp_name="Crédit Mutuel", aspsp_country="FR", session_id="sess-async", status="ACTIVE")
    )
    import_view.refresh()

    def fake_sync_connection(cid, date_from=None, on_progress=None):
        if callable(on_progress):
            on_progress("Récupération des soldes Crédit Mutuel...")
        return {
            "connection_id": cid,
            "aspsp_name": "Crédit Mutuel",
            "accounts_synced": 2,
            "total_found": 5,
            "inserted_count": 3,
            "duplicates_count": 2,
            "categorized_count": 3,
        }

    monkeypatch.setattr(import_view.eb_service, "sync_connection", fake_sync_connection)

    # 1. Tester la pop-up SyncProgressDialog et son spinner directement
    dlg = SyncProgressDialog("Synchronisation test...", parent=import_view)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.set_status("Étape 1/2 en cours...")
    assert "Étape 1/2" in dlg.status_label.text()
    dlg.close()

    # 2. Tester la synchronisation non bloquante d'une connexion
    import_view._sync_single_connection(conn_id)
    assert import_view._sync_worker is not None
    import_view._sync_worker.wait(2000)
    qtbot.waitUntil(lambda: "Crédit Mutuel" in import_view.api_result_title.text(), timeout=3000)

    assert "Crédit Mutuel" in import_view.api_result_title.text()
    assert "3" in import_view.api_result_details.text()

    # 3. Tester 'Tout synchroniser' en mode non bloquant
    import_view._sync_all_connections()
    assert import_view._sync_worker is not None
    import_view._sync_worker.wait(2000)
    qtbot.waitUntil(
        lambda: "Synchronisation globale terminée" in import_view.api_result_title.text(),
        timeout=3000,
    )

    assert "Synchronisation globale terminée" in import_view.api_result_title.text()

    window.close()
    db.close()


def test_transactions_view_collapsible_inspector(qtbot):
    from datetime import date
    from mageco.models.account import Account, AccountType
    from mageco.models.transaction import TransactionStatus

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)  # Afficher l'onglet Opérations

    tx_view = window.transactions_view
    tx_service = tx_view.tx_service

    # Créer un compte et une transaction de test
    acc_id = tx_view.account_repo.create(
        Account(name="Compte Test", bank_name="Banque", account_type=AccountType.CHECKING, balance=100.0)
    )
    tx = tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 11, 1),
        label="Courses Monoprix",
        amount=-45.50,
        status=TransactionStatus.CLEARED,
    )
    tx_view.refresh()

    # 1. Vérification de l'état initial : replié vers la droite pour maximiser la visibilité
    assert not tx_view.is_inspector_expanded
    assert not tx_view.inspector_panel.isVisible()
    assert tx_view.collapsed_bar.isVisible()

    # 2. Clic sur le bandeau replié pour le déployer
    tx_view.collapsed_bar.clicked.emit()
    assert tx_view.is_inspector_expanded
    assert tx_view.inspector_panel.isVisible()
    assert not tx_view.collapsed_bar.isVisible()

    # 3. Clic sur le bouton replier (▶)
    tx_view.btn_collapse_insp.click()
    assert not tx_view.is_inspector_expanded
    assert not tx_view.inspector_panel.isVisible()
    assert tx_view.collapsed_bar.isVisible()

    # 4. Clic sur la colonne Catégorie (colonne 4) d'une opération -> déploiement automatique
    assert tx_view.table.rowCount() > 0
    tx_view._on_row_clicked(0, 4)
    assert tx_view.is_inspector_expanded
    assert tx_view.inspector_panel.isVisible()
    assert not tx_view.collapsed_bar.isVisible()
    assert tx_view.selected_tx_id == tx.id

    # 5. Modification de catégorie et enregistrement
    cats = tx_view.category_repo.list_all()
    if cats:
        tx_view.insp_cat_combo.setCurrentIndex(1)
        target_cat_id = tx_view.insp_cat_combo.currentData()
        tx_view.btn_insp_save.click()
        updated_tx = tx_view.tx_repo.get_by_id(tx.id)
        assert updated_tx.category_id == target_cat_id

    # 6. Double-clic sur le panneau de l'inspecteur pour le replier
    assert tx_view.is_inspector_expanded
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, QPointF, Qt
    dbl_click_event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tx_view.eventFilter(tx_view.inspector_panel, dbl_click_event)
    assert not tx_view.is_inspector_expanded
    assert not tx_view.inspector_panel.isVisible()
    assert tx_view.collapsed_bar.isVisible()

    # 7. Redéploiement et repli via double-clic sur le menu Opérations dans la sidebar
    tx_view.toggle_inspector(True)
    assert tx_view.is_inspector_expanded
    window._on_sidebar_item_double_clicked(window.sidebar_list.item(1))
    assert not tx_view.is_inspector_expanded
    assert not tx_view.inspector_panel.isVisible()

    window.close()
    db.close()


def test_summary_card_widget_and_dashboard_vignettes(qtbot):
    """Test du widget SummaryCard et de la visibilité des vignettes du tableau de bord."""
    from mageco.ui.widgets.summary_card import SummaryCard

    # Test unitaire de SummaryCard
    card = SummaryCard("Patrimoine Net", "25 000,00 €", "🏛️", "#3B82F6")
    qtbot.addWidget(card)
    assert card.objectName() == "SummaryCard"
    assert card.title_label.text() == "PATRIMOINE NET"
    assert card.value_label.text() == "25 000,00 €"
    assert card.icon_label.text() == "🏛️"

    # Vérification des setters
    card.set_value("30 000,00 €")
    assert card.value_label.text() == "30 000,00 €"

    card.set_title("Comptes Courants")
    assert card.title_label.text() == "COMPTES COURANTS"

    card.set_icon("💳")
    assert card.icon_label.text() == "💳"

    card.set_accent_color("#10B981")
    assert "#10B981" in card.styleSheet()

    # Test d'intégration dans DashboardView
    db = Database(":memory:")
    db.run_migrations()
    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()

    dash = window.dashboard_view
    assert hasattr(dash, "card_net_worth")
    assert hasattr(dash, "card_checking")
    assert hasattr(dash, "card_income")
    assert hasattr(dash, "card_expenses")
    assert hasattr(dash, "card_forecast")

    # Vérifier que les labels sont bien renseignés
    assert "0,00" in dash.card_net_worth.value_label.text()
    assert "0,00" in dash.card_checking.value_label.text()

    # Vérification du Sankey Widget et du sélecteur de période (Proposition 2)
    assert hasattr(dash, "sankey_card")
    assert hasattr(dash, "sankey_widget")
    assert hasattr(dash, "sankey_period_combo")
    assert dash.sankey_period_combo.count() == 3

    # Changement de période
    dash.sankey_period_combo.setCurrentIndex(1)  # 30 jours
    assert dash.sankey_period_combo.currentData() == "30d"

    dash.sankey_period_combo.setCurrentIndex(2)  # Année
    assert dash.sankey_period_combo.currentData() == "year"

    # Vérification des tables inférieures côte à côte
    assert hasattr(dash, "accounts_table")
    assert hasattr(dash, "tx_table")

    window.close()
    db.close()


def test_sankey_widget_rendering(qtbot):
    """Test unitaire du composant vectoriel SankeyWidget."""
    from PySide6.QtGui import QPixmap
    from mageco.ui.widgets.sankey_widget import SankeyWidget

    widget = SankeyWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 300)
    widget.show()

    # 1. État vide
    widget.set_data({})
    pix = QPixmap(widget.size())
    widget.render(pix)

    # 2. Données avec excédent / épargne
    data_surplus = {
        "income_sources": [
            {"label": "Salaire", "color": "#10B981", "amount": 3000.0},
            {"label": "Freelance", "color": "#38BDF8", "amount": 500.0},
        ],
        "total_income": 3500.0,
        "expense_groups": [
            {"label": "Logement", "color": "#EF4444", "amount": 800.0, "icon": "🏠"},
            {"label": "Courses", "color": "#F59E0B", "amount": 400.0, "icon": "🛒"},
        ],
        "total_expense": 1200.0,
        "net_savings": 2300.0,
        "deficit": 0.0,
    }
    widget.set_data(data_surplus)
    widget.render(pix)
    assert len(widget._interactive_paths) > 0

    # 3. Données avec déficit
    data_deficit = {
        "income_sources": [
            {"label": "Salaire", "color": "#10B981", "amount": 1000.0},
        ],
        "total_income": 1000.0,
        "expense_groups": [
            {"label": "Loyer", "color": "#EF4444", "amount": 1200.0, "icon": "🏠"},
        ],
        "total_expense": 1200.0,
        "net_savings": 0.0,
        "deficit": 200.0,
    }
    widget.set_data(data_deficit)
    widget.render(pix)
    assert len(widget._interactive_paths) > 0

    widget.close()

def test_quick_category_picker_dialog(qtbot):
    """Test du widget QuickCategoryPickerDialog (recherche instantanée et chips rapides)."""
    from PySide6.QtCore import Qt
    from mageco.models.category import Category, CategoryType
    from mageco.ui.widgets.quick_category_picker import QuickCategoryPickerDialog

    cats = [
        Category(id=1, name="Supermarché", type=CategoryType.EXPENSE, icon="🛒"),
        Category(id=2, name="Restaurants & Cafés", type=CategoryType.EXPENSE, icon="🍽️"),
        Category(id=3, name="Carburant", type=CategoryType.EXPENSE, icon="⛽"),
        Category(id=4, name="Salaire", type=CategoryType.INCOME, icon="💰"),
    ]

    dlg = QuickCategoryPickerDialog(
        categories=cats,
        current_cat_id=1,
        frequent_cat_ids=[2, 3],
        title_hint="Test Sélecteur",
    )
    qtbot.addWidget(dlg)

    # Vérification initiale : liste remplie (+ option "Aucune catégorie")
    assert dlg.list_widget.count() == 5
    assert "Aucune catégorie" in dlg.list_widget.item(0).text()

    # Filtrage par recherche
    dlg.search_edit.setText("rest")
    assert dlg.list_widget.count() == 1
    assert "Restaurants" in dlg.list_widget.item(0).text()

    # Recherche "aucune"
    dlg.search_edit.setText("aucune")
    assert dlg.list_widget.count() == 1
    assert "Aucune catégorie" in dlg.list_widget.item(0).text()
    assert dlg.list_widget.item(0).data(Qt.ItemDataRole.UserRole) is None

    # Effacement recherche
    dlg.search_edit.setText("")
    assert dlg.list_widget.count() == 5

    # Sélection
    dlg._select_and_accept(3)
    assert dlg.get_selected_category_id() == 3
    dlg.close()

def test_transactions_view_multi_selection_and_bulk_actions(qtbot):
    """Test de la sélection multiple et des actions groupées dans TransactionsView."""
    from datetime import date
    from mageco.models.account import Account, AccountType
    from mageco.models.transaction import TransactionStatus

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)

    tx_view = window.transactions_view
    tx_service = tx_view.tx_service

    # Création d'un compte et de 3 opérations
    acc_id = tx_view.account_repo.create(
        Account(name="Compte Courant", bank_name="Banque", account_type=AccountType.CHECKING, balance=500.0)
    )
    tx1 = tx_service.create_manual_transaction(account_id=acc_id, tx_date=date(2026, 11, 1), label="Boulangerie 1", amount=-5.0, status=TransactionStatus.UNCLEARED)
    tx2 = tx_service.create_manual_transaction(account_id=acc_id, tx_date=date(2026, 11, 2), label="Boulangerie 2", amount=-7.5, status=TransactionStatus.UNCLEARED)
    tx3 = tx_service.create_manual_transaction(account_id=acc_id, tx_date=date(2026, 11, 3), label="Pharmacie", amount=-15.0, status=TransactionStatus.UNCLEARED)
    tx_view.refresh()

    assert tx_view.table.rowCount() == 3
    assert not tx_view.bulk_bar.isVisible()

    # 1. Sélectionner 2 lignes (ligne 0 et 1)
    from PySide6.QtWidgets import QTableWidgetSelectionRange
    tx_view.table.clearSelection()
    tx_view.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 1, 6), True)

    assert len(tx_view.selected_tx_ids) == 2
    assert tx3.id in tx_view.selected_tx_ids
    assert tx2.id in tx_view.selected_tx_ids
    assert tx_view.bulk_bar.isVisible()
    assert "2 opérations" in tx_view.bulk_info_lbl.text()
    assert not tx_view.insp_label_edit.isEnabled()

    # 2. Action groupée de pointage (Pointer en masse)
    tx_view.btn_bulk_clear.click()
    assert tx_view.tx_repo.get_by_id(tx3.id).status == TransactionStatus.CLEARED
    assert tx_view.tx_repo.get_by_id(tx2.id).status == TransactionStatus.CLEARED
    assert tx_view.tx_repo.get_by_id(tx1.id).status == TransactionStatus.UNCLEARED

    # 3. Action groupée de catégorisation
    cats = tx_view.category_repo.list_all()
    if cats:
        target_cat_id = cats[0].id
        tx_view._quick_assign_category([tx1.id, tx2.id], target_cat_id)
        assert tx_view.tx_repo.get_by_id(tx1.id).category_id == target_cat_id
        assert tx_view.tx_repo.get_by_id(tx2.id).category_id == target_cat_id

        # 3b. Action groupée pour retirer la catégorie ("Aucune catégorie") via _quick_assign_category
        tx_view._quick_assign_category([tx1.id, tx2.id], None)
        assert tx_view.tx_repo.get_by_id(tx1.id).category_id is None
        assert tx_view.tx_repo.get_by_id(tx2.id).category_id is None

        # Re-catégorisation pour tester via l'inspecteur
        tx_view._quick_assign_category([tx1.id, tx2.id], target_cat_id)
        assert tx_view.tx_repo.get_by_id(tx1.id).category_id == target_cat_id
        assert tx_view.tx_repo.get_by_id(tx2.id).category_id == target_cat_id

        # 3c. Sélection des 2 lignes et attribution de "Aucune catégorie" via l'Inspecteur
        tx_view.table.clearSelection()
        tx_view.table.setRangeSelected(QTableWidgetSelectionRange(1, 0, 2, 6), True)
        assert len(tx_view.selected_tx_ids) == 2
        # Sélection de "— Aucune catégorie —" (itemData == None)
        idx_none = tx_view.insp_cat_combo.findData(None)
        assert idx_none >= 0
        tx_view.insp_cat_combo.setCurrentIndex(idx_none)
        tx_view.btn_insp_save.click()

        # Vérification : les deux opérations n'ont plus aucune catégorie !
        assert tx_view.tx_repo.get_by_id(tx1.id).category_id is None
        assert tx_view.tx_repo.get_by_id(tx2.id).category_id is None

    # 4. Désélection via le bouton annuler
    tx_view.btn_bulk_cancel.click()
    assert not tx_view.bulk_bar.isVisible()

    # 5. Vérification que _prompt_propagation_if_similar fonctionne sans erreur
    from unittest.mock import patch
    from PySide6.QtWidgets import QDialog
    with patch("mageco.ui.widgets.propagation_dialog.CategoryPropagationDialog.exec", return_value=QDialog.DialogCode.Rejected):
        tx_view._prompt_propagation_if_similar(tx1.id, cats[0].id)

    window.close()
    db.close()


def test_category_propagation_dialog(qtbot):
    """Test du dialogue de propagation sélective de catégorie avec défilement et cases à cocher."""
    from datetime import date
    from PySide6.QtCore import Qt
    from mageco.models.transaction import Transaction, TransactionType
    from mageco.ui.widgets.propagation_dialog import CategoryPropagationDialog

    txs = [
        Transaction(
            id=101,
            account_id=1,
            date=date(2026, 11, 10),
            label_raw="PAIEMENT MOB 1011 TILLIERES - AU P'TIT PAIN CARTE 7146",
            label_clean="AU P'TIT PAIN",
            amount=-4.50,
            type=TransactionType.DEBIT,
        ),
        Transaction(
            id=102,
            account_id=1,
            date=date(2026, 11, 12),
            label_raw="PAIEMENT MOB 1211 TILLIERES - AU P'TIT PAIN CARTE 7146",
            label_clean="AU P'TIT PAIN",
            amount=-6.20,
            type=TransactionType.DEBIT,
        ),
        Transaction(
            id=103,
            account_id=1,
            date=date(2026, 11, 15),
            label_raw="PAIEMENT MOB 1511 TILLIERES - AU P'TIT PAIN CARTE 7146",
            label_clean="AU P'TIT PAIN",
            amount=-8.90,
            type=TransactionType.DEBIT,
        ),
    ]

    dlg = CategoryPropagationDialog(
        merchant="AU P'TIT PAIN",
        category_name="Alimentation",
        transactions=txs,
    )
    qtbot.addWidget(dlg)

    # 1. Vérification initiale : tout est coché
    assert dlg.table.rowCount() == 3
    assert dlg.table.item(0, 0).checkState() == Qt.CheckState.Checked
    assert dlg.table.item(1, 0).checkState() == Qt.CheckState.Checked
    assert dlg.table.item(2, 0).checkState() == Qt.CheckState.Checked
    assert dlg.get_selected_transaction_ids() == [101, 102, 103]
    assert dlg.btn_apply.isEnabled()
    assert ">3</b> / 3" in dlg.count_label.text()
    assert "19,60" in dlg.total_label.text()

    # 2. Clic sur une cellule (colonne Libellé) pour décocher la ligne 1
    dlg._on_cell_clicked(1, 2)
    assert dlg.table.item(1, 0).checkState() == Qt.CheckState.Unchecked
    assert dlg.get_selected_transaction_ids() == [101, 103]
    assert ">2</b> / 3" in dlg.count_label.text()

    # 3. Tout décocher
    dlg.btn_deselect_all.click()
    assert dlg.get_selected_transaction_ids() == []
    assert not dlg.btn_apply.isEnabled()
    assert ">0</b> / 3" in dlg.count_label.text()

    # 4. Tout cocher
    dlg.btn_select_all.click()
    assert dlg.get_selected_transaction_ids() == [101, 102, 103]
    assert dlg.btn_apply.isEnabled()
    assert ">3</b> / 3" in dlg.count_label.text()

    dlg.close()

def test_transactions_view_selective_propagation_flow(qtbot):
    """Test du flux complet de propagation sélective dans TransactionsView."""
    from datetime import date
    from unittest.mock import patch
    from PySide6.QtWidgets import QDialog
    from mageco.db.database import Database
    from mageco.models.account import Account, AccountType
    from mageco.models.transaction import TransactionStatus
    from mageco.ui.main_window import MainWindow

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)

    tx_view = window.transactions_view
    tx_service = tx_view.tx_service
    acc_id = tx_view.account_repo.create(
        Account(name="Compte Test", bank_name="Banque", account_type=AccountType.CHECKING, balance=1000.0)
    )

    # 3 transactions avec le même commerçant mais dates différentes
    tx_source = tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 11, 1),
        label="PAIEMENT MOB 0111 TILLIERES - AU P'TIT PAIN CARTE 7146",
        amount=-5.0,
        status=TransactionStatus.UNCLEARED,
    )
    tx_sim1 = tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 11, 2),
        label="PAIEMENT MOB 0211 TILLIERES - AU P'TIT PAIN CARTE 7146",
        amount=-6.0,
        status=TransactionStatus.UNCLEARED,
    )
    tx_sim2 = tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 11, 3),
        label="PAIEMENT MOB 0311 TILLIERES - AU P'TIT PAIN CARTE 7146",
        amount=-7.0,
        status=TransactionStatus.UNCLEARED,
    )
    tx_view.refresh()

    cats = tx_view.category_repo.list_all()
    target_cat_id = cats[0].id

    # Simulation : l'utilisateur valide le dialogue de propagation mais ne sélectionne que tx_sim1 (tx_sim2 décoché)
    with patch(
        "mageco.ui.widgets.propagation_dialog.CategoryPropagationDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    ), patch(
        "mageco.ui.widgets.propagation_dialog.CategoryPropagationDialog.get_selected_transaction_ids",
        return_value=[tx_sim1.id],
    ):
        tx_view._prompt_propagation_if_similar(tx_source.id, target_cat_id)

    # Vérification : tx_sim1 est catégorisée, mais tx_sim2 reste non catégorisée !
    assert tx_view.tx_repo.get_by_id(tx_sim1.id).category_id == target_cat_id
    assert tx_view.tx_repo.get_by_id(tx_sim2.id).category_id is None

    window.close()
    db.close()


def test_transactions_view_label_tooltip(qtbot):
    """Vérifie que la colonne Libellé/Bénéficiaire dispose d'une info-bulle complète au survol."""
    from datetime import date
    from mageco.db.database import Database
    from mageco.models.account import Account, AccountType
    from mageco.models.transaction import TransactionStatus
    from mageco.ui.main_window import MainWindow

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()
    window.sidebar_list.setCurrentRow(1)

    tx_view = window.transactions_view
    tx_service = tx_view.tx_service
    acc_id = tx_view.account_repo.create(
        Account(name="Compte Test", bank_name="Banque", account_type=AccountType.CHECKING, balance=500.0)
    )

    lbl_raw = "PAIEMENT MOB 1511 TILLIERES SUR — AU P'TIT PAIN CARTE 7146"
    tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 11, 15),
        label=lbl_raw,
        amount=-4.20,
        payee_name="AU P'TIT PAIN",
        notes="Achat baguettes et croissants",
        status=TransactionStatus.UNCLEARED,
    )
    tx_view.refresh()

    # Colonne 3 = Libellé / Bénéficiaires
    item = tx_view.table.item(0, 3)
    assert item is not None
    tooltip = item.toolTip()
    assert "Bénéficiaire : AU P'TIT PAIN" in tooltip
    assert lbl_raw in tooltip
    assert "Achat baguettes et croissants" in tooltip

    window.close()
    db.close()


def test_collapsed_sidebar_icons_and_tooltips(qtbot):
    """Vérifie que la barre latérale repliée présente tous les menus sous forme d'icônes avec infobulles."""
    from mageco.db.database import Database
    from mageco.ui.main_window import MainWindow

    db = Database(":memory:")
    db.run_migrations()

    window = MainWindow(db.connection)
    qtbot.addWidget(window)
    window.show()

    # Replier la barre latérale
    window.toggle_sidebar(False)
    assert not window.sidebar_panel.isVisible()
    assert window.collapsed_sidebar_bar.isVisible()

    bar = window.collapsed_sidebar_bar
    # Vérifier que tous les items de navigation ont leur bouton avec icône et infobulle
    assert len(bar._buttons) == len(window.NAV_ITEMS)
    for idx, (icon, label) in enumerate(window.NAV_ITEMS):
        btn = bar._buttons[idx]
        assert btn.text() == icon
        tooltip = btn.toolTip()
        assert label in tooltip

    # Cliquer sur l'icône de la vue 1 (Opérations)
    bar._buttons[1].click()
    assert window.sidebar_list.currentRow() == 1
    assert window.view_stack.currentIndex() == 1

    # Cliquer sur l'icône de la vue 7 (Catégories & Règles)
    bar._buttons[7].click()
    assert window.sidebar_list.currentRow() == 7
    assert window.view_stack.currentIndex() == 7

    # Cliquer sur l'icône de la vue 2 (Budgets)
    bar._buttons[2].click()
    assert window.sidebar_list.currentRow() == 2
    assert window.view_stack.currentIndex() == 2

    # Cliquer sur le bouton déplier (▶)
    bar.btn_expand.click()
    assert window.sidebar_panel.isVisible()
    assert not window.collapsed_sidebar_bar.isVisible()

    window.close()
    db.close()


def test_icon_manager_and_picker(qtbot, tmp_path, monkeypatch):
    """Vérifie le catalogue d'icônes, la recherche, l'import et le dialogue de sélection."""
    import os
    monkeypatch.setenv("MAGECO_DATA_DIR", str(tmp_path / "mageco_data"))
    from mageco.utils.icon_manager import (
        get_category_qicon,
        import_custom_icon,
        search_icons,
    )
    from mageco.ui.widgets.icon_picker import IconPickerDialog

    # 1. Recherche catalogue
    res_bread = search_icons("pain")
    assert any("Boulangerie" in r["name"] for r in res_bread)

    res_fuel = search_icons("carburant")
    assert any("Carburant" in r["name"] for r in res_fuel)

    res_food = search_icons("", group_filter="Alimentation")
    assert len(res_food) >= 10

    # 2. Import de fichier personnalisé (SVG factice)
    dummy_svg = tmp_path / "custom_icon_test.svg"
    dummy_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/></svg>', encoding="utf-8")

    imported_path = import_custom_icon(str(dummy_svg))
    assert os.path.exists(imported_path)

    # 3. get_category_qicon
    qicon_emoji = get_category_qicon("🛒")
    assert qicon_emoji is not None

    qicon_file = get_category_qicon(imported_path)
    assert qicon_file is not None

    # 4. IconPickerDialog
    dlg = IconPickerDialog(current_icon="🛒")
    qtbot.addWidget(dlg)
    dlg.input_search.setText("pain")
    assert len(dlg._buttons) >= 1
    dlg._on_icon_clicked(dlg._buttons[0].icon_data)
    assert dlg.selected_icon is not None
    dlg.close()


def test_analytics_view_matplotlib_311_charts(qtbot):
    """Vérifie le rendu des 4 onglets AnalyticsView (grouped_bar, layout constrained, petroff10)."""
    from datetime import date
    from mageco.db.repositories.account_repo import AccountRepository
    from mageco.db.repositories.transaction_repo import TransactionRepository
    from mageco.models.transaction import Transaction, TransactionType
    from mageco.ui.views.analytics_view import AnalyticsView

    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    try:
        seed_default_accounts(db)
        acc = AccountRepository(db.connection).list_all()[0]

        tx_repo = TransactionRepository(db.connection)
        today = date.today()
        tx_repo.insert(
            Transaction(
                account_id=acc.id,
                date=today,
                label_raw="SALAIRE TEST",
                label_clean="Salaire",
                amount=2500.0,
                type=TransactionType.CREDIT,
            )
        )
        tx_repo.insert(
            Transaction(
                account_id=acc.id,
                date=today,
                label_raw="COURSES TEST",
                label_clean="Courses",
                amount=-320.0,
                type=TransactionType.DEBIT,
            )
        )

        view = AnalyticsView(db.connection)
        qtbot.addWidget(view)
        view.show()
        for idx in range(view.tabs.count()):
            view.tabs.setCurrentIndex(idx)
            view._render_tab(idx)

        assert len(view.fig_cashflow.axes) == 1
        assert len(view.fig_donut.axes) == 1
        assert len(view.fig_nw.axes) == 1
        assert len(view.fig_sankey.axes) == 1
        view.close()
    finally:
        db.close()

