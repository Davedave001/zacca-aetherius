"""`find_similar_decisions` — prior-decision precedent retrieval (Build Phase 1).

Surfaces past decisions structurally similar to the current case so an underwriter sees
precedent. Uses embeddings.embed against an in-memory precedent store populated from
Phase 2 decision-graph crystallizations. Returns pointers/evidence, never "here is the
answer" (CLEANROOM.md §3).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector
from zacca_dcs.retrieval.embeddings import cosine_similarity, embed


@dataclass
class PrecedentMatch:
    decision_id: str
    similarity: float
    summary: str


@dataclass
class _PrecedentRecord:
    decision_id: str
    summary: str
    embedding: list[float] = field(default_factory=list)


class PrecedentStore:
    """In-memory precedent library.

    Holds only already-redacted case summaries (never raw borrower PII, CLEANROOM.md
    §2) — the natural home for this is Phase 2's decision-graph crystallizations, one
    summary per resolved case.
    """

    def __init__(self) -> None:
        self._records: list[_PrecedentRecord] = []

    def add(self, decision_id: str, summary: str) -> None:
        [embedding] = embed([summary])
        self._records.append(
            _PrecedentRecord(decision_id=decision_id, summary=summary, embedding=embedding)
        )

    def search(self, query_embedding: list[float], *, top_k: int) -> list[PrecedentMatch]:
        matches = [
            PrecedentMatch(
                decision_id=record.decision_id,
                similarity=round(cosine_similarity(query_embedding, record.embedding), 4),
                summary=record.summary,
            )
            for record in self._records
        ]
        matches.sort(key=lambda match: match.similarity, reverse=True)
        return matches[:top_k]

    def __len__(self) -> int:
        return len(self._records)


class SimilarDecisionsRetriever(ReadOnlyConnector):
    name = "find_similar_decisions"
    description = "Retrieve prior decisions structurally similar to the current case, as precedent."
    data_category = "decision_precedent"

    def __init__(self, store: PrecedentStore) -> None:
        self._store = store

    def _fetch(self, *, case_summary: str, top_k: int = 5) -> ToolResult:
        [query_embedding] = embed([case_summary])
        matches = self._store.search(query_embedding, top_k=top_k)
        return ToolResult(
            payload=[vars(match) for match in matches],
            # No precedent at all is a real confidence signal — an empty store means
            # nothing to compare against, so the gate should treat this as low-confidence.
            confidence=matches[0].similarity if matches else 0.0,
            source="precedent_store",
            metadata={"n_candidates": len(self._store), "n_matches": len(matches)},
        )
