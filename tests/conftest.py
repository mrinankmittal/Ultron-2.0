"""Shared fixtures. Tests never open windows, microphones, cameras, or press keys."""

from __future__ import annotations

from pathlib import Path

import pytest

from ultron.config import Settings, load_settings
from ultron.events import Event, EventBus


@pytest.fixture
def tmp_config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(
        f"""
[ui]
mode = "none"
port = 0

[paths]
data_dir = "{(tmp_path / "data").as_posix()}"

[assistant]
startup_toast = false

[logging]
to_file = false
""",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def settings(tmp_config: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    # Keep the developer's own environment and .env out of the tests.
    for name in list(__import__("os").environ):
        if name.startswith("ULTRON_"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_config.parent)
    return load_settings(tmp_config)


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


class Recorder:
    """Collects every event published on a bus."""

    def __init__(self, bus: EventBus) -> None:
        self.events: list[Event] = []
        bus.subscribe(Event, self.events.append)

    def of(self, event_type: type[Event]) -> list[Event]:
        return [event for event in self.events if isinstance(event, event_type)]


@pytest.fixture
def recorder(bus: EventBus) -> Recorder:
    return Recorder(bus)
