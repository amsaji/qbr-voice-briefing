"""Data models and account source interfaces for qbr-voice-briefing."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class OpenTicket(BaseModel):
    """Open support ticket associated with an account."""

    priority: Literal["low", "medium", "high", "critical"]
    summary: str = Field(..., min_length=1)

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("summary")
    @classmethod
    def strip_summary(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Ticket summary must not be empty.")
        return cleaned


class AccountData(BaseModel):
    """Validated SaaS account snapshot (Odoo-style)."""

    account_name: str = Field(..., min_length=1)
    renewal_date: date
    active_users: int = Field(..., ge=0)
    purchased_users: int = Field(..., ge=1)
    modules: list[str] = Field(..., min_length=1)
    open_tickets: list[OpenTicket] = Field(default_factory=list)
    last_call_notes: str = Field(..., min_length=1)
    language: Literal["es", "en"] = "es"

    @field_validator("account_name", "last_call_notes")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("modules")
    @classmethod
    def validate_modules(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty module name is required.")
        return cleaned

    @property
    def utilization_pct(self) -> float:
        """Percentage of purchased licenses currently active."""
        return (self.active_users / self.purchased_users) * 100.0


class AccountSource(ABC):
    """Abstract interface for loading validated account data."""

    @abstractmethod
    def load(self) -> AccountData:
        """Load and return a validated AccountData instance."""


class JsonFileSource(AccountSource):
    """Load and validate AccountData from a local JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> AccountData:
        if not self.path.exists():
            raise FileNotFoundError(f"Account JSON file not found: {self.path}")
        if not self.path.is_file():
            raise ValueError(f"Account JSON path is not a file: {self.path}")

        try:
            raw_text = self.path.read_text(encoding="utf-8")
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {self.path}: {exc.msg} (line {exc.lineno})") from exc

        if not isinstance(payload, dict):
            raise ValueError(f"Expected a JSON object at top level in {self.path}.")

        return AccountData.model_validate(payload)


# Future integration stub:
# class OdooJsonRpcSource(AccountSource):
#     """Fetch account metrics, modules, and open tickets from Odoo via JSON-RPC."""
#
#     def __init__(self, url: str, db: str, username: str, api_key: str, account_id: int) -> None:
#         self.url = url
#         self.db = db
#         self.username = username
#         self.api_key = api_key
#         self.account_id = account_id
#
#     def load(self) -> AccountData:
#         raise NotImplementedError("Odoo JSON-RPC integration is not implemented yet.")
