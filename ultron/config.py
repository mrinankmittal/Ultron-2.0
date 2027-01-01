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

from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from ultron.errors import ConfigError
from ultron.tools.destinations import SITE_HOMEPAGES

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

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def code_dir(self) -> Path:
        return self.data_dir / "code"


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
    # When True, spoken turns are ignored until the assistant's name is heard.
    wake_word: bool = False
    # 0 = stay armed until Stop after the first name. A positive value expires the window.
    wake_hold_s: float = Field(default=0.0, ge=0.0, le=86400.0)
    # Routine spoken notices stay queued inside this window. Empty means off.
    # A spoken "quiet hours from 10 pm to 7 am" overrides these until "end quiet hours".
    quiet_start: str = ""
    quiet_end: str = ""
    # Debug aid: write every detected utterance to <data_dir>/debug_audio/*.wav so VAD and
    # recognition problems can be inspected. Off by default - it records what the mic hears.
    save_segments: bool = False

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def _quiet_clock(cls, value: str) -> str:
        from ultron.voice.quiet import normalize_quiet_clock

        return normalize_quiet_clock(value)

    @model_validator(mode="after")
    def _quiet_pair(self) -> VoiceSettings:
        if bool(self.quiet_start) != bool(self.quiet_end):
            raise ValueError("quiet_start and quiet_end must both be set, or both be empty")
        return self


class STTSettings(BaseModel):
    provider: Literal["faster_whisper", "speech_recognition", "none"] = "faster_whisper"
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


class LLMSettings(BaseModel):
    """Local Ollama by default; cloud only when the user sets provider and a key."""

    provider: Literal["auto", "ollama", "cloud", "none"] = "auto"
    model: str = "qwen3.5:4b"
    host: str = "http://127.0.0.1:11434"
    cloud_model: str = "gpt-4o-mini"
    base_url: str = "https://api.openai.com/v1"
    api_key: SecretStr = SecretStr("")
    timeout_s: float = Field(default=45.0, ge=1.0, le=180.0)
    max_reply_tokens: int = Field(default=600, ge=16, le=4096)
    context_tokens: int = Field(default=8192, ge=512, le=32768)
    keep_alive: str = "30m"
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    think: Literal["off", "low", "medium", "high"] = "off"
    allow_tools: bool = True
    max_history: int = Field(default=12, ge=0, le=64)

    @model_validator(mode="after")
    def _cloud_needs_a_key(self) -> LLMSettings:
        if self.provider == "cloud" and not self.api_key.get_secret_value():
            raise ValueError("llm.provider is cloud but ULTRON_LLM__API_KEY is empty")
        return self

    @property
    def label(self) -> str:
        if self.provider == "none":
            return "off"
        if self.provider == "cloud":
            return f"cloud {self.cloud_model}"
        return f"ollama {self.model}"


class RAGSettings(BaseModel):
    """Local document index. Embeddings stay on this machine."""

    documents_dir: Path | None = None
    chunk_chars: int = Field(default=800, ge=200, le=4000)
    chunk_overlap: int = Field(default=100, ge=0, le=800)
    top_k: int = Field(default=4, ge=1, le=12)
    min_score: float = Field(default=0.2, ge=0.0, le=1.0)
    embedder: Literal["auto", "hash", "minilm"] = "hash"
    max_upload_mb: int = Field(default=20, ge=1, le=200)

    def resolved_dir(self, paths: PathsSettings) -> Path:
        return Path(self.documents_dir) if self.documents_dir is not None else paths.documents_dir

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


class ResearchSettings(BaseModel):
    """Deep research (Wikipedia + official RSS, then analysts, writer, critic)."""

    max_sources: int = Field(default=5, ge=1, le=12)
    include_rss: bool = True
    max_analysts: int = Field(default=2, ge=1, le=3)
    complete_timeout_s: float = Field(default=90.0, ge=30.0, le=160.0)
    use_langgraph: bool = True
    langsmith: bool = False
    langsmith_project: str = "ultron-research"
    langsmith_api_key: SecretStr = SecretStr("")


class MediaIntelSettings(BaseModel):
    """YouTube / local recording notes. English stays on this machine."""

    chunk_s: int = Field(default=600, ge=30, le=1800)
    max_seconds: int = Field(default=600, ge=30, le=7200)
    prefer_captions: bool = True
    work_dir: Path | None = None
    sarvam_api_key: SecretStr = SecretStr("")

    def resolved_work_dir(self, paths: PathsSettings) -> Path:
        return Path(self.work_dir) if self.work_dir is not None else paths.media_dir


class CodingSettings(BaseModel):
    """Allowlisted file help. Writes stay in the coding workspace. No free shell."""

    enabled: bool = True
    max_file_bytes: int = Field(default=80_000, ge=1_000, le=500_000)
    test_timeout_s: float = Field(default=60.0, ge=5.0, le=180.0)
    allow_project_read: bool = True


class TravelSettings(BaseModel):
    """Trip briefing. Advice only. Optional official search keys; never required."""

    enabled: bool = True
    default_days: int = Field(default=5, ge=1, le=14)
    max_days: int = Field(default=14, ge=1, le=21)
    tavily_api_key: SecretStr = SecretStr("")
    aviationstack_api_key: SecretStr = SecretStr("")
    llm_draft: bool = False


class WaterSettings(BaseModel):
    """Personal daily hydration log. One configurable goal; not medical advice."""

    enabled: bool = True
    goal_ml: int = Field(default=2000, ge=250, le=10000)
    glass_ml: int = Field(default=250, ge=50, le=1000)
    max_ml_per_log: int = Field(default=3000, ge=100, le=10000)
    llm_feedback: bool = True


class ContextSettings(BaseModel):
    """Foreground app awareness. Off until enabled. Titles of private windows are not stored."""

    enabled: bool = False
    sample_s: float = Field(default=5.0, ge=1.0, le=300.0)
    keep: int = Field(default=400, ge=20, le=5000)
    blocked: list[str] = Field(default_factory=list)


class ProactiveSettings(BaseModel):
    """Rule-based notices. Off until enabled. It does not judge mood or health."""

    enabled: bool = False
    speak: bool = False
    sample_s: float = Field(default=60.0, ge=5.0, le=3600.0)
    long_session_min: int = Field(default=90, ge=1, le=24 * 60)
    switch_window_min: int = Field(default=10, ge=1, le=180)
    switch_count: int = Field(default=4, ge=2, le=20)


class VisionSettings(BaseModel):
    """Camera is off until the user turns it on, asks what it sees, or enables gestures."""

    gestures: bool = False
    vlm_model: str = "moondream"
    device_index: int = Field(default=0, ge=0, le=8)


class ToolsSettings(BaseModel):
    # Seconds the confirm dialog stays open. No answer in time counts as "no".
    confirm_timeout_s: float = Field(default=20.0, ge=0.1, le=120.0)
    # Hard cap for one tool call; the assistant stops waiting and says so.
    tool_timeout_s: float = Field(default=180.0, ge=1.0, le=180.0)
    # Spoken warning plus a toast at or below this charge, once per discharge.
    battery_alert_percent: int = Field(default=20, ge=1, le=100)
    battery_poll_s: float = Field(default=60.0, ge=5.0, le=3600.0)
    # Seconds a confirmed shutdown or restart waits; "cancel shutdown" aborts it.
    power_delay_s: int = Field(default=30, ge=5, le=600)
    browser_headless: bool = False
    # Default city, state, or country for "what's the weather" with no place.
    home_place: str = ""
    # Window-title fragments that identify a media player for arrow-key seeking.
    player_titles: list[str] = Field(
        default_factory=lambda: [
            "youtube",
            "spotify",
            "vlc",
            "media player",
            "prime video",
            "netflix",
        ]
    )
    # Extra spoken name -> number, merged onto BUILTIN_WHATSAPP_CONTACTS.
    whatsapp_contacts: dict[str, str] = Field(default_factory=dict)
    # Pause after the WhatsApp window appears, before pressing Enter to send.
    whatsapp_send_delay_s: float = Field(default=2.5, ge=0.3, le=8.0)


# Built-in allowlists. config.toml [apps] / [sites] add names; an empty value removes one.
# Spoken text is matched against the keys; only the values are ever launched.
BUILTIN_APPS: dict[str, str] = {
    "notepad": "notepad",
    "calculator": "calc",
    "chrome": "chrome",
    "edge": "msedge",
    "explorer": "explorer",
    "file explorer": "explorer",
    "paint": "mspaint",
    "terminal": "wt",
    "settings": "ms-settings:",
    "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:",
    "whatsapp": "whatsapp:",
}

BUILTIN_SITES: dict[str, str] = dict(SITE_HOMEPAGES)

# Spoken keys -> WhatsApp international digits. "mummy" is the first saved number.
BUILTIN_WHATSAPP_CONTACTS: dict[str, str] = {
    "9891326111": "919891326111",
    "9810765085": "919810765085",
    "9958184743": "919958184743",
    "mummy": "919891326111",
    "mom": "919891326111",
    "mum": "919891326111",
    "maa": "919891326111",
    "mamma": "919891326111",
}


def merge_allowlist(builtin: dict[str, str], extra: dict[str, str]) -> dict[str, str]:
    merged = {name.lower(): target for name, target in builtin.items()}
    for name, target in extra.items():
        key = name.strip().lower()
        if not key:
            continue
        if target.strip():
            merged[key] = target.strip()
        else:
            merged.pop(key, None)
    return merged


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
    tools: ToolsSettings = Field(default_factory=ToolsSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    rag: RAGSettings = Field(default_factory=RAGSettings)
    research: ResearchSettings = Field(default_factory=ResearchSettings)
    media_intel: MediaIntelSettings = Field(default_factory=MediaIntelSettings)
    coding: CodingSettings = Field(default_factory=CodingSettings)
    travel: TravelSettings = Field(default_factory=TravelSettings)
    water: WaterSettings = Field(default_factory=WaterSettings)
    context: ContextSettings = Field(default_factory=ContextSettings)
    proactive: ProactiveSettings = Field(default_factory=ProactiveSettings)
    vision: VisionSettings = Field(default_factory=VisionSettings)
    apps: dict[str, str] = Field(default_factory=dict)
    sites: dict[str, str] = Field(default_factory=dict)

    _source_file: Path | None = PrivateAttr(default=None)

    @property
    def source_file(self) -> Path | None:
        """The config.toml that was read, or None when only defaults/env were used."""
        return self._source_file

    @property
    def app_allowlist(self) -> dict[str, str]:
        return merge_allowlist(BUILTIN_APPS, self.apps)

    @property
    def site_catalogue(self) -> dict[str, str]:
        return merge_allowlist(BUILTIN_SITES, self.sites)

    @property
    def whatsapp_book(self) -> dict[str, str]:
        return merge_allowlist(BUILTIN_WHATSAPP_CONTACTS, self.tools.whatsapp_contacts)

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
