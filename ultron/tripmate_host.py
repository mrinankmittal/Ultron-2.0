"""Host the vendored TripMate FastAPI app. Second process; not the Eel panel."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ultron.core.packaging import extra_installed, project_root

log = logging.getLogger(__name__)

REQUIRED_ENV: tuple[str, ...] = (
    "GROQ_API_KEY",
    "DATABASE_URL",
    "TAVILY_API_KEY",
    "AVIATIONSTACK_API_KEY",
    "OPENWEATHER_API_KEY",
)

EXTRA_HINT = 'pip install -e ".[tripmate]"'


def vendor_dir(root: Path | None = None) -> Path:
    return (root if root is not None else project_root()) / "vendor" / "tripmate"


def missing_tripmate_env(environ: dict[str, str] | None = None) -> list[str]:
    env = os.environ if environ is None else environ
    return [name for name in REQUIRED_ENV if not str(env.get(name, "")).strip()]


def run_tripmate(
    *,
    root: Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> int:
    """Start the instructor FastAPI app. Does not start the Ultron panel."""
    base = root if root is not None else project_root()
    vendor = vendor_dir(base)
    app_py = vendor / "app.py"
    if not app_py.is_file():
        print(f"Missing vendored TripMate app at {app_py}", file=sys.stderr)
        return 1
    if not extra_installed("fastapi") or not extra_installed("langchain_groq"):
        print(f"TripMate extras are not installed. Run: {EXTRA_HINT}", file=sys.stderr)
        return 1
    _load_env_file(base / ".env")
    missing = missing_tripmate_env()
    if missing:
        print(
            "TripMate (approach A) is a second web app and needs these in .env: "
            + ", ".join(missing),
            file=sys.stderr,
        )
        print(
            "Ultron's own trip briefing still works without them: "
            "python -m ultron   then   plan a trip to Jaipur",
            file=sys.stderr,
        )
        return 1
    if shutil.which("uvx") is None:
        print(
            "Warning: uvx is not on PATH. The AviationStack MCP server will fail to start.",
            file=sys.stderr,
        )
    print(f"Starting TripMate (second app) at http://{host}:{port}/")
    print("This is not the Ultron panel. Start Ultron in another terminal if you need it.")
    env = os.environ.copy()
    env.setdefault("DEFAULT_ORIGIN_IATA", "DEL")
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "app:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    log.info("launching %s cwd=%s", " ".join(command), vendor)
    return int(subprocess.call(command, cwd=vendor, env=env))


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
