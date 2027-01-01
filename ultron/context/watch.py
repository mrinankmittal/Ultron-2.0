"""Sample the foreground window and store a change. Off unless context is enabled.

The sampler is injected so tests never touch the real desktop. The live sampler
reads the process name and window title only.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence

from ultron.context.snapshot import WorkspaceView, describe
from ultron.errors import ServiceError
from ultron.events import Activity, EventBus
from ultron.integrations.windows import foreground_process_and_title
from ultron.memory.store import Store

log = logging.getLogger(__name__)

Sample = Callable[[], tuple[str, str]]


class WorkspaceWatch:
    name = "workspace"

    def __init__(
        self,
        bus: EventBus,
        store: Store,
        *,
        enabled: bool = False,
        sample_s: float = 5.0,
        keep: int = 400,
        blocked: Sequence[str] = (),
        reader: Sample | None = None,
    ) -> None:
        self._bus = bus
        self._store = store
        self._enabled = enabled
        self._interval = sample_s
        self._keep = keep
        self._blocked = tuple(blocked)
        self._read = reader if reader is not None else foreground_process_and_title
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last: WorkspaceView | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        if not self._enabled:
            log.info("workspace watch is off")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="workspace", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        self._stop.set()
        if self._thread is None:
            return
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise ServiceError("workspace watch did not stop in time")
        self._thread = None

    def check_once(self) -> WorkspaceView | None:
        """Read one sample. Write a row only when the workspace changed."""
        if not self._enabled:
            return None
        try:
            process, title = self._read()
        except Exception:  # noqa: BLE001 - keep sampling; log the cause
            log.exception("workspace read failed")
            return None
        view = describe(process, title, self._blocked)
        if view is None or view == self._last:
            return None
        self._last = view
        self._store.record_workspace(
            process=view.process,
            title=view.title,
            project=view.project,
            workflow=view.workflow,
            keep=self._keep,
        )
        self._store.note_episode(
            process=view.process,
            project=view.project,
            workflow=view.workflow,
        )
        self._bus.publish(Activity(kind="workspace", message=_notice(view), status="ok"))
        log.info("workspace %s %s", view.process, view.workflow)
        return view

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check_once()
            self._stop.wait(self._interval)


def _notice(view: WorkspaceView) -> str:
    if view.private:
        return f"Workspace is {view.process}. The window title was left out."
    if view.project:
        return f"Workspace is {view.process}, {view.project} ({view.workflow})."
    return f"Workspace is {view.process} ({view.workflow})."
