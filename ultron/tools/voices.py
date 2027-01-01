"""List and switch spoken voices. Only catalogued Edge names are accepted."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import Field

from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult

VOICES: dict[str, str] = {
    "eric": "en-US-EricNeural",
    "jenny": "en-US-JennyNeural",
    "ryan": "en-GB-RyanNeural",
    "sonia": "en-GB-SoniaNeural",
    "neerja": "en-IN-NeerjaNeural",
    "swara": "hi-IN-SwaraNeural",
}


class EmptyArgs(ToolArgs):
    pass


class VoiceArgs(ToolArgs):
    voice: str = Field(min_length=2, max_length=40)


class ListVoices(Tool[EmptyArgs]):
    """Name the voices Ultron can switch to."""

    name = "list_voices"
    risk = Risk.SAFE
    Args = EmptyArgs

    def run(self, args: EmptyArgs) -> ToolResult:
        names = ", ".join(sorted(VOICES))
        return ToolResult.done(f"I can speak as {names}.")


class SetVoice(Tool[VoiceArgs]):
    """Use one of the catalogued Edge voices for later replies."""

    name = "set_voice"
    risk = Risk.LOCAL_ACTION
    Args = VoiceArgs

    def __init__(self, apply: Callable[[str], None] | None = None) -> None:
        self._apply = apply

    def run(self, args: VoiceArgs) -> ToolResult:
        key = args.voice.strip().lower()
        resolved = VOICES.get(key)
        if resolved is None:
            for name, short in VOICES.items():
                if key in name or key in short.lower():
                    resolved = short
                    key = name
                    break
        if resolved is None:
            names = ", ".join(sorted(VOICES))
            return ToolResult.failed(
                f"I don't have a voice called {args.voice}. I can speak as {names}."
            )
        if self._apply is not None:
            self._apply(resolved)
        return ToolResult.done(f"I'll speak as {key} from now on.")
