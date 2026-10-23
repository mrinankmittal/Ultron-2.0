"""Command line entry point: `python -m ultron` / `ultron`."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ultron import __version__
from ultron.config import load_settings
from ultron.errors import ConfigError, UltronError
from ultron.logging_setup import setup_logging

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ultron", description="ULTRON 2.0 desktop assistant")
    parser.add_argument("--version", action="version", version=f"ultron {__version__}")
    parser.add_argument("--config", type=Path, help="path to config.toml")
    parser.add_argument("--check", action="store_true", help="run diagnostics and exit")
    parser.add_argument(
        "--no-window", action="store_true", help="serve the panel without opening a browser window"
    )
    parser.add_argument("--port", type=int, help="override ui.port")
    parser.add_argument(
        "--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="override logging.level"
    )
    return parser


def _overrides(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    ui: dict[str, Any] = {}
    if args.no_window:
        ui["mode"] = "none"
    if args.port is not None:
        ui["port"] = args.port
    if ui:
        overrides["ui"] = ui
    if args.log_level:
        overrides["logging"] = {"level": args.log_level}
    return overrides


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.config, **_overrides(args))
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    log_path = setup_logging(settings)
    log.debug("settings loaded from %s", settings.source_file or "defaults/env")

    if args.check:
        from ultron.core.startup import format_diagnostics, run_diagnostics

        results = run_diagnostics(settings)
        print(format_diagnostics(results))
        if log_path:
            print(f"Log file: {log_path}")
        return 1 if any(result.ok is False for result in results) else 0

    from ultron.app import run_app

    try:
        return run_app(settings)
    except UltronError as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
