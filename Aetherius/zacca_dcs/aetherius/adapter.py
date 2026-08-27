"""The boundary between Zacca-DCS and the licensed Aetherius engine.

SOURCE OF TRUTH: Jonathan Fleuren's Aetherius **GitHub** code, used under a commercial
license grant (LICENSE-THIRD-PARTY.md). We build from the canonical GitHub repo, NOT from
the public Hugging Face Space — that Space is a demo deployment plus a research "brain"
crystallized from Wikipedia/dreaming (wrong domain + CC BY-SA provenance). We take the
mechanism and grow our OWN credit-domain memory. See docs/aetherius-integration.md.

Everything in the DCS depends only on the `AetheriusEngine` Protocol below, so the
concrete engine can be:
  - embedded in-process  → local-agent mode / data residency (borrower data never leaves)
  - served behind a private endpoint → hosted mode
without any caller changing. We do NOT route regulated borrower data to the public HF
Space.
"""

from __future__ import annotations

from typing import Any, Protocol

from zacca_dcs.aetherius.signatures import AnalogyMatch, TopologicalSignature


class AetheriusEngine(Protocol):
    """The narrow surface of Aetherius the DCS actually uses.

    Deliberately a small slice: signature + analogy + contradiction + a memory library.
    NOT the autopoietic dreaming loop, the TPU Ricci-Fisher manifold flow, or the
    Wikipedia ingestion — those stay out of the product.
    """

    def compute_signature(self, payload: dict[str, Any]) -> TopologicalSignature: ...

    def find_analogy(
        self, signature: TopologicalSignature, *, top_k: int = 5
    ) -> list[AnalogyMatch]: ...

    def crystallize(self, signature: TopologicalSignature, *, signature_id: str) -> None:
        """Persist a signature into the credit-domain memory library (our brain, not his)."""

    def detect_contradiction(
        self, stated: dict[str, Any], observed: dict[str, Any]
    ) -> list[dict[str, Any]]: ...

    def relationship_graph(self, edges: list[tuple[str, str]]) -> Any:
        """A graph view (BFS `query_graph` / `cluster_around` / `find_path`) over an
        arbitrary relationship edge list — e.g. an application-linkage graph — reusing the
        engine's own traversal code. The home for the wedges' relationship-graph queries."""
        ...


def load_engine(data_directory: str, *, memory_domain: str = "credit") -> AetheriusEngine:
    """Construct the concrete engine (ReferenceAetheriusEngine).

    First-pass mapping is implemented in `reference_engine.py`. It runs once the reference
    slice is vendored (under the executed IP contribution) into `zacca_dcs.aetherius._vendor`
    and cloud-stripped; until then construction raises a clear, actionable NotImplementedError.

    Reality check baked into that impl: the reference has no topological engine, so
    `compute_signature` is a graph fingerprint (not homology), `find_analogy` is
    keyword/feature recall, and `detect_contradiction` stays a DCS wedge. See the
    reference_engine module header.
    """
    from zacca_dcs.aetherius.reference_engine import ReferenceAetheriusEngine

    return ReferenceAetheriusEngine(data_directory, memory_domain=memory_domain)
