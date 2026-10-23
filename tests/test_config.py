from pathlib import Path

import pytest

from ultron.config import Settings, default_data_dir, find_config_file, load_settings
from ultron.errors import ConfigError


def test_defaults_when_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    for name in ("ULTRON_UI__MODE", "ULTRON_UI__PORT"):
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
