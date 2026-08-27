"""Build Phase 3 — Aetherius signature / re-identification round-trips.

Runs against the real vendored mapping (`ReferenceAetheriusEngine` over the cloud-stripped
`OntologyQueryEngine` + `SecondaryBrain`). No third-party deps and no cloud calls — pure
stdlib file I/O in a temp dir.

Honest scope (see reference_engine.py header): `compute_signature` is a graph-shape
fingerprint, not homology, and `find_analogy` is feature-overlap recall. These tests pin
the two properties the re-identification loop needs from *this* mapping:
  1. Determinism   — same relationship graph → same signature.
  2. Shape recall  — a second subject with the same graph shape but different node labels
                     is recalled after the first is crystallized (the loan-hopper who
                     resets surface identifiers but keeps the same behavioural shape).
"""

from __future__ import annotations

from zacca_dcs.aetherius.adapter import load_engine

# A 4-node ring-plus-tail graph, and the SAME shape with different node labels.
_SHAPE_A = {"edges": [["a", "b"], ["b", "c"], ["c", "a"], ["c", "d"]]}
_SHAPE_A_RELABELLED = {"edges": [["x", "y"], ["y", "z"], ["z", "x"], ["z", "w"]]}
# A structurally DIFFERENT 4-node graph (a path, no triangle) — must not collide with A.
_PATH_4 = {"edges": [["p", "q"], ["q", "r"], ["r", "s"]]}
_DIFFERENT_SHAPE = {"edges": [["p", "q"]]}


def test_signature_is_deterministic(tmp_path) -> None:
    eng = load_engine(str(tmp_path))
    s1 = eng.compute_signature(_SHAPE_A)
    s2 = eng.compute_signature(_SHAPE_A)
    assert s1.gm_hash == s2.gm_hash
    assert s1.betti == s2.betti == ()  # placeholder: no homology is computed


def test_same_shape_different_labels_share_hash(tmp_path) -> None:
    eng = load_engine(str(tmp_path))
    assert eng.compute_signature(_SHAPE_A).gm_hash == eng.compute_signature(
        _SHAPE_A_RELABELLED
    ).gm_hash


def test_crystallize_then_find_analogy_roundtrip(tmp_path) -> None:
    """Crystallize borrower-001, then a same-shape/new-label subject recalls it."""
    eng = load_engine(str(tmp_path))

    sig = eng.compute_signature(_SHAPE_A)
    eng.crystallize(sig, signature_id="borrower-001")

    query = eng.compute_signature(_SHAPE_A_RELABELLED)  # reset identifiers, same shape
    matches = eng.find_analogy(query, top_k=5)

    assert any(m.signature_id == "borrower-001" for m in matches)
    top = next(m for m in matches if m.signature_id == "borrower-001")
    assert top.similarity > 0
    assert top.matched_features  # the shared shape tokens are surfaced for the audit trail


def test_distinct_shapes_have_distinct_hashes(tmp_path) -> None:
    """The whole point of the WL upgrade: a ring+tail must not collide with a path."""
    eng = load_engine(str(tmp_path))
    assert eng.compute_signature(_SHAPE_A).gm_hash != eng.compute_signature(_PATH_4).gm_hash


def test_different_shape_is_not_recalled(tmp_path) -> None:
    """Crystallizing shape A must not produce a false analogy hit for a different shape."""
    eng = load_engine(str(tmp_path))
    eng.crystallize(eng.compute_signature(_SHAPE_A), signature_id="borrower-001")
    matches = eng.find_analogy(eng.compute_signature(_PATH_4), top_k=5)
    assert all(m.signature_id != "borrower-001" for m in matches)


def test_find_analogy_empty_memory_returns_nothing(tmp_path) -> None:
    eng = load_engine(str(tmp_path))
    assert eng.find_analogy(eng.compute_signature(_SHAPE_A)) == []
