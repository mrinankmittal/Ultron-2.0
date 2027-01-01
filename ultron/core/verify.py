"""One-command lint + tests + types (Phase 9)."""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ultron.core.packaging import project_root

Runner = Callable[..., subprocess.CompletedProcess[str]]

STEPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ruff", ("-m", "ruff", "check", "ultron", "tests")),
    ("format", ("-m", "ruff", "format", "--check", "ultron", "tests")),
    ("pytest", ("-m", "pytest")),
    ("mypy", ("-m", "mypy")),
)


@dataclass(frozen=True, slots=True)
class VerifyStep:
    name: str
    ok: bool
    detail: str
    output: str = ""


def run_step(
    name: str,
    args: Sequence[str],
    root: Path,
    runner: Runner = subprocess.run,
    timeout_s: float = 180.0,
) -> VerifyStep:
    argv = [sys.executable, *args]
    try:
        completed = runner(
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except FileNotFoundError:
        return VerifyStep(name, False, "interpreter or tool is missing; pip install -e '.[dev]'")
    except subprocess.TimeoutExpired:
        return VerifyStep(name, False, f"timed out after {timeout_s:g}s")
    except OSError as exc:
        return VerifyStep(name, False, str(exc))

    stream = (completed.stdout or "") + (completed.stderr or "")
    ok = completed.returncode == 0
    summary = _summary_line(stream) or ("passed" if ok else f"exit {completed.returncode}")
    return VerifyStep(name, ok, summary, output=stream)


def run_verify(
    root: Path | None = None,
    runner: Runner = subprocess.run,
    timeout_s: float = 180.0,
) -> list[VerifyStep]:
    base = root if root is not None else project_root()
    return [run_step(name, args, base, runner=runner, timeout_s=timeout_s) for name, args in STEPS]


def format_verify(steps: Sequence[VerifyStep]) -> str:
    width = max(len(step.name) for step in steps)
    lines = [
        f"[{'OK  ' if step.ok else 'FAIL'}] {step.name.ljust(width)}  {step.detail}"
        for step in steps
    ]
    failed = sum(1 for step in steps if not step.ok)
    lines.append("")
    lines.append("All checks passed." if not failed else f"{failed} check(s) failed.")
    return "\n".join(lines)


def verify_exit_code(steps: Sequence[VerifyStep]) -> int:
    return 0 if all(step.ok for step in steps) else 1


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _summary_line(stream: str) -> str:
    for raw in reversed(stream.splitlines()):
        line = _ANSI.sub("", raw).strip()
        if line:
            return line[:200]
    return ""
