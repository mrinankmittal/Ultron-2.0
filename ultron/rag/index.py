"""SQLite document index. Vectors live in the same file as memory."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ultron.memory.db import Database
from ultron.rag.chunk import chunk_pages
from ultron.rag.embed import (
    Embedder,
    HashEmbedder,
    blob_to_vector,
    content_overlap,
    cosine,
    query_keys,
    token_set,
    vector_to_blob,
)
from ultron.rag.extract import SUPPORTED, extract
from ultron.rag.ingest import copy_upload, write_upload

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Hit:
    name: str
    path: str
    page: int
    text: str
    score: float


class DocumentIndex:
    """One index per database. Re-reads a file when its size or mtime changes."""

    def __init__(
        self,
        db: Database,
        embedder: Embedder | None = None,
        *,
        chunk_chars: int = 800,
        chunk_overlap: int = 100,
        top_k: int = 4,
        min_score: float = 0.2,
    ) -> None:
        self.db = db
        self._embedder = embedder or HashEmbedder()
        self._chunk_chars = chunk_chars
        self._chunk_overlap = chunk_overlap
        self._top_k = top_k
        self._min_score = min_score

    def passages_for(self, name: str, *, limit: int = 8) -> list[Hit]:
        """Chunks of one indexed file, in order. ``name`` may be a stem or full file name."""
        key = name.strip()
        if not key:
            return []
        rows = self.db.fetchall(
            "SELECT c.page, c.text, d.name, d.path FROM chunks c "
            "JOIN documents d ON d.id = c.doc_id "
            "WHERE lower(d.name) = lower(?) OR lower(d.name) LIKE lower(?) "
            "ORDER BY c.ordinal LIMIT ?",
            (key, f"{key}.%", limit),
        )
        return [Hit(str(r[2]), str(r[3]), int(r[0]), str(r[1]), 1.0) for r in rows]

    def latest_name(self) -> str | None:
        row = self.db.fetchone("SELECT name FROM documents ORDER BY indexed_at DESC LIMIT 1")
        return None if row is None else str(row[0])

    def latest_passages(self, *, limit: int = 8) -> list[Hit]:
        name = self.latest_name()
        return [] if name is None else self.passages_for(name, limit=limit)

    def names_matching(self, query: str) -> list[str]:
        """File names that share a content word with the question (parent/parents)."""
        want = token_set(query)
        if not want:
            return []
        found: list[str] = []
        for doc in self.list_documents():
            stem = Path(str(doc["name"])).stem.replace("-", " ").replace("_", " ")
            if want & token_set(stem):
                found.append(str(doc["name"]))
        return found

    def refresh_stale(self) -> int:
        """Re-extract files whose stored chunks lost table rows (no newlines)."""
        rows = self.db.fetchall("SELECT path FROM documents")
        passages = 0
        for (raw,) in rows:
            path = Path(str(raw))
            if not path.is_file():
                continue
            added = self._index_file(path)
            if added:
                passages += added
        return passages

    def has_chunks(self) -> bool:
        row = self.db.fetchone("SELECT 1 FROM chunks LIMIT 1")
        return row is not None

    def list_documents(self, limit: int = 30) -> list[dict[str, object]]:
        rows = self.db.fetchall(
            "SELECT d.id, d.name, d.path, COUNT(c.id) FROM documents d "
            "LEFT JOIN chunks c ON c.doc_id = d.id GROUP BY d.id "
            "ORDER BY d.name LIMIT ?",
            (limit,),
        )
        return [
            {"id": int(r[0]), "name": str(r[1]), "path": str(r[2]), "chunks": int(r[3])}
            for r in rows
        ]

    def index_path(self, path: Path) -> int:
        """Extract, chunk and embed one file. Returns how many passages are stored."""
        added = self._index_file(path)
        if added is not None:
            return added
        return self._stored_passages(path)

    def _stored_passages(self, path: Path) -> int:
        row = self.db.fetchone(
            "SELECT COUNT(c.id) FROM chunks c JOIN documents d ON d.id = c.doc_id WHERE d.path = ?",
            (str(path.resolve()),),
        )
        return 0 if row is None else int(row[0])

    def ingest_bytes(
        self, filename: str, data: bytes, dest_dir: Path, *, max_bytes: int
    ) -> tuple[str, int]:
        """Save an upload into ``dest_dir``, then index it. Returns (name, passages)."""
        path = write_upload(dest_dir, filename, data, max_bytes=max_bytes)
        return path.name, self.index_path(path)

    def ingest_path(self, source: Path, dest_dir: Path, *, max_bytes: int) -> tuple[str, int]:
        """Copy a local file into ``dest_dir`` (if needed), then index it."""
        path = copy_upload(source, dest_dir, max_bytes=max_bytes)
        return path.name, self.index_path(path)

    def index_folder(self, folder: Path) -> tuple[int, int]:
        """Index supported files. Returns (files_written, passages_written)."""
        if not folder.is_dir():
            raise ValueError(f"{folder} is not a folder")
        files = 0
        passages = 0
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED:
                continue
            files += 1
            try:
                added = self._index_file(path)
            except Exception:  # noqa: BLE001 - one bad file must not skip the rest
                log.exception("could not index %s", path.name)
                continue
            if added:
                passages += added
        return files, passages

    def search(
        self, query: str, *, top_k: int | None = None, min_score: float | None = None
    ) -> list[Hit]:
        query = query.strip()
        if not query:
            return []
        rows = self._candidate_rows(query)
        if not rows:
            return []
        want = self._embedder.dim
        query_vec = self._embedder.embed([query])[0]
        floor = self._min_score if min_score is None else min_score
        atoms, pairs = query_keys(query)
        ranked: list[tuple[int, float, Hit]] = []
        for row in rows:
            _chunk_id, dim, blob, page, text, name, path = row
            if int(dim) != want:
                log.warning("embedding size changed; index the documents folder again")
                return []
            try:
                vec = blob_to_vector(bytes(blob), int(dim))
            except (TypeError, ValueError):
                continue
            passage = str(text)
            if not content_overlap(query, passage):
                continue
            score = cosine(query_vec, vec)
            found = token_set(passage)
            shared = [tok for tok in atoms if tok in found]
            pair_hit = any(left in found and right in found for left, right in pairs)
            distinctive = max((len(tok) for tok in shared), default=0)
            if pair_hit:
                distinctive = max(distinctive, 6)
            if score < floor and distinctive < 6:
                continue
            lexical = sum(len(tok) for tok in shared)
            if pair_hit:
                lexical += 12
            lexical += _definition_boost(query, passage)
            ranked.append((lexical, score, Hit(str(name), str(path), int(page), passage, score)))
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [hit for _lex, _score, hit in ranked[: top_k or self._top_k]]

    def _candidate_rows(self, query: str) -> list[tuple[Any, ...]]:
        """Only chunks that mention a query word. A 4k-page book must not be scanned in full."""
        atoms, pairs = query_keys(query)
        distinctive = [token for token in sorted(atoms, key=len, reverse=True) if len(token) >= 5]
        attempts: list[tuple[str, tuple[str, ...]]] = []
        if len(distinctive) >= 2:
            attempts.append(
                (
                    " AND ".join("lower(c.text) LIKE ?" for _ in distinctive[:4]),
                    tuple(f"%{token}%" for token in distinctive[:4]),
                )
            )
        if pairs:
            pair_clauses = ["(lower(c.text) LIKE ? AND lower(c.text) LIKE ?)" for _ in pairs]
            pair_params = tuple(
                item for left, right in pairs for item in (f"%{left}%", f"%{right}%")
            )
            attempts.append((" OR ".join(pair_clauses), pair_params))
        or_clauses: list[str] = []
        or_params: list[str] = []
        for token in distinctive:
            or_clauses.append("lower(c.text) LIKE ?")
            or_params.append(f"%{token}%")
        if or_clauses:
            attempts.append((" OR ".join(or_clauses), tuple(or_params)))
        select = (
            "SELECT e.chunk_id, e.dim, e.vector, c.page, c.text, d.name, d.path "
            "FROM embeddings e JOIN chunks c ON c.id = e.chunk_id "
            "JOIN documents d ON d.id = c.doc_id"
        )
        for where, params in attempts:
            rows = self.db.fetchall(f"{select} WHERE {where} LIMIT 120", params)
            if rows:
                return rows
        if distinctive or pairs:
            return []
        return self.db.fetchall(f"{select} LIMIT 120")

    def _index_file(self, path: Path) -> int | None:
        stat = path.stat()
        existing = self.db.fetchone(
            "SELECT id, mtime, bytes FROM documents WHERE path = ?", (str(path.resolve()),)
        )
        unchanged = (
            existing is not None
            and float(existing[1]) == stat.st_mtime
            and int(existing[2]) == stat.st_size
        )
        if unchanged and existing is not None and self._index_is_complete(int(existing[0])):
            return None
        pages = extract(path)
        passages = chunk_pages(pages, self._chunk_chars, self._chunk_overlap)
        vectors = self._embedder.embed([text for _page, text in passages]) if passages else []
        resolved = str(path.resolve())
        with self.db.transaction() as conn:
            # By path, inside this write, so a slow extract cannot delete a different file.
            conn.execute("DELETE FROM documents WHERE path = ?", (resolved,))
            if not passages:
                log.info("no extractable text in %s", path.name)
                return 0
            cursor = conn.execute(
                "INSERT INTO documents (path, name, mtime, bytes, indexed_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (str(path.resolve()), path.name, stat.st_mtime, stat.st_size, time.time()),
            )
            doc_id = int(cursor.lastrowid or 0)
            for ordinal, ((page, text), vector) in enumerate(zip(passages, vectors, strict=True)):
                cursor = conn.execute(
                    "INSERT INTO chunks (doc_id, page, ordinal, text) VALUES (?, ?, ?, ?)",
                    (doc_id, page, ordinal, text),
                )
                chunk_id = int(cursor.lastrowid or 0)
                conn.execute(
                    "INSERT INTO embeddings (chunk_id, dim, vector) VALUES (?, ?, ?)",
                    (chunk_id, len(vector), vector_to_blob(vector)),
                )
        log.info("indexed %s (%d passages)", path.name, len(passages))
        return len(passages)

    def _index_is_complete(self, doc_id: int) -> bool:
        """True when the file is unchanged and every chunk has an embedding."""
        counts = self.db.fetchone(
            "SELECT COUNT(c.id), COUNT(e.chunk_id) FROM chunks c "
            "LEFT JOIN embeddings e ON e.chunk_id = c.id WHERE c.doc_id = ?",
            (doc_id,),
        )
        if counts is None:
            return False
        chunks, embeddings = int(counts[0]), int(counts[1])
        return chunks > 0 and chunks == embeddings


def _definition_boost(query: str, passage: str) -> int:
    """Local import: explain.py already imports Hit from this module."""
    from ultron.rag.explain import definition_rank

    rank = definition_rank(passage, query)
    if rank >= 2:
        return 50
    if rank == 1:
        return 10
    return 0
