"""Build Phase 1 — `find_similar_decisions` (retriever.py).

Precedent retrieval must (1) route through the same enforced consent+audit path as
every other connector — no special-cased bypass — and (2) surface pointers/evidence
(decision id + similarity + summary), never a re-stated verdict.
"""

from __future__ import annotations

import pytest

from zacca_dcs.governance.consent import ConsentError, ConsentRecord
from zacca_dcs.retrieval.retriever import PrecedentStore, SimilarDecisionsRetriever


def _consent() -> ConsentRecord:
    return ConsentRecord(
        subject_pseudo_id="b1", lawful_basis="consent", scope=["decision_precedent"], granted=True
    )


def _store_with_precedents() -> PrecedentStore:
    store = PrecedentStore()
    store.add("d-001", "guarantor chain cascade risk flagged across three SACCO members")
    store.add("d-002", "quarterly office rent invoice payment reconciliation")
    return store


def test_precedent_search_requires_consent_like_every_other_connector() -> None:
    retriever = SimilarDecisionsRetriever(store=_store_with_precedents())
    with pytest.raises(ConsentError):
        retriever.retrieve(consent=None, case_summary="cascade risk in guarantor chain")


def test_precedent_search_ranks_the_closer_match_first() -> None:
    retriever = SimilarDecisionsRetriever(store=_store_with_precedents())
    result = retriever.retrieve(
        consent=_consent(), case_summary="possible cascade risk across a SACCO guarantor chain"
    )
    assert result.payload[0]["decision_id"] == "d-001"
    assert result.payload[0]["similarity"] >= result.payload[-1]["similarity"]


def test_precedent_search_returns_pointers_not_a_verdict() -> None:
    retriever = SimilarDecisionsRetriever(store=_store_with_precedents())
    result = retriever.retrieve(consent=_consent(), case_summary="cascade risk in guarantor chain")
    for match in result.payload:
        assert set(match) == {"decision_id", "similarity", "summary"}
        assert set(match).isdisjoint({"score", "verdict", "decision", "approved", "denied"})


def test_empty_precedent_store_is_zero_confidence_not_an_error() -> None:
    retriever = SimilarDecisionsRetriever(store=PrecedentStore())
    result = retriever.retrieve(consent=_consent(), case_summary="anything at all")
    assert result.payload == []
    assert result.confidence == 0.0


def test_top_k_is_respected() -> None:
    store = PrecedentStore()
    for i in range(10):
        store.add(f"d-{i:03d}", f"case number {i} about cascade risk")
    retriever = SimilarDecisionsRetriever(store=store)
    result = retriever.retrieve(consent=_consent(), case_summary="cascade risk", top_k=3)
    assert len(result.payload) == 3
