"""set_volume: master volume and mute through Core Audio (pycaw)."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import Field, model_validator

from ultron.errors import ToolError
from ultron.integrations.windows import com_thread
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class VolumeDevice(Protocol):
    def get_percent(self) -> int: ...

    def set_percent(self, percent: int) -> None: ...

    def is_muted(self) -> bool: ...

    def set_muted(self, muted: bool) -> None: ...


class CoreAudioVolume:
    """Real device. Each call re-acquires the endpoint so a swapped output device works."""

    def _endpoint(self) -> Any:
        try:
            from pycaw.pycaw import AudioUtilities
        except ImportError as exc:
            raise ToolError("Volume control needs the tools extra (pycaw).") from exc
        try:
            return AudioUtilities.GetSpeakers().EndpointVolume
        except Exception as exc:  # noqa: BLE001 - COM errors have no common base
            raise ToolError(f"I couldn't reach the volume control: {exc}") from exc

    def get_percent(self) -> int:
        return round(float(self._endpoint().GetMasterVolumeLevelScalar()) * 100)

    def set_percent(self, percent: int) -> None:
        self._endpoint().SetMasterVolumeLevelScalar(percent / 100.0, None)

    def is_muted(self) -> bool:
        return bool(self._endpoint().GetMute())

    def set_muted(self, muted: bool) -> None:
        self._endpoint().SetMute(1 if muted else 0, None)


class VolumeArgs(ToolArgs):
    delta: int = Field(default=0, ge=-100, le=100)
    level: int | None = Field(default=None, ge=0, le=100)
    mute: Literal["on", "off", "toggle"] | None = None

    @model_validator(mode="after")
    def _one_action(self) -> VolumeArgs:
        chosen = [self.delta != 0, self.level is not None, self.mute is not None]
        if sum(chosen) != 1:
            raise ValueError("give exactly one of delta, level, mute")
        return self


class SetVolume(Tool[VolumeArgs]):
    """Set, raise, lower or mute the system volume."""

    name = "set_volume"
    risk = Risk.LOCAL_ACTION
    Args = VolumeArgs

    def __init__(self, device: VolumeDevice | None = None) -> None:
        self._device: VolumeDevice = device or CoreAudioVolume()

    def run(self, args: VolumeArgs) -> ToolResult:
        try:
            with com_thread():
                if args.mute is not None:
                    muted = {"on": True, "off": False}.get(args.mute, not self._device.is_muted())
                    self._device.set_muted(muted)
                    return ToolResult.done("Muted." if muted else "Unmuted.")
                target = (
                    args.level
                    if args.level is not None
                    else self._device.get_percent() + args.delta
                )
                target = max(0, min(100, target))
                self._device.set_percent(target)
        except ToolError as exc:
            return ToolResult.failed(str(exc))
        return ToolResult.done(f"Volume {target} percent.")
