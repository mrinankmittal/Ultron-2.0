import logging
from pathlib import Path

import pytest

from tests.conftest import Recorder
from ultron.cli import main
from ultron.config import Settings
from ultron.core import startup
from ultron.core.startup import StartupService, format_diagnostics, run_diagnostics
from ultron.events import Activity, EventBus, SpeakRequest
from ultron.logging_setup import SecretFilter


def test_run_diagnostics_covers_every_area(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(startup, "is_online", lambda timeout=1.5: False)
    results = {result.name: result for result in run_diagnostics(settings)}
    for name in (
        "ultron",
        "python",
        "config",
        "extras",
        "ffmpeg",
        "data_dir",
        "log_dir",
        "browser",
        "audio",
        "camera",
        "ollama",
        "gpu",
        "internet",
        "process",
    ):
        assert name in results
    assert results["data_dir"].ok is True
    assert results["browser"].ok is None  # ui.mode = none in the test config
    assert "offline" in results["internet"].detail
    assert (settings.paths.data_dir).is_dir()


def test_format_marks_failures() -> None:
    from ultron.core.startup import CheckResult

    text = format_diagnostics([CheckResult("a", True, "x"), CheckResult("b", False, "y")])
    assert "[OK  ] a" in text
    assert "[FAIL] b" in text
    assert "1 check(s) failed" in text


def test_startup_service_greets_without_toast(
    settings: Settings, bus: EventBus, recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(startup, "is_online", lambda timeout=2.0: True)
    toasts: list[str] = []
    monkeypatch.setattr(startup, "toast", lambda title, msg="": toasts.append(title))

    service = StartupService(settings, bus)
    service.start()
    service.stop(timeout=2.0)

    assert service.online is True
    # The greeting is a SpeakRequest so the assistant shows *and* speaks it.
    replies = recorder.of(SpeakRequest)
    assert len(replies) == 1
    assert settings.assistant.user_title in replies[0].text  # type: ignore[attr-defined]
    assert recorder.of(Activity)[0].status == "ok"  # type: ignore[attr-defined]
    assert toasts == []  # startup_toast = false in the test config


def test_startup_waits_for_the_wake_word(
    settings: Settings, bus: EventBus, recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.voice.wake_word = True
    settings.assistant.startup_toast = True
    monkeypatch.setattr(startup, "is_online", lambda timeout=2.0: True)
    toasts: list[tuple[str, str]] = []
    monkeypatch.setattr(startup, "toast", lambda title, msg="": toasts.append((title, msg)))

    service = StartupService(settings, bus)
    service.start()
    service.stop(timeout=2.0)

    assert recorder.of(SpeakRequest) == []
    wakes = [item for item in recorder.of(Activity) if item.kind == "wake"]  # type: ignore[attr-defined]
    assert wakes and "Ultron" in wakes[0].message  # type: ignore[attr-defined]
    assert toasts and "Ultron" in toasts[0][1]


def test_cli_profile_prints_rss(
    tmp_config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(startup, "is_online", lambda timeout=1.5: False)
    code = main(["--profile", "--config", str(tmp_config)])
    out = capsys.readouterr().out
    assert code == 0
    assert "rss" in out
    assert "cpu" in out


def test_cli_validate_prints_settings(
    tmp_config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(startup, "is_online", lambda timeout=1.5: False)
    code = main(["--validate", "--config", str(tmp_config)])
    out = capsys.readouterr().out
    assert code == 0
    assert "ULTRON" in out
    assert "extras" in out
    assert "ui         none" in out


def test_cli_verify_uses_runner(
    tmp_config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from ultron.core import verify as verify_mod
    from ultron.core.verify import VerifyStep

    monkeypatch.setattr(
        verify_mod,
        "run_verify",
        lambda: [
            VerifyStep("ruff", True, "passed"),
            VerifyStep("format", True, "passed"),
            VerifyStep("pytest", True, "passed"),
            VerifyStep("mypy", True, "passed"),
        ],
    )
    code = main(["--verify", "--config", str(tmp_config)])
    out = capsys.readouterr().out
    assert code == 0
    assert "[OK  ] ruff" in out
    assert "All checks passed" in out


def test_cli_check_exits_zero(
    tmp_config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(startup, "is_online", lambda timeout=1.5: False)
    code = main(["--check", "--config", str(tmp_config)])
    out = capsys.readouterr().out
    assert code == 0
    assert "[OK  ] python" in out


def test_cli_rejects_bad_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "config.toml"
    bad.write_text('[ui]\nport = "many"\n', encoding="utf-8")
    code = main(["--check", "--config", str(bad)])
    assert code == 2
    assert "Configuration error" in capsys.readouterr().err


def test_secret_filter_redacts_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ULTRON_LLM__API_KEY", "super-secret-value-123")
    filt = SecretFilter()
    record = logging.LogRecord(
        "t",
        logging.INFO,
        __file__,
        1,
        "key=%s other sk-abcdefghijklmnop",
        ("super-secret-value-123",),
        None,
    )
    assert filt.filter(record)
    message = record.getMessage()
    assert "super-secret-value-123" not in message
    assert "sk-abcdefghijklmnop" not in message
    assert "[REDACTED]" in message


def test_secret_filter_survives_broken_percent_args() -> None:
    filt = SecretFilter()
    record = logging.LogRecord(
        "t",
        logging.INFO,
        __file__,
        1,
        "loaded %s %s",
        ("one",),
        None,
    )
    assert filt.filter(record)
    assert "loaded" in record.getMessage()
