"""Typed access to the Phase 5 tables. Every write goes through here."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Literal

from ultron.memory.audit import redact_text
from ultron.memory.db import Database
from ultron.memory.privacy import BLOCKED

Role = Literal["user", "assistant"]
ReminderKind = Literal["reminder", "alarm"]


@dataclass(frozen=True, slots=True)
class Note:
    id: int
    title: str
    body: str
    created_at: float


@dataclass(frozen=True, slots=True)
class Task:
    id: int
    title: str
    due_at: float | None
    done_at: float | None


@dataclass(frozen=True, slots=True)
class Reminder:
    id: int
    kind: str
    fire_at: float
    text: str
    fired_at: float | None
    cancelled_at: float | None


@dataclass(frozen=True, slots=True)
class Message:
    id: int
    role: str
    text: str
    created_at: float


@dataclass(frozen=True, slots=True)
class WaterEntry:
    id: int
    intake_ml: int
    logged_at: float


@dataclass(frozen=True, slots=True)
class WorkspaceRow:
    id: int
    at: float
    process: str
    title: str
    project: str
    workflow: str


class Store:
    """One store per database file. Tools and the scheduler share this instance."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ----- preferences -----------------------------------------------------------

    def pref_get(self, key: str) -> str | None:
        row = self.db.fetchone("SELECT value FROM preferences WHERE key = ?", (key,))
        return None if row is None else str(row[0])

    def pref_set(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO preferences (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, value, time.time()),
        )

    # ----- conversations ---------------------------------------------------------

    def start_conversation(self) -> int:
        cid = self.db.insert("INSERT INTO conversations (started_at) VALUES (?)", (time.time(),))
        self.pref_set("current_conversation_id", str(cid))
        return cid

    def current_conversation(self) -> int:
        raw = self.pref_get("current_conversation_id")
        if raw and raw.isdigit():
            exists = self.db.fetchone("SELECT id FROM conversations WHERE id = ?", (int(raw),))
            if exists is not None:
                return int(raw)
        return self.start_conversation()

    def add_turn(self, user: str, assistant: str) -> None:
        cid = self.current_conversation()
        now = time.time()
        self.db.execute(
            "INSERT INTO messages (conv_id, role, text, created_at) VALUES (?, ?, ?, ?)",
            (cid, "user", redact_text(user)[:2000], now),
        )
        self.db.execute(
            "INSERT INTO messages (conv_id, role, text, created_at) VALUES (?, ?, ?, ?)",
            (cid, "assistant", redact_text(assistant)[:2000], now),
        )

    def recent_messages(self, limit: int = 50) -> list[Message]:
        rows = self.db.fetchall(
            "SELECT id, role, text, created_at FROM messages ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [Message(int(r[0]), str(r[1]), str(r[2]), float(r[3])) for r in rows]

    # ----- notes -----------------------------------------------------------------

    def add_note(self, body: str) -> Note:
        body = redact_text(body.strip())
        title = body.split("\n", 1)[0][:80] or "Note"
        now = time.time()
        nid = self.db.insert(
            "INSERT INTO notes (title, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title, body, now, now),
        )
        return Note(nid, title, body, now)

    def list_notes(self, limit: int = 20) -> list[Note]:
        rows = self.db.fetchall(
            "SELECT id, title, body, created_at FROM notes ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [Note(int(r[0]), str(r[1]), str(r[2]), float(r[3])) for r in rows]

    # ----- tasks -----------------------------------------------------------------

    def add_task(self, title: str, due_at: float | None = None) -> Task:
        title = redact_text(title.strip())[:200]
        tid = self.db.insert(
            "INSERT INTO tasks (title, due_at, done_at) VALUES (?, ?, NULL)",
            (title, due_at),
        )
        return Task(tid, title, due_at, None)

    def list_tasks(self, *, open_only: bool = True, limit: int = 20) -> list[Task]:
        sql = "SELECT id, title, due_at, done_at FROM tasks"
        if open_only:
            sql += " WHERE done_at IS NULL"
        sql += " ORDER BY id DESC LIMIT ?"
        rows = self.db.fetchall(sql, (limit,))
        return [
            Task(
                int(r[0]),
                str(r[1]),
                None if r[2] is None else float(r[2]),
                None if r[3] is None else float(r[3]),
            )
            for r in rows
        ]

    def complete_task(self, title: str) -> Task | None:
        needle = title.strip().lower()
        for task in self.list_tasks(open_only=True, limit=50):
            if needle in task.title.lower() or task.title.lower() in needle:
                self.db.execute("UPDATE tasks SET done_at = ? WHERE id = ?", (time.time(), task.id))
                return Task(task.id, task.title, task.due_at, time.time())
        return None

    # ----- reminders -------------------------------------------------------------

    def add_reminder(self, text: str, fire_at: float, kind: ReminderKind = "reminder") -> Reminder:
        text = redact_text(text.strip())[:200]
        rid = self.db.insert(
            "INSERT INTO reminders (kind, fire_at, text, fired_at, cancelled_at) "
            "VALUES (?, ?, ?, NULL, NULL)",
            (kind, fire_at, text),
        )
        return Reminder(rid, kind, fire_at, text, None, None)

    def due_reminders(self, now: float) -> list[Reminder]:
        rows = self.db.fetchall(
            "SELECT id, kind, fire_at, text, fired_at, cancelled_at FROM reminders "
            "WHERE fired_at IS NULL AND cancelled_at IS NULL AND fire_at <= ? "
            "ORDER BY fire_at, id",
            (now,),
        )
        return [_reminder(row) for row in rows]

    def pending_reminders(self, now: float, limit: int = 20) -> list[Reminder]:
        rows = self.db.fetchall(
            "SELECT id, kind, fire_at, text, fired_at, cancelled_at FROM reminders "
            "WHERE fired_at IS NULL AND cancelled_at IS NULL AND fire_at > ? "
            "ORDER BY fire_at, id LIMIT ?",
            (now, limit),
        )
        return [_reminder(row) for row in rows]

    def next_fire_at(self) -> float | None:
        row = self.db.fetchone(
            "SELECT MIN(fire_at) FROM reminders WHERE fired_at IS NULL AND cancelled_at IS NULL"
        )
        if row is None or row[0] is None:
            return None
        return float(row[0])

    def mark_fired(self, reminder_id: int, at: float) -> bool:
        return (
            self.db.execute(
                "UPDATE reminders SET fired_at = ? WHERE id = ? AND fired_at IS NULL "
                "AND cancelled_at IS NULL",
                (at, reminder_id),
            )
            == 1
        )

    def cancel_latest(self) -> Reminder | None:
        row = self.db.fetchone(
            "SELECT id, kind, fire_at, text, fired_at, cancelled_at FROM reminders "
            "WHERE fired_at IS NULL AND cancelled_at IS NULL ORDER BY fire_at, id LIMIT 1"
        )
        if row is None:
            return None
        reminder = _reminder(row)
        self.db.execute(
            "UPDATE reminders SET cancelled_at = ? WHERE id = ?", (time.time(), reminder.id)
        )
        return reminder

    # ----- water intake ----------------------------------------------------------

    def log_water(self, intake_ml: int, logged_at: float | None = None) -> WaterEntry:
        at = time.time() if logged_at is None else logged_at
        wid = self.db.insert(
            "INSERT INTO water_intake (intake_ml, logged_at) VALUES (?, ?)",
            (int(intake_ml), at),
        )
        return WaterEntry(wid, int(intake_ml), at)

    def water_between(self, start: float, end: float) -> list[WaterEntry]:
        rows = self.db.fetchall(
            "SELECT id, intake_ml, logged_at FROM water_intake "
            "WHERE logged_at >= ? AND logged_at < ? ORDER BY logged_at, id",
            (start, end),
        )
        return [_water(row) for row in rows]

    def water_total(self, start: float, end: float) -> int:
        row = self.db.fetchone(
            "SELECT COALESCE(SUM(intake_ml), 0) FROM water_intake "
            "WHERE logged_at >= ? AND logged_at < ?",
            (start, end),
        )
        return 0 if row is None or row[0] is None else int(row[0])

    def list_water(self, limit: int = 20) -> list[WaterEntry]:
        rows = self.db.fetchall(
            "SELECT id, intake_ml, logged_at FROM water_intake ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [_water(row) for row in rows]

    # ----- data page -------------------------------------------------------------

    def summary(self) -> dict[str, int]:
        def count(table: str) -> int:
            row = self.db.fetchone(f"SELECT COUNT(*) FROM {table}")
            return 0 if row is None else int(row[0])

        return {
            "history": count("messages"),
            "notes": count("notes"),
            "tasks": count("tasks"),
            "reminders": count("reminders"),
            "audit": count("audit"),
            "preferences": count("preferences"),
            "documents": count("documents"),
            "water": count("water_intake"),
            "workspace": count("workspace_context"),
            "facts": count("memory_facts"),
            "episodes": count("memory_episodes"),
            "procedures": count("memory_procedures"),
            "decisions": count("memory_decisions"),
            "notices": count("notice_queue"),
            "delegations": count("delegations"),
        }

    def inspect(self, limit: int = 30) -> dict[str, Any]:
        notes = [
            {"id": n.id, "title": n.title, "body": n.body, "created_at": n.created_at}
            for n in self.list_notes(limit)
        ]
        tasks = [
            {"id": t.id, "title": t.title, "due_at": t.due_at, "done_at": t.done_at}
            for t in self.list_tasks(open_only=False, limit=limit)
        ]
        reminders = [
            {
                "id": r.id,
                "kind": r.kind,
                "fire_at": r.fire_at,
                "text": r.text,
                "fired_at": r.fired_at,
                "cancelled_at": r.cancelled_at,
            }
            for r in self._all_reminders(limit)
        ]
        history = [
            {"id": m.id, "role": m.role, "text": m.text, "created_at": m.created_at}
            for m in self.recent_messages(limit)
        ]
        audit = [
            {"id": r[0], "at": r[1], "tool": r[2], "status": r[3], "message": r[4]}
            for r in self.db.fetchall(
                "SELECT id, at, tool, status, message FROM audit ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        ]
        prefs = [
            {"key": r[0], "value": r[1], "updated_at": r[2]}
            for r in self.db.fetchall("SELECT key, value, updated_at FROM preferences ORDER BY key")
        ]
        documents = [
            {"id": r[0], "name": r[1], "path": r[2]}
            for r in self.db.fetchall(
                "SELECT id, name, path FROM documents ORDER BY name LIMIT ?", (limit,)
            )
        ]
        water = [
            {"id": w.id, "intake_ml": w.intake_ml, "logged_at": w.logged_at}
            for w in self.list_water(limit)
        ]
        return {
            "summary": self.summary(),
            "history": history,
            "notes": notes,
            "tasks": tasks,
            "reminders": reminders,
            "audit": audit,
            "preferences": prefs,
            "documents": documents,
            "water": water,
        }

    def clear(self, name: str) -> int:
        tables = {
            "history": ("messages", "conversations"),
            "notes": ("notes",),
            "tasks": ("tasks",),
            "reminders": ("reminders",),
            "audit": ("audit",),
            "preferences": ("preferences",),
            "documents": ("embeddings", "chunks", "documents"),
            "water": ("water_intake",),
            "workspace": ("workspace_context",),
            "facts": ("memory_facts",),
            "episodes": ("memory_episodes", "memory_session"),
            "procedures": ("memory_procedures",),
            "decisions": ("memory_decisions",),
            "notices": ("notice_queue",),
            "delegations": ("delegations",),
        }
        if name not in tables:
            raise ValueError(f"unknown data table {name!r}")
        deleted = 0
        for table in tables[name]:
            deleted += self.db.execute(f"DELETE FROM {table}")
        if name == "history":
            raw = self.pref_get("current_conversation_id")
            if raw:
                self.db.execute(
                    "DELETE FROM preferences WHERE key = ?", ("current_conversation_id",)
                )
        return deleted

    def record_workspace(
        self,
        *,
        process: str,
        title: str,
        project: str,
        workflow: str,
        keep: int = 400,
    ) -> int:
        row_id = self.db.insert(
            "INSERT INTO workspace_context (at, process, title, project, workflow) "
            "VALUES (?, ?, ?, ?, ?)",
            (time.time(), process[:80], title[:300], project[:120], workflow[:40]),
        )
        self.db.execute(
            "DELETE FROM workspace_context WHERE id NOT IN "
            "(SELECT id FROM workspace_context ORDER BY id DESC LIMIT ?)",
            (max(1, keep),),
        )
        return row_id

    def recent_workspace(self, limit: int = 20) -> list[WorkspaceRow]:
        rows = self.db.fetchall(
            "SELECT id, at, process, title, project, workflow FROM workspace_context "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [
            WorkspaceRow(
                int(row[0]),
                float(row[1]),
                str(row[2]),
                str(row[3]),
                str(row[4]),
                str(row[5]),
            )
            for row in rows
        ]

    def set_session(self, *, process: str, project: str, workflow: str) -> None:
        now = time.time()
        self.db.execute(
            "INSERT INTO memory_session (id, updated_at, process, project, workflow) "
            "VALUES (1, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "updated_at = excluded.updated_at, process = excluded.process, "
            "project = excluded.project, workflow = excluded.workflow",
            (now, process[:80], project[:120], workflow[:40]),
        )

    def session(self) -> tuple[str, str, str] | None:
        row = self.db.fetchone("SELECT process, project, workflow FROM memory_session WHERE id = 1")
        if row is None:
            return None
        return str(row[0]), str(row[1]), str(row[2])

    def note_episode(self, *, process: str, project: str, workflow: str) -> str:
        """Keep one open episode per process, project, and workflow."""
        self.set_session(process=process, project=project, workflow=workflow)
        current = self.db.fetchone(
            "SELECT id, process, project, workflow FROM memory_episodes "
            "WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1"
        )
        if current is not None and (str(current[1]), str(current[2]), str(current[3])) == (
            process,
            project,
            workflow,
        ):
            return "same"
        now = time.time()
        if current is not None:
            self.db.execute(
                "UPDATE memory_episodes SET ended_at = ? WHERE id = ?",
                (now, int(current[0])),
            )
        self.db.insert(
            "INSERT INTO memory_episodes (started_at, ended_at, process, project, workflow) "
            "VALUES (?, NULL, ?, ?, ?)",
            (now, process[:80], project[:120], workflow[:40]),
        )
        return "opened"

    def open_episode(self) -> tuple[int, float, str, str, str] | None:
        row = self.db.fetchone(
            "SELECT id, started_at, process, project, workflow FROM memory_episodes "
            "WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1"
        )
        if row is None:
            return None
        return int(row[0]), float(row[1]), str(row[2]), str(row[3]), str(row[4])

    def episode_starts_since(self, since: float) -> int:
        row = self.db.fetchone(
            "SELECT COUNT(*) FROM memory_episodes WHERE started_at >= ?",
            (since,),
        )
        return 0 if row is None else int(row[0])

    def enqueue_notice(self, *, kind: str, marker: str, priority: str, summary: str) -> bool:
        existing = self.db.fetchone("SELECT id FROM notice_queue WHERE marker = ?", (marker,))
        if existing is not None:
            return False
        self.db.insert(
            "INSERT INTO notice_queue (at, kind, marker, priority, summary, delivered_at) "
            "VALUES (?, ?, ?, ?, ?, NULL)",
            (time.time(), kind, marker, priority, summary[:300]),
        )
        return True

    def deliver_notices(self) -> list[str]:
        rows = self.db.fetchall(
            "SELECT id, summary FROM notice_queue WHERE delivered_at IS NULL ORDER BY id"
        )
        if not rows:
            return []
        now = time.time()
        for row in rows:
            self.db.execute(
                "UPDATE notice_queue SET delivered_at = ? WHERE id = ?",
                (now, int(row[0])),
            )
        return [str(row[1]) for row in rows]

    def add_fact(self, text: str) -> str | None:
        kept = _keep_memory(text)
        if kept is None:
            return None
        existing = self.db.fetchone("SELECT id FROM memory_facts WHERE text = ?", (kept,))
        now = time.time()
        if existing is not None:
            self.db.execute(
                "UPDATE memory_facts SET updated_at = ? WHERE id = ?",
                (now, int(existing[0])),
            )
            return kept
        self.db.insert(
            "INSERT INTO memory_facts (text, created_at, updated_at) VALUES (?, ?, ?)",
            (kept, now, now),
        )
        return kept

    def add_procedure(self, name: str, steps: str) -> tuple[str, str] | None:
        kept_name = _keep_memory(name)
        kept_steps = _keep_memory(steps)
        if kept_name is None or kept_steps is None:
            return None
        now = time.time()
        existing = self.db.fetchone(
            "SELECT id FROM memory_procedures WHERE name = ?", (kept_name[:80],)
        )
        if existing is not None:
            self.db.execute(
                "UPDATE memory_procedures SET steps = ?, updated_at = ? WHERE id = ?",
                (kept_steps, now, int(existing[0])),
            )
        else:
            self.db.insert(
                "INSERT INTO memory_procedures (name, steps, created_at, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (kept_name[:80], kept_steps, now, now),
            )
        return kept_name[:80], kept_steps

    def recall_speech(self, query: str) -> str:
        needle = _like_needle(query)
        like = f"%{needle}%"
        facts = self.db.fetchall(
            "SELECT text FROM memory_facts WHERE lower(text) LIKE ? "
            "ORDER BY updated_at DESC LIMIT 3",
            (like,),
        )
        procedures = self.db.fetchall(
            "SELECT name, steps FROM memory_procedures "
            "WHERE lower(name) LIKE ? OR lower(steps) LIKE ? ORDER BY updated_at DESC LIMIT 2",
            (like, like),
        )
        episodes = self.db.fetchall(
            "SELECT process, project, workflow FROM memory_episodes "
            "WHERE lower(project) LIKE ? OR lower(workflow) LIKE ? OR lower(process) LIKE ? "
            "ORDER BY id DESC LIMIT 2",
            (like, like, like),
        )
        parts: list[str] = []
        if facts:
            parts.append("Facts: " + "; ".join(str(row[0]) for row in facts))
        if procedures:
            parts.append("Procedures: " + "; ".join(f"{row[0]}: {row[1]}" for row in procedures))
        if episodes:
            parts.append(
                "Recent work: "
                + "; ".join(_episode_phrase(row[0], row[1], row[2]) for row in episodes)
            )
        if not parts:
            return f"I have nothing stored about {query}."
        return " ".join(parts)

    def session_speech(self) -> str:
        current = self.session()
        if current is None:
            return (
                "I do not have a workspace yet. "
                "Turn on context awareness if you want me to follow the front window."
            )
        return _episode_phrase(*current) + "."

    def record_decision(
        self,
        *,
        query: str,
        summary: str,
        evidence: str,
        confidence: str,
        action: str,
        priority: str,
    ) -> int:
        return self.db.insert(
            "INSERT INTO memory_decisions "
            "(at, query, summary, evidence, confidence, action, priority) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (time.time(), query, summary, evidence, confidence, action, priority),
        )

    def latest_decision(self) -> tuple[str, str, str, str] | None:
        row = self.db.fetchone(
            "SELECT action, confidence, priority, summary FROM memory_decisions "
            "ORDER BY id DESC LIMIT 1"
        )
        if row is None:
            return None
        return str(row[0]), str(row[1]), str(row[2]), str(row[3])

    def offer_delegation(self, *, query: str, tool: str, args: dict[str, str], summary: str) -> int:
        now = time.time()
        self.db.execute(
            "UPDATE delegations SET status = 'replaced', result = 'Replaced.' "
            "WHERE status = 'offered'"
        )
        return self.db.insert(
            "INSERT INTO delegations (at, query, tool, args, summary, status, result) "
            "VALUES (?, ?, ?, ?, ?, 'offered', '')",
            (now, query[:300], tool, json.dumps(args, ensure_ascii=False), summary[:300]),
        )

    def pending_delegation(self) -> tuple[int, str, dict[str, Any], str] | None:
        row = self.db.fetchone(
            "SELECT id, tool, args, summary FROM delegations "
            "WHERE status = 'offered' ORDER BY id DESC LIMIT 1"
        )
        if row is None:
            return None
        try:
            args = json.loads(str(row[2]))
        except json.JSONDecodeError:
            args = {}
        if not isinstance(args, dict):
            args = {}
        return int(row[0]), str(row[1]), {str(k): v for k, v in args.items()}, str(row[3])

    def panel_board(self) -> dict[str, Any]:
        """Rows the panel may show. Reading this does not mark notices delivered."""
        from ultron.proactive.watch import FOCUS_KEY
        from ultron.voice.quiet import QUIET_KEY

        session = self.session()
        workspace = None
        if session is not None:
            workspace = {"process": session[0], "project": session[1], "workflow": session[2]}
        notices = [
            {"priority": str(row[0]), "summary": str(row[1])}
            for row in self.db.fetchall(
                "SELECT priority, summary FROM notice_queue "
                "WHERE delivered_at IS NULL ORDER BY id DESC LIMIT 4"
            )
        ]
        decisions = [
            {"action": str(row[0]), "priority": str(row[1]), "summary": str(row[2])}
            for row in self.db.fetchall(
                "SELECT action, priority, summary FROM memory_decisions ORDER BY id DESC LIMIT 3"
            )
        ]
        pending = self.pending_delegation()
        quiet = (self.pref_get(QUIET_KEY) or "").strip()
        return {
            "workspace": workspace,
            "notices": notices,
            "decisions": decisions,
            "offer": "" if pending is None else pending[3],
            "focus": (self.pref_get(FOCUS_KEY) or "").lower() == "on",
            "quiet": quiet,
        }

    def finish_delegation(self, row_id: int, status: str, result: str) -> None:
        self.db.execute(
            "UPDATE delegations SET status = ?, result = ? WHERE id = ?",
            (status, result[:500], row_id),
        )

    def forget_memory(self, query: str) -> int:
        needle = _like_needle(query)
        if not needle:
            return 0
        like = f"%{needle}%"
        deleted = self.db.execute("DELETE FROM memory_facts WHERE lower(text) LIKE ?", (like,))
        deleted += self.db.execute(
            "DELETE FROM memory_procedures WHERE lower(name) LIKE ? OR lower(steps) LIKE ?",
            (like, like),
        )
        return deleted

    def _all_reminders(self, limit: int) -> list[Reminder]:
        rows = self.db.fetchall(
            "SELECT id, kind, fire_at, text, fired_at, cancelled_at FROM reminders "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [_reminder(row) for row in rows]


def _like_needle(query: str) -> str:
    return " ".join(query.lower().replace("%", " ").replace("_", " ").split())


def _keep_memory(text: str) -> str | None:
    cleaned = " ".join(text.split())[:500]
    if len(cleaned) < 2:
        return None
    if redact_text(cleaned) != cleaned:
        return None
    lowered = cleaned.lower()
    if any(fragment in lowered for fragment in BLOCKED):
        return None
    return cleaned


def _episode_phrase(process: str, project: str, workflow: str) -> str:
    if workflow == "private":
        return f"{process}, private window"
    if project:
        return f"{process}, {project}, {workflow}"
    return f"{process}, {workflow}"


def _water(row: tuple[Any, ...]) -> WaterEntry:
    return WaterEntry(int(row[0]), int(row[1]), float(row[2]))


def _reminder(row: tuple[Any, ...]) -> Reminder:
    return Reminder(
        int(row[0]),
        str(row[1]),
        float(row[2]),
        str(row[3]),
        None if row[4] is None else float(row[4]),
        None if row[5] is None else float(row[5]),
    )
