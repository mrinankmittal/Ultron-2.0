"""A short, typed consultation. It reads memory and recommends a next step.

It does not run research, edit files, or send messages. The spoken result is a
decision summary with the evidence, not a hidden chain of thought.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ultron.memory.audit import redact_text
from ultron.memory.store import Store

_CODING = re.compile(r"\b(error|bug|fail|failed|failure|test|tests|exception|traceback)\b", re.I)
_RESEARCH = re.compile(r"\b(what is|who is|explain|how does|why does|look up)\b", re.I)
_DRAFT = re.compile(r"\b(reply|email|message|whatsapp)\b", re.I)


@dataclass(frozen=True, slots=True)
class AgentNote:
    agent: str
    claim: str
    evidence: str
    confidence: str


@dataclass(frozen=True, slots=True)
class Consultation:
    summary: str
    evidence: str
    confidence: str
    action: str
    priority: str
    notes: tuple[AgentNote, ...]


def consult(store: Store, query: str) -> Consultation:
    """Gather notes, choose one action, and store the decision."""
    text = " ".join(query.split())
    notes = (
        _context_note(store),
        _memory_note(store, text),
        _coding_note(store, text),
        _research_note(text),
        _draft_note(text),
    )
    decision = _choose(notes, text)
    store.record_decision(
        query=redact_text(text)[:300],
        summary=redact_text(decision.summary)[:500],
        evidence=decision.evidence[:500],
        confidence=decision.confidence,
        action=decision.action,
        priority=decision.priority,
    )
    return decision


def _context_note(store: Store) -> AgentNote:
    claim = store.session_speech().rstrip(".")
    if claim.startswith("I do not have a workspace"):
        return AgentNote("context", claim, "context watch has no session", "low")
    return AgentNote("context", claim, "current workspace session", "medium")


_SKIP_WORDS = {"what", "when", "where", "this", "that", "with", "from", "about", "have", "does"}


def _memory_note(store: Store, query: str) -> AgentNote:
    claim = _recall_any(store, query)
    if claim.startswith("I have nothing stored"):
        return AgentNote("memory", claim, "no fact, procedure, or episode matched", "low")
    return AgentNote("memory", claim, "stored memory matched the request", "high")


def _recall_any(store: Store, query: str) -> str:
    claim = store.recall_speech(query)
    if not claim.startswith("I have nothing stored"):
        return claim
    words = [
        word
        for word in re.findall(r"[a-z0-9]+", query.lower())
        if len(word) >= 4 and word not in _SKIP_WORDS
    ]
    for word in words:
        claim = store.recall_speech(word)
        if not claim.startswith("I have nothing stored"):
            return claim
    return store.recall_speech(query)


def _coding_note(store: Store, query: str) -> AgentNote:
    current = store.session()
    workflow = current[2] if current else ""
    if workflow == "coding" and _CODING.search(query):
        return AgentNote(
            "coding",
            "A code check may help.",
            "workspace is coding and the request mentions a failure",
            "medium",
        )
    return AgentNote("coding", "No code change.", "no coding failure was described", "low")


def _research_note(query: str) -> AgentNote:
    if _RESEARCH.search(query):
        return AgentNote(
            "research",
            "A source lookup may help.",
            "the request asks for an explanation",
            "medium",
        )
    return AgentNote(
        "research",
        "No lookup requested.",
        "the request is not a research question",
        "low",
    )


def _draft_note(query: str) -> AgentNote:
    if _DRAFT.search(query):
        return AgentNote(
            "communication",
            "A draft can be prepared. Nothing will be sent.",
            "the request mentions a reply or a message",
            "medium",
        )
    return AgentNote("communication", "No message to draft.", "no reply was requested", "low")


def _choose(notes: tuple[AgentNote, ...], query: str) -> Consultation:
    by_name = {note.agent: note for note in notes}
    evidence = "; ".join(f"{note.agent}: {note.evidence}" for note in notes)
    draft = by_name["communication"]
    memory = by_name["memory"]
    coding = by_name["coding"]
    research = by_name["research"]
    context = by_name["context"]
    if draft.confidence != "low":
        return _decision(
            "I can draft a reply if you tell me the words. I will not send it.",
            evidence,
            "medium",
            "draft_only",
            "P2",
            notes,
        )
    if memory.confidence == "high":
        return _decision(memory.claim, evidence, "high", "answer_from_memory", "P3", notes)
    if coding.confidence != "low":
        project = context.claim if context.confidence != "low" else "this project"
        return _decision(
            f"You are in {project}. Ask me to review the file or run the tests. "
            "I have not changed any files.",
            evidence,
            "medium",
            "suggest_code",
            "P2",
            notes,
        )
    if research.confidence != "low":
        return _decision(
            f"I do not have a stored fact for {query}. Ask me to research it. "
            "I have not opened a search.",
            evidence,
            "medium",
            "suggest_research",
            "P3",
            notes,
        )
    if context.confidence != "low":
        return _decision(
            f"{context.claim}. That is the current workspace. I have not taken an action.",
            evidence,
            "medium",
            "answer_from_context",
            "P3",
            notes,
        )
    return _decision(
        "I do not have enough local context to choose an action.",
        evidence,
        "low",
        "insufficient",
        "P4",
        notes,
    )


def _decision(
    summary: str,
    evidence: str,
    confidence: str,
    action: str,
    priority: str,
    notes: tuple[AgentNote, ...],
) -> Consultation:
    return Consultation(summary, evidence, confidence, action, priority, notes)
