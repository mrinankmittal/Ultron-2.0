"""Console + rotating-file logging with secret redaction."""

from __future__ import annotations

import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ultron.config import Settings

LOG_FILE_NAME = "ultron.log"
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%H:%M:%S"

_SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password)(\s*[:=]\s*)(\S+)"),
)


def _secret_values_from_env() -> list[str]:
    values = []
    for name, value in os.environ.items():
        if any(hint in name.upper() for hint in _SECRET_ENV_HINTS) and len(value) >= 8:
            values.append(value)
    return sorted(set(values), key=len, reverse=True)


class SecretFilter(logging.Filter):
    """Replace API keys and secret-looking values in every log record."""

    def __init__(self, extra_values: list[str] | None = None) -> None:
        super().__init__()
        self._values = _secret_values_from_env() + list(extra_values or [])

    def redact(self, text: str) -> str:
        for value in self._values:
            text = text.replace(value, "[REDACTED]")
        text = _SECRET_PATTERNS[0].sub("[REDACTED]", text)
        text = _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
            record.msg = message
            record.args = ()
        redacted = self.redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def setup_logging(settings: Settings) -> Path | None:
    """Configure the root logger. Returns the log file path when file logging is on."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_ultron", False):
            root.removeHandler(handler)
            handler.close()

    root.setLevel(settings.logging.level)
    secret_filter = SecretFilter()
    formatter = logging.Formatter(_FORMAT, datefmt=_DATEFMT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    console.addFilter(secret_filter)
    console._ultron = True  # type: ignore[attr-defined]
    root.addHandler(console)

    log_path: Path | None = None
    if settings.logging.to_file:
        log_dir = settings.paths.log_dir
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / LOG_FILE_NAME
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=settings.logging.max_bytes,
            backupCount=settings.logging.backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(_FORMAT))
        file_handler.addFilter(secret_filter)
        file_handler._ultron = True  # type: ignore[attr-defined]
        root.addHandler(file_handler)

    # Third-party chatter that drowns our own lines.
    for noisy in (
        "geventwebsocket",
        "bottle",
        "urllib3",
        "asyncio",
        "httpcore",
        "httpcore2",
        "httpx",
        "httpx2",
        "faster_whisper",
        "numba",
        "comtypes",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return log_path
