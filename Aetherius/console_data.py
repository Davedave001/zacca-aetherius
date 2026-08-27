"""Computes the Zacca-DCS console's Queue/Detail/Portfolio data by actually running the
wedge logic in `zacca_dcs/` (copied into this build context — see `sync_zacca_dcs.sh`),
in-process, inside this same Aetherius app.

The INPUT data below is a fixed example case book, not a live lender feed — there is no
real connector wired up yet (Build Phase 1's "real per-pilot data source" is still open,
per PHASES.md). What's real here is the COMPUTATION: every number in the response below
comes from actually calling FraudRingGraph.detect_rings(), simulate_default(),
detect(), and simulate_portfolio_losses() — not hardcoded output.
"""

from __future__ import annotations

import datetime
from dataclasses import asdict
from typing import Any

from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators, PortfolioAssumptions
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses
from zacca_dcs.wedges.cascade_risk.cascade_sim import capital_readiness, simulate_default
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member
from zacca_dcs.wedges.contradiction.detector import detect as detect_contradiction
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    ObservedBehavior,
    StatedApplication,
)
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal


def _example_fraud_ring() -> dict[str, Any]:
    apps = [
        Application(
            application_id=f"A{i:04d}",
            applicant_pseudo_id=f"P{i:04d}",
            apply_date=datetime.date(2026, 8, 1),
            device_id=f"dev-{i}",
            sim_hash=f"sim-{i}",
            requested_amount=15_000.0,
        )
        for i in range(231, 236)
    ]
    signals = [
        LinkageSignal(application_id=a.application_id, signal_type="device", value_hash="SHARED_DEVICE")
        for a in apps
    ] + [
        LinkageSignal(application_id=a.application_id, signal_type="mpesa", value_hash="SHARED_MPESA")
        for a in apps
    ]
    graph = FraudRingGraph()
    graph.ingest(apps, signals)
    rings = graph.detect_rings()
    return {"rings": [asdict(r) for r in rings], "n_applications": len(apps)}


def _example_cascade_risk() -> dict[str, Any]:
    members = [
        Member(member_id="M1", join_date=datetime.date(2026, 1, 1), sub_group="route-8", savings_balance=1_000),
        Member(member_id="M2", join_date=datetime.date(2026, 1, 1), sub_group="route-8", savings_balance=100),
        Member(member_id="M3", join_date=datetime.date(2026, 1, 1), sub_group="route-8", savings_balance=5_000),
    ]
    loans = [
        Loan(loan_id="L1", borrower_id="M1", amount=800, outstanding=800, status=LoanStatus.CURRENT),
        Loan(loan_id="L2", borrower_id="M2", amount=500, outstanding=500, status=LoanStatus.CURRENT),
    ]
    links = [
        GuarantorLink(loan_id="L1", guarantor_id="M2", guaranteed_amount=800),
        GuarantorLink(loan_id="L2", guarantor_id="M3", guaranteed_amount=500),
    ]
    graph = GuarantorGraph()
    graph.build(members, loans, links)
    cascade = simulate_default(graph, "M1")
    over_exposed = graph.over_exposed()
    return {
        "cascade": asdict(cascade),
        "over_exposed": [asdict(e) for e in over_exposed],
        "capital_readiness": asdict(capital_readiness(graph)),
    }


def _example_contradiction() -> dict[str, Any]:
    stated = StatedApplication(application_id="B0117", stated_income_monthly=260_000, stated_employer="")
    observed = ObservedBehavior(
        application_id="B0117",
        mpesa_inflow_monthly=78_000,
        payroll_reference_present=True,
        counterparty_consistency=0.9,
        evaluation_month=4,
    )
    business_context = BusinessProfile(
        application_id="B0117",
        business_type="food_vendor",
        location="Kajiado",
        record_keeping_method="notebook",
        low_season_months=[4, 11],
        low_season_factor=0.6,
    )
    flags = detect_contradiction(stated, observed, business_context=business_context)
    return {
        "application_id": "B0117",
        "flags": [asdict(f) for f in flags],
        "stated_income_monthly": stated.stated_income_monthly,
        "observed_inflow_monthly": observed.mpesa_inflow_monthly,
        "business_context": business_context.model_dump(),
    }


def _example_portfolio_risk() -> dict[str, Any]:
    assumptions = PortfolioAssumptions(n_loans=3_000, avg_loan_size=120_000, mean_pd=0.15, loss_given_default=0.5)
    macro = MacroIndicators(as_of="2026-08", inflation_rate_pct=11.0, cbk_policy_rate_pct=14.0)
    adjusted_pd = macro_adjusted_pd(assumptions.mean_pd, macro)
    profile = simulate_portfolio_losses(assumptions, macro_adjusted_mean_pd=adjusted_pd, n_simulations=2000, seed=42)
    return {"assumptions": assumptions.model_dump(), "macro": macro.model_dump(), "risk_profile": asdict(profile)}


def build_console_data() -> dict[str, Any]:
    """Assemble everything the console's initial load needs, in one response —
    every field computed by the wedges just now, not read from a fixture file."""
    return {
        "fraud_ring": _example_fraud_ring(),
        "cascade_risk": _example_cascade_risk(),
        "contradiction": _example_contradiction(),
        "portfolio_risk": _example_portfolio_risk(),
    }
