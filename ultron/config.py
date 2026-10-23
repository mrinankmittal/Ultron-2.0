"""Typed settings.

Precedence, highest first: explicit overrides passed by the CLI, environment variables
(``ULTRON_SECTION__KEY``), a ``.env`` file in the working directory, ``config.toml``
(working directory, then the data directory), then the defaults below.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from ultron.errors import ConfigError

APP_DIR_NAME = "Ultron_2.0"
CONFIG_FILE_NAME = "config.toml"


def default_data_dir() -> Path:
    """``%LOCALAPPDATA%\\Ultron_2.0`` on Windows, ``~/.local/share/Ultron_2.0`` elsewhere."""
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


class UISettings(BaseModel):
    mode: Literal["chrome", "edge", "none"] = "chrome"
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=0, le=65535)
    width: int = Field(default=1120, ge=480)
    height: int = Field(default=760, ge=360)


class PathsSettings(BaseModel):
    data_dir: Path = Field(default_factory=default_data_dir)

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ultron.db"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"


class AssistantSettings(BaseModel):
    name: str = "Ultron"
    user_title: str = "Sir"
    languages: list[str] = Field(default_factory=lambda: ["en", "hi"])
    startup_toast: bool = True
    greetings_online: list[str] = Field(
        default_factory=lambda: [
            "Systems online. Good to see you, {title}.",
            "All cores are awake. What are we doing today, {title}?",
            "Online and ready, {title}.",
        ]
    )
    greetings_offline: list[str] = Field(
        default_factory=lambda: [
            "Running offline, {title}. Local systems only.",
            "No internet right now, {title}. I will work with what is on this machine.",
        ]
    )


class VoiceSettings(BaseModel):
    """Microphone capture and voice-activity detection."""

    auto_listen: bool = False
    input_device: str = ""  # device index or a substring of its name; "" = system default
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    vad_threshold: float = Field(default=0.0, ge=0.0, le=1.0)  # RMS; 0 = calibrate from noise
    silence_ms: int = Field(default=700, ge=200, le=3000)
    min_speech_ms: int = Field(default=300, ge=100, le=2000)
    max_utterance_s: float = Field(default=15.0, ge=2.0, le=60.0)
    listen_timeout_s: float = Field(default=0.0, ge=0.0)  # 0 = keep listening
    # Debug aid: write every detected utterance to <data_dir>/debug_audio/*.wav so VAD and
    # recognition problems can be inspected. Off by default - it records what the mic hears.
    save_segments: bool = False


class STTSettings(BaseModel):
    provider: Literal["faster_whisper", "none"] = "faster_whisper"
    model: str = "small"
    device: Literal["auto", "cuda", "cpu"] = "auto"
    compute_type: str = "auto"
    language: str = ""  # "" = detect per utterance (English / Hindi expected)
    beam_size: int = Field(default=2, ge=1, le=8)
    # Whisper's own non-speech probability above which a segment is discarded. Measured on
    # this machine (docs/TESTING.md): genuine speech <= 0.25, noise phantoms ("Thank you.",
    # "you") >= 0.45. 0.35 sits between them.
    max_no_speech_prob: float = Field(default=0.35, ge=0.0, le=1.0)
    # Mean exp(avg_logprob) of the kept segments; below this the utterance is ignored.
    # Short genuine commands score as low as 0.45, so this is only a last-resort floor.
    min_confidence: float = Field(default=0.3, ge=0.0, le=1.0)


class TTSSettings(BaseModel):
    provider: Literal["auto", "edge", "sapi", "none"] = "auto"
    voice: str = "en-US-EricNeural"
    rate: str = "+15%"
    sapi_voice: str = ""  # substring of a Windows voice name; "" = system default
    output_device: str = ""


class LoggingSettings(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    to_file: bool = True
    max_bytes: int = Field(default=2_000_000, ge=10_000)
    backup_count: int = Field(default=3, ge=0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ULTRON_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ui: UISettings = Field(default_factory=UISettings)
    paths: PathsSettings = Field(default_factory=PathsSettings)
    assistant: AssistantSettings = Field(default_factory=AssistantSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    stt: STTSettings = Field(default_factory=STTSettings)
    tts: TTSSettings = Field(default_factory=TTSSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    _source_file: Path | None = PrivateAttr(default=None)

    @property
    def source_file(self) -> Path | None:
        """The config.toml that was read, or None when only defaults/env were used."""
        return self._source_file

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            TomlConfigSettingsSource(settings_cls),
        )


def find_config_file(explicit: Path | None = None) -> Path | None:
    """Return the config file to use, or None when none exists."""
    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(f"Config file not found: {explicit}")
        return explicit
    for candidate in (Path.cwd() / CONFIG_FILE_NAME, default_data_dir() / CONFIG_FILE_NAME):
        if candidate.is_file():
            return candidate
    return None


def load_settings(config_path: Path | None = None, **overrides: Any) -> Settings:
    """Build Settings from the sources described in the module docstring.

    ``overrides`` are nested dicts such as ``ui={"mode": "none"}`` and win over everything.
    """
    path = find_config_file(config_path)

    class _Settings(Settings):
        model_config = SettingsConfigDict({**Settings.model_config, "toml_file": path})

    try:
        settings = _Settings(**overrides)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigError(f"Invalid configuration ({path or 'defaults/env'}): {problems}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Could not parse {path}: {exc}") from exc

    settings._source_file = path
    return settings
