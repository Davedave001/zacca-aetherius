"""Loan-stacking / fraud-ring detection (Build Phase 3a).

The strongest wedge on technical merits — a genuine graph-topology problem (plan §5).
Applications are linked by SHARED HASHED identifiers (device, SIM, M-Pesa reference,
guarantor overlap, near-duplicate text). Coordinated rings surface as dense clusters that
exact-match rules miss; the graph sharpens with every observed relationship.

Three hardened signals here:
  • Edge weight = how many identifier types two applications share. Two apps sharing a
    device AND an M-Pesa ref are a stronger link than sharing one — this feeds cluster
    strength and ranking.
  • Spectral cohesion = the algebraic connectivity (Fiedler value λ₂ of the graph
    Laplacian) of the cluster. Unlike raw edge density it measures how *robustly* connected
    a ring is — a tight clique scores high, a fragile chain/bridge scores low even at the
    same density. This is the graph-Laplacian spectral-gap primitive from the PMCA engine,
    computed here on CPU via numpy.
  • Single-value fan-out = one identifier value (classically one DEVICE) tied to many
    DISTINCT applicants. Counting *distinct applicants* (not applications) is the guard that
    stops one person legitimately reapplying from their own phone from tripping the flag.

Output: flagged clusters + fan-out flags — a graph and flags, never a decision (CLEANROOM.md §3).
Relationship-graph queries (neighbourhood, path) are delegated to the Aetherius engine.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from zacca_dcs.aetherius.adapter import AetheriusEngine
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal

try:  # numpy powers the spectral cohesion; the wedge degrades gracefully without it
    import numpy as _np
except ImportError:  # pragma: no cover
    _np = None


@dataclass
class RingFlag:
    cluster_id: str
    member_application_ids: list[str]
    distinct_applicants: int        # distinct applicant identities in the cluster (the fraud dial)
    shared_signals: list[str]       # which linkage types bind the cluster
    density: float                  # edge density 0..1 (fraction of possible pairs linked) — descriptive
    algebraic_connectivity: float   # Fiedler value λ₂ of the cluster Laplacian — robust cohesion
    avg_shared_signals: float       # mean edge weight — identifier types per link
    max_shared_signals: int         # strongest single link in the cluster
    fanout_values: list[str]        # identifier values inside the cluster that fan out to many applicants
    severity: str                   # "low" | "watch" | "elevated" | "high" — combined band
    severity_score: int             # transparent points behind the band (reconstructable)
    evidence_graph_ref: str | None = None


@dataclass
class FanOutFlag:
    signal_type: str                # "device", "sim", "mpesa", ...
    value_ref: str                  # "{signal_type}:{value_hash}" — pseudonymised evidence pointer
    application_ids: list[str]
    distinct_applicants: int        # distinct applicant identities on this ONE value
    severity: str                   # "watch" | "elevated" | "high"


def _fanout_severity(distinct_applicants: int) -> str:
    if distinct_applicants >= 10:
        return "high"
    if distinct_applicants >= 5:
        return "elevated"
    return "watch"


def _algebraic_connectivity(nodes: list[str], adj: dict[str, set[str]]) -> float:
    """Fiedler value λ₂ — the second-smallest eigenvalue of the cluster's graph Laplacian.

    λ₂ > 0 iff the cluster is connected, and larger λ₂ means it is *harder to disconnect*
    (a clique scores high, a chain/bridge scores low). This is the graph-Laplacian
    spectral-gap primitive from the PMCA engine (their NetworkX algebraic-connectivity),
    computed here on CPU with numpy. Returns 0.0 for <2 nodes or if numpy is unavailable —
    the caller then falls back to density for cohesion.
    """
    n = len(nodes)
    if n < 2 or _np is None:
        return 0.0
    index = {node: i for i, node in enumerate(nodes)}
    laplacian = _np.zeros((n, n))
    for node in nodes:
        degree = 0
        for neighbour in adj.get(node, ()):
            if neighbour in index and neighbour != node:
                laplacian[index[node], index[neighbour]] = -1.0
                degree += 1
        laplacian[index[node], index[node]] = degree
    eigenvalues = _np.linalg.eigvalsh(laplacian)  # symmetric → real, ascending
    return float(eigenvalues[1])


# ── Ring severity: transparent, weight-thresholded scoring ───────────────────────────────
# Each dimension contributes points; the total is banded. Named thresholds so it's tunable
# and a reviewer can reconstruct the band. distinct_applicants <= 1 is a hard "low" floor —
# one person reapplying from their own device is never a ring, whatever the other signals.
_APPLICANT_POINTS = ((5, 3), (3, 2), (2, 1))   # distinct applicants: >=5 →3, >=3 →2, >=2 →1
_LINK_POINTS = ((3, 2), (2, 1))                # avg shared identifier types: >=3 →2, >=2 →1
_TIGHT_COHESION = 0.5                           # normalised λ₂ (λ₂/n) at/above this → +1
_FANOUT_POINTS = 1                              # cluster contains a single-value fan-out → +1
_SEVERITY_BANDS = ((5, "high"), (3, "elevated"), (1, "watch"))


def _ring_severity(
    *, distinct_applicants: int, avg_shared_signals: float, cohesion: float, has_fanout: bool
) -> tuple[str, int]:
    """Combine the ring signals into a single (band, score). Pure thresholds — no opaque
    weighting — so the score is fully explainable for human review. `cohesion` is the
    normalised algebraic connectivity λ₂/n (1.0 for a clique, small for a fragile chain)."""
    score = 0
    for threshold, points in _APPLICANT_POINTS:
        if distinct_applicants >= threshold:
            score += points
            break
    for threshold, points in _LINK_POINTS:
        if avg_shared_signals >= threshold:
            score += points
            break
    if cohesion >= _TIGHT_COHESION:
        score += 1
    if has_fanout:
        score += _FANOUT_POINTS

    if distinct_applicants <= 1:
        return "low", score  # benign-reapplication floor
    for threshold, band in _SEVERITY_BANDS:
        if score >= threshold:
            return band, score
    return "low", score


class FraudRingGraph:
    """Persistent relationship graph across applications, built from shared linkage signals."""

    def __init__(self, engine: AetheriusEngine | None = None) -> None:
        self._engine = engine
        self._app_ids: set[str] = set()
        self._app_applicant: dict[str, str] = {}                 # application_id -> applicant identity
        self._groups: dict[tuple[str, str], list[str]] = {}      # (signal_type, value) -> [application_id]
        self._agent_explained_groups: dict[tuple[str, str], list[str]] = {}
        self._adj: dict[str, set[str]] = {}
        self._shared: dict[tuple[str, str], set[str]] = defaultdict(set)  # edge -> {signal_type,...}

    def ingest(self, applications: list[Application], signals: list[LinkageSignal]) -> None:
        """Connect any two applications that share the same hashed value for some signal.

        Grouping by (signal_type, value_hash) links every application in a group — that's how
        a shared device/SIM/M-Pesa ref becomes an edge, and how a ring becomes a cluster. The
        group itself is retained so single-value fan-outs can be flagged with their cause.

        A group whose EVERY signal declares `source="authorized_agent"` is excluded from
        graph-building entirely — the same "known benign pattern" floor `_ring_severity`
        already applies to one applicant reapplying from their own device, extended to a
        known bookkeeping bot/aggregator reusing its own device or reference id across
        every real, distinct client it serves. A MIXED group (some agent-sourced signals,
        some not) is NOT excluded: that mismatch is exactly the kind of ambiguity worth
        flagging for review, not silently excusing. Excluded groups are kept, not dropped
        — see `agent_explained_groups()` — so a reviewer can see what was filtered and why.
        """
        self._app_ids = {a.application_id for a in applications}
        self._app_applicant = {a.application_id: a.applicant_pseudo_id for a in applications}
        self._adj = {}
        self._shared = defaultdict(set)

        groups: dict[tuple[str, str], list[str]] = defaultdict(list)
        group_sources: dict[tuple[str, str], set[str]] = defaultdict(set)
        for s in signals:
            key = (s.signal_type, s.value_hash)
            groups[key].append(s.application_id)
            group_sources[key].add(s.source)
        all_groups = {k: sorted(set(v)) for k, v in groups.items()}

        self._agent_explained_groups = {
            k: v for k, v in all_groups.items() if group_sources[k] == {"authorized_agent"}
        }
        self._groups = {k: v for k, v in all_groups.items() if k not in self._agent_explained_groups}

        for (signal_type, _value), members in self._groups.items():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    self._adj.setdefault(a, set()).add(b)
                    self._adj.setdefault(b, set()).add(a)
                    self._shared[_key(a, b)].add(signal_type)

    def agent_explained_groups(self) -> dict[tuple[str, str], list[str]]:
        """Shared-identifier groups excluded from ring/fan-out consideration because every
        signal in the group came from a known, authorized agent — transparency for a
        reviewer, not a silent filter. Keys are (signal_type, value_hash)."""
        return dict(self._agent_explained_groups)

    def edges(self) -> list[tuple[str, str]]:
        """Deduplicated undirected edge list — also what the engine graph view is built from."""
        seen: set[tuple[str, str]] = set()
        for a, neighbours in self._adj.items():
            for b in neighbours:
                seen.add(_key(a, b))
        return sorted(seen)

    def _applicants_of(self, application_ids) -> set[str]:
        """Map applications to their distinct applicant identities (fallback: the app id)."""
        return {self._app_applicant.get(a, a) for a in application_ids}

    # ── ring detection (hardened) ────────────────────────────────────────────────────────

    def detect_rings(
        self,
        *,
        min_size: int = 2,
        min_shared_types: int = 1,
        min_fanout_applicants: int = 3,
    ) -> list[RingFlag]:
        """Connected components of the linkage graph, weighted and ranked by fraud signal.

        Ranking prioritises DISTINCT APPLICANTS (the real fraud dimension), then link strength
        (avg shared identifier types), then size — not raw node count, so a big cluster of one
        applicant's own reapplications sinks below a small ring of many distinct people.
        """
        visited: set[str] = set()
        rings: list[RingFlag] = []
        edges = self.edges()

        for start in sorted(self._adj):
            if start in visited:
                continue
            component = self._bfs_component(start, visited)
            if len(component) < min_size:
                continue
            comp_set = set(component)
            member_edges = [e for e in edges if e[0] in comp_set and e[1] in comp_set]
            shared_types = sorted({t for e in member_edges for t in self._shared.get(e, set())})
            if len(shared_types) < min_shared_types:
                continue

            weights = [len(self._shared.get(e, set())) for e in member_edges]
            possible = len(component) * (len(component) - 1) / 2
            fanouts = sorted(
                f"{stype}:{value}"
                for (stype, value), members in self._groups.items()
                if set(members) <= comp_set
                and len(self._applicants_of(members)) >= min_fanout_applicants
            )

            distinct = len(self._applicants_of(component))
            density = round(len(member_edges) / possible, 3) if possible else 0.0
            avg_shared = round(sum(weights) / len(weights), 3) if weights else 0.0
            lambda2 = _algebraic_connectivity(component, self._adj)
            # Normalise λ₂ to [0,1] (a clique on n nodes has λ₂ = n); fall back to density
            # when numpy is unavailable so cohesion still means something.
            cohesion = (lambda2 / len(component)) if lambda2 > 0 else density
            severity, severity_score = _ring_severity(
                distinct_applicants=distinct,
                avg_shared_signals=avg_shared,
                cohesion=cohesion,
                has_fanout=bool(fanouts),
            )

            rings.append(
                RingFlag(
                    cluster_id=f"ring-{len(rings) + 1:03d}",
                    member_application_ids=sorted(component),
                    distinct_applicants=distinct,
                    shared_signals=shared_types,
                    density=density,
                    algebraic_connectivity=round(lambda2, 3),
                    avg_shared_signals=avg_shared,
                    max_shared_signals=max(weights) if weights else 0,
                    fanout_values=fanouts,
                    severity=severity,
                    severity_score=severity_score,
                )
            )

        rings.sort(
            key=lambda r: (
                r.severity_score,
                r.distinct_applicants,
                r.avg_shared_signals,
                len(r.member_application_ids),
            ),
            reverse=True,
        )
        return rings

    # ── single-value fan-out detection (e.g. one device, many applicants) ────────────────

    def detect_fanouts(
        self,
        *,
        min_applicants: int = 3,
        focus_signal_types: tuple[str, ...] | None = None,
    ) -> list[FanOutFlag]:
        """Flag any single identifier value shared by many DISTINCT applicants.

        The classic single-device-many-applicant stacking signature. Counting distinct
        applicants (not applications) is deliberate: one applicant reapplying from their own
        device many times has distinct_applicants == 1 and is NOT flagged.

        `focus_signal_types` narrows to specific identifiers (e.g. ("device",)); None = all.
        """
        flags: list[FanOutFlag] = []
        for (signal_type, value), app_ids in self._groups.items():
            if focus_signal_types and signal_type not in focus_signal_types:
                continue
            applicants = self._applicants_of(app_ids)
            if len(applicants) >= min_applicants:
                flags.append(
                    FanOutFlag(
                        signal_type=signal_type,
                        value_ref=f"{signal_type}:{value}",
                        application_ids=sorted(app_ids),
                        distinct_applicants=len(applicants),
                        severity=_fanout_severity(len(applicants)),
                    )
                )
        flags.sort(key=lambda f: f.distinct_applicants, reverse=True)
        return flags

    def _bfs_component(self, start: str, visited: set[str]) -> list[str]:
        component: list[str] = []
        queue = deque([start])
        visited.add(start)
        while queue:
            node = queue.popleft()
            component.append(node)
            for neighbour in self._adj[node]:
                if neighbour not in visited:
                    visited.add(neighbour)
                    queue.append(neighbour)
        return component

    # ── relationship-graph queries: delegated to the Aetherius engine ────────────────────

    def neighbourhood(self, application_id: str) -> dict:
        """Immediate linkage neighbourhood of one application (engine `cluster_around`)."""
        return self._graph_view().cluster_around(application_id)

    def path(self, application_a: str, application_b: str) -> dict:
        """Shortest linkage path between two applications (engine `find_path`)."""
        return self._graph_view().find_path(application_a, application_b)

    def _graph_view(self):
        if self._engine is None:
            raise RuntimeError(
                "FraudRingGraph needs an AetheriusEngine for relationship-graph queries. "
                "Construct with FraudRingGraph(engine=load_engine(data_dir))."
            )
        return self._engine.relationship_graph(self.edges())


def _key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)
