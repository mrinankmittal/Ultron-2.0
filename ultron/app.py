"""Supervisor: owns every service and starts/stops them in order."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ultron.config import Settings
from ultron.errors import ServiceError
from ultron.events import Activity, EventBus, ListenRequested, PanelReport, ShutdownRequested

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
    """Wire every service. Imported lazily so `--check` never touches Eel or Playwright."""
    from ultron.context.watch import WorkspaceWatch
    from ultron.core.assistant import Assistant
    from ultron.core.battery import BatteryWatch
    from ultron.core.startup import StartupService
    from ultron.llm.factory import build_provider
    from ultron.llm.orchestrator import Orchestrator
    from ultron.memory.audit import AuditLog
    from ultron.memory.db import Database
    from ultron.memory.scheduler import Scheduler
    from ultron.memory.store import Store
    from ultron.proactive.watch import ProactiveWatch
    from ultron.rag.embed import build_embedder
    from ultron.rag.index import DocumentIndex
    from ultron.tools.browser import BrowserSession
    from ultron.tools.factory import build_registry
    from ultron.ui.server import UIServer
    from ultron.vision.camera import CameraService
    from ultron.vision.gestures import GestureService
    from ultron.voice.audio_io import Microphone
    from ultron.voice.quiet import speech_allowed
    from ultron.voice.stt import Transcriber, build_stt
    from ultron.voice.tts import Speaker, build_tts

    bus = EventBus()
    supervisor = Supervisor(bus)
    speaker = Speaker(settings, bus, build_tts(settings))
    microphone = Microphone(settings, bus)
    browser = BrowserSession(
        settings.paths.data_dir / "browser", headless=settings.tools.browser_headless
    )
    database = Database(settings.paths.db_path)
    store = Store(database)
    documents = DocumentIndex(
        database,
        build_embedder(settings.rag.embedder),
        chunk_chars=settings.rag.chunk_chars,
        chunk_overlap=settings.rag.chunk_overlap,
        top_k=settings.rag.top_k,
        min_score=settings.rag.min_score,
    )
    settings.rag.resolved_dir(settings.paths).mkdir(parents=True, exist_ok=True)
    scheduler = Scheduler(store, bus)
    camera = CameraService(settings, bus)
    gestures = GestureService(settings, bus, camera)

    def request_listen(on: bool) -> None:
        bus.publish(ListenRequested(on=on, reason="command"))

    research_title = ""
    research_stages: list[str] = []

    def research_stage(name: str, status: str, detail: str) -> None:
        from ultron.research.nodes import research_graph_snapshot

        nonlocal research_title, research_stages
        if name == "search" and status == "running":
            research_title = detail
            research_stages = []
        if status == "ok" and name not in research_stages:
            research_stages.append(name)
        bus.publish(
            Activity(kind="deep_research", message=f"{name}: {detail}"[:800], status=status)
        )
        bus.publish(
            PanelReport(
                title=research_title or "Deep research",
                body=f"{name}: {detail}"[:400],
                kind="deep_research",
                nodes=research_graph_snapshot(
                    research_stages, current=name, status=status, detail=detail
                ),
            )
        )

    def research_report(state: object) -> None:
        from ultron.research.analysts import format_analysts
        from ultron.research.nodes import research_graph_snapshot
        from ultron.research.pipeline import PipelineState, parse_score

        if not isinstance(state, PipelineState):
            return
        extras: list[str] = []
        if state.analysts:
            extras.append("Analysts\n" + format_analysts(state.analysts))
        if state.feedback:
            extras.append(state.feedback)
        stages = list(state.stages)
        if "finalize" not in stages:
            stages.append("finalize")

        bus.publish(
            PanelReport(
                title=state.topic,
                body=state.report,
                extra="\n\n".join(extras),
                kind="deep_research",
                score=parse_score(state.feedback),
                nodes=research_graph_snapshot(
                    stages,
                    current="finalize",
                    status="ok" if state.ok else "failed",
                ),
            )
        )

    def media_stage(name: str, status: str, detail: str) -> None:
        bus.publish(Activity(kind="media_intel", message=f"{name}: {detail}"[:800], status=status))

    travel_title = ""
    travel_stages: list[str] = []

    def travel_stage(name: str, status: str, detail: str) -> None:
        from ultron.travel.nodes import travel_graph_snapshot

        nonlocal travel_title, travel_stages
        if name == "guard" and status == "ok":
            travel_title = "Trip briefing"
            travel_stages = []
        if status == "ok" and name not in travel_stages:
            travel_stages.append(name)
        bus.publish(Activity(kind="plan_trip", message=f"{name}: {detail}"[:800], status=status))
        bus.publish(
            PanelReport(
                title=travel_title or "Trip briefing",
                body=f"{name}: {detail}"[:400],
                kind="plan_trip",
                nodes=travel_graph_snapshot(
                    travel_stages, current=name, status=status, detail=detail
                ),
            )
        )

    def travel_report(state: object) -> None:
        from ultron.travel.nodes import travel_graph_snapshot
        from ultron.travel.pipeline import TravelState

        if not isinstance(state, TravelState):
            return
        extras: list[str] = []
        if state.selected:
            extras.append("Specialists\n" + ", ".join(state.selected))
        if state.approved is False:
            extras.append("Left as a draft. Nothing was booked.")
        stages = list(state.stages)
        if "finalize" not in stages:
            stages.append("finalize")
        bus.publish(
            PanelReport(
                title=state.destination or "Trip briefing",
                body=state.report,
                extra="\n\n".join(extras),
                kind="plan_trip",
                nodes=travel_graph_snapshot(
                    stages,
                    current="finalize",
                    status="ok" if state.ok else "failed",
                ),
            )
        )

    def code_report(title: str, body: str) -> None:
        bus.publish(PanelReport(title=title, body=body, kind="code_assist"))

    def media_report(state: object) -> None:
        from ultron.media_intel.pipeline import MediaState

        if not isinstance(state, MediaState):
            return
        extras = []
        if state.action_items:
            extras.append(f"Action items\n{state.action_items}")
        if state.decisions:
            extras.append(f"Key decisions\n{state.decisions}")
        if state.questions:
            extras.append(f"Open questions\n{state.questions}")
        bus.publish(
            PanelReport(
                title=state.title or "Meeting notes",
                body=state.report,
                extra="\n\n".join(extras),
                kind="media_intel",
            )
        )

    stt = build_stt(settings)
    debug_dir = settings.paths.data_dir / "debug_audio" if settings.voice.save_segments else None
    transcriber = Transcriber(
        bus,
        stt,
        min_confidence=settings.stt.min_confidence,
        debug_dir=debug_dir,
    )

    def transcribe_media(path: object, language: str = "english") -> str:
        import os
        from pathlib import Path

        from ultron.media_intel.transcribe import transcribe_media as run_stt

        key = settings.media_intel.sarvam_api_key.get_secret_value() or os.environ.get(
            "SARVAM_API_KEY", ""
        )
        return run_stt(
            Path(str(path)),
            provider=stt,
            ready=transcriber.ready,
            language=language,
            sarvam_key=key,
            chunk_s=settings.media_intel.chunk_s,
        )

    provider = build_provider(settings)

    def complete(system: str, user: str, timeout_s: float | None = None) -> str:
        from ultron.errors import ProviderError

        if provider is None:
            raise ProviderError("the language-model extra is not installed")
        wait = timeout_s if timeout_s is not None else max(settings.llm.timeout_s, 60.0)
        response = provider.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            [],
            wait,
        )
        text = (response.text or "").strip()
        if not text:
            raise ProviderError("The model gave me nothing to say.")
        return text

    def research_complete(system: str, user: str) -> str:
        wait = max(settings.llm.timeout_s, settings.research.complete_timeout_s)
        return complete(system, user, wait)

    registry = build_registry(
        settings,
        browser,
        store=store,
        on_reminder=scheduler.kick,
        documents=documents,
        camera=camera,
        speaker=speaker,
        on_listen=request_listen,
        complete=complete if provider is not None else None,
        research_complete=research_complete if provider is not None else None,
        on_research_stage=research_stage,
        on_research_report=research_report,
        transcribe_media=transcribe_media,
        on_media_stage=media_stage,
        on_media_report=media_report,
        on_travel_stage=travel_stage,
        on_travel_report=travel_report,
        on_code_report=code_report,
    )
    orchestrator = Orchestrator(settings, bus, provider, registry) if provider is not None else None
    # The browser is added before the assistant so it is stopped after it: a tool call
    # in flight finishes (or times out) before its browser goes away. The orchestrator
    # sits in front of the assistant for the same reason. The scheduler is added before
    # the assistant so stop is assistant then scheduler.
    supervisor.add(browser)
    if orchestrator is not None:
        supervisor.add(orchestrator)
    supervisor.add(scheduler)
    supervisor.add(camera)
    supervisor.add(gestures)
    supervisor.add(
        Assistant(
            settings,
            bus,
            speaker=speaker,
            registry=registry,
            audit=AuditLog(database),
            orchestrator=orchestrator,
            store=store,
            documents=documents,
        )
    )
    supervisor.add(speaker)
    supervisor.add(transcriber)
    supervisor.add(microphone)
    supervisor.add(StartupService(settings, bus))
    supervisor.add(
        BatteryWatch(
            bus,
            threshold=settings.tools.battery_alert_percent,
            interval_s=settings.tools.battery_poll_s,
        )
    )
    supervisor.add(
        WorkspaceWatch(
            bus,
            store,
            enabled=settings.context.enabled,
            sample_s=settings.context.sample_s,
            keep=settings.context.keep,
            blocked=settings.context.blocked,
        )
    )
    supervisor.add(
        ProactiveWatch(
            bus,
            store,
            enabled=settings.proactive.enabled,
            speak=settings.proactive.speak,
            sample_s=settings.proactive.sample_s,
            long_session_min=settings.proactive.long_session_min,
            switch_window_min=settings.proactive.switch_window_min,
            switch_count=settings.proactive.switch_count,
            allow_speech=lambda: speech_allowed(store, settings),
        )
    )
    ui = UIServer(
        settings,
        bus,
        microphone=microphone,
        store=store,
        documents=documents,
        camera=camera,
    )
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
        # After every subscriber is up. Opening the mic in Microphone.start()
        # happened before the panel subscribed, so the button stayed "Mic off".
        if settings.voice.auto_listen:
            bus.publish(ListenRequested(on=True, reason="auto_listen"))
        ui.serve_forever()
    except KeyboardInterrupt:
        log.info("interrupted from the console")
    finally:
        reports = supervisor.stop()
        supervisor.close()
        bus.clear()
    from ultron.core.lifecycle import cycle_is_clean, leftover_workers

    leftover = leftover_workers()
    leaked = [report for report in reports if not report.ok]
    ok, detail = cycle_is_clean(leftover=leftover, reports=reports)
    if leftover:
        log.error("leftover worker threads after stop: %s", ", ".join(leftover))
    if leaked:
        log.error("services that did not stop cleanly: %s", ", ".join(r.name for r in leaked))
    if not ok:
        log.error("shutdown was not clean: %s", detail)
        return 1
    log.info("ULTRON stopped cleanly")
    return 0
