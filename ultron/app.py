"""Supervisor: owns every service and starts/stops them in order."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ultron.config import Settings
from ultron.errors import ServiceError
from ultron.events import EventBus, ShutdownRequested

if TYPE_CHECKING:
    from ultron.ui.server import UIServer

log = logging.getLogger(__name__)


@runtime_checkable
class Service(Protocol):
    name: str

    def start(self) -> None: ...

    def stop(self, timeout: float) -> None: ...


@dataclass(slots=True)
class StopReport:
    name: str
    ok: bool
    seconds: float
    error: str = ""


class Supervisor:
    """Starts services in the order added and stops them in reverse.

    ``stop()`` never raises: every service gets its chance to stop, and the returned
    reports say which ones failed or overran their timeout (a leak we must fix, not hide).
    """

    def __init__(self, bus: EventBus, stop_timeout: float = 5.0) -> None:
        self._bus = bus
        self._stop_timeout = stop_timeout
        self._services: list[Service] = []
        self._started: list[Service] = []
        self._lock = threading.Lock()
        self.stop_requested = threading.Event()
        self._unsubscribe = bus.subscribe(ShutdownRequested, self._on_shutdown)

    @property
    def services(self) -> tuple[Service, ...]:
        return tuple(self._services)

    @property
    def running(self) -> tuple[Service, ...]:
        return tuple(self._started)

    def add(self, service: Service) -> Service:
        if not isinstance(service, Service):
            raise TypeError(f"{service!r} does not implement Service")
        self._services.append(service)
        return service

    def start(self) -> None:
        with self._lock:
            for service in self._services:
                if service in self._started:
                    continue
                log.info("starting %s", service.name)
                try:
                    service.start()
                except Exception as exc:
                    log.exception("service %s failed to start", service.name)
                    self._stop_started()
                    raise ServiceError(f"{service.name} failed to start: {exc}") from exc
                self._started.append(service)

    def stop(self) -> list[StopReport]:
        with self._lock:
            return self._stop_started()

    def _stop_started(self) -> list[StopReport]:
        reports: list[StopReport] = []
        while self._started:
            service = self._started.pop()
            began = time.perf_counter()
            try:
                service.stop(self._stop_timeout)
                elapsed = time.perf_counter() - began
                ok = elapsed <= self._stop_timeout
                error = "" if ok else f"took {elapsed:.1f}s (limit {self._stop_timeout:.1f}s)"
            except Exception as exc:  # noqa: BLE001 - keep stopping the others
                elapsed = time.perf_counter() - began
                ok, error = False, f"{type(exc).__name__}: {exc}"
                log.exception("service %s failed to stop", service.name)
            level = logging.INFO if ok else logging.ERROR
            log.log(level, "stopped %s in %.2fs %s", service.name, elapsed, error)
            reports.append(StopReport(service.name, ok, elapsed, error))
        return reports

    def _on_shutdown(self, event: ShutdownRequested) -> None:
        log.info("shutdown requested: %s", event.reason or "no reason given")
        self.stop_requested.set()

    def close(self) -> None:
        self._unsubscribe()


def build(settings: Settings) -> tuple[EventBus, Supervisor, UIServer]:
    """Wire the Phase 1 services. Imported lazily so `--check` never touches Eel."""
    from ultron.core.assistant import Assistant
    from ultron.core.startup import StartupService
    from ultron.ui.server import UIServer
    from ultron.voice.audio_io import Microphone
    from ultron.voice.stt import Transcriber, build_stt
    from ultron.voice.tts import Speaker, build_tts

    bus = EventBus()
    supervisor = Supervisor(bus)
    speaker = Speaker(settings, bus, build_tts(settings))
    microphone = Microphone(settings, bus)
    supervisor.add(Assistant(settings, bus, speaker=speaker))
    supervisor.add(speaker)
    debug_dir = settings.paths.data_dir / "debug_audio" if settings.voice.save_segments else None
    supervisor.add(
        Transcriber(
            bus,
            build_stt(settings),
            min_confidence=settings.stt.min_confidence,
            debug_dir=debug_dir,
        )
    )
    supervisor.add(microphone)
    supervisor.add(StartupService(settings, bus))
    ui = UIServer(settings, bus, microphone=microphone)
    supervisor.add(ui)
    return bus, supervisor, ui


def run_app(settings: Settings) -> int:
    """Start everything, block on the UI, then stop everything. Returns a process exit code."""
    bus, supervisor, ui = build(settings)
    try:
        supervisor.start()
    except ServiceError as exc:
        log.error("%s", exc)
        return 1
    try:
        ui.serve_forever()
    except KeyboardInterrupt:
        log.info("interrupted from the console")
    finally:
        reports = supervisor.stop()
        supervisor.close()
        bus.clear()
    leaked = [report for report in reports if not report.ok]
    if leaked:
        log.error("services that did not stop cleanly: %s", ", ".join(r.name for r in leaked))
        return 1
    log.info("ULTRON stopped cleanly")
    return 0
