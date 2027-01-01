"""Index a folder of documents and answer only from retrieved passages."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import Field

from ultron.integrations.windows import pick_document_files
from ultron.rag.cite import NO_EVIDENCE
from ultron.rag.explain import answer_from_documents
from ultron.rag.index import DocumentIndex
from ultron.rag.ingest import SUPPORTED_LABEL, indexed_message
from ultron.tools.base import Risk, Tool, ToolArgs, ToolResult


class FolderArgs(ToolArgs):
    folder: str = ""


class SearchArgs(ToolArgs):
    query: str = Field(min_length=2, max_length=500)


class UploadArgs(ToolArgs):
    path: str = ""


class EmptyArgs(ToolArgs):
    pass


class IndexDocuments(Tool[FolderArgs]):
    """Read a folder of PDF, Word, text and markdown files into the local index."""

    name = "index_documents"
    risk = Risk.LOCAL_ACTION
    timeout_s = 180.0
    Args = FolderArgs

    def __init__(self, index: DocumentIndex, default_dir: Path) -> None:
        self._index = index
        self._default = default_dir

    def run(self, args: FolderArgs) -> ToolResult:
        folder = _resolve_folder(args.folder, self._default)
        if folder is None:
            target = args.folder.strip() or str(self._default)
            return ToolResult.failed(f"I could not find a documents folder at {target}.")
        try:
            files, passages = self._index.index_folder(folder)
        except ValueError as exc:
            return ToolResult.failed(str(exc))
        if files == 0:
            return ToolResult.done(f"No PDF, Word, text or markdown files to index in {folder}.")
        return ToolResult.done(f"Indexed {files} files, {passages} passages from {folder}.")


class SearchDocuments(Tool[SearchArgs]):
    """Answer from indexed documents only. No evidence if nothing matches."""

    name = "search_documents"
    risk = Risk.SAFE
    Args = SearchArgs

    def __init__(self, index: DocumentIndex) -> None:
        self._index = index

    def run(self, args: SearchArgs) -> ToolResult:
        hits = self._index.search(args.query)
        if not hits:
            return ToolResult.done(NO_EVIDENCE)
        spoken = answer_from_documents(args.query, hits)
        return ToolResult.done(spoken or NO_EVIDENCE)


class ListDocuments(Tool[EmptyArgs]):
    """Name the files currently in the index."""

    name = "list_documents"
    risk = Risk.SAFE
    Args = EmptyArgs

    def __init__(self, index: DocumentIndex) -> None:
        self._index = index

    def run(self, args: EmptyArgs) -> ToolResult:
        docs = self._index.list_documents()
        if not docs:
            return ToolResult.done("You have no indexed documents yet.")
        names = [str(d["name"]) for d in docs[:6]]
        extra = f" and {len(docs) - len(names)} more" if len(docs) > len(names) else ""
        return ToolResult.done(f"You have {len(docs)} documents. {'; '.join(names)}{extra}.")


class UploadDocuments(Tool[UploadArgs]):
    """Copy a file into the documents folder, then extract, chunk and embed it."""

    name = "upload_documents"
    risk = Risk.LOCAL_ACTION
    timeout_s = 180.0
    Args = UploadArgs

    def __init__(
        self,
        index: DocumentIndex,
        dest_dir: Path,
        *,
        max_bytes: int,
        picker: Callable[[], list[Path]] | None = None,
    ) -> None:
        self._index = index
        self._dest = dest_dir
        self._max_bytes = max_bytes
        self._picker = picker if picker is not None else pick_document_files

    def run(self, args: UploadArgs) -> ToolResult:
        raw = args.path.strip().strip('"')
        if raw:
            try:
                name, passages = self._index.ingest_path(
                    Path(raw), self._dest, max_bytes=self._max_bytes
                )
            except ValueError as exc:
                return ToolResult.failed(str(exc))
            return ToolResult.done(_ready_message(name, passages))
        paths = self._picker()
        if not paths:
            return ToolResult.done(
                f"No file selected. Use Upload on the Data card for {SUPPORTED_LABEL}."
            )
        lines: list[str] = []
        for path in paths:
            try:
                name, passages = self._index.ingest_path(
                    path, self._dest, max_bytes=self._max_bytes
                )
            except ValueError as exc:
                lines.append(str(exc))
                continue
            lines.append(_ready_message(name, passages))
        return ToolResult.done(" ".join(lines) if lines else f"I index {SUPPORTED_LABEL}.")


def document_tools(
    index: DocumentIndex,
    default_dir: Path,
    *,
    max_bytes: int = 20 * 1024 * 1024,
    picker: Callable[[], list[Path]] | None = None,
) -> list[Tool[Any]]:
    return [
        IndexDocuments(index, default_dir),
        SearchDocuments(index),
        ListDocuments(index),
        UploadDocuments(index, default_dir, max_bytes=max_bytes, picker=picker),
    ]


def _ready_message(name: str, passages: int) -> str:
    base = indexed_message(name, passages)
    if passages == 0:
        return base
    return f"{base} You can ask me about it."


def _resolve_folder(raw: str, default: Path) -> Path | None:
    text = raw.strip().strip('"')
    path = Path(text) if text else default
    path = path.expanduser()
    if not path.is_absolute():
        path = (default / path) if text else default
    path = path.resolve()
    return path if path.is_dir() else None
