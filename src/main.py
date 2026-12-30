"""CLI entrypoint for qbr-voice-briefing."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import time
import unicodedata
from collections.abc import Sequence
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from src.cache import AudioCache
from src.loader import JsonFileSource
from src.script_builder import build_script
from src.tts_client import CartesiaTTSClient

DEFAULT_INPUT_PATH = "data/sample_account.json"
DEFAULT_CACHE_DIR = ".cache"
DEFAULT_OUTPUT_DIR = "output"


def sanitize_filename(name: str) -> str:
    """Convert an arbitrary account name into a safe lowercase ASCII filename stem."""
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", normalized).strip("_").lower()
    return cleaned or "account"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a 60-90s executive QBR voice briefing script and audio from account JSON."
    )
    parser.add_argument(
        "--input",
        default=DEFAULT_INPUT_PATH,
        help=f"Path to the account JSON file (default: {DEFAULT_INPUT_PATH}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate JSON and print the plain-text script without calling any external TTS API.",
    )
    parser.add_argument(
        "--cache-dir",
        default=DEFAULT_CACHE_DIR,
        help=f"Directory used for SHA-256 audio cache (default: {DEFAULT_CACHE_DIR}).",
    )
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for exported audio files (default: {DEFAULT_OUTPUT_DIR}).",
    )
    return parser


def _write_output_audio(source_path: Path, output_dir: Path, account_name: str, ext: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"{sanitize_filename(account_name)}.{ext}"
    shutil.copy2(source_path, destination)
    return destination


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    start = time.perf_counter()

    try:
        account = JsonFileSource(args.input).load()
    except ValidationError as exc:
        print(f"Validation error in {args.input}:", file=sys.stderr)
        for err in exc.errors():
            location = ".".join(str(part) for part in err["loc"])
            print(f"  {location}: {err['msg']}", file=sys.stderr)
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    script = build_script(account)
    word_count = len(script.split())

    if args.dry_run:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        print(script)
        print()
        print("Mode: dry-run (no external API called)")
        print(f"Language: {account.language}")
        print(f"Words: {word_count}")
        print(f"Execution time: {elapsed_ms:.2f} ms")
        return 0

    load_dotenv(override=False)
    voice_id = os.getenv("VOICE_ID", "").strip()
    model_id = os.getenv("MODEL_ID", "").strip()
    if not voice_id or not model_id:
        print(
            "Error: VOICE_ID and MODEL_ID must be set in your environment or .env file.",
            file=sys.stderr,
        )
        return 1

    cache = AudioCache(args.cache_dir)
    cache_key = cache.compute_key(script, model_id, voice_id)
    cached_path = cache.get(cache_key)
    output_dir = Path(args.output_dir)

    if cached_path is not None:
        ext = cached_path.suffix.lstrip(".") or "wav"
        output_path = _write_output_audio(cached_path, output_dir, account.account_name, ext)
        size_kb = cached_path.stat().st_size / 1024.0
        latency_ms = (time.perf_counter() - start) * 1000.0
        print("cache_status=HIT")
        print(f"cache_key={cache_key}")
        print(f"output={output_path}")
        print(f"size_kb={size_kb:.2f}")
        print(f"latency_ms={latency_ms:.2f}")
        return 0

    try:
        tts_client = CartesiaTTSClient(voice_id=voice_id, model_id=model_id, load_env=False)
        audio_bytes, latency_ms = tts_client.synthesize(
            script,
            output_format="wav",
            language=account.language,
        )
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    saved_cache_path = cache.put(cache_key, audio_bytes, ext="wav")
    output_path = _write_output_audio(saved_cache_path, output_dir, account.account_name, "wav")
    size_kb = len(audio_bytes) / 1024.0

    print("cache_status=MISS")
    print(f"cache_key={cache_key}")
    print(f"output={output_path}")
    print(f"size_kb={size_kb:.2f}")
    print(f"latency_ms={latency_ms:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
