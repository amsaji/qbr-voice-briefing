"""Cartesia AI TTS client wrapper with validation, retries, and latency measurement."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

import httpx
from cartesia import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    Cartesia,
    CartesiaError,
    InternalServerError,
    RateLimitError,
)
from dotenv import load_dotenv

DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_BASE_SECONDS = 0.5
SUPPORTED_OUTPUT_FORMATS = ("wav", "mp3")


def _build_output_format(output_format: str) -> dict[str, Any]:
    fmt = output_format.strip().lower().lstrip(".")
    if fmt == "wav":
        return {
            "container": "wav",
            "encoding": "pcm_s16le",
            "sample_rate": 44100,
        }
    if fmt == "mp3":
        return {
            "container": "mp3",
            "sample_rate": 44100,
            "bit_rate": 128000,
        }
    supported = ", ".join(SUPPORTED_OUTPUT_FORMATS)
    raise ValueError(f"Unsupported output format {output_format!r}. Expected one of: {supported}.")


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(
        exc,
        (
            APITimeoutError,
            APIConnectionError,
            RateLimitError,
            InternalServerError,
            TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.NetworkError,
        ),
    ):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or 500 <= exc.status_code < 600
    return False


def _sanitize_error_message(exc: Exception, secret: str) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    if secret:
        message = message.replace(secret, "[REDACTED]")
    return message


class CartesiaTTSClient:
    """Thin wrapper over the official Cartesia SDK with retry and latency tracking."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        voice_id: str | None = None,
        model_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_base: float = DEFAULT_BACKOFF_BASE_SECONDS,
        load_env: bool = True,
        client: Any | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if load_env:
            load_dotenv(override=False)

        self._api_key = (api_key if api_key is not None else os.getenv("CARTESIA_API_KEY", "")).strip()
        self.voice_id = (voice_id if voice_id is not None else os.getenv("VOICE_ID", "")).strip()
        self.model_id = (model_id if model_id is not None else os.getenv("MODEL_ID", "")).strip()

        if not self._api_key:
            raise ValueError(
                "Missing CARTESIA_API_KEY. Set it in your environment or .env file before synthesizing audio."
            )
        if not self.voice_id:
            raise ValueError(
                "Missing VOICE_ID. Set it in your environment or .env file before synthesizing audio."
            )
        if not self.model_id:
            raise ValueError(
                "Missing MODEL_ID. Set it in your environment or .env file before synthesizing audio."
            )

        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")
        if max_retries < 0:
            raise ValueError("max_retries must be zero or greater.")

        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._sleep = sleep_fn
        # Disable SDK-level retries so our explicit backoff loop stays deterministic and testable.
        self._client = (
            client
            if client is not None
            else Cartesia(api_key=self._api_key, timeout=self.timeout, max_retries=0)
        )

    def _call_api(
        self,
        script: str,
        output_format_spec: dict[str, Any],
        language: str | None,
    ) -> bytes:
        request_kwargs: dict[str, Any] = {
            "model_id": self.model_id,
            "transcript": script,
            "voice": {"id": self.voice_id},
            "output_format": output_format_spec,
            "timeout": self.timeout,
        }
        if language:
            request_kwargs["language"] = language

        response = self._client.tts.generate(**request_kwargs)
        try:
            audio_bytes = response.read()
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        if not isinstance(audio_bytes, (bytes, bytearray)) or len(audio_bytes) == 0:
            raise RuntimeError("Cartesia TTS returned empty audio payload.")
        return bytes(audio_bytes)

    def synthesize(
        self,
        script: str,
        output_format: str = "wav",
        *,
        language: str | None = None,
    ) -> tuple[bytes, float]:
        """Synthesize plain-text script via Cartesia AI and return (audio_bytes, latency_ms)."""
        if not script.strip():
            raise ValueError("Cannot synthesize an empty script.")

        output_format_spec = _build_output_format(output_format)
        start = time.perf_counter()
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                audio_bytes = self._call_api(script, output_format_spec, language)
                latency_ms = (time.perf_counter() - start) * 1000.0
                return audio_bytes, latency_ms
            except Exception as exc:
                if _is_retryable_error(exc) and attempt < self.max_retries:
                    last_error = exc
                    delay = self.backoff_base * (2**attempt)
                    self._sleep(delay)
                    continue

                safe_msg = _sanitize_error_message(exc, self._api_key)
                if isinstance(exc, (CartesiaError, httpx.HTTPError, TimeoutError, ConnectionError)):
                    raise RuntimeError(f"Cartesia TTS request failed: {safe_msg}") from None
                raise

        safe_msg = _sanitize_error_message(last_error, self._api_key) if last_error else "unknown error"
        raise RuntimeError(
            f"Cartesia TTS request failed after {self.max_retries + 1} attempts: {safe_msg}"
        ) from None
