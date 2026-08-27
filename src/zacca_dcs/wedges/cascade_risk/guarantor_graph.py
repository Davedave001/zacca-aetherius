"""Guarantor-exposure graph for the SACCO/chama wedge (Build Phase 3b).

Members are nodes; guarantees tie a guarantor to the borrower whose loan they back. From
this we surface over-exposed guarantors (guaranteed >> capacity) and single points of
failure (the sole guarantor on a loan). Feeds the cascade simulation and the
capital-readiness artifact (cascade_sim.py).

Relationship-graph queries (neighbourhood, path) are delegated to the Aetherius engine's
traversal — the same split as the fraud-ring wedge: the engine provides graph traversal,
the wedge owns the credit logic (exposure, cascade dynamics). Output is signal, not a
decision (CLEANROOM.md §3).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from zacca_dcs.aetherius.adapter import AetheriusEngine
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, Member


@dataclass
class GuarantorExposure:
    member_id: str
    guaranteed_total: float          # contingent liability = sum of guaranteed amounts
    capacity: float                  # savings_balance — what they can actually cover
    exposure_ratio: float            # guaranteed_total / capacity; >1 is over-exposed (inf if no savings)
    distinct_borrowers: int          # how many different borrowers they back
    sole_guarantor_loans: int        # loans where they are the ONLY guarantor
    single_point_of_failure: bool    # sole guarantor of at least one loan


class GuarantorGraph:
    """The guarantee network of one SACCO / chama, built from its own records."""

    def __init__(self, engine: AetheriusEngine | None = None) -> None:
        self._engine = engine
        self._members: dict[str, Member] = {}
        self._loans: dict[str, Loan] = {}
        self._links: list[GuarantorLink] = []
        self._loans_by_borrower: dict[str, list[str]] = defaultdict(list)
        self._links_by_loan: dict[str, list[GuarantorLink]] = defaultdict(list)
        self._links_by_guarantor: dict[str, list[GuarantorLink]] = defaultdict(list)

    def build(
        self,
        members: list[Member],
        loans: list[Loan],
        links: list[GuarantorLink],
    ) -> None:
        self._members = {m.member_id: m for m in members}
        self._loans = {loan.loan_id: loan for loan in loans}
        self._links = list(links)
        self._loans_by_borrower = defaultdict(list)
        self._links_by_loan = defaultdict(list)
        self._links_by_guarantor = defaultdict(list)
        for loan in loans:
            self._loans_by_borrower[loan.borrower_id].append(loan.loan_id)
        for link in links:
            self._links_by_loan[link.loan_id].append(link)
            self._links_by_guarantor[link.guarantor_id].append(link)

    # ── exposure ──────────────────────────────────────────────────────────────────────

    def exposures(self) -> list[GuarantorExposure]:
        """One GuarantorExposure per guarantor, ranked by exposure ratio (worst first)."""
        out: list[GuarantorExposure] = []
        for guarantor_id, links in self._links_by_guarantor.items():
            guaranteed_total = sum(link.guaranteed_amount for link in links)
            capacity = self.capacity(guarantor_id)
            if capacity > 0:
                ratio = round(guaranteed_total / capacity, 3)
            else:
                ratio = math.inf if guaranteed_total > 0 else 0.0
            borrowers = {
                self._loans[link.loan_id].borrower_id
                for link in links
                if link.loan_id in self._loans
            }
            sole = sum(1 for link in links if len(self._links_by_loan[link.loan_id]) == 1)
            out.append(
                GuarantorExposure(
                    member_id=guarantor_id,
                    guaranteed_total=round(guaranteed_total, 2),
                    capacity=capacity,
                    exposure_ratio=ratio,
                    distinct_borrowers=len(borrowers),
                    sole_guarantor_loans=sole,
                    single_point_of_failure=sole > 0,
                )
            )
        out.sort(key=lambda e: e.exposure_ratio, reverse=True)
        return out

    def over_exposed(self, *, min_ratio: float = 1.0) -> list[GuarantorExposure]:
        """Guarantors whose guarantees meet/exceed `min_ratio` of their savings."""
        return [e for e in self.exposures() if e.exposure_ratio >= min_ratio]

    def single_points_of_failure(self) -> list[GuarantorExposure]:
        """Guarantors who are the sole backer of at least one loan (no redundancy)."""
        return [e for e in self.exposures() if e.single_point_of_failure]

    # ── accessors used by the cascade simulation ────────────────────────────────────────

    def member_ids(self) -> list[str]:
        return list(self._members)

    def capacity(self, member_id: str) -> float:
        member = self._members.get(member_id)
        return member.savings_balance if member else 0.0

    def loans_of_borrower(self, borrower_id: str) -> list[str]:
        return self._loans_by_borrower.get(borrower_id, [])

    def guarantors_of_loan(self, loan_id: str) -> list[GuarantorLink]:
        return self._links_by_loan.get(loan_id, [])

    def loans(self) -> dict[str, Loan]:
        return self._loans

    def links(self) -> list[GuarantorLink]:
        return self._links

    # ── relationship-graph queries: delegated to the Aetherius engine ────────────────────

    def edges(self) -> list[tuple[str, str]]:
        """Undirected member↔member ties (guarantor ↔ the borrower they back)."""
        seen: set[tuple[str, str]] = set()
        for link in self._links:
            loan = self._loans.get(link.loan_id)
            if loan is None or link.guarantor_id == loan.borrower_id:
                continue
            a, b = link.guarantor_id, loan.borrower_id
            seen.add((a, b) if a < b else (b, a))
        return sorted(seen)

    def neighbourhood(self, member_id: str) -> dict:
        """Immediate guarantee neighbourhood of a member (engine `cluster_around`)."""
        return self._graph_view().cluster_around(member_id)

    def path(self, member_a: str, member_b: str) -> dict:
        """Shortest guarantee path between two members (engine `find_path`)."""
        return self._graph_view().find_path(member_a, member_b)

    def _graph_view(self):
        if self._engine is None:
            raise RuntimeError(
                "GuarantorGraph needs an AetheriusEngine for relationship-graph queries. "
                "Construct with GuarantorGraph(engine=load_engine(data_dir))."
            )
        return self._engine.relationship_graph(self.edges())
