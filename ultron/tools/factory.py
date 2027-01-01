"""Build the registry with the real Windows backends. Tests build their own with fakes."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ultron.config import Settings
from ultron.media_intel.pipeline import MeetingSession
from ultron.memory.store import Store
from ultron.rag.index import DocumentIndex
from ultron.tools.apps import OpenApplication
from ultron.tools.base import Tool
from ultron.tools.brightness import SetBrightness
from ultron.tools.browser import BrowserExtract, BrowserNavigate, BrowserSession
from ultron.tools.clock import LocalTime
from ultron.tools.coding import CodeAssist
from ultron.tools.delegate import ToolBridge, delegation_tools
from ultron.tools.documents import document_tools
from ultron.tools.listen import StartListening, StopListening
from ultron.tools.media import MediaControl
from ultron.tools.media_intel import AnalyzeMedia, AskMeeting
from ultron.tools.news import GetNews
from ultron.tools.notes import memory_tools
from ultron.tools.power import PowerAction
from ultron.tools.registry import Registry
from ultron.tools.research import DeepResearch, ResearchTopic
from ultron.tools.system import SystemStatus
from ultron.tools.travel import PlanTrip
from ultron.tools.vision import CameraOff, CameraOn, DescribeScene
from ultron.tools.voices import ListVoices, SetVoice
from ultron.tools.volume import SetVolume
from ultron.tools.water import water_tools
from ultron.tools.weather import GetWeather
from ultron.tools.web import OpenWebsite, PlayMedia, SearchWeb
from ultron.tools.whatsapp import CallWhatsApp, SendWhatsApp
from ultron.vision.camera import CameraService

if TYPE_CHECKING:
    from ultron.voice.tts import Speaker


def build_registry(
    settings: Settings,
    browser: BrowserSession,
    store: Store | None = None,
    on_reminder: Callable[[], None] | None = None,
    documents: DocumentIndex | None = None,
    camera: CameraService | None = None,
    speaker: Speaker | None = None,
    on_listen: Callable[[bool], None] | None = None,
    complete: Callable[[str, str], str] | None = None,
    research_complete: Callable[[str, str], str] | None = None,
    on_research_stage: Callable[[str, str, str], None] | None = None,
    on_research_report: Callable[..., None] | None = None,
    transcribe_media: Callable[..., str] | None = None,
    on_media_stage: Callable[[str, str, str], None] | None = None,
    on_media_report: Callable[..., None] | None = None,
    on_travel_stage: Callable[[str, str, str], None] | None = None,
    on_travel_report: Callable[..., None] | None = None,
    ask_travel_confirm: Callable[[str], bool] | None = None,
    on_code_report: Callable[[str, str], None] | None = None,
    meeting_session: MeetingSession | None = None,
) -> Registry:
    session = meeting_session if meeting_session is not None else MeetingSession()
    tools: list[Tool[Any]] = [
        OpenApplication(settings.app_allowlist),
        OpenWebsite(settings.site_catalogue),
        SearchWeb(sites=settings.site_catalogue, apps=settings.app_allowlist),
        PlayMedia(session=browser),
        MediaControl(settings.tools.player_titles),
        SystemStatus(),
        LocalTime(),
        GetWeather(home_place=settings.tools.home_place),
        GetNews(),
        ResearchTopic(),
        DeepResearch(
            complete=research_complete or complete,
            store=store,
            include_rss=settings.research.include_rss,
            max_sources=settings.research.max_sources,
            max_analysts=settings.research.max_analysts,
            use_langgraph=settings.research.use_langgraph,
            langsmith=settings.research.langsmith,
            langsmith_api_key=settings.research.langsmith_api_key.get_secret_value(),
            langsmith_project=settings.research.langsmith_project,
            on_stage=on_research_stage,
            on_report=on_research_report,
        ),
        *([_coding_tool(settings, complete, on_code_report)] if settings.coding.enabled else []),
        *(
            [
                PlanTrip(
                    complete=complete if settings.travel.llm_draft else None,
                    store=store,
                    ask_confirm=ask_travel_confirm,
                    tavily_api_key=settings.travel.tavily_api_key.get_secret_value(),
                    aviationstack_api_key=settings.travel.aviationstack_api_key.get_secret_value(),
                    origin=settings.tools.home_place.strip() or "Delhi",
                    max_days=settings.travel.max_days,
                    on_stage=on_travel_stage,
                    on_report=on_travel_report,
                )
            ]
            if settings.travel.enabled
            else []
        ),
        AnalyzeMedia(
            work_dir=settings.media_intel.resolved_work_dir(settings.paths),
            documents_dir=settings.rag.resolved_dir(settings.paths),
            transcribe=transcribe_media,
            complete=complete,
            documents=documents,
            store=store,
            session=session,
            max_seconds=settings.media_intel.max_seconds,
            prefer_captions=settings.media_intel.prefer_captions,
            on_stage=on_media_stage,
            on_report=on_media_report,
        ),
        SendWhatsApp(
            contacts=settings.whatsapp_book,
            settle_s=settings.tools.whatsapp_send_delay_s,
        ),
        CallWhatsApp(
            contacts=settings.whatsapp_book,
            settle_s=settings.tools.whatsapp_send_delay_s,
        ),
        ListVoices(),
        SetVoice(apply=speaker.set_voice if speaker is not None else None),
        *([StartListening(on_listen), StopListening(on_listen)] if on_listen is not None else []),
        SetVolume(),
        SetBrightness(),
        BrowserNavigate(browser),
        BrowserExtract(browser),
        PowerAction(delay_s=settings.tools.power_delay_s),
    ]
    if camera is not None:
        tools.extend(
            [
                CameraOn(camera),
                CameraOff(camera),
                DescribeScene(
                    camera,
                    host=settings.llm.host,
                    model=settings.vision.vlm_model,
                ),
            ]
        )
    bridge = ToolBridge()
    if store is not None:
        tools.extend(memory_tools(store, on_reminder=on_reminder))
        tools.extend(delegation_tools(store, bridge))
        if settings.water.enabled:
            tools.extend(water_tools(store, settings.water, complete=complete))
    if documents is not None:
        tools.extend(
            document_tools(
                documents,
                settings.rag.resolved_dir(settings.paths),
                max_bytes=settings.rag.max_upload_bytes,
            )
        )
        tools.append(AskMeeting(documents, session))
    registry = Registry(tools)
    bridge.bind(registry)
    return registry


def _coding_tool(
    settings: Settings,
    complete: Callable[[str, str], str] | None,
    on_report: Callable[[str, str], None] | None,
) -> CodeAssist:
    from ultron.core.packaging import project_root
    from ultron.errors import ConfigError

    workspace = settings.paths.code_dir
    roots: list[Path] = [workspace]
    if settings.coding.allow_project_read:
        try:
            roots.insert(0, project_root())
        except ConfigError:
            pass
    return CodeAssist(
        workspace=workspace,
        roots=roots,
        complete=complete,
        on_report=on_report,
        max_bytes=settings.coding.max_file_bytes,
        test_timeout_s=settings.coding.test_timeout_s,
    )
