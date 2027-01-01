"""An offered step runs only after approval, and only from the allowlist."""

from pathlib import Path
from typing import Any

from ultron.agents.delegate import plan_step
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.router import route
from ultron.tools.base import ToolResult
from ultron.tools.delegate import ApproveTask, DeclineTask, OfferArgs, OfferTask, ToolBridge
from ultron.tools.registry import Registry


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


class _FakeTool:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[Any] = []

    def parse(self, raw: Any) -> Any:
        return raw

    def run(self, args: Any) -> ToolResult:
        self.calls.append(args)
        return ToolResult.done(f"{self.name} ran")


def test_a_coding_session_offers_pytest_without_running_it(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.note_episode(process="Code", project="Ultron 2.0", workflow="coding")
    result = OfferTask(store).run(OfferArgs(text="the tests failed"))
    assert result.ok
    assert "Run pytest" in result.message
    pending = store.pending_delegation()
    assert pending is not None
    assert pending[1] == "code_assist"
    assert pending[2]["action"] == "test"


def test_research_and_review_are_offers_and_a_write_is_not() -> None:
    research = plan_step("what is photosynthesis", None)
    assert research is not None and research.tool == "research_topic"
    assert research.args["query"] == "photosynthesis"
    review = plan_step("review ultron/app.py", None)
    assert review is not None and review.args["action"] == "review"
    assert plan_step("write the file app.py", None) is None


def test_approval_runs_the_offered_tool_once(tmp_path: Path) -> None:
    store = _store(tmp_path)
    fake = _FakeTool("code_assist")
    bridge = ToolBridge()
    bridge.bind(Registry([fake]))  # type: ignore[list-item]
    OfferTask(store).run(OfferArgs(text="the tests failed"))
    approve = ApproveTask(store, bridge)
    assert approve.risk_for(OfferArgs()).value == "consequential"
    assert "pytest" in approve.summary(OfferArgs()).lower()
    result = approve.run(OfferArgs())
    assert result.ok
    assert fake.calls == [{"action": "test", "path": "", "query": "the tests failed"}]
    assert store.pending_delegation() is None


def test_decline_and_an_empty_approval_do_nothing(tmp_path: Path) -> None:
    store = _store(tmp_path)
    bridge = ToolBridge()
    approve = ApproveTask(store, bridge)
    assert approve.risk_for(OfferArgs()).value == "safe"
    assert not approve.run(OfferArgs()).ok
    OfferTask(store).run(OfferArgs(text="the tests failed"))
    assert DeclineTask(store).run(OfferArgs()).ok
    assert store.pending_delegation() is None


def test_a_new_offer_replaces_the_open_one(tmp_path: Path) -> None:
    store = _store(tmp_path)
    OfferTask(store).run(OfferArgs(text="the tests failed"))
    OfferTask(store).run(OfferArgs(text="what is photosynthesis"))
    pending = store.pending_delegation()
    assert pending is not None and pending[1] == "research_topic"


def test_a_write_row_is_refused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    fake = _FakeTool("code_assist")
    bridge = ToolBridge()
    bridge.bind(Registry([fake]))  # type: ignore[list-item]
    store.offer_delegation(
        query="write it",
        tool="code_assist",
        args={"action": "write", "path": "app.py", "query": ""},
        summary="Write app.py?",
    )
    result = ApproveTask(store, bridge).run(OfferArgs())
    assert not result.ok
    assert fake.calls == []


def test_a_secret_in_the_offer_is_redacted(tmp_path: Path) -> None:
    store = _store(tmp_path)
    key = "sk-live-SECRETVALUE1"
    OfferTask(store).run(OfferArgs(text=f"the tests failed {key}"))
    blob = (tmp_path / "ultron.db").read_bytes()
    assert key.encode("ascii") not in blob


def test_direct_commands_still_win() -> None:
    assert route("run the tests", apps={}, sites={}).tool == "code_assist"  # type: ignore[union-attr]
    assert route("research photosynthesis", apps={}, sites={}).tool == "research_topic"  # type: ignore[union-attr]
    offered = route("delegate the failing tests", apps={}, sites={})
    assert offered is not None and offered.tool == "offer_task"
    assert route("go ahead", apps={}, sites={}).tool == "approve_task"  # type: ignore[union-attr]
    assert route("decline that", apps={}, sites={}).tool == "decline_task"  # type: ignore[union-attr]
    assert route("offer a fix", apps={}, sites={}).tool == "offer_task"  # type: ignore[union-attr]
