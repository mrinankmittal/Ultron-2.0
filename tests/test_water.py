"""Daily water log: store, conversion, tools, factory switch, no tutorial stack."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from ultron.config import Settings, WaterSettings, load_settings
from ultron.errors import ProviderError
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.tools.browser import BrowserSession
from ultron.tools.factory import build_registry
from ultron.tools.water import (
    LogWater,
    WaterStatus,
    convert_to_ml,
    day_bounds,
    rule_status,
    water_tools,
)


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


def _noon() -> datetime:
    return datetime(2026, 10, 24, 12, 0, tzinfo=UTC)


def test_convert_units_and_day_bounds() -> None:
    assert convert_to_ml(250, "ml", glass_ml=250) == 250
    assert convert_to_ml(2, "glass", glass_ml=250) == 500
    assert convert_to_ml(1, "liter", glass_ml=250) == 1000
    start, end = day_bounds(_noon())
    assert end - start == 86400
    assert start < _noon().timestamp() < end


def test_rule_status_bands() -> None:
    empty = rule_status(today_ml=0, goal_ml=2000)
    assert "No water" in empty and "2000" in empty
    low = rule_status(today_ml=250, goal_ml=2000, just_logged=250)
    assert "Logged 250" in low and "low" in low
    track = rule_status(today_ml=1200, goal_ml=2000)
    assert "on track" in track
    met = rule_status(today_ml=2000, goal_ml=2000)
    assert "reached the goal" in met
    over = rule_status(today_ml=4000, goal_ml=2000)
    assert "well past" in over


def test_store_logs_sums_and_clears(tmp_path: Path) -> None:
    store = _store(tmp_path)
    start, end = day_bounds(_noon())
    first = store.log_water(250, start + 3600)
    store.log_water(250, start + 7200)
    store.log_water(100, end + 10)
    assert first.intake_ml == 250
    assert store.water_total(start, end) == 500
    assert len(store.water_between(start, end)) == 2
    assert store.summary()["water"] == 3
    notes_before = store.add_note("keep")
    deleted = store.clear("water")
    assert deleted == 3
    assert store.water_total(start, end) == 0
    assert store.list_notes()[0].id == notes_before.id


def test_log_water_adds_to_today_total(tmp_path: Path) -> None:
    store = _store(tmp_path)
    settings = WaterSettings(llm_feedback=False)
    tool = LogWater(store, settings, clock=_noon)
    first = tool.run(LogWater.Args(amount=250, unit="ml"))
    assert first.ok
    assert "250" in first.message
    assert "2000" in first.message
    second = tool.run(LogWater.Args(amount=250, unit="ml"))
    assert second.ok and "500" in second.message
    assert store.summary()["water"] == 2


def test_glass_and_liter_units(tmp_path: Path) -> None:
    store = _store(tmp_path)
    settings = WaterSettings(llm_feedback=False)
    tool = LogWater(store, settings, clock=_noon)
    glasses = tool.run(LogWater.Args(amount=2, unit="glass"))
    assert glasses.ok and "500" in glasses.message
    liters = tool.run(LogWater.Args(amount=1, unit="liter"))
    assert liters.ok and "1500" in liters.message


def test_water_status_does_not_write(tmp_path: Path) -> None:
    store = _store(tmp_path)
    settings = WaterSettings(llm_feedback=False)
    empty = WaterStatus(store, settings, clock=_noon).run(WaterStatus.Args())
    assert empty.ok
    assert "No water" in empty.message
    assert store.summary()["water"] == 0
    LogWater(store, settings, clock=_noon).run(LogWater.Args(amount=300, unit="ml"))
    status = WaterStatus(store, settings, clock=_noon).run(WaterStatus.Args())
    assert status.ok and "300" in status.message
    assert store.summary()["water"] == 1


def test_invalid_and_over_limit_amounts(tmp_path: Path) -> None:
    store = _store(tmp_path)
    settings = WaterSettings(llm_feedback=False, max_ml_per_log=3000)
    tool = LogWater(store, settings, clock=_noon)
    with pytest.raises(ValidationError):
        tool.parse({"amount": 0, "unit": "ml"})
    with pytest.raises(ValidationError):
        tool.parse({"amount": -1, "unit": "ml"})
    failed = tool.run(LogWater.Args(amount=4, unit="liter"))
    assert not failed.ok
    assert "3000" in failed.message
    assert store.summary()["water"] == 0


def test_complete_success_and_fallback(tmp_path: Path) -> None:
    store = _store(tmp_path)
    settings = WaterSettings(llm_feedback=True)
    tool = LogWater(
        store,
        settings,
        complete=lambda _system, _user: "You logged a quarter litre. Today is 250 of 2000.",
        clock=_noon,
    )
    result = tool.run(LogWater.Args(amount=250, unit="ml"))
    assert result.ok
    assert result.message.startswith("You logged a quarter litre")
    assert store.summary()["water"] == 1

    broken = LogWater(
        store,
        settings,
        complete=lambda _system, _user: (_ for _ in ()).throw(ProviderError("down")),
        clock=_noon,
    )
    fallback = broken.run(LogWater.Args(amount=250, unit="ml"))
    assert fallback.ok
    assert "Logged 250" in fallback.message
    assert store.summary()["water"] == 2


def test_llm_feedback_off_skips_complete(tmp_path: Path) -> None:
    store = _store(tmp_path)
    calls: list[tuple[str, str]] = []

    def complete(system: str, user: str) -> str:
        calls.append((system, user))
        return "should not run"

    tool = LogWater(
        store,
        WaterSettings(llm_feedback=False),
        complete=complete,
        clock=_noon,
    )
    result = tool.run(LogWater.Args(amount=250, unit="ml"))
    assert result.ok
    assert calls == []
    assert "Logged 250" in result.message


def _settings(tmp_path: Path, body: str = '[ui]\nmode = "none"\n') -> Settings:
    path = tmp_path / "config.toml"
    path.write_text(body, encoding="utf-8")
    return load_settings(path)


def test_factory_omits_water_when_disabled(tmp_path: Path) -> None:
    settings = _settings(tmp_path, "[water]\nenabled = false\n")
    store = _store(tmp_path)
    registry = build_registry(
        settings,
        BrowserSession(tmp_path / "browser"),
        store=store,
    )
    assert registry.get("log_water") is None
    assert registry.get("water_status") is None
    assert registry.get("create_note") is not None


def test_factory_registers_water_by_default(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = _store(tmp_path)
    registry = build_registry(
        settings,
        BrowserSession(tmp_path / "browser"),
        store=store,
    )
    assert registry.get("log_water") is not None
    assert registry.get("water_status") is not None
    names = {tool.name for tool in water_tools(store, settings.water)}
    assert names == {"log_water", "water_status"}


def test_goal_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("ULTRON_WATER__GOAL_ML", "2500")
    settings = load_settings()
    assert settings.water.goal_ml == 2500


def test_ui_can_wipe_water(tmp_path: Path) -> None:
    from ultron.config import Settings
    from ultron.events import EventBus
    from ultron.ui.server import UIServer

    store = _store(tmp_path)
    store.log_water(250, _noon().timestamp())
    server = UIServer(Settings(), EventBus(), store=store)
    data = server.get_data()
    assert data["summary"]["water"] == 1
    result = server.clear_data("water")
    assert result["ok"] is True
    assert result["summary"]["water"] == 0


def test_water_source_has_no_tutorial_stack() -> None:
    root = Path(__file__).resolve().parents[1] / "ultron"
    forbidden = ("langchain", "streamlit", "fastapi", "pandas")
    files = (root / "tools" / "water.py",)
    for path in files:
        text = path.read_text(encoding="utf-8")
        for name in forbidden:
            assert name not in text, f"{path} mentions {name}"
