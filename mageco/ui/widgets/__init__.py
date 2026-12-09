"""Widgets personnalisés pour l'interface de MAGECO."""

from mageco.ui.widgets.propagation_dialog import CategoryPropagationDialog
from mageco.ui.widgets.quick_category_picker import QuickCategoryPickerDialog
from mageco.ui.widgets.sankey_widget import SankeyWidget
from mageco.ui.widgets.summary_card import SummaryCard

__all__ = ["SummaryCard", "SankeyWidget", "QuickCategoryPickerDialog", "CategoryPropagationDialog"]
