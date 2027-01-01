"""Resolve files inside approved roots. Secrets and VCS folders stay closed."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ultron.errors import ToolError

_BLOCKED_NAMES = frozenset(
    {
        ".env",
        ".env.local",
        "config.toml",
        "credentials.json",
        "id_rsa",
        "id_ed25519",
        ".netrc",
    }
)
_BLOCKED_PARTS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".ssh"})
_SECRET_SUFFIX = (".pem", ".key", ".p12", ".pfx")
_WRITE_SUFFIX = frozenset(
    {".py", ".md", ".txt", ".json", ".toml", ".js", ".ts", ".css", ".html", ".sql", ".ps1"}
)


def is_blocked(path: Path) -> bool:
    name = path.name.lower()
    if name in _BLOCKED_NAMES or name.endswith(_SECRET_SUFFIX):
        return True
    return any(part.lower() in _BLOCKED_PARTS for part in path.parts)


def inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def resolve_read(raw: str, roots: Sequence[Path], *, max_bytes: int) -> Path:
    text = raw.strip().strip('"')
    if not text:
        raise ToolError("I need a file path to read.")
    candidate = Path(text)
    if candidate.is_absolute():
        target = candidate.resolve()
        if not any(inside(target, root) for root in roots):
            raise ToolError("That file is outside the allowed folders.")
    else:
        found: Path | None = None
        for root in roots:
            trial = (root / text).resolve()
            if trial.is_file() and inside(trial, root):
                found = trial
                break
        if found is None:
            raise ToolError(f"I could not find {text} in the coding folders.")
        target = found
    if is_blocked(target):
        raise ToolError("I will not open that file.")
    if not target.is_file():
        raise ToolError(f"{target.name} is not a file I can read.")
    size = target.stat().st_size
    if size > max_bytes:
        raise ToolError(f"{target.name} is larger than the coding limit.")
    return target


def resolve_write(raw: str, workspace: Path) -> Path:
    text = raw.strip().strip('"')
    if not text:
        raise ToolError("I need a file name to write.")
    relative = Path(text)
    if relative.is_absolute():
        target = relative.resolve()
    else:
        target = (workspace / relative).resolve()
    workspace = workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    if not inside(target, workspace):
        raise ToolError("I only write new files in the coding workspace.")
    if is_blocked(target):
        raise ToolError("I will not write that file.")
    if target.suffix.lower() not in _WRITE_SUFFIX:
        raise ToolError("I only write source or text files.")
    return target


def resolve_tests(raw: str, roots: Sequence[Path], workspace: Path) -> Path:
    text = raw.strip().strip('"')
    if not text:
        for root in roots:
            folder = (root / "tests").resolve()
            if folder.is_dir() and inside(folder, root):
                return folder
        workspace.mkdir(parents=True, exist_ok=True)
        return workspace
    if Path(text).suffix:
        return _ensure_test_path(resolve_read(text, roots, max_bytes=10_000_000))
    for root in roots:
        folder = (root / text).resolve()
        if folder.is_dir() and inside(folder, root) and not is_blocked(folder):
            return _ensure_test_path(folder)
    raise ToolError(f"I could not find tests at {text}.")


def _ensure_test_path(path: Path) -> Path:
    if path.is_dir():
        return path
    name = path.name.lower()
    if name.startswith("test_") or name.endswith("_test.py") or "tests" in path.parts:
        return path
    raise ToolError("I only run pytest on a tests folder or a test_*.py file.")


def read_text(path: Path, max_bytes: int) -> str:
    data = path.read_bytes()
    if len(data) > max_bytes:
        raise ToolError(f"{path.name} is larger than the coding limit.")
    return data.decode("utf-8", errors="replace")
