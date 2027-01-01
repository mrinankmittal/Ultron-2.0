"""Runs tool calls on one worker thread with a deadline.

A call that overruns is reported as failed and left to finish on its own; the
assistant never blocks forever on COM, WMI, or a wedged subprocess.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from ultron.errors import ServiceError
from ultron.integrations.windows import com_thread
from ultron.tools.base import ToolResult

log = logging.getLogger(__name__)


@dataclass(slots=True)
class _Job:
    fn: Callable[[], ToolResult]
    done: threading.Event = field(default_factory=threading.Event)
    result: ToolResult | None = None
    error: BaseException | None = None


class ToolRunner:
    name = "tools"

    def __init__(self) -> None:
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="tools", daemon=True)
        self._thread.start()

    def stop(self, timeout: float) -> None:
        if self._thread is None:
            return
        self._jobs.put(None)
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise ServiceError("tool runner did not stop in time (a tool call is stuck)")
        self._thread = None

    def call(self, fn: Callable[[], ToolResult], timeout: float) -> ToolResult:
        if self._thread is None:
            raise ServiceError("tool runner is not started")
        job = _Job(fn)
        self._jobs.put(job)
        if not job.done.wait(timeout):
            log.error("tool call exceeded %.1fs; no longer waiting for it", timeout)
            return ToolResult.failed("That took too long, so I stopped waiting.")
        if job.error is not None:
            log.error("tool call raised %s: %s", type(job.error).__name__, job.error)
            return ToolResult.failed(f"That failed: {job.error}")
        assert job.result is not None
        return job.result

    def _loop(self) -> None:
        with com_thread():
            while True:
                job = self._jobs.get()
                if job is None:
                    return
                try:
                    job.result = job.fn()
                except Exception as exc:  # noqa: BLE001 - reported to the caller above
                    log.exception("tool crashed")
                    job.error = exc
                finally:
                    job.done.set()
