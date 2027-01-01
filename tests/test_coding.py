"""Allowlisted coding agent: read, draft, write, pytest. No free shell."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ultron.coding.workspace import resolve_read, resolve_write
from ultron.errors import ToolError
from ultron.tools.base import Risk
from ultron.tools.browser import BrowserSession
from ultron.tools.coding import CodeAssist, CodeAssistArgs
from ultron.tools.factory import build_registry


def _tool(
    workspace: Path,
    *,
    complete=None,
    run=None,
    reports: list[tuple[str, str]] | None = None,
    roots: list[Path] | None = None,
) -> CodeAssist:
    captured = reports if reports is not None else []
    return CodeAssist(
        workspace=workspace,
        roots=roots or [workspace],
        complete=complete,
        run=run,
        on_report=lambda title, body: captured.append((title, body)),
        max_bytes=8_000,
        test_timeout_s=5.0,
    )


def test_explain_reads_an_allowlisted_file(tmp_path: Path) -> None:
    source = tmp_path / "sample.py"
    source.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    reports: list[tuple[str, str]] = []
    tool = _tool(
        tmp_path,
        complete=lambda _system, user: "It adds two numbers." if "add" in user else "wrong",
        reports=reports,
    )
    result = tool.run(tool.parse({"action": "explain", "path": "sample.py"}))
    assert result.ok
    assert "adds two numbers" in result.message
    assert reports and "sample.py" in reports[0][0]


def test_write_stays_in_the_workspace(tmp_path: Path) -> None:
    tool = _tool(
        tmp_path,
        complete=lambda _s, _u: "```python\nprint('hi')\n```",
    )
    result = tool.run(tool.parse({"action": "write", "path": "hello.py", "query": "print hi"}))
    written = tmp_path / "hello.py"
    assert result.ok
    assert written.is_file()
    assert "print('hi')" in written.read_text(encoding="utf-8")


def test_write_refuses_secrets_and_escapes(tmp_path: Path) -> None:
    tool = _tool(tmp_path, complete=lambda _s, _u: "secret=1")
    blocked = tool.run(tool.parse({"action": "write", "path": ".env", "query": "keys"}))
    assert not blocked.ok
    assert "will not write" in blocked.message.lower()
    with pytest.raises(ToolError, match="coding workspace"):
        resolve_write("../escape.py", tmp_path)


def test_read_refuses_files_outside_the_roots(tmp_path: Path) -> None:
    workspace = tmp_path / "code"
    other = tmp_path / "other"
    workspace.mkdir()
    other.mkdir()
    secret = other / "note.txt"
    secret.write_text("nope", encoding="utf-8")
    with pytest.raises(ToolError, match="outside the allowed folders"):
        resolve_read(str(secret), [workspace], max_bytes=1000)


def test_pytest_uses_an_argv_list(tmp_path: Path) -> None:
    seen: list[list[str]] = []

    def fake_run(command: list[str], cwd: Path, timeout: float) -> str:
        seen.append(command)
        assert cwd == tmp_path
        assert timeout == 5.0
        return "1 passed in 0.01s"

    (tmp_path / "tests").mkdir()
    tool = _tool(tmp_path, run=fake_run)
    result = tool.run(tool.parse({"action": "test"}))
    assert result.ok
    assert seen
    command = seen[0]
    assert command[:3] == [sys.executable, "-m", "pytest"]
    assert all(";" not in part and "&" not in part for part in command)


def test_write_and_test_are_consequential() -> None:
    tool = CodeAssist(workspace=Path("."), roots=[Path(".")])
    assert tool.risk_for(CodeAssistArgs(action="explain", path="a.py")) is Risk.SAFE
    assert tool.risk_for(CodeAssistArgs(action="write", path="a.py")) is Risk.CONSEQUENTIAL
    assert tool.risk_for(CodeAssistArgs(action="test")) is Risk.CONSEQUENTIAL


def test_factory_registers_code_assist(tmp_path: Path) -> None:
    from ultron.config import load_settings

    path = tmp_path / "on.toml"
    path.write_text('[ui]\nmode = "none"\n', encoding="utf-8")
    registry = build_registry(load_settings(path), BrowserSession(tmp_path / "b"))
    assert registry.get("code_assist") is not None


def test_factory_omits_code_assist_when_disabled(tmp_path: Path) -> None:
    from ultron.config import load_settings

    path = tmp_path / "off.toml"
    path.write_text("[coding]\nenabled = false\n", encoding="utf-8")
    registry = build_registry(load_settings(path), BrowserSession(tmp_path / "d"))
    assert registry.get("code_assist") is None
