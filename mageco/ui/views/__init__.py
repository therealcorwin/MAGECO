"""Vues de l'interface graphique de MAGECO."""

from mageco.ui.views.budget_view import BudgetView
from mageco.ui.views.categories_rules_view import CategoriesRulesView
from mageco.ui.views.dashboard_view import DashboardView
from mageco.ui.views.import_view import ImportView
from mageco.ui.views.patrimoine_view import PatrimoineView
from mageco.ui.views.settings_view import SettingsView
from mageco.ui.views.transactions_view import TransactionsView

__all__ = [
    "BudgetView",
    "CategoriesRulesView",
    "DashboardView",
    "ImportView",
    "PatrimoineView",
    "SettingsView",
    "TransactionsView",
]

