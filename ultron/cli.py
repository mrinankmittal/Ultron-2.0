"""Command line entry point: `python -m ultron` / `ultron`."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from ultron import __version__
from ultron.config import Settings, load_settings
from ultron.errors import ConfigError, UltronError
from ultron.logging_setup import setup_logging

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ultron", description="ULTRON 2.0 desktop assistant")
    parser.add_argument("--version", action="version", version=f"ultron {__version__}")
    parser.add_argument("--config", type=Path, help="path to config.toml")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="run diagnostics and exit")
    mode.add_argument(
        "--profile",
        action="store_true",
        help="print CPU, RAM, GPU and worker threads, then exit",
    )
    mode.add_argument(
        "--validate",
        action="store_true",
        help="print the effective, non-secret settings and extras, then exit",
    )
    mode.add_argument(
        "--verify",
        action="store_true",
        help="run ruff, format check, pytest and mypy, then exit",
    )
    mode.add_argument(
        "--research-studio",
        action="store_true",
        help="open LangGraph Studio for the deep-research graph",
    )
    mode.add_argument(
        "--tripmate",
        action="store_true",
        help="start the vendored TripMate FastAPI app (second process; needs .[tripmate] keys)",
    )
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


def _ultron_panel_running(settings: Settings) -> bool:
    url = f"http://{settings.ui.host}:{settings.ui.port}/index.html"
    try:
        with urlopen(url, timeout=1.5) as response:
            body = response.read(8192).decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, OSError):
        return False
    return "ULTRON 2.0" in body and "/eel.js" in body


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings(args.config, **_overrides(args))
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    log_path = setup_logging(settings)
    log.debug("settings loaded from %s", settings.source_file or "defaults/env")

    if args.profile:
        from ultron.core.lifecycle import format_profile, profile_process

        print(format_profile(profile_process()))
        return 0

    if args.validate:
        from ultron.core.packaging import format_validation

        print(format_validation(settings))
        return 0

    if args.verify:
        from ultron.core.verify import format_verify, run_verify, verify_exit_code

        steps = run_verify()
        print(format_verify(steps))
        return verify_exit_code(steps)

    if args.research_studio:
        from ultron.research.studio import run_research_studio

        return run_research_studio()

    if args.tripmate:
        from ultron.tripmate_host import run_tripmate

        return run_tripmate()

    if args.check:
        from ultron.core.startup import format_diagnostics, run_diagnostics

        results = run_diagnostics(settings)
        print(format_diagnostics(results))
        if log_path:
            print(f"Log file: {log_path}")
        return 1 if any(result.ok is False for result in results) else 0

    if _ultron_panel_running(settings):
        url = f"http://{settings.ui.host}:{settings.ui.port}/index.html"
        print(f"ULTRON is already running. Open: {url}")
        webbrowser.open(url)
        return 0

    from ultron.app import run_app

    try:
        if args.no_window:
            url = f"http://{settings.ui.host}:{settings.ui.port}/index.html"
            threading.Timer(2.0, webbrowser.open, args=(url,)).start()
        return run_app(settings)
    except UltronError as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
