"""Disk-based SHA-256 cache for synthesized voice briefing audio."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

SUPPORTED_EXTENSIONS: tuple[str, ...] = ("wav", "mp3")


class AudioCache:
    """Persist and retrieve generated TTS audio files keyed by SHA-256 hash."""

    def __init__(self, cache_dir: str | Path = ".cache") -> None:
        self.cache_dir = Path(cache_dir)

    @staticmethod
    def compute_key(script: str, model_id: str, voice_id: str) -> str:
        """Return a deterministic SHA-256 hex digest for (script, model_id, voice_id)."""
        payload = json.dumps(
            [script, model_id, voice_id],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def _validate_key(key: str) -> str:
        cleaned = key.strip()
        if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
            raise ValueError(f"Invalid cache key: {key!r}")
        return cleaned

    @staticmethod
    def _normalize_ext(ext: str) -> str:
        normalized = ext.strip().lower().lstrip(".")
        if normalized not in SUPPORTED_EXTENSIONS:
            supported = ", ".join(SUPPORTED_EXTENSIONS)
            raise ValueError(f"Unsupported audio extension {ext!r}. Expected one of: {supported}.")
        return normalized

    def get(self, key: str) -> Path | None:
        """Return the cached .wav or .mp3 Path if it exists and is non-empty, else None."""
        safe_key = self._validate_key(key)
        for ext in SUPPORTED_EXTENSIONS:
            candidate = self.cache_dir / f"{safe_key}.{ext}"
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        return None

    def put(self, key: str, audio_bytes: bytes, ext: str = "wav") -> Path:
        """Atomically write audio bytes into cache and return the resulting Path."""
        safe_key = self._validate_key(key)
        safe_ext = self._normalize_ext(ext)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        target = self.cache_dir / f"{safe_key}.{safe_ext}"

        tmp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.cache_dir,
                prefix=f".{safe_key}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_name = tmp_file.name
                tmp_file.write(audio_bytes)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_name, target)
            tmp_name = None
        finally:
            if tmp_name is not None and os.path.exists(tmp_name):
                os.unlink(tmp_name)

        return target
