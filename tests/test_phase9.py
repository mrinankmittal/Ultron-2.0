"""Phase 9: packaging, config validation, one-command verify."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from ultron.config import Settings, load_settings
from ultron.core.packaging import (
    config_warnings,
    extras_status,
    format_validation,
    missing_ship_files,
    project_root,
)
from ultron.core.verify import (
    VerifyStep,
    _summary_line,
    format_verify,
    run_verify,
    verify_exit_code,
)


def test_example_config_loads() -> None:
    settings = load_settings(project_root() / "config.example.toml")
    assert settings.ui.port == 8765
    assert settings.llm.provider == "auto"
    assert settings.assistant.name == "Ultron"


def test_required_ship_files_are_present() -> None:
    assert missing_ship_files() == []


def test_project_root_finds_pyproject(tmp_path: Path) -> None:
    nested = tmp_path / "ultron" / "core"
    nested.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='ultron'\n", encoding="utf-8")
    (tmp_path / "ultron" / "__init__.py").write_text("", encoding="utf-8")
    assert project_root(nested) == tmp_path


def test_extras_status_has_every_group() -> None:
    status = extras_status()
    assert set(status) == {
        "voice",
        "tools",
        "llm",
        "rag",
        "vision",
        "media",
        "graph",
        "tripmate",
    }
    assert all(isinstance(ok, bool) for ok in status.values())


def test_validation_report_redacts_secrets_and_counts(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "ultron.core.packaging.extras_status",
        lambda: {
            name: True
            for name in (
                "voice",
                "tools",
                "llm",
                "rag",
                "vision",
                "media",
                "graph",
                "tripmate",
            )
        },
    )
    settings.llm.api_key = SecretStr("super-secret-value-123")
    settings.tools.home_place = "Delhi"
    text = format_validation(settings)
    assert "super-secret-value-123" not in text
    assert "ULTRON" in text
    assert "extras" in text
    assert "919891326111" not in text
    assert "contacts" in text
    assert "warnings   none" in text


def test_wake_without_auto_listen_is_a_warning(settings: Settings) -> None:
    settings.voice.wake_word = True
    settings.voice.auto_listen = False
    keys = [item.key for item in config_warnings(settings)]
    assert "voice.auto_listen" in keys


def test_verify_uses_injected_runner(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    cwds: list[Path] = []

    def runner(argv, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(argv))
        cwds.append(kwargs["cwd"])
        return SimpleNamespace(returncode=0, stdout=f"{argv[2]} passed\n", stderr="")

    steps = run_verify(root=tmp_path, runner=runner)
    names = [step.name for step in steps]
    assert names == ["ruff", "format", "pytest", "mypy"]
    assert all(step.ok for step in steps)
    assert verify_exit_code(steps) == 0
    assert any("-m" in argv and "pytest" in argv for argv in calls)
    assert cwds[0] == tmp_path


def test_verify_timeout_and_missing_tool(tmp_path: Path) -> None:
    def boom(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    steps = run_verify(root=tmp_path, runner=boom, timeout_s=1)
    assert all(not step.ok for step in steps)
    assert "timed out" in steps[0].detail
    assert verify_exit_code(steps) == 1


def test_summary_line_strips_color() -> None:
    assert _summary_line("\x1b[1;32mAll checks passed!\x1b[0m\n") == "All checks passed!"


def test_format_verify_marks_failures() -> None:
    text = format_verify(
        [
            VerifyStep("ruff", True, "passed"),
            VerifyStep("pytest", False, "exit 1"),
        ]
    )
    assert "[OK  ] ruff" in text
    assert "[FAIL] pytest" in text
    assert "1 check(s) failed" in text
