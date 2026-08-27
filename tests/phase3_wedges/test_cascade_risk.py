"""Build Phase 3b — SACCO/chama cascade-risk tests.

A small synthetic SACCO with a known-by-hand answer:
  M1 borrows L1 (800 outstanding), guaranteed solely by M2 (savings 100 — thin).
  M2 borrows L2 (500 outstanding), guaranteed solely by M3 (savings 5000 — deep).

So M2 is over-exposed (guarantees 800 on 100 savings) and a single point of failure, and a
default by M1 cascades through M2 (who cannot cover) but stops at the well-capitalised M3.
"""

from __future__ import annotations

import datetime

from zacca_dcs.aetherius.adapter import load_engine
from zacca_dcs.wedges.cascade_risk.cascade_sim import (
    capital_readiness,
    most_fragile,
    simulate_default,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member


def _member(mid: str, savings: float) -> Member:
    return Member(
        member_id=mid, join_date=datetime.date(2026, 1, 1), sub_group="route-8", savings_balance=savings
    )


def _built_graph(engine=None) -> GuarantorGraph:
    members = [_member("M1", 1000), _member("M2", 100), _member("M3", 5000)]
    loans = [
        Loan(loan_id="L1", borrower_id="M1", amount=800, outstanding=800, status=LoanStatus.CURRENT),
        Loan(loan_id="L2", borrower_id="M2", amount=500, outstanding=500, status=LoanStatus.CURRENT),
    ]
    links = [
        GuarantorLink(loan_id="L1", guarantor_id="M2", guaranteed_amount=800),
        GuarantorLink(loan_id="L2", guarantor_id="M3", guaranteed_amount=500),
    ]
    g = GuarantorGraph(engine=engine)
    g.build(members, loans, links)
    return g


def test_over_exposure_and_spof() -> None:
    g = _built_graph()
    exposures = {e.member_id: e for e in g.exposures()}

    assert exposures["M2"].exposure_ratio == 8.0        # 800 guaranteed on 100 savings
    assert exposures["M2"].single_point_of_failure is True
    assert exposures["M3"].exposure_ratio == 0.1        # 500 on 5000 — comfortable
    assert {e.member_id for e in g.over_exposed()} == {"M2"}
    assert {e.member_id for e in g.single_points_of_failure()} == {"M2", "M3"}


def test_cascade_propagates_through_thin_guarantor_and_stops_at_deep_one() -> None:
    g = _built_graph()
    result = simulate_default(g, "M1")

    assert result.members_called == 2          # M2 (called 800) and M3 (called 500)
    assert result.kes_exposed == 1300.0        # 800 + 500
    assert result.waves == 2                    # M1 → M2 fails → M2's loan calls M3 (who holds)
    assert result.defaulted_members == ["M2"]  # M3 is solvent, does not fail


def test_deep_guarantor_default_calls_no_one() -> None:
    g = _built_graph()
    # M3 has savings and guarantees but is nobody's… M3 borrows nothing, so its default
    # triggers no loans and calls no guarantors.
    result = simulate_default(g, "M3")
    assert result.members_called == 0
    assert result.kes_exposed == 0.0


def test_capital_readiness_flags_full_sole_guarantor_exposure() -> None:
    g = _built_graph()
    cr = capital_readiness(g)
    assert cr.coverage_ratio == 1.0             # 1300 guaranteed / 1300 outstanding
    assert cr.cascade_exposure_pct == 100.0     # both loans are sole-guaranteed
    assert cr.resilience_score == "D"           # no redundancy, concentrated, over-exposed


def test_most_fragile_ranks_m1_default_worst() -> None:
    g = _built_graph()
    worst = most_fragile(g, top_k=3)
    assert worst[0].origin_member_id == "M1"
    assert worst[0].kes_exposed == 1300.0


def test_relationship_queries_delegate_to_engine(tmp_path) -> None:
    g = _built_graph(engine=load_engine(str(tmp_path)))
    cluster = g.neighbourhood("M2")["cluster"]      # M2 ties to M1 (guarantees) and M3 (borrows from)
    assert "M1" in cluster and "M3" in cluster
    p = g.path("M1", "M3")
    assert p["path"][0] == "M1" and p["path"][-1] == "M3"
    assert p["length"] == 2                          # M1 — M2 — M3
