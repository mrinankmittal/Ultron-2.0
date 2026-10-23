"""UIServer logic without starting Eel or opening a window."""

from ultron.config import Settings
from ultron.events import Activity, EventBus, Reply, ShutdownRequested, StateChanged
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
