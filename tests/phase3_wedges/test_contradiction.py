"""Build Phase 3c — application-vs-behaviour contradiction detection.

Synthetic applications only. Each test isolates one check, plus a clean case (no flags) and
a stacked case (all three fire). Flags are evidence for review, never a decision.
"""

from __future__ import annotations

from zacca_dcs.wedges.contradiction.detector import detect
from zacca_dcs.wedges.contradiction.schema import ObservedBehavior, StatedApplication


def _stated(app_id="A1", income=50000.0, employer="Acme Distribution") -> StatedApplication:
    return StatedApplication(
        application_id=app_id, stated_income_monthly=income, stated_employer=employer
    )


def _observed(app_id="A1", inflow=60000.0, payroll=True, consistency=0.85) -> ObservedBehavior:
    return ObservedBehavior(
        application_id=app_id,
        mpesa_inflow_monthly=inflow,
        payroll_reference_present=payroll,
        counterparty_consistency=consistency,
    )


def _codes(flags) -> set[str]:
    return {f.reason_code for f in flags}


def test_consistent_application_has_no_flags() -> None:
    assert detect(_stated(), _observed()) == []


def test_income_far_above_inflow_flags_high() -> None:
    flags = detect(_stated(income=180000, employer=""), _observed(inflow=60000))
    assert _codes(flags) == {"INCOME_GT_INFLOW"}
    assert flags[0].severity == "high"  # 180k / 60k = 3.0×


def test_income_claimed_with_no_inflow_flags_high() -> None:
    flags = detect(_stated(income=100000, employer=""), _observed(inflow=0))
    assert _codes(flags) == {"INCOME_NO_INFLOW"}
    assert flags[0].severity == "high"


def test_employer_without_payroll_reference_flags() -> None:
    flags = detect(_stated(income=50000), _observed(inflow=60000, payroll=False))
    assert _codes(flags) == {"EMPLOYER_NO_PAYROLL"}
    assert flags[0].severity == "elevated"


def test_irregular_counterparty_for_salaried_claim_flags() -> None:
    flags = detect(_stated(income=50000), _observed(inflow=60000, consistency=0.20))
    assert _codes(flags) == {"IRREGULAR_COUNTERPARTY"}
    assert flags[0].severity == "elevated"


def test_stacked_contradictions_all_fire_with_reason_codes() -> None:
    flags = detect(
        _stated(income=180000, employer="Acme Distribution"),
        _observed(inflow=60000, payroll=False, consistency=0.20),
    )
    assert _codes(flags) == {"INCOME_GT_INFLOW", "EMPLOYER_NO_PAYROLL", "IRREGULAR_COUNTERPARTY"}
    # every flag carries a plain-language pointer for the underwriter
    assert all(f.detail for f in flags)


def test_no_stated_employer_suppresses_employment_and_counterparty_checks() -> None:
    # With no employer claimed, only the income check can fire.
    flags = detect(_stated(income=50000, employer=""), _observed(inflow=60000, consistency=0.10))
    assert flags == []
