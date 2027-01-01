"""Vendored TripMate (approach A) stays a second app and does not leak into Ultron."""

from __future__ import annotations

from pathlib import Path

from ultron.cli import build_parser
from ultron.core.packaging import extra_installed, extras_status
from ultron.tripmate_host import missing_tripmate_env, run_tripmate, vendor_dir


def test_vendor_tree_is_present() -> None:
    vendor = vendor_dir()
    assert (vendor / "app.py").is_file()
    assert (vendor / "backend.py").is_file()
    assert (vendor / "mcp_client.py").is_file()
    assert (vendor / "custom_weather_mcp_server.py").is_file()
    assert (vendor / "LICENSE").is_file()
    license_text = (vendor / "LICENSE").read_text(encoding="utf-8")
    assert "MIT" in license_text
    assert "entbappy/TripMate-AI-Using-MCP" in (vendor / "ULTRON.md").read_text(encoding="utf-8")


def test_ultron_travel_does_not_import_tripmate_stack() -> None:
    root = Path(__file__).resolve().parents[1] / "ultron"
    files = list((root / "travel").glob("*.py")) + [root / "tools" / "travel.py"]
    text = "\n".join(path.read_text(encoding="utf-8") for path in files).lower()
    assert "from fastapi" not in text
    assert "import mcp" not in text
    assert "from groq" not in text
    assert "langchain_groq" not in text
    assert "postgres" not in text


def test_missing_keys_are_listed() -> None:
    assert missing_tripmate_env({}) == [
        "GROQ_API_KEY",
        "DATABASE_URL",
        "TAVILY_API_KEY",
        "AVIATIONSTACK_API_KEY",
        "OPENWEATHER_API_KEY",
    ]
    assert missing_tripmate_env({"GROQ_API_KEY": "g"}) == [
        "DATABASE_URL",
        "TAVILY_API_KEY",
        "AVIATIONSTACK_API_KEY",
        "OPENWEATHER_API_KEY",
    ]


def test_run_without_extra_explains_install(capsys) -> None:
    if extra_installed("fastapi") and extra_installed("langchain_groq"):
        return
    code = run_tripmate()
    captured = capsys.readouterr()
    assert code == 1
    assert "tripmate" in (captured.err + captured.out).lower()


def test_cli_has_tripmate_flag() -> None:
    args = build_parser().parse_args(["--tripmate"])
    assert args.tripmate is True


def test_extras_status_includes_tripmate() -> None:
    assert "tripmate" in extras_status()
