"""CLI entrypoint for qbr-voice-briefing."""

from __future__ import annotations

import argparse
import sys
import time
from typing import Sequence

from pydantic import ValidationError

from src.loader import JsonFileSource
from src.script_builder import build_script

DEFAULT_INPUT_PATH = "data/sample_account.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a 60-90s executive QBR voice briefing script from account JSON."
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
    return parser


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

    if args.dry_run:
        script = build_script(account)
        word_count = len(script.split())
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        print(script)
        print()
        print("Mode: dry-run (no external API called)")
        print(f"Language: {account.language}")
        print(f"Words: {word_count}")
        print(f"Execution time: {elapsed_ms:.2f} ms")
        return 0

    print(
        "Error: TTS synthesis is not implemented yet. Run with --dry-run to validate input "
        "and preview the generated script.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
