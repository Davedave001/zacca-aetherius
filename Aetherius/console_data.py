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

Consent is now real, not a stated gap: `save_case_book` requires a `"consent"` block
naming the subject the upload is about, looks it up in a persistent `ConsentStore`
(SQLite, survives restarts, `/data/consent_store.sqlite3`), and refuses the upload with a
clear `ConsentError` if that subject hasn't consented to every section being written.
Grant consent via `POST /v1/console/consent/grant` before a subject's first upload — see
`DEPLOYMENT.md`. This is still one case at a time, human- or poller-triggered (see
`case_ingestion_poller.py`), not a connector to a lender's live consent database — that
would need the lender's own consent records as the source of truth, which don't exist
here to connect to.
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import asdict, dataclass
from typing import Any

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.audit.prov_export import to_prov_o
from zacca_dcs.governance.consent import require_consent
from zacca_dcs.governance.consent_store import ConsentStore
from zacca_dcs.governance.pii import redact
from zacca_dcs.notifications.webhook import NotificationError, notify_escalation
from zacca_dcs.informal_commerce.concentration import compute_customer_concentration
from zacca_dcs.informal_commerce.inventory import compute_restock_activity
from zacca_dcs.informal_commerce.velocity import compute_sales_velocity
from zacca_dcs.output_forecast.livestock import forecast_herd
from zacca_dcs.output_forecast.schema import HerdProfile
from zacca_dcs.portfolio_risk.events import EventShock, active_events, real_time_adjusted_pd
from zacca_dcs.portfolio_risk.learned_pd import estimate_segment_pd, train_segment_pd_model
from zacca_dcs.portfolio_risk.macro import macro_adjusted_pd
from zacca_dcs.portfolio_risk.schema import MacroIndicators, PortfolioAssumptions, SegmentProfile
from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses
from zacca_dcs.retrieval.connectors.informal_sources.chama_ledger import (
    compute_consistency as compute_chama_consistency,
)
from zacca_dcs.retrieval.connectors.informal_sources.chama_ledger import parse_chama_ledger
from zacca_dcs.retrieval.connectors.informal_sources.handwritten_ledger import parse_ledger
from zacca_dcs.retrieval.connectors.informal_sources.invoice_extractor import extract_invoice
from zacca_dcs.retrieval.connectors.informal_sources.whatsapp_export import (
    extract_transactions as extract_whatsapp_transactions,
)
from zacca_dcs.retrieval.connectors.informal_sources.whatsapp_export import (
    parse_export as parse_whatsapp_export,
)
from zacca_dcs.wedges.cascade_risk.cascade_sim import (
    capital_readiness,
    most_fragile,
    simulate_default,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorGraph
from zacca_dcs.wedges.cascade_risk.schema import GuarantorLink, Loan, LoanStatus, Member
from zacca_dcs.wedges.contradiction.detector import detect as detect_contradiction
from zacca_dcs.wedges.contradiction.livelihood import combined_business_context
from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    IncomeActivity,
    LivelihoodProfile,
    ObservedBehavior,
    StatedApplication,
)
from zacca_dcs.wedges.contradiction.seasonality import (
    SeasonalityResult,
    apply_to_business_profile,
    detect_seasonality,
)
from zacca_dcs.wedges.fraud_ring.graph import FraudRingGraph
from zacca_dcs.wedges.fraud_ring.schema import Application, LinkageSignal

_CASE_BOOK_PATH = "/data/console_case_book.json"
_CONSENT_DB_PATH = "/data/consent_store.sqlite3"
# Build Phase 6g — the human-in-the-loop decision, kept structurally separate from the
# case book above: it is never merged into a section's own data, only ever read
# alongside it (see build_evidence_decision_graph()).
_DECISION_PATH = "/data/underwriter_decision.json"
_ALLOWED_DECISIONS = ("approve", "decline", "request_more_info", "escalate")

# All six sections double as the consent "data category" names checked against a
# subject's granted scope — see save_case_book(). Kept in one place so a new section
# can't be added to the upload schema without also updating what consent covers it.
_SECTION_NAMES = (
    "fraud_ring",
    "cascade_risk",
    "contradiction",
    "portfolio_risk",
    "output_forecast",
    "informal_commerce",
)

# Seeded lazily (first call to save_case_book, never at import time — see
# ConsentStore's own docstring on why construction must not touch the filesystem) so
# the bundled example_case_upload.json works on a fresh deployment without an operator
# having to call the grant endpoint first. Any OTHER subject still needs real consent
# granted before their first upload — this seed covers nothing else.
_DEMO_CONSENT_SUBJECT = "C0450"

# Constructing a ConsentStore does no I/O (see its own docstring) — safe at import time
# even before /data exists, e.g. when this module is merely imported for testing.
consent_store = ConsentStore(_CONSENT_DB_PATH)

# Trained once per process, at import time — pure computation on synthetic data (see
# learned_pd.py's docstring), no filesystem I/O, so eager training here is safe and
# means every request shares one model instead of retraining it (deterministically,
# but wastefully) on every call.
_segment_pd_model = train_segment_pd_model()


def _ensure_demo_consent_seeded() -> None:
    if consent_store.get(_DEMO_CONSENT_SUBJECT) is None:
        consent_store.grant(_DEMO_CONSENT_SUBJECT, lawful_basis="consent", scope=list(_SECTION_NAMES))


def grant_consent(
    subject_pseudo_id: str,
    *,
    lawful_basis: str = "consent",
    scope: list[str] | None = None,
    expires_at: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Grant consent for a subject to have their data ingested via console uploads.
    `scope` defaults to all four sections — narrow it if the real consent only covers
    some of them (e.g. a SACCO's data-sharing agreement might cover cascade_risk only)."""
    record = consent_store.grant(
        subject_pseudo_id, lawful_basis=lawful_basis, scope=scope or list(_SECTION_NAMES), expires_at=expires_at
    )
    return {
        "subject_pseudo_id": record.subject_pseudo_id,
        "lawful_basis": record.lawful_basis,
        "scope": record.scope,
        "expires_at": record.expires_at.isoformat() if record.expires_at else None,
    }


def get_consent(subject_pseudo_id: str) -> dict[str, Any]:
    """The current record for a subject (None if never granted) plus its full,
    append-only grant/revoke history — the Admin tab's consent lookup."""
    record = consent_store.get(subject_pseudo_id)
    history = consent_store.history(subject_pseudo_id)
    return {
        "record": (
            {
                "subject_pseudo_id": record.subject_pseudo_id,
                "lawful_basis": record.lawful_basis,
                "scope": record.scope,
                "granted": record.granted,
                "expires_at": record.expires_at.isoformat() if record.expires_at else None,
            }
            if record is not None
            else None
        ),
        "history": [
            {
                "action": event.action,
                "lawful_basis": event.lawful_basis,
                "scope": event.scope,
                "expires_at": event.expires_at.isoformat() if event.expires_at else None,
                "at": event.at.isoformat(),
            }
            for event in history
        ],
    }


def revoke_consent(subject_pseudo_id: str) -> None:
    consent_store.revoke(subject_pseudo_id)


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
    return {
        "rings": [asdict(r) for r in rings],
        "n_applications": len(apps),
        # Raw graph structure for the console's connectivity visualization — every
        # application as a node, every shared-identifier link as an edge, regardless of
        # whether it ended up inside a detected ring. Rings above are the flagged
        # subset; this is the full picture they were flagged out of.
        "nodes": [a.application_id for a in apps],
        "edges": [list(e) for e in graph.edges()],
        # Build Phase 6b: shared-identifier groups excluded from the graph above because
        # every signal in the group came from a known, authorized agent (e.g. a
        # bookkeeping bot's own device id, expected to repeat across its real, distinct
        # clients) — transparency for a reviewer, not a silent filter.
        "agent_explained_groups": [
            {"signal_type": stype, "value_hash": value, "application_ids": app_ids}
            for (stype, value), app_ids in graph.agent_explained_groups().items()
        ],
    }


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


def _default_contradiction_objects() -> (
    tuple[StatedApplication, ObservedBehavior, BusinessProfile | None, LivelihoodProfile | None, SeasonalityResult | None]
):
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
    return stated, observed, business_context, None, None


def _parse_contradiction_objects(
    section: dict[str, Any],
) -> tuple[StatedApplication, ObservedBehavior, BusinessProfile | None, LivelihoodProfile | None, SeasonalityResult | None]:
    stated = StatedApplication(**section["stated"])
    observed = ObservedBehavior(**section["observed"])
    livelihood = (
        LivelihoodProfile(
            application_id=stated.application_id,
            activities=[IncomeActivity(**a) for a in section["livelihood"]],
        )
        if section.get("livelihood")
        else None
    )
    # A livelihood profile, when present, is the more complete signal (it's WHY
    # combined_business_context exists) — it derives the seasonal-adjustment context
    # instead of requiring one hand-authored, taking precedence over a plain
    # business_context if a case somehow supplies both.
    if livelihood is not None:
        business_context = combined_business_context(livelihood, observed.evaluation_month)
    else:
        business_context = BusinessProfile(**section["business_context"]) if section.get("business_context") else None

    # Optional third layer (Build Phase 6a): a raw monthly-history override for
    # business_context specifically — "measure the real seasonal dip instead of
    # hand-guessing it." Requires business_context (for business_type/location/etc.);
    # not combined with livelihood, which already derives its own seasonal blend.
    seasonality: SeasonalityResult | None = None
    raw_observations = section.get("seasonality_observations")
    if raw_observations and business_context is not None:
        seasonality = detect_seasonality([(int(m), float(v)) for m, v in raw_observations])
        business_context = apply_to_business_profile(business_context, seasonality)

    return stated, observed, business_context, livelihood, seasonality


def _compute_contradiction(
    stated: StatedApplication,
    observed: ObservedBehavior,
    business_context: BusinessProfile | None,
    livelihood: LivelihoodProfile | None,
    seasonality: SeasonalityResult | None,
) -> dict[str, Any]:
    flags = detect_contradiction(stated, observed, business_context=business_context)
    return {
        "application_id": stated.application_id,
        "flags": [asdict(f) for f in flags],
        "stated_income_monthly": stated.stated_income_monthly,
        "observed_inflow_monthly": observed.mpesa_inflow_monthly,
        "business_context": business_context.model_dump() if business_context else None,
        "livelihood": livelihood.model_dump() if livelihood else None,
        "seasonality": asdict(seasonality) if seasonality else None,
    }


# ── Portfolio risk (Build Phase 3 extension) ────────────────────────────────────────────


@dataclass
class _PortfolioEventContext:
    """Real-time event-shock query context for one portfolio_risk section — see
    zacca_dcs/portfolio_risk/events.py. Bundled into one object rather than several
    return values since this whole context travels together (parse -> compute)."""

    shocks: list[EventShock]
    as_of: datetime.date
    sector: str | None = None
    region: str | None = None


def _default_portfolio_risk_objects() -> (
    tuple[PortfolioAssumptions, MacroIndicators | None, SegmentProfile | None, _PortfolioEventContext | None]
):
    assumptions = PortfolioAssumptions(n_loans=3_000, avg_loan_size=120_000, mean_pd=0.15, loss_given_default=0.5)
    macro = MacroIndicators(as_of="2026-08", inflation_rate_pct=11.0, cbk_policy_rate_pct=14.0)
    # Illustrates the learned layer alongside the lender-supplied assumption above — a
    # digital lender's short-tenure, high-growth product, the kind of segment history a
    # SACCO/MFI book like the one `assumptions` describes wouldn't have on its own.
    segment = SegmentProfile(
        institution_type="digital_lender",
        avg_loan_size=15_000,
        avg_tenure_months=3,
        historical_late_payment_rate=0.15,
        portfolio_growth_rate_pct=40.0,
    )
    # Illustrates the real-time event layer: a nationwide, sector-agnostic shock (an
    # election period affects urban and rural business alike) active around the same
    # `as_of` window as the macro snapshot above.
    events = _PortfolioEventContext(
        shocks=[
            EventShock(
                event_type="election",
                description="General election period — business activity historically dips during campaign season.",
                pd_multiplier_addon=0.08,
                start_date=datetime.date(2026, 7, 15),
                end_date=datetime.date(2026, 9, 15),
            )
        ],
        as_of=datetime.date(2026, 8, 15),
    )
    return assumptions, macro, segment, events


def _parse_portfolio_risk_objects(
    section: dict[str, Any],
) -> tuple[PortfolioAssumptions, MacroIndicators | None, SegmentProfile | None, _PortfolioEventContext | None]:
    assumptions = PortfolioAssumptions(**section["assumptions"])
    macro = MacroIndicators(**section["macro"]) if section.get("macro") else None
    segment = SegmentProfile(**section["segment"]) if section.get("segment") else None
    events_section = section.get("events")
    events = (
        _PortfolioEventContext(
            shocks=[EventShock(**e) for e in events_section.get("shocks", [])],
            as_of=datetime.date.fromisoformat(events_section["as_of"]),
            sector=events_section.get("sector"),
            region=events_section.get("region"),
        )
        if events_section
        else None
    )
    return assumptions, macro, segment, events


def _compute_portfolio_risk(
    assumptions: PortfolioAssumptions,
    macro: MacroIndicators | None,
    segment: SegmentProfile | None,
    events: _PortfolioEventContext | None,
) -> dict[str, Any]:
    adjusted_pd = macro_adjusted_pd(assumptions.mean_pd, macro) if macro else assumptions.mean_pd
    profile = simulate_portfolio_losses(assumptions, macro_adjusted_mean_pd=adjusted_pd, n_simulations=2000, seed=42)

    learned_pd: dict[str, Any] | None = None
    if segment is not None:
        # Deterministic layer above is untouched — this is a SEPARATE, additive
        # estimate for comparison: "if this segment's own history set the PD instead
        # of the lender-supplied assumption, what would the book's loss look like."
        estimated_mean_pd = estimate_segment_pd(segment, model=_segment_pd_model)
        learned_assumptions = PortfolioAssumptions(
            n_loans=assumptions.n_loans,
            avg_loan_size=assumptions.avg_loan_size,
            mean_pd=estimated_mean_pd,
            loss_given_default=assumptions.loss_given_default,
        )
        learned_profile = simulate_portfolio_losses(learned_assumptions, n_simulations=2000, seed=42)
        learned_pd = {
            "segment": segment.model_dump(),
            "estimated_mean_pd": round(estimated_mean_pd, 4),
            "risk_profile": asdict(learned_profile),
        }

    real_time_adjustment: dict[str, Any] | None = None
    if events is not None:
        # Same additive-comparison pattern as learned_pd above — the macro-adjusted
        # profile above is untouched; this is "if today's active event shocks were
        # layered on top too, what would the book's loss look like right now."
        real_time_pd = real_time_adjusted_pd(
            assumptions.mean_pd, macro, events.shocks, as_of=events.as_of, sector=events.sector, region=events.region
        )
        active = active_events(events.shocks, as_of=events.as_of, sector=events.sector, region=events.region)
        real_time_assumptions = PortfolioAssumptions(
            n_loans=assumptions.n_loans,
            avg_loan_size=assumptions.avg_loan_size,
            mean_pd=real_time_pd,
            loss_given_default=assumptions.loss_given_default,
        )
        real_time_profile = simulate_portfolio_losses(real_time_assumptions, n_simulations=2000, seed=42)
        real_time_adjustment = {
            "as_of": events.as_of.isoformat(),
            "sector": events.sector,
            "region": events.region,
            "active_events": [e.model_dump(mode="json") for e in active],
            "adjusted_mean_pd": round(real_time_pd, 4),
            "risk_profile": asdict(real_time_profile),
        }

    return {
        "assumptions": assumptions.model_dump(),
        "macro": macro.model_dump() if macro else None,
        "risk_profile": asdict(profile),
        "learned_pd": learned_pd,
        "real_time_adjustment": real_time_adjustment,
    }


# ── Output/asset forecasting (Build Phase 3 extension) ──────────────────────────────────


def _default_output_forecast_objects() -> tuple[HerdProfile | None, int]:
    # None by default — the bundled example (B0117, a food vendor) has no livestock to
    # forecast. See example_case_upload_livestock.json for a case that populates this.
    return None, 24


def _parse_output_forecast_objects(section: dict[str, Any]) -> tuple[HerdProfile | None, int]:
    herd = HerdProfile(**section["herd"]) if section.get("herd") else None
    horizon_months = section.get("horizon_months", 24)
    return herd, horizon_months


def _compute_output_forecast(herd: HerdProfile | None, horizon_months: int) -> dict[str, Any] | None:
    if herd is None:
        return None
    points = forecast_herd(herd, horizon_months=horizon_months)
    return {
        "herd": herd.model_dump(),
        "horizon_months": horizon_months,
        "points": [asdict(p) for p in points],
    }


# ── Informal Commerce Signal (Build Phase 6d wiring) ────────────────────────────────────
#
# Ties the Build Phase 6c connectors (WhatsApp export, invoice extractor, handwritten
# ledger, chama ledger) to the Build Phase 6d analytics tools (velocity, restock
# activity, customer concentration) into one demonstrable case-book section — the gap
# explicitly flagged as remaining in docs/agentic-tool-platform-plan.md §7. Every
# connector's own module-level parse function is called directly here, the same "call
# the wedge logic in-process" pattern every other section in this file already uses
# (none of the sections above go through ReadOnlyConnector.retrieve()'s consent/audit
# path either — see the plan's own 6b note on why that's a separate, larger change).


@dataclass
class _InformalCommerceInputs:
    """Raw, already-extracted text plus the explicit dates every connector here
    requires (CLEANROOM.md §2: never assume "this year" from wall-clock time for
    records that could cover any past period). Any subset of the four sources may be
    omitted — a lender uploads whatever records this specific MSME actually keeps."""

    as_of: datetime.date
    whatsapp_text: str | None = None
    invoice_texts: list[str] | None = None
    ledger_text: str | None = None
    ledger_year: int | None = None
    chama_text: str | None = None
    chama_default_year: int | None = None


def _default_informal_commerce_objects() -> _InformalCommerceInputs:
    # A small food vendor's records for one August (illustrative, not tied to the
    # B0117 contradiction example's own evaluation month) — enough of each source to
    # demonstrate the full connector -> analytics pipeline out of the box, matching the
    # plan's "zero-friction first touch" design principle (§5).
    # Dates are day-first (D/M/Y) — whatsapp_export.py's own parsing convention
    # (`_parse_date`'s ambiguous-field default), the same as every other connector's
    # date parser in this codebase.
    whatsapp_text = (
        "[1/8/26, 9:14 AM] Mary Wanjiru: Order 2kg beans, will pick up today\n"
        "[1/8/26, 9:20 AM] Mary Wanjiru: Paid Ksh 800 mpesa\n"
        "[3/8/26, 10:02 AM] John Otieno: Sent Ksh 500 for maize flour\n"
        "[6/8/26, 4:45 PM] Mary Wanjiru: Order rice 3kg, payment sent Ksh 600\n"
        "[10/8/26, 8:30 AM] Grace Achieng: Mpesa payment Ksh 450 received thanks\n"
    )
    ledger_text = (
        "1/8 Sold vegetables 1200\n"
        "3/8 Bought stock 3000\n"
        "5/8 Sold maize flour 900\n"
        "8/8 Sold beans 1500\n"
        "10/8 Bought sacks of rice 4000\n"
        "15/8 Sold onions 1100\n"
    )
    invoice_text = (
        "Invoice Number: INV-2026-014\n"
        "Invoice Date: 2026-08-05\n"
        "Vendor: Kajiado Wholesalers\n"
        "Bill To: Mary's Kiosk\n"
        "Rice 50kg bag 4500\n"
        "Cooking oil 20L 3800\n"
        "Subtotal 8300\n"
        "Tax 0\n"
        "Total 8300\n"
    )
    chama_text = (
        "Meeting: 1/7\nM1: 500\nM2: 500\nM3: 500\n"
        "Meeting: 8/7\nM1: 500\nM2: 500\n"
        "Meeting: 15/7\nM1: 500\nM2: 500\nM3: 500\n"
    )
    return _InformalCommerceInputs(
        as_of=datetime.date(2026, 8, 15),
        whatsapp_text=whatsapp_text,
        invoice_texts=[invoice_text],
        ledger_text=ledger_text,
        ledger_year=2026,
        chama_text=chama_text,
        chama_default_year=2026,
    )


def _parse_informal_commerce_objects(section: dict[str, Any]) -> _InformalCommerceInputs:
    return _InformalCommerceInputs(
        as_of=datetime.date.fromisoformat(section["as_of"]),
        whatsapp_text=section.get("whatsapp_export_text"),
        invoice_texts=section.get("invoice_texts"),
        ledger_text=section.get("handwritten_ledger_text"),
        ledger_year=section.get("ledger_year"),
        chama_text=section.get("chama_ledger_text"),
        chama_default_year=section.get("chama_default_year"),
    )


def _parse_loose_invoice_date(raw: str) -> datetime.date | None:
    """`invoice_extractor.py` deliberately keeps `invoice_date` as a raw, unparsed
    string (it doesn't commit to one format — see its own docstring). Restock cadence
    needs an actual date, so this wiring-only helper tries ISO first, then falls back
    to the same ambiguous-D/M-defaults-to-day-first convention every other connector's
    date parser in this codebase already uses, for consistency. Returns None (excluded
    from restock cadence, not guessed at) rather than raising, on anything else."""
    raw = raw.strip()
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        pass
    parts = raw.replace("-", "/").split("/")
    if len(parts) != 3:
        return None
    try:
        a, b, c = (int(p) for p in parts)
    except ValueError:
        return None
    year = c if c > 99 else 2000 + c
    if a > 12:
        day, month = a, b
    elif b > 12:
        month, day = a, b
    else:
        day, month = a, b  # ambiguous — default to day-first
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _compute_informal_commerce(inputs: _InformalCommerceInputs) -> dict[str, Any] | None:
    """None (not a zeroed section) when no source was supplied at all — "nothing
    uploaded" is a different state from "uploaded but empty", the same distinction
    `_compute_output_forecast` already draws for a herd-less case."""
    if not any([inputs.whatsapp_text, inputs.invoice_texts, inputs.ledger_text, inputs.chama_text]):
        return None

    sales_transactions: list[tuple[datetime.date, float]] = []
    customer_transactions: list[tuple[str, float]] = []
    restock_transactions: list[tuple[datetime.date, float]] = []

    whatsapp_summary: dict[str, Any] | None = None
    if inputs.whatsapp_text is not None:
        messages = parse_whatsapp_export(inputs.whatsapp_text)
        wa_transactions = extract_whatsapp_transactions(messages)
        for t in wa_transactions:
            if t.kind in ("order", "payment"):
                sales_transactions.append((t.message_date, t.amount))
            # Redacted before it's ever used as a grouping key or leaves this function —
            # deterministic hashing (governance/pii.py) means repeat-sender counting for
            # concentration is unaffected by grouping on the token instead of the name.
            customer_id = redact({"sender_name": t.sender_name})["sender_name"]
            customer_transactions.append((customer_id, t.amount))
        whatsapp_summary = redact(
            {
                "message_count": len(messages),
                "transaction_count": len(wa_transactions),
                "transactions": [
                    {
                        "message_date": t.message_date.isoformat(),
                        "sender_name": t.sender_name,
                        "amount": t.amount,
                        "kind": t.kind,
                    }
                    for t in wa_transactions
                ],
                # Same binary "anything recognisable found at all" confidence
                # WhatsAppExportConnector._fetch() itself computes — this call site
                # runs the parse/extract functions directly rather than through the
                # connector, so the value has to be computed here too, not inherited.
                "confidence": 1.0 if messages else 0.0,
            }
        )

    ledger_summary: dict[str, Any] | None = None
    if inputs.ledger_text is not None:
        if inputs.ledger_year is None:
            raise ValueError("ledger_year is required when handwritten_ledger_text is supplied")
        entries, structured, scanned = parse_ledger(inputs.ledger_text, ledger_year=inputs.ledger_year)
        for e in entries:
            if e.kind == "income":
                sales_transactions.append((e.entry_date, e.amount))
            elif e.kind == "expense":
                restock_transactions.append((e.entry_date, e.amount))
        ledger_summary = redact(
            {
                "entries": [
                    {
                        "entry_date": e.entry_date.isoformat(),
                        "description": e.description,
                        "amount": e.amount,
                        "kind": e.kind,
                    }
                    for e in entries
                ],
                "confidence": round(structured / scanned, 4) if scanned else 0.0,
            }
        )

    invoice_summaries: list[dict[str, Any]] = []
    for raw_text in inputs.invoice_texts or []:
        invoice = extract_invoice(raw_text)
        invoice_amount = invoice.stated_total if invoice.stated_total is not None else invoice.line_items_sum
        invoice_date = _parse_loose_invoice_date(invoice.invoice_date) if invoice.invoice_date else None
        if invoice_date is not None and invoice_amount:
            restock_transactions.append((invoice_date, invoice_amount))
        invoice_summaries.append(
            redact(
                {
                    "invoice_number": invoice.invoice_number,
                    "invoice_date": invoice.invoice_date,
                    "vendor_name": invoice.vendor_name,
                    "amount": invoice_amount,
                    "date_recognised": invoice_date is not None,
                    # Same continuous "fraction of lines structured" confidence
                    # InvoiceExtractorConnector._fetch() itself computes — this call
                    # site runs extract_invoice() directly rather than through the
                    # connector, so the value has to be computed here too.
                    "confidence": (
                        round(invoice.lines_structured / invoice.lines_scanned, 4) if invoice.lines_scanned else 0.0
                    ),
                }
            )
        )

    chama_summary: dict[str, Any] | None = None
    if inputs.chama_text is not None:
        if inputs.chama_default_year is None:
            raise ValueError("chama_default_year is required when chama_ledger_text is supplied")
        contributions, structured, scanned = parse_chama_ledger(inputs.chama_text, default_year=inputs.chama_default_year)
        consistency = compute_chama_consistency(contributions)
        chama_summary = redact(
            {
                "member_consistency": [asdict(m) for m in consistency],
                "n_meetings": consistency[0].meetings_total if consistency else 0,
                "confidence": round(structured / scanned, 4) if scanned else 0.0,
            }
        )

    velocity = compute_sales_velocity(sales_transactions, as_of=inputs.as_of)
    concentration = compute_customer_concentration(customer_transactions)
    inventory = compute_restock_activity(
        restock_transactions, sales_revenue_total=velocity.revenue_total, as_of=inputs.as_of
    )

    # Build Phase 6g: confidence as a first-class value on every one of this section's
    # tools, not just the four raw sources above — the same binary "was there anything
    # to compute over at all" measure `informal_commerce.tools`'s Tool wrappers already
    # use (SalesVelocityTool etc.), computed inline here since this call site invokes
    # the bare functions directly rather than through those wrappers.
    return {
        "as_of": inputs.as_of.isoformat(),
        "sources_provided": {
            "whatsapp_export": inputs.whatsapp_text is not None,
            "invoice_count": len(inputs.invoice_texts or []),
            "handwritten_ledger": inputs.ledger_text is not None,
            "chama_ledger": inputs.chama_text is not None,
        },
        "velocity": {**asdict(velocity), "confidence": 1.0 if sales_transactions else 0.0},
        "inventory": {**asdict(inventory), "confidence": 1.0 if restock_transactions else 0.0},
        "concentration": {**asdict(concentration), "confidence": 1.0 if customer_transactions else 0.0},
        "whatsapp": whatsapp_summary,
        "handwritten_ledger": ledger_summary,
        "invoices": invoice_summaries or None,
        "chama": chama_summary,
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
        stated, observed, business_context, livelihood, seasonality = _parse_contradiction_objects(case_book["contradiction"])
    else:
        stated, observed, business_context, livelihood, seasonality = _default_contradiction_objects()
    contradiction = _compute_contradiction(stated, observed, business_context, livelihood, seasonality)

    if "portfolio_risk" in case_book:
        assumptions, macro, segment, events = _parse_portfolio_risk_objects(case_book["portfolio_risk"])
    else:
        assumptions, macro, segment, events = _default_portfolio_risk_objects()
    portfolio_risk = _compute_portfolio_risk(assumptions, macro, segment, events)

    if "output_forecast" in case_book:
        herd, horizon_months = _parse_output_forecast_objects(case_book["output_forecast"])
    else:
        herd, horizon_months = _default_output_forecast_objects()
    output_forecast = _compute_output_forecast(herd, horizon_months)

    if "informal_commerce" in case_book:
        informal_inputs = _parse_informal_commerce_objects(case_book["informal_commerce"])
    else:
        informal_inputs = _default_informal_commerce_objects()
    informal_commerce = _compute_informal_commerce(informal_inputs)

    return {
        "fraud_ring": fraud_ring,
        "cascade_risk": cascade_risk,
        "contradiction": contradiction,
        "portfolio_risk": portfolio_risk,
        "output_forecast": output_forecast,
        "informal_commerce": informal_commerce,
        "is_example_data": case_book == {},
    }


def save_case_book(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate, consent-check, and persist an uploaded case file. Only the sections
    present in `payload` are touched — omitted sections keep whatever they were before
    (example or a prior upload). Raises on the first invalid section, with a clear
    message naming which one, rather than a bare Pydantic traceback.

    Consent is checked BEFORE anything is parsed or written: `payload["consent"]` must
    name a subject who has a granted, in-scope, unexpired record (via `ConsentStore`)
    covering every section this specific call is about to write. This is the same
    `require_consent` used by every `ReadOnlyConnector` — no separate, weaker check
    for the console's upload path.
    """
    _ensure_demo_consent_seeded()

    consent_block = payload.get("consent")
    if not consent_block or not consent_block.get("subject_pseudo_id"):
        raise ValueError(
            'Missing required "consent" block — expected {"consent": {"subject_pseudo_id": "..."}}. '
            "Grant consent for that subject via POST /v1/console/consent/grant first."
        )
    subject_pseudo_id = consent_block["subject_pseudo_id"]
    sections_present = [name for name in _SECTION_NAMES if name in payload]
    if not sections_present:
        raise ValueError(
            "No recognised sections in the upload — expected one or more of: "
            + ", ".join(_SECTION_NAMES)
        )

    record = consent_store.get(subject_pseudo_id)
    for section_name in sections_present:
        require_consent(record, data_category=section_name)  # raises ConsentError, uncaught here on purpose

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
            stated, _observed, _ctx, _livelihood, _seasonality = _parse_contradiction_objects(payload["contradiction"])
        except Exception as e:
            raise ValueError(f"contradiction section: {e}") from e
        stored["contradiction"] = payload["contradiction"]
        ingested.append(f"1 contradiction case ({stated.application_id})")

    if "portfolio_risk" in payload:
        try:
            _assumptions, _macro, _segment, _events = _parse_portfolio_risk_objects(payload["portfolio_risk"])
        except Exception as e:
            raise ValueError(f"portfolio_risk section: {e}") from e
        stored["portfolio_risk"] = payload["portfolio_risk"]
        ingested.append("updated portfolio assumptions")

    if "output_forecast" in payload:
        try:
            herd, _horizon = _parse_output_forecast_objects(payload["output_forecast"])
        except Exception as e:
            raise ValueError(f"output_forecast section: {e}") from e
        stored["output_forecast"] = payload["output_forecast"]
        ingested.append(f"output/asset forecast ({herd.livestock_type})" if herd else "cleared output forecast")

    if "informal_commerce" in payload:
        try:
            informal_inputs = _parse_informal_commerce_objects(payload["informal_commerce"])
        except Exception as e:
            raise ValueError(f"informal_commerce section: {e}") from e
        stored["informal_commerce"] = payload["informal_commerce"]
        n_sources = sum(
            [
                informal_inputs.whatsapp_text is not None,
                bool(informal_inputs.invoice_texts),
                informal_inputs.ledger_text is not None,
                informal_inputs.chama_text is not None,
            ]
        )
        ingested.append(f"informal-commerce signal ({n_sources} source(s))")

    # `ingested` is guaranteed non-empty here: `sections_present` (checked above) and the
    # `if "<section>" in payload` branches below it are built from the same condition set.
    _save_stored_case_book(stored)
    return {"ingested": ingested}


# ── Human-in-the-loop decision + evidence export (Build Phase 6g) ──────────────────────
#
# Plan §5's own design principle: "the human-in-the-loop boundary drawn on screen, not
# just enforced in code — a structurally separate 'Zacca's evidence' panel next to
# (never merged into) an explicit 'Underwriter decision' field." The functions below
# are that field's persistence, kept in its own file (never folded into the case book
# above) so an uploaded case's sections and the underwriter's decision about them can
# never accidentally collide into one write.


def record_underwriter_decision(*, decision: str, notes: str = "") -> dict[str, Any]:
    """Persist the underwriter's decision for the CURRENT case — this console is
    still one case at a time (see the module docstring), so this is one record, not
    a per-case store; a real multi-case deployment would key this by case id, which
    doesn't exist anywhere else in this codebase yet either.

    `decision` is never a value Zacca computes — it is the console UI's decision
    <select> only, and this function's only job is to store what a human chose. If
    this function ever gained a code path that COMPUTED a decision instead of merely
    recording one handed to it, that would be a CLEANROOM.md §3 defect.
    """
    if decision not in _ALLOWED_DECISIONS:
        raise ValueError(f"decision must be one of {_ALLOWED_DECISIONS}, got {decision!r}")
    record = {
        "decision": decision,
        "notes": notes,
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    os.makedirs(os.path.dirname(_DECISION_PATH), exist_ok=True)
    with open(_DECISION_PATH, "w", encoding="utf-8") as f:
        json.dump(record, f)

    if decision == "escalate":
        _notify_escalation_if_configured(record)

    return record


def _notify_escalation_if_configured(record: dict[str, Any]) -> None:
    """Workflow-native notification (Build Phase 6g, plan §5) — "instead of relying
    on underwriters to poll a dashboard." Best-effort only: a lender who hasn't set
    `ZACCA_NOTIFICATION_WEBHOOK_URL` gets no notification (not an error, silence is
    the correct behaviour for "not configured"), and a lender who HAS set it still
    never has a failed notification break the decision recording that triggered it —
    the decision is already durably written to disk by the time this runs; a Slack
    outage is not a reason to lose an underwriter's actual decision.
    """
    webhook_url = os.environ.get("ZACCA_NOTIFICATION_WEBHOOK_URL", "")
    if not webhook_url:
        return
    platform = os.environ.get("ZACCA_NOTIFICATION_PLATFORM", "generic")
    console_base_url = os.environ.get("ZACCA_CONSOLE_BASE_URL", "")
    # The Underwriter Decision panel now lives in the Chief Underwriter bot's own
    # thread (the console's bot-roster redesign), not the old Contradictions tab —
    # the deep link has to point at wherever the decision UI actually is.
    deep_link = f"{console_base_url}#chief-underwriter" if console_base_url else None

    text = "A Zacca case was escalated for review."
    if record.get("notes"):
        text += f' Underwriter notes: "{record["notes"]}"'

    try:
        notify_escalation(webhook_url=webhook_url, platform=platform, text=text, deep_link=deep_link)
    except (NotificationError, ValueError) as e:
        # Logged, not raised — see the docstring above on why a failed notification
        # must never unwind into the caller and appear to fail the decision itself.
        print(f"[console_data] escalation notification failed: {e}")


def get_underwriter_decision() -> dict[str, Any] | None:
    """None if no decision has been recorded yet for the current case — a distinct,
    displayable state ("not yet decided"), not an error."""
    if not os.path.exists(_DECISION_PATH):
        return None
    try:
        with open(_DECISION_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def build_evidence_decision_graph(data: dict[str, Any] | None = None) -> DecisionGraph:
    """Snapshot the CURRENT case's computed evidence (`data`, defaulting to a fresh
    `build_console_data()`) into a fresh `DecisionGraph` — one node per section that
    actually has evidence to show, skipping sections with nothing flagged so an empty
    case doesn't produce a graph full of empty nodes. If an underwriter decision has
    been recorded, it becomes its OWN node, `caused_by` every evidence node present at
    export time — PROV-O's `wasInformedBy` relation applied literally: "the decision
    was informed by this evidence", not merged into it. Every payload passed to
    `record_decision` already goes through `governance.pii.redact()` internally
    (`DecisionGraph.record_decision`'s own unconditional discipline), the same as
    every other decision-graph write in this codebase.

    Honest scope, stated plainly: this graph is built freshly at export/read time from
    already-computed section data — it is NOT wired into the wedges' own computation
    functions (`_compute_fraud_ring` etc.), so it cannot show the intermediate
    reasoning steps a live agent run's `core.agent.Agent` would record. What it CAN
    show, correctly: exactly which sections had evidence, what that evidence was, and
    what the underwriter decided given it — which is what `/v1/console/evidence/export`
    hands a lender to attach to their own case file.
    """
    if data is None:
        data = build_console_data()

    graph = DecisionGraph()
    evidence_node_ids: list[str] = []

    fraud_ring = data.get("fraud_ring") or {}
    if fraud_ring.get("rings"):
        node = graph.record_decision(
            "fraud_ring_evidence", {"n_rings": len(fraud_ring["rings"]), "rings": fraud_ring["rings"]}
        )
        evidence_node_ids.append(node.node_id)

    cascade_risk = data.get("cascade_risk") or {}
    if cascade_risk.get("over_exposed"):
        node = graph.record_decision("cascade_risk_evidence", {"over_exposed": cascade_risk["over_exposed"]})
        evidence_node_ids.append(node.node_id)

    contradiction = data.get("contradiction") or {}
    if contradiction.get("flags"):
        node = graph.record_decision(
            "contradiction_evidence",
            {"application_id": contradiction.get("application_id"), "flags": contradiction["flags"]},
        )
        evidence_node_ids.append(node.node_id)

    informal_commerce = data.get("informal_commerce")
    if informal_commerce:
        node = graph.record_decision(
            "informal_commerce_evidence",
            {
                "velocity": informal_commerce.get("velocity"),
                "inventory": informal_commerce.get("inventory"),
                "concentration": informal_commerce.get("concentration"),
            },
        )
        evidence_node_ids.append(node.node_id)

    decision_record = get_underwriter_decision()
    if decision_record is not None:
        graph.record_decision("underwriter_decision", decision_record, caused_by=evidence_node_ids or None)

    return graph


def export_evidence_prov_o(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """The console's one-click evidence export (plan §5) — a W3C PROV-O JSON-LD
    document (`audit.prov_export.to_prov_o`, Build Phase 2's existing exporter, not a
    new format invented for this) a lender can attach to their own case file."""
    return to_prov_o(build_evidence_decision_graph(data))
