"""Interface de base pour les fournisseurs d'import bancaire."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from collections.abc import Sequence

from mageco.models.account import Account
from mageco.models.transaction import Transaction


class AbstractProvider(ABC):
    """Classe abstraite pour tout fournisseur de transactions (fichier ou API)."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Nom lisible du fournisseur."""
        ...

    @abstractmethod
    def import_transactions(
        self, source: Path | str, account: Account
    ) -> Sequence[Transaction]:
        """Importe et convertit les transactions pour un compte donné."""
        ...

    @abstractmethod
    def detect_format(self, source: Path) -> bool:
        """Vérifie si le fichier source correspond à ce format."""
        ...

