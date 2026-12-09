"""Tests complets pour les fonctionnalités des Phases 1 à 5 de MAGECO v0.2.0."""
from datetime import date

from mageco.db.database import Database
from mageco.db.repositories.account_repo import AccountRepository
from mageco.db.repositories.category_repo import CategoryRepository
from mageco.db.repositories.investment_repo import InvestmentRepository
from mageco.db.repositories.loan_repo import LoanRepository
from mageco.db.repositories.tag_repo import TagRepository
from mageco.mcp.server import MagecoMCPServer
from mageco.models.account import Account, AccountType
from mageco.models.budget import BudgetMode, TargetType
from mageco.models.category import CategoryType
from mageco.models.investment import Investment, InvestmentType
from mageco.models.loan import LoanDetail
from mageco.models.transaction import (
    ScheduledTransaction,
    ScheduleFrequency,
    TransactionSplit,
    TransactionStatus,
)
from mageco.providers.csv.custom_mapper import (
    CSVImportProfile,
    CustomCSVMapperProvider,
    export_transactions_to_csv,
    list_csv_profiles,
    save_csv_profile,
)
from mageco.services.analytics_service import AnalyticsService
from mageco.services.budget_service import BudgetService
from mageco.services.currency_service import CurrencyService
from mageco.services.loan_service import LoanService
from mageco.services.patrimoine_service import PatrimoineService
from mageco.services.schedule_service import ScheduleService
from mageco.services.transaction_service import TransactionService


def _setup_db():
    db = Database(":memory:")
    db.connect()
    db.run_migrations()
    return db


def test_phase1_operations_splits_tags_payees_reconcile_and_schedules():
    db = _setup_db()
    conn = db.connection
    acc_repo = AccountRepository(conn)
    cat_repo = CategoryRepository(conn)
    tag_repo = TagRepository(conn)
    tx_service = TransactionService(conn)
    sched_service = ScheduleService(conn)

    acc_id = acc_repo.create(
        Account(name="Compte Courant", bank_name="CM", account_type=AccountType.CHECKING, balance=0.0)
    )
    cats = cat_repo.list_all()
    cat_food = next(c for c in cats if c.type == CategoryType.EXPENSE)
    cat_leisure = next(c for c in cats if c.id != cat_food.id and c.type == CategoryType.EXPENSE)

    tag_fam = tag_repo.get_or_create("famille")
    tag_wk = tag_repo.get_or_create("weekend")

    # 1. Création manuelle avec Tiers et Tags
    tx = tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 5, 10),
        label="Achat Hypermarché",
        amount=-100.0,
        category_id=cat_food.id,
        payee_name="Carrefour",
        tag_ids=[tag_fam.id, tag_wk.id],
        status=TransactionStatus.CLEARED,
    )
    acc = acc_repo.get_by_id(acc_id)
    assert acc.balance == -100.0
    assert tx.payee_id is not None
    assert len(tx.tags) == 2

    # 2. Ventilation (Split transaction) : -70€ Courses, -30€ Loisirs
    tx_service.split_transaction(
        tx.id,
        [
            TransactionSplit(category_id=cat_food.id, amount=-70.0, notes="Alimentation"),
            TransactionSplit(category_id=cat_leisure.id, amount=-30.0, notes="Jeux"),
        ],
    )
    tx_split = tx_service.tx_repo.get_by_id(tx.id)
    assert tx_split.is_split is True
    assert len(tx_split.splits) == 2

    spent_by_cat = tx_service.tx_repo.get_spending_by_category(2026, 5)
    spent_map = {r["category_id"]: r["total"] for r in spent_by_cat}
    assert abs(spent_map[cat_food.id] - 70.0) < 0.01
    assert abs(spent_map[cat_leisure.id] - 30.0) < 0.01

    # 3. Rapprochement bancaire (Reconciliation avec ajustement)
    rec_res = tx_service.reconcile_account(
        acc_id, statement_balance=-120.0, statement_date=date(2026, 5, 31), create_adjustment=True
    )
    assert rec_res.reconciled_count >= 1
    assert abs(rec_res.difference - (-20.0)) < 0.01
    assert abs(acc_repo.get_by_id(acc_id).balance - (-120.0)) < 0.01

    # 4. Échéancier récurrent & Prévisionnel 30 jours
    today = date.today()
    sched_id = sched_service.schedule_repo.create(
        ScheduledTransaction(
            account_id=acc_id,
            label="Prélèvement EDF",
            amount=-80.0,
            category_id=cat_food.id,
            frequency=ScheduleFrequency.MONTHLY,
            next_date=today,
            is_auto_enter=True,
        )
    )
    entered = sched_service.process_due_schedules(as_of=today)
    assert len(entered) == 1
    assert abs(acc_repo.get_by_id(acc_id).balance - (-200.0)) < 0.01

    # L'échéance a avancé d'un mois
    updated_sched = sched_service.schedule_repo.get_by_id(sched_id)
    assert updated_sched.next_date > today

    forecast = sched_service.forecast_cashflow(account_id=acc_id, days=35)
    assert forecast["current_balance"] == -200.0
    assert forecast["expected_expense"] == 80.0
    assert forecast["projected_balance"] == -280.0

    db.close()


def test_phase2_budget_dual_mode_rollover_targets_and_auto_assign():
    db = _setup_db()
    conn = db.connection
    acc_repo = AccountRepository(conn)
    cat_repo = CategoryRepository(conn)
    tx_service = TransactionService(conn)
    budget_service = BudgetService(conn)

    acc_id = acc_repo.create(
        Account(
            name="Courant Budget",
            bank_name="SG",
            account_type=AccountType.CHECKING,
            balance=2000.0,
            is_on_budget=True,
        )
    )
    cat = next(c for c in cat_repo.list_all() if c.type == CategoryType.EXPENSE)

    # Mois 1 (Avril 2026) : Budget 300€, Dépensé -200€ -> Reliquat +100€
    budget_service.set_category_budget(cat.id, 300.0, 2026, 4, rollover_enabled=True)
    tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 4, 15),
        label="Courses Avril",
        amount=-200.0,
        category_id=cat.id,
    )

    # Mois 2 (Mai 2026) : Budget 300€, Dépensé -50€
    budget_service.set_category_budget(cat.id, 300.0, 2026, 5, rollover_enabled=True)
    tx_service.create_manual_transaction(
        account_id=acc_id,
        tx_date=date(2026, 5, 10),
        label="Courses Mai",
        amount=-50.0,
        category_id=cat.id,
    )

    # En Mode SIMPLE : remaining_amount = 300 - 50 = 250€ (pas de report)
    budget_service.set_budget_mode(BudgetMode.SIMPLE)
    cockpit_simple = budget_service.get_monthly_cockpit(2026, 5)
    line_simple = next(l for l in cockpit_simple["lines"] if l["category_id"] == cat.id)
    assert abs(line_simple["remaining_amount"] - 250.0) < 0.01

    # En Mode HYBRIDE SOUPLE : carried_over = +100€ d'Avril -> available_amount = 300 + 100 - 50 = 350€
    budget_service.set_budget_mode(BudgetMode.HYBRID)
    cockpit_hybrid = budget_service.get_monthly_cockpit(2026, 5)
    line_hybrid = next(l for l in cockpit_hybrid["lines"] if l["category_id"] == cat.id)
    assert abs(line_hybrid["carried_over"] - 100.0) < 0.01
    assert abs(line_hybrid["available_amount"] - 350.0) < 0.01

    # Objectif (Target MONTHLY_SAVINGS) à 400€ -> underfunded = 400 - 300 = 100€
    budget_service.set_category_target(cat.id, TargetType.MONTHLY_SAVINGS, 400.0)
    cockpit = budget_service.get_monthly_cockpit(2026, 5)
    assert abs(cockpit["underfunded_total"] - 100.0) < 0.01

    # Auto-Assign "underfunded" -> passe l'enveloppe de 300€ à 400€
    budget_service.auto_assign(2026, 5, strategy="underfunded")
    cockpit_after = budget_service.get_monthly_cockpit(2026, 5)
    line_after = next(l for l in cockpit_after["lines"] if l["category_id"] == cat.id)
    assert abs(line_after["limit_amount"] - 400.0) < 0.01

    db.close()


def test_phase3_investments_pru_and_loan_planner():
    db = _setup_db()
    conn = db.connection
    acc_repo = AccountRepository(conn)
    inv_repo = InvestmentRepository(conn)
    loan_service = LoanService(conn)
    pat_service = PatrimoineService(conn)

    acc_id = acc_repo.create(
        Account(name="PEA", bank_name="Bourse", account_type=AccountType.INVESTMENT, balance=5000.0)
    )
    inv = Investment(
        account_id=acc_id,
        label="ETF MSCI World",
        type=InvestmentType.ETF,
        ticker="CW8.PA",
        quantity=10.0,
        pru=400.0,
        unit_price=500.0,
        dividends_received=120.0,
    )
    inv.recompute_metrics()
    inv_repo.create(inv)

    assert abs(inv.total_value - 5000.0) < 0.01
    assert abs(inv.gain_loss - 1120.0) < 0.01
    assert abs(inv.gain_loss_percent - 28.0) < 0.01

    # Prêt immobilier & Simulateur Loan Planner
    loan_acc_id = acc_repo.create(
        Account(name="Prêt Immo", bank_name="CM", account_type=AccountType.LOAN, balance=-180000.0)
    )
    loan = loan_service.create_or_update_loan(
        LoanDetail(
            account_id=loan_acc_id,
            initial_amount=200000.0,
            remaining_amount=180000.0,
            interest_rate=3.6,
            insurance_rate=0.30,
            duration_months=240,
            start_date=date(2024, 1, 1),
        )
    )
    assert loan.monthly_payment > 0
    assert loan.principal_repaid == 20000.0
    assert loan.repaid_percentage == 10.0

    rep_summary = loan_service.get_repayment_summary(loan)
    assert rep_summary["principal_repaid"] == 20000.0
    assert rep_summary["next_principal"] > 0
    assert rep_summary["next_interest"] > 0

    sim = loan_service.simulate_early_payoff(
        loan, extra_monthly=200.0, lump_sum=5000.0
    )
    assert sim.interest_saved > 0
    assert sim.months_saved > 0
    assert sim.accelerated_months < sim.baseline_months

    summary = pat_service.get_summary()
    assert summary.portfolio_gain_loss == 1120.0
    assert summary.total_liabilities == 180000.0

    # Test du pointage d'échéance et remboursement anticipé
    chk_acc_id = acc_repo.create(
        Account(name="Courant Immo", bank_name="CM", account_type=AccountType.CHECKING, balance=3000.0)
    )
    pmt_res = loan_service.record_payment(
        loan_id=loan.id,
        extra_principal=500.0,
        checking_account_id=chk_acc_id,
    )
    assert pmt_res["principal_paid"] > 500.0
    assert pmt_res["remaining_amount"] < 180000.0
    assert pmt_res["principal_repaid"] > 20000.0
    assert pmt_res["checking_transaction_id"] is not None

    summary_after = pat_service.get_summary()
    assert abs(summary_after.total_liabilities - pmt_res["remaining_amount"]) < 0.01

    db.close()


def test_phase4_and_phase5_analytics_custom_csv_fx_and_mcp(tmp_path):
    db = _setup_db()
    conn = db.connection
    acc_repo = AccountRepository(conn)
    tx_service = TransactionService(conn)

    acc_id = acc_repo.create(
        Account(name="Compte Principal", bank_name="SG", account_type=AccountType.CHECKING, balance=1500.0)
    )

    # 1. Test Custom CSV Mapper & Export CSV
    csv_file = tmp_path / "custom_bank.csv"
    csv_file.write_text(
        "DateOp|Description|MontantOp\n15/05/2026|Salaire Mai|2500,00\n18/05/2026|Supermarché|-120,50\n",
        encoding="utf-8",
    )
    profile = CSVImportProfile(
        name="Banque Pipe",
        delimiter="|",
        date_col=0,
        label_col=1,
        amount_col=2,
    )
    save_csv_profile(conn, profile)
    assert len(list_csv_profiles(conn)) == 1

    provider = CustomCSVMapperProvider(profile)
    res = tx_service.import_file(csv_file, acc_id, provider=provider)
    assert res.inserted_count == 2

    export_path = tmp_path / "export.csv"
    exported_count = export_transactions_to_csv(
        export_path,
        tx_service.tx_repo.find(),
        {acc_id: "Compte Principal"},
        {},
    )
    assert exported_count == 2
    assert export_path.exists()

    # 2. Test AnalyticsService
    analytics = AnalyticsService(conn)
    history = analytics.get_monthly_cashflow_history(months=6, ref_year=2026, ref_month=5)
    assert len(history) == 6
    sankey = analytics.get_sankey_flows(year=2026, month=5)
    assert sankey["total_income"] == 2500.0
    assert sankey["total_expense"] == 120.50

    # 3. Test CurrencyService
    fx = CurrencyService(conn)
    fx.set_rate("USD", "EUR", 0.90)
    assert abs(fx.convert(100.0, "USD", "EUR") - 90.0) < 0.01

    # 4. Test Serveur MCP JSON-RPC (lecture seule par défaut + mode écriture explicite)
    mcp = MagecoMCPServer(conn)
    tools_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(tools_resp["result"]["tools"]) == 6

    mcp_rw = MagecoMCPServer(conn, allow_write=True)
    tools_rw_resp = mcp_rw.handle_jsonrpc({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
    assert len(tools_rw_resp["result"]["tools"]) == 8

    call_resp = mcp.handle_jsonrpc({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "get_net_worth", "arguments": {}},
    })
    assert "net_worth" in call_resp["result"]["content"][0]["text"]

    db.close()


def test_date_utils_shift_and_navigation():
    from mageco.utils.date_utils import format_month_year, next_month, prev_month, shift_months

    assert format_month_year(2026, 11) == "Novembre 2026"
    assert prev_month(2026, 1) == (2025, 12)
    assert prev_month(2026, 5) == (2026, 4)
    assert next_month(2026, 12) == (2027, 1)
    assert next_month(2026, 5) == (2026, 6)
    assert shift_months(2026, 3, -4) == (2025, 11)
    assert shift_months(2026, 10, 5) == (2027, 3)

