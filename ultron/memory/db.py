"""SQLite connection with numbered SQL migrations applied once at open."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

MIGRATIONS_DIR = Path(__file__).with_name("migrations")


class Database:
    """One file, one lock. Callers never hold a connection across methods."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._apply_migrations()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock:
            conn = self._connect()
            try:
                cursor = conn.execute(sql, params)
                conn.commit()
                return int(cursor.rowcount)
            finally:
                conn.close()

    def insert(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock:
            conn = self._connect()
            try:
                cursor = conn.execute(sql, params)
                conn.commit()
                row_id = cursor.lastrowid
                if row_id is None:
                    raise RuntimeError("insert did not produce a row id")
                return int(row_id)
            finally:
                conn.close()

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
        with self._lock:
            conn = self._connect()
            try:
                return conn.execute(sql, params).fetchone()
            finally:
                conn.close()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        with self._lock:
            conn = self._connect()
            try:
                return list(conn.execute(sql, params).fetchall())
            finally:
                conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """One commit for a whole index write. A failure rolls the file back."""
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _apply_migrations(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    "id INTEGER PRIMARY KEY, applied_at REAL NOT NULL)"
                )
                applied = {int(row[0]) for row in conn.execute("SELECT id FROM schema_migrations")}
                for file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                    number = int(file.name.split("_", 1)[0])
                    if number in applied:
                        continue
                    conn.executescript(file.read_text(encoding="utf-8"))
                    conn.execute(
                        "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                        (number, time.time()),
                    )
                conn.commit()
            finally:
                conn.close()
