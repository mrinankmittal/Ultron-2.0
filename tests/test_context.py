"""Workspace watch: a changed foreground window is stored, and private titles are not."""

from pathlib import Path

from ultron.context.snapshot import describe
from ultron.context.watch import WorkspaceWatch
from ultron.events import Activity, EventBus
from ultron.memory.db import Database
from ultron.memory.store import Store


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


def test_a_code_window_names_the_project() -> None:
    view = describe("Code.exe", "config.py - Ultron 2.0 - Visual Studio Code")
    assert view is not None
    assert view.process == "Code"
    assert view.workflow == "coding"
    assert view.project == "Ultron 2.0"
    assert "config.py" in view.title


def test_a_private_window_keeps_the_app_and_drops_the_title() -> None:
    view = describe("WhatsApp.exe", "Mum")
    assert view is not None
    assert view.process == "WhatsApp"
    assert view.title == "[private]"
    assert view.project == ""
    assert view.workflow == "private"


def test_a_bank_page_and_a_secret_token_are_not_stored() -> None:
    bank = describe("chrome", "HDFC Bank - Google Chrome")
    secret = describe("chrome", "token sk-live-abcdefghij123456")
    assert bank is not None and bank.workflow == "private" and bank.title == "[private]"
    assert secret is not None and secret.title == "[private]"


def test_a_pdf_is_reading_and_a_browser_is_not_a_project() -> None:
    pdf = describe("AcroRd32.exe", "Notes.pdf - Adobe Acrobat")
    page = describe("chrome", "GitHub - Google Chrome")
    assert pdf is not None and pdf.workflow == "reading" and pdf.project == "Notes.pdf"
    assert page is not None and page.workflow == "browsing" and page.project == ""


def test_an_empty_sample_is_ignored() -> None:
    assert describe("", "   ") is None


def test_only_a_change_is_written(tmp_path: Path, bus: EventBus) -> None:
    samples = iter(
        [
            ("Code.exe", "a.py - Ultron 2.0 - Visual Studio Code"),
            ("Code.exe", "a.py - Ultron 2.0 - Visual Studio Code"),
            ("WindowsTerminal.exe", "Ultron 2.0 - Windows Terminal"),
        ]
    )
    store = _store(tmp_path)
    seen: list[Activity] = []
    bus.subscribe(Activity, seen.append)
    watch = WorkspaceWatch(bus, store, enabled=True, reader=lambda: next(samples))
    assert watch.check_once() is not None
    assert watch.check_once() is None
    third = watch.check_once()
    assert third is not None and third.workflow == "terminal"
    rows = store.recent_workspace()
    assert [row.workflow for row in rows] == ["terminal", "coding"]
    assert [item.message for item in seen][0].startswith("Workspace is Code, Ultron 2.0")
    assert "a.py" not in seen[0].message


def test_disabled_watch_does_not_read(tmp_path: Path, bus: EventBus) -> None:
    def fail() -> tuple[str, str]:
        raise AssertionError("disabled watch read the desktop")

    watch = WorkspaceWatch(bus, _store(tmp_path), enabled=False, reader=fail)
    watch.start()
    assert watch.check_once() is None
    watch.stop(1.0)
    assert _store(tmp_path).recent_workspace() == []


def test_old_rows_are_dropped(tmp_path: Path, bus: EventBus) -> None:
    store = _store(tmp_path)
    watch = WorkspaceWatch(
        bus,
        store,
        enabled=True,
        keep=2,
        reader=lambda: ("Code.exe", "a.py - Ultron 2.0 - Visual Studio Code"),
    )
    for name in ("One", "Two", "Three"):
        watch._read = lambda name=name: (  # type: ignore[method-assign]
            "Code.exe",
            f"a.py - {name} - Visual Studio Code",
        )
        watch.check_once()
    projects = [row.project for row in store.recent_workspace(limit=10)]
    assert projects == ["Three", "Two"]


def test_the_thread_stops(tmp_path: Path, bus: EventBus) -> None:
    watch = WorkspaceWatch(
        bus,
        _store(tmp_path),
        enabled=True,
        sample_s=30,
        reader=lambda: ("notepad", "notes.txt - Notepad"),
    )
    watch.start()
    watch.stop(2.0)
    assert watch._thread is None
