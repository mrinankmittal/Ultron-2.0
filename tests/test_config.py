from pathlib import Path

import pytest

from ultron.config import Settings, default_data_dir, find_config_file, load_settings
from ultron.errors import ConfigError


def test_defaults_when_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    for name in ("ULTRON_UI__MODE", "ULTRON_UI__PORT", "ULTRON_PATHS__DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings()
    assert settings.source_file is None
    assert settings.ui.mode == "chrome"
    assert settings.ui.port == 8765
    assert settings.paths.data_dir == default_data_dir()
    assert settings.paths.log_dir == default_data_dir() / "logs"


def test_toml_values_are_read(settings: Settings, tmp_config: Path) -> None:
    assert settings.source_file == tmp_config
    assert settings.ui.mode == "none"
    assert settings.assistant.startup_toast is False
    assert settings.logging.to_file is False
    assert settings.llm.provider == "auto"
    assert settings.llm.model == "qwen3.5:4b"
    assert settings.llm.think == "off"
    assert settings.llm.allow_tools is True
    assert settings.llm.label == "ollama qwen3.5:4b"
    assert settings.voice.wake_word is False
    assert settings.voice.quiet_start == ""
    assert settings.voice.quiet_end == ""
    assert settings.tools.home_place == ""
    assert settings.research.max_sources == 5
    assert settings.research.include_rss is True
    assert settings.research.max_analysts == 2
    assert settings.research.complete_timeout_s == 90.0
    assert settings.research.use_langgraph is True
    assert settings.research.langsmith is False
    assert settings.research.langsmith_project == "ultron-research"
    assert settings.media_intel.chunk_s == 600
    assert settings.media_intel.max_seconds == 600
    assert settings.media_intel.prefer_captions is True
    assert settings.coding.enabled is True
    assert settings.coding.allow_project_read is True
    assert settings.travel.enabled is True
    assert settings.travel.default_days == 5
    assert settings.travel.max_days == 14
    assert settings.travel.llm_draft is False
    assert settings.water.enabled is True
    assert settings.water.goal_ml == 2000
    assert settings.water.glass_ml == 250
    assert settings.water.max_ml_per_log == 3000
    assert settings.water.llm_feedback is True
    assert settings.tools.tool_timeout_s == 180.0
    assert settings.vision.gestures is False
    assert settings.context.enabled is False
    assert settings.proactive.enabled is False
    assert settings.proactive.speak is False
    assert settings.context.sample_s == 5.0
    assert settings.vision.vlm_model == "moondream"


def test_cloud_provider_without_key_is_a_config_error(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[llm]\nprovider = "cloud"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="API_KEY"):
        load_settings(path)


def test_env_overrides_toml(tmp_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ULTRON_UI__PORT", "9001")
    monkeypatch.setenv("ULTRON_ASSISTANT__USER_TITLE", "Boss")
    settings = load_settings(tmp_config)
    assert settings.ui.port == 9001
    assert settings.assistant.user_title == "Boss"
    assert settings.ui.mode == "none"  # untouched toml value survives the deep merge


def test_overrides_win_over_everything(tmp_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ULTRON_UI__PORT", "9001")
    settings = load_settings(tmp_config, ui={"port": 7000})
    assert settings.ui.port == 7000
    assert settings.ui.mode == "none"


def test_invalid_mode_is_a_config_error(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[ui]\nmode = "firefox"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="ui.mode"):
        load_settings(path)


def test_broken_toml_is_a_config_error(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[ui\nmode = ", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(path)


def test_missing_explicit_file_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        find_config_file(tmp_path / "nope.toml")


def test_cwd_config_is_discovered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.toml").write_text("[ui]\nport = 8123\n", encoding="utf-8")
    monkeypatch.delenv("ULTRON_UI__PORT", raising=False)
    settings = load_settings()
    assert settings.source_file == tmp_path / "config.toml"
    assert settings.ui.port == 8123
