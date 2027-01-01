"""Save an uploaded file into the documents folder. Indexing happens after this."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from ultron.rag.extract import SUPPORTED

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SUPPORTED_LABEL = "PDF, Word (.docx), text or markdown"

# Spoken / UI copy. Keep in sync with SUPPORTED.
ACCEPT = ".pdf,.docx,.txt,.md,.markdown"


def type_error(name: str = "") -> str:
    suffix = Path(name).suffix.lower() if name else ""
    if suffix == ".doc":
        return "Save that Word file as .docx and upload it again."
    if suffix:
        return f"I cannot read {suffix} files. I index {SUPPORTED_LABEL}."
    return f"I index {SUPPORTED_LABEL}."


def safe_filename(name: str) -> str:
    """A single file name with no path. Raises ValueError if nothing usable remains."""
    base = Path(str(name).replace("\\", "/")).name
    base = _UNSAFE.sub("_", base).strip(" .")
    if not base:
        raise ValueError("that file name is not usable")
    stem = Path(base).stem[:80].strip(" .") or "document"
    suffix = Path(base).suffix.lower()
    return stem + suffix


def write_upload(dest_dir: Path, filename: str, data: bytes, *, max_bytes: int) -> Path:
    """Write ``data`` under ``dest_dir`` as a safe name. Does not index."""
    name = safe_filename(filename)
    if Path(name).suffix not in SUPPORTED:
        raise ValueError(type_error(name))
    if not data:
        raise ValueError("that file is empty")
    if len(data) > max_bytes:
        raise ValueError(f"that file is larger than {max(1, max_bytes // (1024 * 1024))} megabytes")
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / name
    path.write_bytes(data)
    return path


def copy_upload(source: Path, dest_dir: Path, *, max_bytes: int) -> Path:
    """Copy ``source`` into ``dest_dir``. Same path is returned unchanged."""
    source = source.expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"I could not find a file at {source}")
    name = safe_filename(source.name)
    if source.suffix.lower() not in SUPPORTED:
        raise ValueError(type_error(source.name))
    size = source.stat().st_size
    if size == 0:
        raise ValueError("that file is empty")
    if size > max_bytes:
        raise ValueError(f"that file is larger than {max(1, max_bytes // (1024 * 1024))} megabytes")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / name
    if source != dest:
        shutil.copy2(source, dest)
    return dest


def indexed_message(name: str, passages: int) -> str:
    if passages == 0:
        return f"Saved {name} but found no new text to index."
    word = "passage" if passages == 1 else "passages"
    return f"Indexed {name}, {passages} {word}."
