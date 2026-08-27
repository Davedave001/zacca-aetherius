"""Value types the Aetherius engine produces. Pure data — no licensed code here.

These are the outputs the rest of the DCS consumes. Keeping them in their own module
means callers (wedges, retrieval) depend on plain dataclasses, not on the engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TopologicalSignature:
    """A borrower/application's behavioural fingerprint — the re-identification moat.

    Derived from the *shape* of behaviour/relationships, so it survives a borrower
    changing name/SIM/device (loan-hopping) and binds coordinated rings (fraud). The
    persistent-memory library is a store of these; `find_analogy` matches against it.
    """

    betti: tuple[int, ...]          # persistent-homology Betti numbers
    gm_hash: str                    # stable content hash of the stabilized signature
    dim: int                        # graph size the signature was computed over
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AnalogyMatch:
    """A hit from matching a signature against the crystallized memory library."""

    signature_id: str               # id of the matched prior signature
    similarity: float               # 0..1
    matched_features: list[str]     # which structural features aligned (for the audit trail)
