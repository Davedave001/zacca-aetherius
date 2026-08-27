"""Cascade simulation + capital-readiness artifact (Build Phase 3b).

Simulate the chain: if member X defaults, their guarantors are called; those whose calls
exceed their savings fail in turn, defaulting on *their* loans and calling *their*
guarantors — how far does it propagate and how much KES is exposed?
("If member X defaults, KES Y is called across N members.")

The capacity dynamics here are the wedge's own logic — the engine provides graph traversal
(GuarantorGraph.neighbourhood / .path), not the solvency propagation. Two outputs, both
signal not verdict:
  - cascade-risk view (for group officials): who fails, how much, how many waves
  - capital-readiness view (for a wholesale funder): coverage, resilience grade, exposure
"""

from __future__ import annotations

from dataclasses import dataclass, field

from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph


@dataclass
class CascadeResult:
    origin_member_id: str
    members_called: int              # distinct guarantors who received a call
    kes_exposed: float               # total KES called across the cascade
    waves: int                       # propagation rounds before it settled
    defaulted_members: list[str] = field(default_factory=list)  # who failed (excl. origin)


@dataclass
class CapitalReadiness:
    coverage_ratio: float            # total guarantees held vs total loan book outstanding
    resilience_score: str            # "A" | "B" | "C" | "D" — diversification/robustness grade
    cascade_exposure_pct: float      # % of the book sitting behind single points of failure


def simulate_default(graph: GuarantorGraph, member_id: str) -> CascadeResult:
    """Propagate a hypothetical default of `member_id` through the guarantee graph.

    Capacity-aware wave propagation: a guarantor absorbs calls up to their savings; once
    cumulative calls exceed capacity they fail and their own loans default in the next wave.
    Each member fails at most once, so the cascade always terminates.
    """
    called: dict[str, float] = {}
    defaulted: set[str] = {member_id}
    frontier: list[str] = [member_id]
    waves = 0

    while frontier:
        waves += 1
        next_frontier: list[str] = []
        for borrower in frontier:
            for loan_id in graph.loans_of_borrower(borrower):
                for link in graph.guarantors_of_loan(loan_id):
                    g = link.guarantor_id
                    called[g] = called.get(g, 0.0) + link.guaranteed_amount
                    if g not in defaulted and called[g] > graph.capacity(g):
                        defaulted.add(g)
                        next_frontier.append(g)
        frontier = next_frontier

    return CascadeResult(
        origin_member_id=member_id,
        members_called=len(called),
        kes_exposed=round(sum(called.values()), 2),
        waves=waves,
        defaulted_members=sorted(defaulted - {member_id}),
    )


def most_fragile(graph: GuarantorGraph, *, top_k: int = 5) -> list[CascadeResult]:
    """Simulate every member's default; return the top_k by KES exposed (worst first)."""
    results = [simulate_default(graph, mid) for mid in graph.member_ids()]
    results.sort(key=lambda r: (r.kes_exposed, r.members_called, r.waves), reverse=True)
    return results[:top_k]


# ── capital readiness ────────────────────────────────────────────────────────────────────
# Transparent, weight-thresholded resilience grade (same philosophy as the fraud-ring
# severity band): points per dimension, banded to a letter. Tunable, reconstructable.
_REDUNDANCY_POINTS = ((0.75, 2), (0.40, 1))    # share of loans with >=2 guarantors
_CONCENTRATION_POINTS = ((0.25, 2), (0.50, 1))  # largest guarantor's share (LOWER is better)
_OVEREXPOSED_POINTS = ((0.10, 2), (0.30, 1))    # share of guarantors over-exposed (LOWER is better)
_RESILIENCE_BANDS = ((5, "A"), (3, "B"), (1, "C"))


def capital_readiness(graph: GuarantorGraph) -> CapitalReadiness:
    """Roll the graph up into a funder-facing readiness artifact."""
    loans = graph.loans()
    links = graph.links()
    total_outstanding = sum(loan.outstanding for loan in loans.values())
    total_guaranteed = sum(link.guaranteed_amount for link in links)

    coverage_ratio = (
        round(total_guaranteed / total_outstanding, 3) if total_outstanding > 0 else 0.0
    )

    # Loan-book value sitting behind a sole guarantor (no redundancy).
    sole_outstanding = sum(
        loan.outstanding
        for loan_id, loan in loans.items()
        if len(graph.guarantors_of_loan(loan_id)) == 1
    )
    cascade_exposure_pct = (
        round(100 * sole_outstanding / total_outstanding, 1) if total_outstanding > 0 else 0.0
    )

    resilience_score = _resilience_grade(graph)
    return CapitalReadiness(
        coverage_ratio=coverage_ratio,
        resilience_score=resilience_score,
        cascade_exposure_pct=cascade_exposure_pct,
    )


def _resilience_grade(graph: GuarantorGraph) -> str:
    loans = graph.loans()
    links = graph.links()
    guaranteed_loans = [lid for lid in loans if graph.guarantors_of_loan(lid)]
    if not guaranteed_loans or not links:
        return "D"

    redundancy = sum(
        1 for lid in guaranteed_loans if len(graph.guarantors_of_loan(lid)) >= 2
    ) / len(guaranteed_loans)

    exposures = graph.exposures()
    total_guaranteed = sum(link.guaranteed_amount for link in links) or 1.0
    top_share = max(e.guaranteed_total for e in exposures) / total_guaranteed
    overexposed_frac = sum(1 for e in exposures if e.exposure_ratio >= 1.0) / len(exposures)

    score = 0
    for threshold, points in _REDUNDANCY_POINTS:
        if redundancy >= threshold:
            score += points
            break
    for threshold, points in _CONCENTRATION_POINTS:
        if top_share <= threshold:
            score += points
            break
    for threshold, points in _OVEREXPOSED_POINTS:
        if overexposed_frac <= threshold:
            score += points
            break

    for threshold, grade in _RESILIENCE_BANDS:
        if score >= threshold:
            return grade
    return "D"
