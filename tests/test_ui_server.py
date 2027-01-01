"""UIServer logic without starting Eel or opening a window."""

import base64
from pathlib import Path

from ultron.config import Settings
from ultron.events import (
    Activity,
    EventBus,
    PanelReport,
    Reply,
    ShutdownRequested,
    SpeakRequest,
    StateChanged,
)
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.rag.embed import HashEmbedder
from ultron.rag.index import DocumentIndex
from ultron.ui.server import UIServer


def _drain(server: UIServer) -> list[tuple[str, object]]:
    items = []
    while not server._outbox.empty():
        items.append(server._outbox.get_nowait())
    return items


def test_bus_events_are_queued_for_the_page(settings: Settings, bus: EventBus) -> None:
    server = UIServer(settings, bus)
    server.start()
    try:
        bus.publish(StateChanged(state="thinking", detail="x"))
        bus.publish(Reply(text="hello"))
        bus.publish(Activity(kind="router", message="m", status="skipped"))
    finally:
        server.stop(timeout=1.0)

    names = [name for name, _ in _drain(server)]
    assert names == ["on_state", "on_reply", "on_activity"]
    assert server.last_state == {"state": "thinking", "detail": "x"}
    assert list(server.recent_replies) == ["hello"]

    snapshot = server.snapshot()
    assert snapshot["state"]["state"] == "thinking"
    assert snapshot["activity"][0]["kind"] == "router"
    assert snapshot["system"]["ui_mode"] == "none"
    assert snapshot["report"] is None


def test_panel_report_is_queued_and_snapshotted(settings: Settings, bus: EventBus) -> None:
    server = UIServer(settings, bus)
    server.start()
    try:
        bus.publish(
            PanelReport(
                title="photosynthesis",
                body="Introduction\n\nPhotosynthesis feeds plants from light.",
                extra="Score: 6/10\nOne line verdict:\nSolid briefing.",
                score="6",
            )
        )
    finally:
        server.stop(timeout=1.0)

    names = [name for name, _ in _drain(server)]
    assert names == ["on_report"]
    snapshot = server.snapshot()
    assert snapshot["report"] is not None
    assert snapshot["report"]["title"] == "photosynthesis"
    assert "Photosynthesis feeds plants" in snapshot["report"]["body"]
    assert snapshot["report"]["score"] == "6"
    assert "Solid briefing" in snapshot["report"]["extra"]
    assert snapshot["report"]["nodes"] == []


def test_panel_report_opens_with_a_node_graph(settings: Settings, bus: EventBus) -> None:
    server = UIServer(settings, bus)
    server.start()
    try:
        bus.publish(
            PanelReport(
                title="photosynthesis",
                body="",
                kind="deep_research",
                nodes=(
                    {"name": "search", "status": "running", "detail": "photosynthesis"},
                    {"name": "read", "status": "pending", "detail": ""},
                ),
            )
        )
    finally:
        server.stop(timeout=1.0)

    payload = [item for name, item in _drain(server) if name == "on_report"][0]
    assert isinstance(payload, dict)
    assert payload["kind"] == "deep_research"
    assert payload["nodes"][0]["name"] == "search"
    assert payload["nodes"][0]["status"] == "running"
    assert server.snapshot()["report"]["nodes"][0]["status"] == "running"


def test_panel_html_has_the_research_graph() -> None:
    html = (Path(__file__).resolve().parents[1] / "ultron" / "ui" / "web" / "index.html").read_text(
        encoding="utf-8"
    )
    js = (Path(__file__).resolve().parents[1] / "ultron" / "ui" / "web" / "app.js").read_text(
        encoding="utf-8"
    )
    assert 'id="research-graph"' in html
    assert 'id="research-graph-nodes"' in html
    assert "renderGraph" in js
    assert "GRAPH_FLOW" in js


def test_snapshot_shows_a_mic_that_is_already_on(settings: Settings, bus: EventBus) -> None:
    class _Mic:
        listening = True

    server = UIServer(settings, bus, microphone=_Mic())  # type: ignore[arg-type]
    server.start()
    try:
        assert server.listening is True
        assert server.snapshot()["listening"] is True
    finally:
        server.stop(timeout=1.0)


def test_stop_unsubscribes(settings: Settings, bus: EventBus) -> None:
    server = UIServer(settings, bus)
    server.start()
    server.stop(timeout=1.0)
    bus.publish(Reply(text="after stop"))
    assert _drain(server) == []


def test_shutdown_pushes_stopping_once(settings: Settings, bus: EventBus, monkeypatch) -> None:
    import ultron.ui.server as module

    class FakeEel:
        spawned: list = []

        @staticmethod
        def spawn(fn, *args):
            FakeEel.spawned.append(fn)

    monkeypatch.setitem(__import__("sys").modules, "eel", FakeEel)
    server = UIServer(settings, bus)
    server.start()
    bus.publish(ShutdownRequested(reason="test"))
    bus.publish(ShutdownRequested(reason="again"))
    server.stop(timeout=1.0)

    pushes = _drain(server)
    assert pushes == [("on_state", {"state": "stopping", "detail": "test"})]
    assert FakeEel.spawned == [server._exit_soon]
    assert module.WEB_DIR.joinpath("index.html").is_file()


def test_snapshot_shows_the_workspace_queue_and_decisions(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    store = Store(Database(tmp_path / "ultron.db"))
    store.note_episode(process="Code", project="Ultron 2.0", workflow="coding")
    store.enqueue_notice(
        kind="long_session",
        marker="long_session:1",
        priority="P3",
        summary="A short break is optional.",
    )
    store.record_decision(
        query="the tests",
        summary="Run the tests.",
        evidence="coding",
        confidence="medium",
        action="suggest_code",
        priority="P2",
    )
    store.offer_delegation(
        query="the tests",
        tool="code_assist",
        args={"action": "test"},
        summary="Run pytest?",
    )
    store.pref_set("proactive_focus", "on")
    settings.voice.quiet_start = "22:00"
    settings.voice.quiet_end = "07:00"
    server = UIServer(settings, bus, store=store)
    board = server.snapshot()["board"]
    assert board["workspace"] == {
        "process": "Code",
        "project": "Ultron 2.0",
        "workflow": "coding",
    }
    assert board["notices"] == [{"priority": "P3", "summary": "A short break is optional."}]
    assert board["decisions"][0]["action"] == "suggest_code"
    assert board["offer"] == "Run pytest?"
    assert board["focus"] is True
    assert board["quiet"] == "22:00-07:00"
    assert store.deliver_notices() == ["A short break is optional."]
    store.pref_set("quiet_hours", "off")
    assert server.snapshot()["board"]["quiet"] == "off"


def test_upload_document_indexes_and_lists(
    settings: Settings, bus: EventBus, tmp_path: Path
) -> None:
    dest = tmp_path / "uploads"
    settings.rag.documents_dir = dest
    db = Database(tmp_path / "ultron.db")
    store = Store(db)
    index = DocumentIndex(db, HashEmbedder())
    spoken: list[str] = []
    bus.subscribe(SpeakRequest, lambda e: spoken.append(e.text))
    server = UIServer(settings, bus, store=store, documents=index)
    server.start()
    try:
        payload = base64.b64encode(b"The workshop coolant is argon gas only.\n").decode("ascii")
        result = server.upload_document(r"..\\notes.md", payload)
        assert result["ok"] is True
        assert result["name"] == "notes.md"
        assert result["passages"] >= 1
        assert "Indexed notes.md" in result["message"]
        assert "ask me about it" in result["message"]
        assert (dest / "notes.md").is_file()
        data = server.get_data()
        assert data["summary"]["documents"] == 1
        assert data["documents"][0]["name"] == "notes.md"
        assert data["documents"][0]["chunks"] >= 1
        hits = index.search("workshop coolant")
        assert hits and "argon" in hits[0].text.lower()
        names = [name for name, _ in _drain(server)]
        assert "on_reply" in names and "on_activity" in names
        assert spoken and "notes.md" in spoken[0]
        refused = server.upload_document("virus.exe", base64.b64encode(b"MZ").decode("ascii"))
        assert refused["ok"] is False
        assert "exe" in refused["error"].lower() or "cannot" in refused["error"].lower()
    finally:
        server.stop(timeout=1.0)
