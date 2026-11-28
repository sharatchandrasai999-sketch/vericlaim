"""Semantic cache (Phase 3).

The cache keys on the *policy question* — claim type + policy text —
never on raw PII. A hit means the policy interpretation was already
paid for, so the request costs ~$0 and skips the model entirely.

Embeddings are pluggable:
- ``HashingEmbedder`` (default): deterministic, stdlib-only TF hashing
  over tokens + bigrams. No model download, no API call, reproducible
  in the benchmark. It is a real similarity measure, not a keyword
  match — but it is not a transformer, and it is labelled as such.
- ``SentenceTransformerEmbedder``: a real transformer embedder, used
  when ``vericlaim[embeddings]`` is installed.

Entries expire after a TTL (default from settings). Similarity is
cosine over the embedding vectors.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from dataclasses import dataclass
from typing import Protocol

from vericlaim.config import settings
from vericlaim.errors import CacheError

DIM = 256
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    toks = _TOKEN_RE.findall(text.lower())
    return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:], strict=False)]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    # Clamp: float rounding can otherwise return 1.0000000000000002.
    return max(-1.0, min(1.0, dot / (na * nb)))


class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...


class HashingEmbedder:
    """Deterministic TF-hashing embedder. Same text -> same vector, always."""

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * DIM
        for token in _tokens(text):
            idx = int(hashlib.sha256(token.encode()).hexdigest(), 16) % DIM
            vector[idx] += 1.0
        norm = math.sqrt(sum(x * x for x in vector))
        return [x / norm for x in vector] if norm else vector


class SentenceTransformerEmbedder:
    """Transformer embedder (sentence-transformers). Lazy import."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise CacheError("SentenceTransformerEmbedder requires vericlaim[embeddings].") from exc
        self._model = SentenceTransformer(model_name)

    def embed(self, text: str) -> list[float]:
        return [float(x) for x in self._model.encode(text, normalize_embeddings=True)]


@dataclass
class CacheEntry:
    key: str
    value: str
    similarity: float


@dataclass
class _Stored:
    value: str
    vector: list[float]
    expires_at: float


class SemanticCache(Protocol):
    def lookup(self, query: str, *, threshold: float = 0.85) -> CacheEntry | None: ...
    def store(self, query: str, value: str) -> None: ...


class InMemorySemanticCache:
    """Embedding-backed in-memory cache with TTL."""

    def __init__(
        self,
        *,
        embedder: Embedder | None = None,
        ttl_seconds: int | None = None,
    ) -> None:
        self._embedder = embedder or HashingEmbedder()
        self._ttl = ttl_seconds if ttl_seconds is not None else settings.cache_ttl_seconds
        self._store: dict[str, _Stored] = {}

    @staticmethod
    def _normalise(query: str) -> str:
        return " ".join(query.strip().lower().split())

    def lookup(self, query: str, *, threshold: float = 0.85) -> CacheEntry | None:
        key = self._normalise(query)
        now = time.time()
        vector = self._embedder.embed(key)
        best: CacheEntry | None = None
        for stored_key, stored in list(self._store.items()):
            if stored.expires_at < now:
                del self._store[stored_key]
                continue
            similarity = _cosine(vector, stored.vector)
            if similarity >= threshold and (best is None or similarity > best.similarity):
                best = CacheEntry(key=stored_key, value=stored.value, similarity=similarity)
        return best

    def store(self, query: str, value: str) -> None:
        key = self._normalise(query)
        self._store[key] = _Stored(
            value=value,
            vector=self._embedder.embed(key),
            expires_at=time.time() + self._ttl,
        )

    def __len__(self) -> int:
        return len(self._store)
