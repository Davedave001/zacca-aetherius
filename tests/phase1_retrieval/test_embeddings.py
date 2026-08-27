"""Build Phase 1 — the dependency-free hashing embedding used by `find_similar_decisions`.

Not testing semantic quality (there's no learned model here) — testing the properties
the retriever actually depends on: determinism, a fixed dimensionality, sensible
similarity ordering, and safe handling of degenerate input.
"""

from __future__ import annotations

import pytest

from zacca_dcs.retrieval.embeddings import cosine_similarity, embed


def test_embed_is_deterministic_across_calls() -> None:
    assert embed(["loan stacking across three tills"]) == embed(["loan stacking across three tills"])


def test_embed_respects_the_requested_dimensionality() -> None:
    [vector] = embed(["short text"], dimensions=32)
    assert len(vector) == 32


def test_embed_output_is_l2_normalised() -> None:
    [vector] = embed(["guarantor chain cascade risk in a SACCO"])
    norm_sq = sum(v * v for v in vector)
    assert norm_sq == pytest.approx(1.0, abs=1e-9)


def test_empty_text_embeds_to_a_zero_vector() -> None:
    [vector] = embed([""])
    assert vector == [0.0] * len(vector)


def test_identical_text_is_maximally_similar() -> None:
    [a] = embed(["stated income does not match M-Pesa inflows"])
    [b] = embed(["stated income does not match M-Pesa inflows"])
    assert cosine_similarity(a, b) == pytest.approx(1.0, abs=1e-9)


def test_shared_vocabulary_scores_higher_than_unrelated_text() -> None:
    [query] = embed(["guarantor chain cascade risk across SACCO members"])
    [related] = embed(["cascade risk observed in the SACCO guarantor chain last quarter"])
    [unrelated] = embed(["quarterly office rent invoice payment"])
    assert cosine_similarity(query, related) > cosine_similarity(query, unrelated)


def test_cosine_similarity_rejects_mismatched_lengths() -> None:
    with pytest.raises(ValueError, match="length mismatch"):
        cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])


def test_cosine_similarity_zero_vector_is_zero_not_a_crash() -> None:
    zero = [0.0] * 8
    [other] = embed(["anything"], dimensions=8)
    assert cosine_similarity(zero, other) == 0.0
