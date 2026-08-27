"""First-pass concrete `AetheriusEngine`, mapped onto the real reference APIs.

This wires the two genuinely reusable reference components onto the Protocol:

  - `OntologyQueryEngine` (BFS graph walk / `cluster_around` / `find_path`)  → graph recall
  - `SecondaryBrain`     (domain-partitioned persistent memory)             → crystallize + recall

═══════════════════════════════════════════════════════════════════════════════════════
HONEST MAPPING NOTES — read before trusting any of this (see Aetherius-reference/README.md)
═══════════════════════════════════════════════════════════════════════════════════════
The reference has **no topological / Betti / homology engine** (confirmed absent in both
the GitHub repo and the HF Space). Its "memory match" is *keyword + graph adjacency*, not
signature similarity. Consequences, made explicit rather than hidden:

  • compute_signature() → a WEISFEILER-LEHMAN graph fingerprint (label-invariant colour
    refinement). Distinct graph shapes separate; same-shape/relabelled graphs collide. It is
    still NOT persistent homology — `betti` is left EMPTY on purpose — but it is a real
    structural signature, not just bucketed counts. Ours, CPU-only.
  • find_analogy() → KEYWORD / FEATURE-OVERLAP recall over the crystallized memory
    (SecondaryBrain domain search). NOT topological-similarity matching.
  • detect_contradiction() → NOT provided by the reference. `axiomatic_resolver` is a
    philosophical axiom-conflict tool, not credit contradiction. Stays a DCS wedge
    (wedges/contradiction/). This method raises and points there.

CLOUD-STRIPPED: this adapter calls ONLY the reference's pure-file, no-API methods
(`append_concept` / `ingest` with no models, `search`, `query_graph`, `cluster_around`,
`find_path`). It NEVER invokes the reference's Gemini/GCP paths — borrower data must never
leave the lender's environment.

STATUS: reviewable draft. It runs once the reference is (1) vendored into this package under
the executed IP contribution, at `zacca_dcs.aetherius._vendor`, and (2) cloud-stripped — the
vendored `services.config` must be a minimal stub exposing only `DATA_DIR` (no genai / GCP
import side effects). Until then construction raises a clear error.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

from zacca_dcs.aetherius.signatures import AnalogyMatch, TopologicalSignature

_MEMORY_DOMAIN_DEFAULT = "credit"


def _stable_hash(text: str) -> str:
    """Deterministic short hash — same input, same output across processes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _wl_fingerprint(
    edges: list[tuple[str, str]],
    extra_nodes: list[str] | None = None,
    *,
    iterations: int = 3,
    max_tokens: int = 64,
) -> tuple[int, int, str, list[str], dict[int, int]]:
    """Weisfeiler-Lehman graph fingerprint — label-invariant, CPU-only, no deps, ours.

    Iterative colour refinement: each round a node's colour becomes a hash of its own
    colour plus the sorted multiset of its neighbours' colours. After `iterations` rounds,
    the multiset of colours characterises the graph's *shape* independent of node names —
    so isomorphic graphs (same behaviour, relabelled identifiers) collide, while
    structurally distinct graphs almost always separate. This is our own signature; it is
    NOT persistent homology (`betti` stays empty).

    Returns (n_nodes, n_edges, gm_hash, feature_tokens, degree_histogram):
      - gm_hash        : exact hash of the canonical colour multiset → exact re-identification
      - feature_tokens : distinct colours → graded feature-overlap recall in find_analogy
                         (identical shapes share all tokens; similar shapes share some)
    """
    # Build an undirected simple graph (dedupe edges, drop self-loops).
    adj: dict[str, set[str]] = {}
    edge_set: set[tuple[str, str]] = set()
    for a, b in edges:
        a, b = str(a), str(b)
        if a == b:
            continue
        edge_set.add((a, b) if a < b else (b, a))
    for a, b in edge_set:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    for n in extra_nodes or []:
        adj.setdefault(str(n), set())

    n_nodes = len(adj)
    n_edges = len(edge_set)
    if n_nodes == 0:
        return 0, 0, _stable_hash("0|0|[]"), [], {}

    # Initial colour = degree (a label-invariant starting point), then refine.
    labels = {n: str(len(neigh)) for n, neigh in adj.items()}
    for _ in range(iterations):
        nxt: dict[str, str] = {}
        for n, neigh in adj.items():
            neighbour_colours = ",".join(sorted(labels[m] for m in neigh))
            nxt[n] = _stable_hash(f"{labels[n]}|{neighbour_colours}")
        labels = nxt

    colour_counts = Counter(labels.values())
    canonical = sorted(colour_counts.items())  # deterministic (colour, count) list
    gm_hash = _stable_hash(f"{n_nodes}|{n_edges}|{canonical}")

    # Distinct colours as recall tokens (most frequent first, capped).
    ordered = [c for c, _ in colour_counts.most_common(max_tokens)]
    feature_tokens = [f"wl:{c}" for c in ordered]

    degree_hist = dict(Counter(len(neigh) for neigh in adj.values()))
    return n_nodes, n_edges, gm_hash, feature_tokens, degree_hist


class ReferenceAetheriusEngine:
    """Concrete `AetheriusEngine` backed by the (vendored, cloud-stripped) reference slice."""

    def __init__(
        self,
        data_directory: str,
        *,
        memory_domain: str = _MEMORY_DOMAIN_DEFAULT,
    ) -> None:
        self._data_directory = data_directory
        self._memory_domain = memory_domain

        # Lazy import of the vendored reference. Fails loudly until it's vendored + stripped.
        try:
            from zacca_dcs.aetherius._vendor.ontology_query_engine import OntologyQueryEngine
            from zacca_dcs.aetherius._vendor.secondary_brain import SecondaryBrain
        except Exception as exc:  # noqa: BLE001 — surface the real cause to the caller
            raise NotImplementedError(
                "Aetherius reference not vendored/cloud-stripped yet. "
                "Vendor the June-06-2026 slice into zacca_dcs/aetherius/_vendor/ under the "
                "executed IP contribution, with a stubbed services.config (DATA_DIR only, no "
                "genai/GCP). See Aetherius-reference/README.md and LICENSE-THIRD-PARTY.md §1. "
                f"Underlying import error: {exc!r}"
            ) from exc

        # `models={}` → every model-calling path in SecondaryBrain guards on `if not model`
        # and no-ops, so ingest/search stay pure-file and never touch Gemini.
        self._ontology = OntologyQueryEngine(data_directory=data_directory)
        self._brain = SecondaryBrain(data_directory=data_directory, models={})

    # ── Protocol: signature ──────────────────────────────────────────────────────────────

    def compute_signature(self, payload: dict[str, Any]) -> TopologicalSignature:
        """Weisfeiler-Lehman graph fingerprint of a relationship set. NOT homology.

        payload accepts either:
          - {"edges": [[a, b], ...], "nodes": [...]}      — an explicit relationship graph
                                                            (optional isolated `nodes`), or
          - {"start_concept": "...", "max_depth": 3}      — pull a subgraph from the ontology
        """
        edges = payload.get("edges")
        if edges is None and payload.get("start_concept"):
            edges = self._edges_from_ontology(
                payload["start_concept"], int(payload.get("max_depth", 3))
            )
        edges = [tuple(e) for e in (edges or [])]

        n_nodes, n_edges, gm_hash, tokens, degree_hist = _wl_fingerprint(
            edges, payload.get("nodes")
        )
        return TopologicalSignature(
            betti=(),  # deliberately empty: no persistent homology was computed
            gm_hash=gm_hash,
            dim=n_nodes,
            meta={
                "method": "wl_graph_fingerprint_v1",
                "note": "Weisfeiler-Lehman colour-refinement hash; graph shape, not homology",
                "n_edges": n_edges,
                "degree_histogram": degree_hist,
                "feature_tokens": tokens,
            },
        )

    def _edges_from_ontology(self, start_concept: str, max_depth: int) -> list[tuple[str, str]]:
        """Use OntologyQueryEngine's BFS walk to materialise a subgraph edge list."""
        result = self._ontology.query_graph(start_concept, max_depth=max_depth)
        subgraph = result.get("subgraph", {})
        edges: list[tuple[str, str]] = []
        for concept, node in subgraph.items():
            for neighbour in node.get("related_concepts", []):
                if neighbour in subgraph:
                    edges.append((concept, neighbour))
        return edges

    # ── Protocol: crystallize (SecondaryBrain persistence) ───────────────────────────────

    def crystallize(self, signature: TopologicalSignature, *, signature_id: str) -> None:
        """Persist a signature into the credit-domain memory via SecondaryBrain.

        Maps the signature onto the reference's SQT-entry shape and calls `ingest`, which
        is API-safe here because `models={}` disables every model-calling branch.
        """
        sqt_data = {
            "sqt": signature_id,
            "summary": signature.gm_hash,
            "tags": list(signature.meta.get("feature_tokens", [])),
            "domain": self._memory_domain,
        }
        self._brain.ingest(sqt_data, "")  # raw_text unused on the pure path

    # ── Protocol: find_analogy (keyword/feature recall over the memory) ──────────────────

    def find_analogy(
        self, signature: TopologicalSignature, *, top_k: int = 5
    ) -> list[AnalogyMatch]:
        """Recall crystallized signatures sharing feature tokens with `signature`.

        Feature-overlap recall via the reference's per-domain search — NOT topological
        similarity. Similarity is the normalised keyword-match score.
        """
        layer = self._brain.domain_layers.get(self._memory_domain)
        if layer is None:
            return []

        keywords = list(signature.meta.get("feature_tokens", []))
        if not keywords:
            return []

        raw = layer.search(keywords, top_k=top_k)  # list[{"score", "type", "entry"}]
        max_score = max((r["score"] for r in raw), default=0) or 1
        matches: list[AnalogyMatch] = []
        for r in raw:
            entry = r["entry"]
            matched = [k for k in keywords if k in entry.get("tags", [])]
            matches.append(
                AnalogyMatch(
                    signature_id=entry.get("sqt", ""),
                    similarity=round(r["score"] / max_score, 4),
                    matched_features=matched,
                )
            )
        return matches

    # ── Graph calls surfaced for the wedges ──────────────────────────────────────────────

    def relationship_graph(self, edges: list[tuple[str, str]]) -> Any:
        """Build a graph view over an arbitrary relationship edge list (e.g. an
        application-linkage graph) using the vendored engine's own BFS / cluster / path
        code — reusing their traversal algorithms on OUR data, without touching the
        ontology legend files. Returns an OntologyQueryEngine exposing `query_graph`,
        `cluster_around`, and `find_path`.
        """
        from zacca_dcs.aetherius._vendor.ontology_query_engine import OntologyQueryEngine

        view = OntologyQueryEngine(data_directory=self._data_directory)
        graph: dict[str, dict[str, Any]] = {}
        for a, b in edges:
            a, b = str(a), str(b)
            graph.setdefault(a, {"definition": "", "domain": "", "related_concepts": []})
            graph.setdefault(b, {"definition": "", "domain": "", "related_concepts": []})
            if b not in graph[a]["related_concepts"]:
                graph[a]["related_concepts"].append(b)
            if a not in graph[b]["related_concepts"]:
                graph[b]["related_concepts"].append(a)
        view.graph = graph
        view._loaded = True  # graph is injected; skip the file-load path
        return view

    def graph_neighbourhood(self, concept: str) -> dict:
        """Wrap of OntologyQueryEngine.cluster_around over the ONTOLOGY graph (concepts)."""
        return self._ontology.cluster_around(concept)

    def graph_path(self, concept_a: str, concept_b: str) -> dict:
        """Wrap of OntologyQueryEngine.find_path over the ONTOLOGY graph (concepts)."""
        return self._ontology.find_path(concept_a, concept_b)

    # ── Protocol: detect_contradiction — NOT from the reference ──────────────────────────

    def detect_contradiction(
        self, stated: dict[str, Any], observed: dict[str, Any]
    ) -> list[dict[str, Any]]:
        raise NotImplementedError(
            "The reference provides no credit-contradiction detector "
            "(axiomatic_resolver is a philosophical axiom-conflict tool). "
            "Build this in wedges/contradiction/detector.py, not here."
        )
