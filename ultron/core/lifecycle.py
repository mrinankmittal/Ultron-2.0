"""Start/stop leak checks and a cheap process profile. No extra services."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

WORKER_NAMES = frozenset(
    {
        "assistant",
        "battery",
        "browser",
        "gestures",
        "llm-chat",
        "llm-health",
        "scheduler",
        "startup",
        "tools",
        "transcriber",
    }
)


def worker_threads() -> list[str]:
    """Names of Ultron worker threads that are still alive."""
    names = [thread.name for thread in threading.enumerate() if thread.name in WORKER_NAMES]
    names.sort()
    return names


def leftover_workers() -> list[str]:
    """Worker threads that should be gone after a clean stop."""
    return worker_threads()


@dataclass(frozen=True, slots=True)
class ProcessProfile:
    rss_mb: float
    cpu_percent: float
    threads: int
    workers: tuple[str, ...]
    gpu: str


def profile_process(*, cpu_interval_s: float = 0.15) -> ProcessProfile:
    """RSS, a short CPU sample, thread count, and one nvidia-smi line when present."""
    rss_mb = 0.0
    cpu = 0.0
    threads = threading.active_count()
    try:
        import psutil

        proc = psutil.Process()
        rss_mb = proc.memory_info().rss / (1024 * 1024)
        cpu = float(proc.cpu_percent(interval=cpu_interval_s))
        threads = int(proc.num_threads())
    except Exception:  # noqa: BLE001 - profile must never break --check
        pass
    return ProcessProfile(
        rss_mb=round(rss_mb, 1),
        cpu_percent=round(cpu, 1),
        threads=threads,
        workers=tuple(worker_threads()),
        gpu=_gpu_line(),
    )


def format_profile(profile: ProcessProfile) -> str:
    gpu = profile.gpu or "no nvidia-smi"
    workers = ", ".join(profile.workers) if profile.workers else "none"
    return (
        f"rss {profile.rss_mb:.1f} MiB, cpu {profile.cpu_percent:.1f}%, "
        f"{profile.threads} threads, workers: {workers}; gpu {gpu}"
    )


def cycle_is_clean(
    *,
    camera_on: bool = False,
    listening: bool = False,
    leftover: list[str] | None = None,
    reports: list[Any] | None = None,
) -> tuple[bool, str]:
    """True when stop released the mic, camera, workers, and every service joined."""
    leftover = leftover if leftover is not None else leftover_workers()
    if leftover:
        return False, "leftover threads: " + ", ".join(leftover)
    if camera_on:
        return False, "camera still on"
    if listening:
        return False, "microphone still listening"
    failed = [item.name for item in (reports or []) if not getattr(item, "ok", True)]
    if failed:
        return False, "slow or failed stop: " + ", ".join(failed)
    return True, "clean"


def _gpu_line() -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    try:
        output = subprocess.run(
            [exe, "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
            env=os.environ,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""
    return output.splitlines()[0] if output else ""
