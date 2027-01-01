"""SQLite audit of every tool attempt: what, with which (redacted) arguments, and how it went."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ultron.memory.db import Database

_SECRET_KEY = re.compile(r"password|passwd|token|secret|api[_-]?key|authorization", re.I)
_SECRET_VALUE = re.compile(r"\b(sk|ghp|xox[abp]|AKIA)[A-Za-z0-9_-]{8,}\b|\bBearer\s+\S+", re.I)
_MAX_VALUE = 200


def redact_text(text: str) -> str:
    """Replace secret-shaped tokens in free text. Used before anything is stored."""
    return _SECRET_VALUE.sub("***", text)


def redact(args: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in args.items():
        text = "" if value is None else str(value)
        if _SECRET_KEY.search(str(key)) or _SECRET_VALUE.search(text):
            out[str(key)] = "***"
        else:
            out[str(key)] = text if len(text) <= _MAX_VALUE else text[:_MAX_VALUE] + "…"
    return out


class AuditLog:
    def __init__(self, source: Path | Database) -> None:
        self._db = source if isinstance(source, Database) else Database(source)
        self._path = self._db.path

    def record(
        self,
        *,
        tool: str,
        args: Mapping[str, Any],
        status: str,
        duration_ms: int,
        message: str,
    ) -> None:
        self._execute(
            "INSERT INTO audit (at, tool, args_redacted, status, duration_ms, message) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                time.time(),
                tool,
                json.dumps(redact(args), ensure_ascii=False),
                status,
                int(duration_ms),
                redact_text(message)[:500],
            ),
        )

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._execute(
            "SELECT id, at, tool, args_redacted, status, duration_ms, message "
            "FROM audit ORDER BY id DESC LIMIT ?",
            (limit,),
            fetch=True,
        )
        return [
            {
                "id": row[0],
                "at": row[1],
                "tool": row[2],
                "args": json.loads(row[3]),
                "status": row[4],
                "duration_ms": row[5],
                "message": row[6],
            }
            for row in rows
        ]

    def _execute(self, sql: str, params: tuple[Any, ...] = (), *, fetch: bool = False) -> list[Any]:
        if fetch:
            return self._db.fetchall(sql, params)
        self._db.execute(sql, params)
        return []
