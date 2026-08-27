"""Computes the Zacca-DCS console's Queue/Detail/Portfolio data by actually running the
wedge logic in `zacca_dcs/` (copied into this build context — see `sync_zacca_dcs.sh`),
in-process, inside this same Aetherius app.

Two data sources, same computation path either way:
  - No upload yet: a fixed example case book (the `_default_*` functions below).
  - After a console upload (`save_case_book`, `POST /v1/console/upload`): the uploaded
    case, persisted at `_CASE_BOOK_PATH` on the /data volume so it survives restarts.
    Sections are independent — uploading just a contradiction case, say, leaves the
    fraud-ring/cascade-risk/portfolio sections on whatever they were before (example or
    a prior upload), rather than requiring one all-or-nothing payload.

Still true, unchanged from before: this is one underwriter's case file at a time, not a
live lender data feed — there is no per-borrower consent gate here yet (the console has
no notion of a per-subject ConsentRecord the way `governance.consent` expects; building
that out is real work, not something to fake with a placeholder check), so treat this as
a staff-uploaded working file, not a production ingestion pipeline.
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import asdict
from typing import Any

from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators, PortfolioAssumptions
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses
from zacca_dcs.wedges.cascade_risk.cascade_sim import capital_readiness, most_fragile, simulate_default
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

_CASE_BOOK_PATH = "/data/console_case_book.json"


# ── Persisted case book (uploaded sections override the built-in example) ────────────────


def _load_stored_case_book() -> dict[str, Any]:
    if not os.path.exists(_CASE_BOOK_PATH):
        return {}
    try:
        with open(_CASE_BOOK_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_stored_case_book(book: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(_CASE_BOOK_PATH), exist_ok=True)
    with open(_CASE_BOOK_PATH, "w", encoding="utf-8") as f:
        json.dump(book, f)


# ── Fraud ring (3a) ────────────────────────────────────────────────────────────────────


def _default_fraud_ring_objects() -> tuple[list[Application], list[LinkageSignal]]:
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
    return apps, signals


def _parse_fraud_ring_objects(section: dict[str, Any]) -> tuple[list[Application], list[LinkageSignal]]:
    apps = [Application(**a) for a in section["applications"]]
    signals = [LinkageSignal(**s) for s in section["signals"]]
    return apps, signals


def _compute_fraud_ring(apps: list[Application], signals: list[LinkageSignal]) -> dict[str, Any]:
    graph = FraudRingGraph()
    graph.ingest(apps, signals)
    rings = graph.detect_rings()
    return {"rings": [asdict(r) for r in rings], "n_applications": len(apps)}


# ── Cascade risk (3b) ────────────────────────────────────────────────────────────────────


def _default_cascade_risk_objects() -> tuple[list[Member], list[Loan], list[GuarantorLink], str | None]:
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
    return members, loans, links, "M1"


def _parse_cascade_risk_objects(
    section: dict[str, Any],
) -> tuple[list[Member], list[Loan], list[GuarantorLink], str | None]:
    members = [Member(**m) for m in section["members"]]
    loans = [Loan(**l) for l in section["loans"]]
    links = [GuarantorLink(**g) for g in section["links"]]
    return members, loans, links, section.get("origin_member_id")


def _compute_cascade_risk(
    members: list[Member], loans: list[Loan], links: list[GuarantorLink], origin_member_id: str | None
) -> dict[str, Any]:
    graph = GuarantorGraph()
    graph.build(members, loans, links)

    if origin_member_id is None:
        # No origin specified — simulate the worst case (highest KES exposure) so an
        # underwriter reviewing an unfamiliar book sees its most fragile point first.
        worst = most_fragile(graph, top_k=1)
        origin_member_id = worst[0].origin_member_id if worst else None

    cascade = simulate_default(graph, origin_member_id) if origin_member_id else None
    return {
        "cascade": asdict(cascade) if cascade else None,
        "over_exposed": [asdict(e) for e in graph.over_exposed()],
        "capital_readiness": asdict(capital_readiness(graph)),
    }


# ── Contradiction (3c) ───────────────────────────────────────────────────────────────────


def _default_contradiction_objects() -> tuple[StatedApplication, ObservedBehavior, BusinessProfile | None]:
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
    return stated, observed, business_context


def _parse_contradiction_objects(
    section: dict[str, Any],
) -> tuple[StatedApplication, ObservedBehavior, BusinessProfile | None]:
    stated = StatedApplication(**section["stated"])
    observed = ObservedBehavior(**section["observed"])
    business_context = BusinessProfile(**section["business_context"]) if section.get("business_context") else None
    return stated, observed, business_context


def _compute_contradiction(
    stated: StatedApplication, observed: ObservedBehavior, business_context: BusinessProfile | None
) -> dict[str, Any]:
    flags = detect_contradiction(stated, observed, business_context=business_context)
    return {
        "application_id": stated.application_id,
        "flags": [asdict(f) for f in flags],
        "stated_income_monthly": stated.stated_income_monthly,
        "observed_inflow_monthly": observed.mpesa_inflow_monthly,
        "business_context": business_context.model_dump() if business_context else None,
    }


# ── Portfolio risk (Build Phase 3 extension) ────────────────────────────────────────────


def _default_portfolio_risk_objects() -> tuple[PortfolioAssumptions, MacroIndicators | None]:
    assumptions = PortfolioAssumptions(n_loans=3_000, avg_loan_size=120_000, mean_pd=0.15, loss_given_default=0.5)
    macro = MacroIndicators(as_of="2026-08", inflation_rate_pct=11.0, cbk_policy_rate_pct=14.0)
    return assumptions, macro


def _parse_portfolio_risk_objects(section: dict[str, Any]) -> tuple[PortfolioAssumptions, MacroIndicators | None]:
    assumptions = PortfolioAssumptions(**section["assumptions"])
    macro = MacroIndicators(**section["macro"]) if section.get("macro") else None
    return assumptions, macro


def _compute_portfolio_risk(assumptions: PortfolioAssumptions, macro: MacroIndicators | None) -> dict[str, Any]:
    adjusted_pd = macro_adjusted_pd(assumptions.mean_pd, macro) if macro else assumptions.mean_pd
    profile = simulate_portfolio_losses(assumptions, macro_adjusted_mean_pd=adjusted_pd, n_simulations=2000, seed=42)
    return {
        "assumptions": assumptions.model_dump(),
        "macro": macro.model_dump() if macro else None,
        "risk_profile": asdict(profile),
    }


# ── Public API ───────────────────────────────────────────────────────────────────────────


def build_console_data() -> dict[str, Any]:
    """Assemble everything the console's Queue/Detail/Portfolio panels need. Every
    field is computed just now (not read from a fixture) — the only question is
    whether the INPUT came from an uploaded case or the built-in example."""
    case_book = _load_stored_case_book()

    if "fraud_ring" in case_book:
        apps, signals = _parse_fraud_ring_objects(case_book["fraud_ring"])
    else:
        apps, signals = _default_fraud_ring_objects()
    fraud_ring = _compute_fraud_ring(apps, signals)

    if "cascade_risk" in case_book:
        members, loans, links, origin = _parse_cascade_risk_objects(case_book["cascade_risk"])
    else:
        members, loans, links, origin = _default_cascade_risk_objects()
    cascade_risk = _compute_cascade_risk(members, loans, links, origin)

    if "contradiction" in case_book:
        stated, observed, business_context = _parse_contradiction_objects(case_book["contradiction"])
    else:
        stated, observed, business_context = _default_contradiction_objects()
    contradiction = _compute_contradiction(stated, observed, business_context)

    if "portfolio_risk" in case_book:
        assumptions, macro = _parse_portfolio_risk_objects(case_book["portfolio_risk"])
    else:
        assumptions, macro = _default_portfolio_risk_objects()
    portfolio_risk = _compute_portfolio_risk(assumptions, macro)

    return {
        "fraud_ring": fraud_ring,
        "cascade_risk": cascade_risk,
        "contradiction": contradiction,
        "portfolio_risk": portfolio_risk,
        "is_example_data": case_book == {},
    }


def save_case_book(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and persist an uploaded case file. Only the sections present in
    `payload` are touched — omitted sections keep whatever they were before (example
    or a prior upload). Raises on the first invalid section, with a clear message
    naming which one, rather than a bare Pydantic traceback.
    """
    stored = _load_stored_case_book()
    ingested: list[str] = []

    if "fraud_ring" in payload:
        try:
            apps, signals = _parse_fraud_ring_objects(payload["fraud_ring"])
        except Exception as e:
            raise ValueError(f"fraud_ring section: {e}") from e
        stored["fraud_ring"] = payload["fraud_ring"]
        ingested.append(f"{len(apps)} application(s) / {len(signals)} linkage signal(s) (fraud-ring)")

    if "cascade_risk" in payload:
        try:
            members, loans, links, _origin = _parse_cascade_risk_objects(payload["cascade_risk"])
        except Exception as e:
            raise ValueError(f"cascade_risk section: {e}") from e
        stored["cascade_risk"] = payload["cascade_risk"]
        ingested.append(f"{len(members)} member(s) / {len(loans)} loan(s) / {len(links)} guarantor link(s) (cascade-risk)")

    if "contradiction" in payload:
        try:
            stated, _observed, _ctx = _parse_contradiction_objects(payload["contradiction"])
        except Exception as e:
            raise ValueError(f"contradiction section: {e}") from e
        stored["contradiction"] = payload["contradiction"]
        ingested.append(f"1 contradiction case ({stated.application_id})")

    if "portfolio_risk" in payload:
        try:
            _assumptions, _macro = _parse_portfolio_risk_objects(payload["portfolio_risk"])
        except Exception as e:
            raise ValueError(f"portfolio_risk section: {e}") from e
        stored["portfolio_risk"] = payload["portfolio_risk"]
        ingested.append("updated portfolio assumptions")

    if not ingested:
        raise ValueError(
            "No recognised sections in the upload — expected one or more of: "
            "fraud_ring, cascade_risk, contradiction, portfolio_risk."
        )

    _save_stored_case_book(stored)
    return {"ingested": ingested}
