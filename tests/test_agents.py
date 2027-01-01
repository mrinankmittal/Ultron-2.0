"""The consult supervisor recommends one step and does not carry it out."""

from pathlib import Path

from ultron.agents.supervisor import consult
from ultron.memory.db import Database
from ultron.memory.store import Store
from ultron.router import route


def _store(tmp_path: Path) -> Store:
    return Store(Database(tmp_path / "ultron.db"))


def test_a_stored_fact_is_the_answer(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.add_fact("the desk is by the window")
    decision = consult(store, "where is the desk")
    assert decision.action == "answer_from_memory"
    assert "desk" in decision.summary
    assert store.latest_decision() is not None
    assert store.latest_decision()[0] == "answer_from_memory"  # type: ignore[index]


def test_a_coding_failure_is_only_a_suggestion(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.note_episode(process="Code", project="Ultron 2.0", workflow="coding")
    decision = consult(store, "the tests failed")
    assert decision.action == "suggest_code"
    assert "not changed any files" in decision.summary
    assert decision.priority == "P2"


def test_an_unknown_explanation_is_not_looked_up(tmp_path: Path) -> None:
    store = _store(tmp_path)
    decision = consult(store, "what is photosynthesis")
    assert decision.action == "suggest_research"
    assert "have not opened a search" in decision.summary


def test_a_reply_is_not_sent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    decision = consult(store, "a reply to the email")
    assert decision.action == "draft_only"
    assert "will not send" in decision.summary


def test_a_secret_in_the_question_is_redacted(tmp_path: Path) -> None:
    store = _store(tmp_path)
    key = "sk-live-SECRETVALUE1"
    consult(store, f"what is {key}")
    blob = (tmp_path / "ultron.db").read_bytes()
    assert key.encode("ascii") not in blob


def test_direct_commands_still_win() -> None:
    assert route("think about the tests", apps={}, sites={}).tool == "consult"  # type: ignore[union-attr]
    assert route("research photosynthesis", apps={}, sites={}).tool == "research_topic"  # type: ignore[union-attr]
    send = route("send a message to mummy hello", apps={}, sites={})
    assert send is not None and send.tool == "send_whatsapp"
