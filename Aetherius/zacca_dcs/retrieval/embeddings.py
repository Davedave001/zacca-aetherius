"""Three-tier embedding pattern (Build Phase 1; RAG rails doc §3).

Not three embedding *models* — three deployment *tiers* of the same retrieval layer,
the pilot-progression ladder (plan §6):

    1. read-only connector   — retrieve only, write back nothing but the decision
    2. shadow-mode overlay   — run alongside the lender's process, emit "% agreement"
                               (read that metric skeptically — agreement != correctness)
    3. embedded decisioning  — only once trust is established

This module owns embedding/similarity used by `find_similar_decisions`.
"""

from __future__ import annotations

import hashlib
import math
from enum import IntEnum
from typing import Sequence


class EmbeddingTier(IntEnum):
    READ_ONLY = 1
    SHADOW = 2
    EMBEDDED = 3


_DIMENSIONS = 256


def _tokenize(text: str) -> list[str]:
    normalized = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return [token for token in normalized.split() if token]


def embed(texts: Sequence[str], *, dimensions: int = _DIMENSIONS) -> list[list[float]]:
    """Deterministic, dependency-free feature-hashed bag-of-words embedding.

    Not a learned semantic embedding — each token hashes into a fixed-size vector
    (sign-weighted, so hash collisions partially cancel rather than only ever adding),
    then the result is L2-normalised. CPU-only, no model download, reproducible across
    processes — good enough for "structurally similar prior case" recall without pulling
    in an ML dependency. Swap for a learned model behind this same signature once the
    retrieval layer's recall quality actually needs it.
    """
    vectors: list[list[float]] = []
    for text in texts:
        vector = [0.0] * dimensions
        for token in _tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(v * v for v in vector))
        vectors.append([v / norm for v in vector] if norm else vector)
    return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity between two equal-length vectors. 0.0 if either is a zero vector."""
    if len(a) != len(b):
        raise ValueError(f"vector length mismatch: {len(a)} vs {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)
