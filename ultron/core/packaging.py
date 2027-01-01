"""Effective-settings report and optional-extra inventory (Phase 9)."""

from __future__ import annotations

import importlib
import os
from dataclasses import dataclass
from pathlib import Path

from ultron import __version__
from ultron.config import Settings
from ultron.errors import ConfigError

# Import names that prove each optional extra is present in this interpreter.
EXTRAS: dict[str, str] = {
    "voice": "faster_whisper",
    "tools": "playwright",
    "llm": "ollama",
    "rag": "pypdf",
    "vision": "cv2",
    "media": "yt_dlp",
    "graph": "langgraph",
    "tripmate": "fastapi",
}

REQUIRED_SHIP_FILES: tuple[str, ...] = (
    "README.md",
    "LICENSE",
    "pyproject.toml",
    "requirements-lock.txt",
    "config.example.toml",
    ".env.example",
    "docs/PACKAGING.md",
    "docs/USER_GUIDE.md",
    "scripts/setup.ps1",
    "scripts/verify.ps1",
    "langgraph.json",
    "vendor/tripmate/app.py",
    "vendor/tripmate/LICENSE",
)


@dataclass(frozen=True, slots=True)
class ConfigWarning:
    key: str
    message: str


def extra_installed(module: str) -> bool:
    try:
        importlib.import_module(module)
    except ImportError:
        return False
    return True


def extras_status() -> dict[str, bool]:
    return {name: extra_installed(module) for name, module in EXTRAS.items()}


def format_extras(status: dict[str, bool] | None = None) -> str:
    present = extras_status() if status is None else status
    return " ".join(f"{name}={'yes' if ok else 'no'}" for name, ok in present.items())


def project_root(start: Path | None = None) -> Path:
    """Directory that contains ``pyproject.toml`` and the ``ultron`` package."""
    here = (start or Path.cwd()).resolve()
    candidates = [here, *here.parents, Path(__file__).resolve().parents[2]]
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        marker = candidate / "pyproject.toml"
        package = candidate / "ultron" / "__init__.py"
        if marker.is_file() and package.is_file():
            return candidate
    raise ConfigError("Could not find the ULTRON project root (pyproject.toml)")


def missing_ship_files(root: Path | None = None) -> list[str]:
    base = root if root is not None else project_root()
    return [relative for relative in REQUIRED_SHIP_FILES if not (base / relative).is_file()]


def config_warnings(settings: Settings) -> list[ConfigWarning]:
    """Non-fatal mismatches a fresh install should see before the first run."""
    warnings: list[ConfigWarning] = []
    extras = extras_status()
    if settings.voice.wake_word and not settings.voice.auto_listen:
        warnings.append(
            ConfigWarning(
                "voice.auto_listen",
                "wake_word is on but auto_listen is off; click Mic before saying the name",
            )
        )
    if settings.stt.provider == "faster_whisper" and not extras["voice"]:
        warnings.append(
            ConfigWarning(
                "stt.provider",
                "faster-whisper is not installed; pip install -e '.[voice]'",
            )
        )
    if settings.llm.provider != "none" and not extras["llm"]:
        warnings.append(
            ConfigWarning("llm.provider", "the llm extra is not installed; pip install -e '.[llm]'")
        )
    if settings.vision.gestures and not extras["vision"]:
        warnings.append(
            ConfigWarning("vision.gestures", "OpenCV is not installed; pip install -e '.[vision]'")
        )
    if settings.research.use_langgraph and not extras.get("graph"):
        warnings.append(
            ConfigWarning(
                "research.use_langgraph",
                "LangGraph is not installed; pip install -e '.[graph]' "
                "or set use_langgraph = false",
            )
        )
    if settings.research.langsmith and not settings.research.langsmith_api_key.get_secret_value():
        if not (os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY")):
            warnings.append(
                ConfigWarning(
                    "research.langsmith",
                    "on, but no LANGSMITH_API_KEY; traces stay off",
                )
            )
    if not settings.tools.home_place:
        warnings.append(
            ConfigWarning(
                "tools.home_place",
                "empty; 'what's the weather' and 'good morning' have no default city",
            )
        )
    return warnings


def format_validation(settings: Settings) -> str:
    """Human report of the effective, non-secret settings."""
    extras = extras_status()
    source = settings.source_file or "defaults + environment"
    lines = [
        f"ULTRON {__version__}",
        f"config     {source}",
        f"data_dir   {settings.paths.data_dir}",
        f"assistant  name={settings.assistant.name} title={settings.assistant.user_title}",
        (
            f"ui         {settings.ui.mode} {settings.ui.host}:{settings.ui.port} "
            f"{settings.ui.width}x{settings.ui.height}"
        ),
        (
            f"voice      wake_word={'on' if settings.voice.wake_word else 'off'} "
            f"auto_listen={'on' if settings.voice.auto_listen else 'off'}"
        ),
        f"stt        {settings.stt.provider} {settings.stt.model} {settings.stt.device}",
        f"tts        {settings.tts.provider} {settings.tts.voice}",
        f"llm        {settings.llm.label} think={settings.llm.think}",
        (
            f"research   analysts={settings.research.max_analysts} "
            f"langgraph={'on' if settings.research.use_langgraph else 'off'} "
            f"langsmith={'on' if settings.research.langsmith else 'off'}"
        ),
        f"rag        embedder={settings.rag.embedder} top_k={settings.rag.top_k}",
        (
            f"vision     gestures={'on' if settings.vision.gestures else 'off'} "
            f"vlm={settings.vision.vlm_model}"
        ),
        (
            f"tools      home_place={settings.tools.home_place or '(empty)'} "
            f"confirm={settings.tools.confirm_timeout_s:g}s"
        ),
        (
            f"water      enabled={'on' if settings.water.enabled else 'off'} "
            f"goal={settings.water.goal_ml}ml"
        ),
        (
            f"allowlist  {len(settings.app_allowlist)} apps, "
            f"{len(settings.site_catalogue)} sites, "
            f"{len(settings.whatsapp_book)} contacts"
        ),
        f"coding     enabled={'on' if settings.coding.enabled else 'off'}",
        f"extras     {format_extras(extras)}",
    ]
    warnings = config_warnings(settings)
    if not warnings:
        lines.append("warnings   none")
    else:
        lines.append(f"warnings   {len(warnings)}")
        lines.extend(f"  - {item.key}: {item.message}" for item in warnings)
    return "\n".join(lines)
