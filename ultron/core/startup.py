"""Startup diagnostics (`ultron --check`) and the greeting service."""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import subprocess
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ultron import __version__
from ultron.config import Settings
from ultron.events import Activity, EventBus, SpeakRequest
from ultron.integrations.network import is_online
from ultron.integrations.notify import toast

log = logging.getLogger(__name__)

OLLAMA_URL = "http://127.0.0.1:11434/api/tags"

_CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
)
_EDGE_PATHS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


@dataclass(slots=True)
class CheckResult:
    name: str
    ok: bool | None  # None = informational / not applicable yet
    detail: str

    @property
    def symbol(self) -> str:
        return {True: "OK  ", False: "FAIL", None: "INFO"}[self.ok]


def _check_python() -> CheckResult:
    version = ".".join(str(part) for part in sys.version_info[:3])
    ok = sys.version_info[:2] == (3, 11)
    detail = f"{version} ({sys.executable})"
    if not ok:
        detail += " - 3.11 is the supported interpreter"
    return CheckResult("python", ok, detail)


def _check_config(settings: Settings) -> CheckResult:
    source = settings.source_file
    return CheckResult(
        "config", True, str(source) if source else "defaults + environment (no config.toml found)"
    )


def _check_extras() -> CheckResult:
    from ultron.core.packaging import extras_status, format_extras

    status = extras_status()
    missing = [name for name, ok in status.items() if not ok]
    detail = format_extras(status)
    if missing:
        return CheckResult(
            "extras", None, f"{detail} (optional: {', '.join(missing)} not installed)"
        )
    return CheckResult("extras", True, detail)


def _check_ffmpeg() -> CheckResult:
    path = shutil.which("ffmpeg")
    if path:
        return CheckResult("ffmpeg", True, path)
    return CheckResult(
        "ffmpeg",
        None,
        "not on PATH (needed to analyze YouTube or a local recording)",
    )


def _check_writable(name: str, directory: Path) -> CheckResult:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return CheckResult(name, True, str(directory))
    except OSError as exc:
        return CheckResult(name, False, f"{directory}: {exc}")


def _check_audio() -> CheckResult:
    try:
        import sounddevice
    except ImportError:
        return CheckResult("audio", None, "sounddevice not installed yet (Phase 2)")
    try:
        inputs = [
            device["name"]
            for device in sounddevice.query_devices()
            if device.get("max_input_channels", 0) > 0
        ]
    except Exception as exc:  # noqa: BLE001
        return CheckResult("audio", False, f"could not list devices: {exc}")
    if not inputs:
        return CheckResult("audio", False, "no input device found")
    return CheckResult("audio", True, f"{len(inputs)} input device(s): {', '.join(inputs[:3])}")


def _check_ollama(settings: Settings) -> CheckResult:
    if settings.llm.provider in {"none", "cloud"}:
        return CheckResult("ollama", None, f"skipped (llm.provider = {settings.llm.provider})")
    try:
        with urllib.request.urlopen(OLLAMA_URL, timeout=1.5) as response:
            payload = json.load(response)
    except Exception as exc:  # noqa: BLE001
        return CheckResult("ollama", False, f"not reachable at {OLLAMA_URL} ({type(exc).__name__})")
    models = [model.get("name", "?") for model in payload.get("models", [])]
    wanted = settings.llm.model
    if not any(_same_ollama_model(name, wanted) for name in models):
        return CheckResult(
            "ollama",
            False,
            f"model {wanted} is not pulled (have: {', '.join(models) or 'none'}); "
            f"run: ollama pull {wanted}",
        )
    return CheckResult(
        "ollama", True, f"{wanted} ready; {len(models)} model(s): {', '.join(models)}"
    )


def _same_ollama_model(have: str, want: str) -> bool:
    return (
        have == want
        or have == f"{want}:latest"
        or (":" not in want and have.startswith(want + ":"))
    )


def _check_gpu() -> CheckResult:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return CheckResult("gpu", None, "nvidia-smi not found; CPU inference will be used")
    try:
        output = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=4,
            check=True,
        ).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        return CheckResult("gpu", False, f"nvidia-smi failed: {exc}")
    return CheckResult("gpu", True, output.splitlines()[0] if output else "no GPU reported")


def _check_browser(settings: Settings) -> CheckResult:
    mode = settings.ui.mode
    if mode == "none":
        return CheckResult("browser", None, "ui.mode = none; open the printed URL yourself")
    paths = _CHROME_PATHS if mode == "chrome" else _EDGE_PATHS
    for candidate in paths:
        if Path(candidate).is_file():
            return CheckResult("browser", True, f"{mode}: {candidate}")
    return CheckResult("browser", False, f"{mode} executable not found in the usual locations")


def _check_camera(settings: Settings) -> CheckResult:
    """Report the extra without opening the device (that would flash the LED)."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return CheckResult("camera", None, "off until you ask; install .[vision] to capture frames")
    try:
        import mediapipe  # noqa: F401
    except ImportError:
        hands = "OpenCV present; MediaPipe missing (outline tracker)"
    else:
        hands = "OpenCV + MediaPipe Hands ready"
    vlm = settings.vision.vlm_model
    vlm_note = f"; pull `ollama pull {vlm}` for what-do-you-see"
    try:
        with urllib.request.urlopen(OLLAMA_URL, timeout=1.0) as response:
            payload = json.load(response)
        names = [model.get("name", "") for model in payload.get("models", [])]
        if any(_same_ollama_model(name, vlm) for name in names):
            vlm_note = f"; {vlm} ready"
    except Exception:  # noqa: BLE001 - check stays informational
        pass
    return CheckResult(
        "camera",
        True,
        f"off until you ask (device {settings.vision.device_index}; {hands}{vlm_note})",
    )


def _check_process() -> CheckResult:
    from ultron.core.lifecycle import format_profile, profile_process

    return CheckResult("process", True, format_profile(profile_process()))


def _check_internet() -> CheckResult:
    online = is_online(timeout=1.5)
    return CheckResult("internet", True, "online" if online else "offline (local features only)")


def run_diagnostics(settings: Settings) -> list[CheckResult]:
    return [
        CheckResult("ultron", True, f"version {__version__}"),
        _check_python(),
        _check_config(settings),
        _check_extras(),
        _check_ffmpeg(),
        _check_writable("data_dir", settings.paths.data_dir),
        _check_writable("log_dir", settings.paths.log_dir),
        _check_browser(settings),
        _check_audio(),
        _check_camera(settings),
        _check_ollama(settings),
        _check_gpu(),
        _check_internet(),
        _check_process(),
    ]


def format_diagnostics(results: list[CheckResult]) -> str:
    width = max(len(result.name) for result in results)
    lines = [f"[{result.symbol}] {result.name.ljust(width)}  {result.detail}" for result in results]
    failures = sum(1 for result in results if result.ok is False)
    lines.append("")
    lines.append("All required checks passed." if not failures else f"{failures} check(s) failed.")
    return "\n".join(lines)


class StartupService:
    """Probes the network and greets the user once the panel is up. Non-blocking."""

    name = "startup"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self._settings = settings
        self._bus = bus
        self._thread: threading.Thread | None = None
        self.online: bool | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="startup", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def greeting(self, online: bool) -> str:
        return pick_greeting(self._settings, online)

    def _run(self) -> None:
        self.online = is_online(timeout=2.0)
        self._bus.publish(
            Activity(
                kind="network",
                message="Internet reachable" if self.online else "Offline - local features only",
                status="ok" if self.online else "skipped",
            )
        )
        if self._settings.voice.wake_word:
            hint = f"Say {self._settings.assistant.name} to wake me."
            self._bus.publish(Activity(kind="wake", message=hint, status="ok"))
            if self._settings.assistant.startup_toast:
                toast(self._settings.assistant.name, hint)
            return
        text = self.greeting(self.online)
        self._bus.publish(SpeakRequest(text=text))
        if self._settings.assistant.startup_toast:
            toast(self._settings.assistant.name, text)


def pick_greeting(settings: Settings, online: bool) -> str:
    """One line from the online or offline greeting pool."""
    pool = settings.assistant.greetings_online if online else settings.assistant.greetings_offline
    return random.choice(pool).format(title=settings.assistant.user_title)
