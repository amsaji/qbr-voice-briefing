"""Tests for account loader, script builder, and dry-run CLI."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.loader import AccountData, AccountSource, JsonFileSource, OpenTicket
from src.main import main
from src.script_builder import build_script

SAMPLE_ACCOUNT_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_account.json"


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _assert_no_markdown(script: str) -> None:
    assert "*" not in script
    assert "#" not in script
    assert "- " not in script
    assert "`" not in script


def test_sample_account_passes_pydantic() -> None:
    account = JsonFileSource(SAMPLE_ACCOUNT_PATH).load()

    assert isinstance(account, AccountData)
    assert account.account_name == "Distribuidora Sol del Sur S.A. de C.V."
    assert account.active_users == 18
    assert account.purchased_users == 25
    assert account.language == "es"
    assert len(account.open_tickets) == 3
    assert all(isinstance(ticket, OpenTicket) for ticket in account.open_tickets)


def test_account_source_is_abstract() -> None:
    with pytest.raises(TypeError):
        AccountSource()  # type: ignore[abstract]


def test_missing_file_raises_clean_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(FileNotFoundError, match="not found"):
        JsonFileSource(missing).load()


def test_malformed_json_raises_value_error(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid JSON"):
        JsonFileSource(bad_file).load()


def test_invalid_schema_raises_validation_error(tmp_path: Path) -> None:
    payload = {
        "account_name": "Acme Demo",
        "renewal_date": "not-a-date",
        "active_users": -3,
        "purchased_users": 0,
        "modules": ["CRM"],
        "open_tickets": [{"priority": "invalid", "summary": "Test"}],
        "last_call_notes": "Follow-up needed.",
        "language": "fr",
    }
    bad_schema_file = _write_json(tmp_path / "invalid.json", payload)
    with pytest.raises(ValidationError):
        JsonFileSource(bad_schema_file).load()


def test_spanish_script_plain_text_and_content() -> None:
    account = JsonFileSource(SAMPLE_ACCOUNT_PATH).load()
    script = build_script(account, today=date(2026, 12, 29))

    _assert_no_markdown(script)
    assert account.account_name in script
    assert "18 usuarios activos" in script
    assert "25 contratados" in script
    assert "tickets abiertos" in script
    assert "expansión" in script
    assert script.count("?") >= 2
    assert 120 <= len(script.split()) <= 250


def test_english_script_respects_language_and_sanitizes_markdown() -> None:
    account = AccountData(
        account_name="Northwind Demo LLC",
        renewal_date=date(2027, 4, 10),
        active_users=12,
        purchased_users=15,
        modules=["CRM", "Sales", "Inventory"],
        open_tickets=[
            OpenTicket(priority="high", summary="**Sync** #failure - export timeout"),
        ],
        last_call_notes="- Interested in expanding\n* Wants faster reporting",
        language="en",
    )
    script = build_script(account, today=date(2026, 12, 29))

    _assert_no_markdown(script)
    assert "Executive briefing" in script
    assert "12 active users out of 15 purchased seats" in script
    assert "open ticket" in script
    assert "expansion opportunities" in script
    assert script.count("?") >= 2


def test_cli_dry_run_outputs_script_words_and_elapsed_ms(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--input", str(SAMPLE_ACCOUNT_PATH), "--dry-run"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "Distribuidora Sol del Sur" in captured.out
    assert "Words:" in captured.out
    assert "Execution time:" in captured.out
    assert "ms" in captured.out
    _assert_no_markdown(captured.out)


def test_cli_invalid_json_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_file = _write_json(tmp_path / "broken.json", {"account_name": "Incomplete"})
    exit_code = main(["--input", str(bad_file), "--dry-run"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "Validation error" in captured.err
