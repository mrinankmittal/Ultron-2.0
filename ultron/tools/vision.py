"""Turn the camera on or off, or describe one frame."""

from __future__ import annotations

import logging
from collections.abc import Callable

from ultron.errors import ServiceError
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult
from ultron.vision.camera import CameraService

log = logging.getLogger(__name__)


class EmptyArgs(ToolArgs):
    pass


class CameraOn(Tool[EmptyArgs]):
    """Open the camera and keep it open until told otherwise."""

    name = "camera_on"
    risk = Risk.LOCAL_ACTION
    Args = EmptyArgs

    def __init__(self, camera: CameraService) -> None:
        self._camera = camera

    def run(self, args: EmptyArgs) -> ToolResult:
        try:
            self._camera.enable(reason="command")
        except ServiceError as exc:
            return ToolResult.failed(str(exc))
        return ToolResult.done("Camera is on.")


class CameraOff(Tool[EmptyArgs]):
    """Release the camera."""

    name = "camera_off"
    risk = Risk.LOCAL_ACTION
    Args = EmptyArgs

    def __init__(self, camera: CameraService) -> None:
        self._camera = camera

    def run(self, args: EmptyArgs) -> ToolResult:
        self._camera.disable(reason="command", force=True)
        return ToolResult.done("Camera is off.")


class DescribeScene(Tool[EmptyArgs]):
    """Capture one frame. Uses a local VLM when one is pulled; otherwise says so."""

    name = "describe_scene"
    risk = Risk.LOCAL_ACTION
    timeout_s = 90.0
    Args = EmptyArgs

    def __init__(
        self,
        camera: CameraService,
        *,
        host: str,
        model: str,
        describe: Callable[[bytes, str, str], str] | None = None,
    ) -> None:
        self._camera = camera
        self._host = host
        self._model = model
        self._describe = describe or _ollama_describe

    def run(self, args: EmptyArgs) -> ToolResult:
        held = self._camera.on
        try:
            if not held:
                self._camera.enable(reason="one shot")
            frame = self._camera.capture()
        except ServiceError as exc:
            if not held:
                self._camera.disable(reason="one shot")
            return ToolResult.failed(str(exc))
        if not held:
            self._camera.disable(reason="one shot")
        try:
            text = self._describe(frame, self._model, self._host)
        except Exception as exc:  # noqa: BLE001 - VLM missing is a spoken failure
            log.info("vision model unavailable: %s", exc)
            return ToolResult.failed(
                f"I captured a frame but {self._model} is not ready. Run: ollama pull {self._model}"
            )
        text = " ".join(text.split())
        if not text:
            return ToolResult.failed("The vision model returned nothing.")
        return ToolResult.done(text)


def _model_present(client: object, model: str) -> bool:
    listing = getattr(client, "list", lambda: None)()
    models = getattr(listing, "models", None) or []
    names: list[str] = []
    for item in models:
        name = getattr(item, "model", None)
        if name is None and isinstance(item, dict):
            name = item.get("model") or item.get("name")
        if name:
            names.append(str(name))
    return any(
        have == model
        or have == f"{model}:latest"
        or (":" not in model and have.startswith(model + ":"))
        for have in names
    )


def _ollama_describe(jpeg: bytes, model: str, host: str) -> str:
    import ollama

    client = ollama.Client(host=host, timeout=90)
    if not _model_present(client, model):
        raise RuntimeError(f"{model} is not pulled")
    response = client.chat(
        model=model,
        messages=[
            {
                "role": "user",
                "content": "What do you see?",
                "images": [jpeg],
            }
        ],
    )
    message = getattr(response, "message", None) or response.get("message")
    if isinstance(message, dict):
        text = str(message.get("content") or "")
    else:
        text = str(getattr(message, "content", "") or "")
    if text.strip():
        return text
    generated = client.generate(model=model, prompt="What do you see?", images=[jpeg])
    return str(getattr(generated, "response", "") or "")
