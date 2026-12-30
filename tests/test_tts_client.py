"""Mocked unit tests for CartesiaTTSClient and CLI cache/TTS wiring."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from cartesia import APITimeoutError, AuthenticationError

from src.cache import AudioCache
from src.loader import JsonFileSource
from src.main import main, sanitize_filename
from src.script_builder import build_script
from src.tts_client import CartesiaTTSClient

SAMPLE_ACCOUNT_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_account.json"


def _mock_binary_response(payload: bytes) -> MagicMock:
    response = MagicMock()
    response.read.return_value = payload
    response.close.return_value = None
    return response


def test_missing_api_key_fails_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CARTESIA_API_KEY", raising=False)
    monkeypatch.setenv("VOICE_ID", "voice-test")
    monkeypatch.setenv("MODEL_ID", "sonic-2")

    with pytest.raises(ValueError, match="CARTESIA_API_KEY"):
        CartesiaTTSClient(load_env=False)


def test_missing_voice_or_model_fails_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CARTESIA_API_KEY", "sk-test-secret")
    monkeypatch.delenv("VOICE_ID", raising=False)
    monkeypatch.setenv("MODEL_ID", "sonic-2")

    with pytest.raises(ValueError, match="VOICE_ID"):
        CartesiaTTSClient(load_env=False)

    monkeypatch.setenv("VOICE_ID", "voice-test")
    monkeypatch.delenv("MODEL_ID", raising=False)

    with pytest.raises(ValueError, match="MODEL_ID"):
        CartesiaTTSClient(load_env=False)


def test_synthesize_retries_on_transient_error_then_succeeds() -> None:
    mock_sdk = MagicMock()
    request = httpx.Request("POST", "https://api.cartesia.ai/tts/bytes")
    mock_sdk.tts.generate.side_effect = [
        APITimeoutError(request=request),
        _mock_binary_response(b"RIFFmockedwavdata"),
    ]
    delays: list[float] = []

    client = CartesiaTTSClient(
        api_key="sk-test-secret",
        voice_id="voice-es",
        model_id="sonic-2",
        max_retries=2,
        backoff_base=0.5,
        load_env=False,
        client=mock_sdk,
        sleep_fn=delays.append,
    )

    audio_bytes, latency_ms = client.synthesize("Hola mundo", output_format="wav", language="es")

    assert audio_bytes == b"RIFFmockedwavdata"
    assert latency_ms >= 0.0
    assert mock_sdk.tts.generate.call_count == 2
    assert delays == [0.5]


def test_synthesize_does_not_retry_authentication_error_or_leak_secret() -> None:
    secret = "sk-super-secret-value-123"
    request = httpx.Request("POST", "https://api.cartesia.ai/tts/bytes")
    response = httpx.Response(401, request=request)
    mock_sdk = MagicMock()
    mock_sdk.tts.generate.side_effect = AuthenticationError(
        f"Invalid API key {secret}",
        response=response,
        body={"error": f"bad key {secret}"},
    )
    delays: list[float] = []

    client = CartesiaTTSClient(
        api_key=secret,
        voice_id="voice-es",
        model_id="sonic-2",
        max_retries=2,
        load_env=False,
        client=mock_sdk,
        sleep_fn=delays.append,
    )

    with pytest.raises(RuntimeError) as exc_info:
        client.synthesize("Hola mundo")

    assert secret not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
    assert mock_sdk.tts.generate.call_count == 1
    assert delays == []


def test_cli_cache_hit_skips_synthesize(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cache_dir = tmp_path / ".cache"
    output_dir = tmp_path / "output"
    model_id = "sonic-2"
    voice_id = "voice-es-demo"

    monkeypatch.setenv("VOICE_ID", voice_id)
    monkeypatch.setenv("MODEL_ID", model_id)
    monkeypatch.delenv("CARTESIA_API_KEY", raising=False)
    monkeypatch.setattr("src.main.load_dotenv", lambda **_: False)

    account = JsonFileSource(SAMPLE_ACCOUNT_PATH).load()
    script = build_script(account)
    cache = AudioCache(cache_dir)
    key = cache.compute_key(script, model_id, voice_id)
    cache.put(key, b"RIFFcachedaudio", ext="wav")

    mock_synthesize = MagicMock(side_effect=AssertionError("synthesize should not be called on HIT"))
    monkeypatch.setattr(CartesiaTTSClient, "synthesize", mock_synthesize)

    exit_code = main(
        [
            "--input",
            str(SAMPLE_ACCOUNT_PATH),
            "--cache-dir",
            str(cache_dir),
            "--output-dir",
            str(output_dir),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "cache_status=HIT" in captured.out
    assert "latency_ms=" in captured.out
    mock_synthesize.assert_not_called()

    expected_output = output_dir / f"{sanitize_filename(account.account_name)}.wav"
    assert expected_output.exists()
    assert expected_output.read_bytes() == b"RIFFcachedaudio"


def test_cli_cache_miss_calls_synthesize_and_saves_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cache_dir = tmp_path / ".cache"
    output_dir = tmp_path / "output"
    monkeypatch.setenv("CARTESIA_API_KEY", "sk-test-key")
    monkeypatch.setenv("VOICE_ID", "voice-es-demo")
    monkeypatch.setenv("MODEL_ID", "sonic-2")
    monkeypatch.setattr("src.main.load_dotenv", lambda **_: False)

    mock_client = MagicMock()
    mock_client.synthesize.return_value = (b"RIFFnewsynthesized", 123.45)
    monkeypatch.setattr("src.main.CartesiaTTSClient", lambda **_: mock_client)

    exit_code = main(
        [
            "--input",
            str(SAMPLE_ACCOUNT_PATH),
            "--cache-dir",
            str(cache_dir),
            "--output-dir",
            str(output_dir),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "cache_status=MISS" in captured.out
    assert "size_kb=" in captured.out
    assert "latency_ms=123.45" in captured.out
    mock_client.synthesize.assert_called_once()

    account = JsonFileSource(SAMPLE_ACCOUNT_PATH).load()
    expected_output = output_dir / f"{sanitize_filename(account.account_name)}.wav"
    assert expected_output.exists()
    assert expected_output.read_bytes() == b"RIFFnewsynthesized"
