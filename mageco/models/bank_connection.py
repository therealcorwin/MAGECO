"""Modèle BankConnection — représente une session d'autorisation Open Banking."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class BankConnection:
    aspsp_name: str
    session_id: str
    aspsp_country: str = "FR"
    provider: str = "enable_banking"
    id: int | None = None
    status: str = "ACTIVE"
    accounts_metadata: list[dict[str, Any]] = field(default_factory=list)
    last_sync: datetime | None = None
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None

