"""Local embeddings. Hashing is always available; MiniLM is optional."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import struct
from typing import Protocol

log = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+", re.I)
_STOP = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "from",
        "with",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "am",
        "do",
        "does",
        "did",
        "what",
        "who",
        "where",
        "when",
        "why",
        "how",
        "which",
        "my",
        "your",
        "our",
        "me",
        "you",
        "we",
        "they",
        "it",
        "this",
        "that",
        "these",
        "those",
        "please",
        "tell",
        "about",
        "into",
        "than",
        "then",
        "also",
        "just",
        "can",
        "could",
        "would",
        "should",
        "have",
        "has",
        "had",
        "not",
        "no",
        "yes",
        "as",
        "by",
        "if",
        "but",
        "so",
        "there",
        "many",
        "much",
        "some",
        "any",
        "each",
        "every",
        "say",
        "said",
        "asking",
        "regarding",
        "disease",
        "diseases",
        "condition",
        "conditions",
        "problem",
        "problems",
        "detail",
        "details",
        "paragraph",
    }
)

HASH_DIM = 256


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


_VOWELS = frozenset("aeiou")


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) >= 3]


def token_set(text: str) -> set[str]:
    """Content words plus simple singular/plural stems so parent matches parents."""
    out: set[str] = set()
    for token in tokens(text):
        out.update(_stems(token))
    return out


def query_keys(text: str) -> tuple[set[str], list[tuple[str, str]]]:
    """Atoms plus splits of mashed words (maculardegeneration → macular + degeneration)."""
    atoms = token_set(text)
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for token in tokens(text):
        for left, right in _compound_parts(token):
            pair = (left, right)
            if pair not in seen:
                seen.add(pair)
                pairs.append(pair)
    return atoms, pairs


def _looks_word(word: str) -> bool:
    return len(word) >= 4 and any(char in _VOWELS for char in word)


def _compound_parts(word: str) -> list[tuple[str, str]]:
    if len(word) < 10:
        return []
    if len(word) < 14 and word.endswith(("tion", "sion", "ment", "ness", "ity")):
        return []
    parts: list[tuple[str, str]] = []
    for index in range(4, len(word) - 3):
        left, right = word[:index], word[index:]
        if _looks_word(left) and _looks_word(right):
            parts.append((left, right))
    return parts


def _stems(word: str) -> set[str]:
    forms = {word}
    if word.endswith("ies") and len(word) > 5:
        forms.add(word[:-3] + "y")
    elif word.endswith("es") and len(word) > 4:
        forms.add(word[:-2])
        forms.add(word[:-1])
    elif word.endswith("s") and len(word) > 4:
        forms.add(word[:-1])
    return forms


def content_overlap(query: str, passage: str) -> bool:
    """True when the question and passage share a real content word."""
    atoms, pairs = query_keys(query)
    if not atoms and not pairs:
        return False
    found = token_set(passage)
    hits = [token for token in atoms if token in found]
    if len(hits) >= 2 or (hits and max(len(token) for token in hits) >= 6):
        return True
    return any(left in found and right in found for left, right in pairs)


class HashEmbedder:
    """Signed token hashing. Stable across processes; no model download."""

    dim = HASH_DIM

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_hash_one(text, self.dim) for text in texts]


class MiniLMEmbedder:
    """Optional ``sentence-transformers`` MiniLM on CPU."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
        return [list(map(float, row)) for row in vectors]


def build_embedder(kind: str = "auto") -> Embedder:
    if kind == "hash":
        return HashEmbedder()
    if kind == "minilm":
        return MiniLMEmbedder()
    if kind == "auto":
        try:
            return MiniLMEmbedder()
        except Exception:
            log.info("sentence-transformers not available; using hashing embeddings")
            return HashEmbedder()
    raise ValueError(f"unknown embedder {kind!r}")


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(x * y for x, y in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(x * x for x in left))
    norm_right = math.sqrt(sum(y * y for y in right))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return dot / (norm_left * norm_right)


def vector_to_blob(vector: list[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def blob_to_vector(blob: bytes, dim: int) -> list[float]:
    if len(blob) != dim * 4:
        raise ValueError("embedding blob length does not match dim")
    return list(struct.unpack(f"<{dim}f", blob))


def _hash_one(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    for token in tokens(text):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:2], "little") % dim
        sign = 1.0 if digest[2] & 1 else -1.0
        vec[idx] += sign
    return vec
