"""Application-vs-behavior contradiction detection (Build Phase 3c).

The most directly explainable wedge (plan §5): compare STATED application fields against
OBSERVED behaviour and emit direct, human-readable pointers — never a black-box score.
Every flag carries a reason code and a plain-language detail, so an underwriter (and an
adverse-action notice, if one ever follows) can see exactly what was inconsistent.

Signal, not verdict (CLEANROOM.md §3): a contradiction is evidence for review, not a
decline. An empty list means stated and observed are consistent on these checks.
"""

from __future__ import annotations

from dataclasses import dataclass

from zacca_dcs.wedges.contradiction.schema import (
    BusinessProfile,
    ObservedBehavior,
    StatedApplication,
)


@dataclass
class ContradictionFlag:
    application_id: str
    field: str                  # "income" | "employment" | "counterparty"
    detail: str                 # human-readable pointer for the underwriter
    severity: str               # "watch" | "elevated" | "high"
    reason_code: str            # stable audit/adverse-action code


# ── Transparent thresholds (tunable; a reviewer can reconstruct every flag) ───────────────
# Income overstatement: stated monthly income as a multiple of observed M-Pesa inflow.
_INCOME_RATIO_BANDS = ((3.0, "high"), (2.0, "elevated"), (1.5, "watch"))
# Counterparty consistency (0..1): below this, income sources look irregular.
_COUNTERPARTY_BANDS = ((0.25, "elevated"), (0.40, "watch"))


def detect(
    stated: StatedApplication,
    observed: ObservedBehavior,
    *,
    business_context: BusinessProfile | None = None,
) -> list[ContradictionFlag]:
    """Emit contradiction flags comparing stated claims against observed behaviour.

    `business_context` is optional and additive: it never invents a new check, it only
    widens the income-vs-inflow tolerance during a business's known low season, so a
    normal seasonal dip (field study: 73% of surveyed MSMEs report regular cash-flow
    shortages, often clustered around predictable low-demand periods) isn't misread as a
    contradiction. Omit it and behaviour is identical to the un-contextualised check.
    """
    flags: list[ContradictionFlag] = []
    app_id = stated.application_id

    # 1. Stated income vs observed M-Pesa inflow.
    if stated.stated_income_monthly > 0:
        inflow = observed.mpesa_inflow_monthly
        in_low_season = (
            business_context is not None
            and observed.evaluation_month is not None
            and observed.evaluation_month in business_context.low_season_months
        )
        if inflow <= 0:
            flags.append(
                ContradictionFlag(
                    application_id=app_id,
                    field="income",
                    detail=(
                        f"Stated income KES {stated.stated_income_monthly:,.0f}/mo but no "
                        f"observed M-Pesa inflow."
                    ),
                    severity="high",
                    reason_code="INCOME_NO_INFLOW",
                )
            )
        else:
            # In a known low season, the inflow this business would "normally" produce is
            # scaled up by the inverse of the expected seasonal dampening before comparing
            # to stated income — the same dip that would look like overstatement in a
            # normal month is expected here.
            comparison_inflow = inflow
            if in_low_season:
                comparison_inflow = inflow / business_context.low_season_factor
            ratio = stated.stated_income_monthly / comparison_inflow
            band = _band(ratio, _INCOME_RATIO_BANDS)
            if band:
                detail = (
                    f"Stated income KES {stated.stated_income_monthly:,.0f}/mo is "
                    f"{ratio:.1f}× observed M-Pesa inflow KES {inflow:,.0f}/mo."
                )
                if in_low_season:
                    detail += " (seasonally adjusted for this business's known low season.)"
                flags.append(
                    ContradictionFlag(
                        application_id=app_id,
                        field="income",
                        detail=detail,
                        severity=band,
                        reason_code="INCOME_GT_INFLOW",
                    )
                )

    # 2. Stated employment vs a payroll reference in the flows.
    if stated.stated_employer.strip() and not observed.payroll_reference_present:
        flags.append(
            ContradictionFlag(
                application_id=app_id,
                field="employment",
                detail=(
                    f"Claims employer '{stated.stated_employer}' but no payroll reference is "
                    f"present in the observed flows."
                ),
                severity="elevated",
                reason_code="EMPLOYER_NO_PAYROLL",
            )
        )

    # 3. Irregular counterparty pattern vs a stated salaried employer.
    if stated.stated_employer.strip():
        band = _band_low(observed.counterparty_consistency, _COUNTERPARTY_BANDS)
        if band:
            flags.append(
                ContradictionFlag(
                    application_id=app_id,
                    field="counterparty",
                    detail=(
                        f"Counterparty consistency {observed.counterparty_consistency:.2f} is "
                        f"irregular for the stated salaried employment."
                    ),
                    severity=band,
                    reason_code="IRREGULAR_COUNTERPARTY",
                )
            )

    return flags


def _band(value: float, bands: tuple[tuple[float, str], ...]) -> str | None:
    """First band whose threshold `value` meets or exceeds (bands high→low)."""
    for threshold, label in bands:
        if value >= threshold:
            return label
    return None


def _band_low(value: float, bands: tuple[tuple[float, str], ...]) -> str | None:
    """First band whose threshold `value` is at/below (bands low→high) — for 'lower is worse'."""
    for threshold, label in bands:
        if value <= threshold:
            return label
    return None
