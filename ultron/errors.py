"""Exception hierarchy. Every error ULTRON raises on purpose derives from UltronError."""


class UltronError(Exception):
    """Base class for all ULTRON errors."""


class ConfigError(UltronError):
    """Configuration file or environment is invalid."""


class ServiceError(UltronError):
    """A service failed to start or to stop cleanly."""


class InvalidTransition(UltronError):
    """The assistant state machine was asked for a transition it does not allow."""


class ToolError(UltronError):
    """A tool was called with bad arguments, timed out, or failed (Phase 3)."""


class ProviderError(UltronError):
    """An STT, TTS or LLM provider is unavailable or returned an unusable result."""
