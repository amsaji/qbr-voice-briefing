"""Unit tests for the SHA-256 disk audio cache."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.cache import AudioCache


def test_compute_key_is_deterministic() -> None:
    first = AudioCache.compute_key("Hola mundo", "sonic-2", "voice-es-1")
    second = AudioCache.compute_key("Hola mundo", "sonic-2", "voice-es-1")

    assert first == second
    assert len(first) == 64
    assert all(ch in "0123456789abcdef" for ch in first)


def test_compute_key_changes_when_any_input_changes() -> None:
    base = AudioCache.compute_key("Briefing text", "model-a", "voice-1")
    diff_script = AudioCache.compute_key("Briefing text!", "model-a", "voice-1")
    diff_model = AudioCache.compute_key("Briefing text", "model-b", "voice-1")
    diff_voice = AudioCache.compute_key("Briefing text", "model-a", "voice-2")

    assert len({base, diff_script, diff_model, diff_voice}) == 4


def test_compute_key_avoids_delimiter_collisions() -> None:
    left = AudioCache.compute_key("a|b", "c", "d")
    right = AudioCache.compute_key("a", "b|c", "d")

    assert left != right


def test_get_returns_none_on_miss_and_path_on_hit(tmp_path: Path) -> None:
    cache_dir = tmp_path / "nested" / ".cache"
    cache = AudioCache(cache_dir)
    key = cache.compute_key("Resumen QBR", "sonic-2", "voice-es")

    assert cache.get(key) is None

    saved_path = cache.put(key, b"RIFFfakewavbytes")
    assert saved_path == cache_dir / f"{key}.wav"
    assert saved_path.exists()
    assert saved_path.read_bytes() == b"RIFFfakewavbytes"

    hit_path = cache.get(key)
    assert hit_path == saved_path


def test_put_and_get_supports_mp3(tmp_path: Path) -> None:
    cache = AudioCache(tmp_path)
    key = cache.compute_key("Executive summary", "sonic-2", "voice-en")

    saved_path = cache.put(key, b"ID3fakemp3bytes", ext=".MP3")
    assert saved_path == tmp_path / f"{key}.mp3"
    assert cache.get(key) == saved_path


@pytest.mark.parametrize("ext", ["wav", "mp3"])
def test_empty_cached_file_is_treated_as_miss(tmp_path: Path, ext: str) -> None:
    cache = AudioCache(tmp_path)
    key = cache.compute_key("Empty audio test", "model-1", "voice-1")

    empty_file = tmp_path / f"{key}.{ext}"
    empty_file.write_bytes(b"")

    assert empty_file.exists()
    assert cache.get(key) is None


def test_put_rejects_unsupported_extension(tmp_path: Path) -> None:
    cache = AudioCache(tmp_path)
    key = cache.compute_key("Test", "model-1", "voice-1")

    with pytest.raises(ValueError, match="Unsupported audio extension"):
        cache.put(key, b"data", ext="ogg")


@pytest.mark.parametrize("bad_key", ["", "..", "../escape", "sub/key"])
def test_cache_rejects_invalid_keys(tmp_path: Path, bad_key: str) -> None:
    cache = AudioCache(tmp_path)

    with pytest.raises(ValueError, match="Invalid cache key"):
        cache.get(bad_key)

    with pytest.raises(ValueError, match="Invalid cache key"):
        cache.put(bad_key, b"data")
