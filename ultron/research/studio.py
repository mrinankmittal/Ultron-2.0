"""Launch LangGraph Studio for the deep-research graph."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path

from ultron.core.packaging import project_root
from ultron.research.graph import langgraph_available

log = logging.getLogger(__name__)


def run_research_studio(root: Path | None = None) -> int:
    """Start ``langgraph dev`` against this repo's ``langgraph.json``."""
    if not langgraph_available():
        print(
            'LangGraph is not installed. Run: pip install -e ".[graph]"',
            file=sys.stderr,
        )
        return 1
    base = root if root is not None else project_root()
    config = base / "langgraph.json"
    if not config.is_file():
        print(f"Missing {config}", file=sys.stderr)
        return 1
    command = _studio_command(config)
    if command is None:
        print(
            'langgraph CLI is missing. pip install -e ".[graph]" then retry.',
            file=sys.stderr,
        )
        return 1
    print("Starting LangGraph Studio. The live node graph is on the Ultron Report card.")
    print("Studio's editor is hosted at smith.langchain.com and needs a LangSmith login.")
    print("Set LANGSMITH_API_KEY in .env to send traces to LangSmith.")
    log.info("launching %s", " ".join(command))
    return int(subprocess.call(command, cwd=base))


def _studio_command(config: Path) -> list[str] | None:
    exe = shutil.which("langgraph")
    if exe:
        return [exe, "dev", "--config", str(config)]
    try:
        import langgraph_cli  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "langgraph_cli", "dev", "--config", str(config)]
