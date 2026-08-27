"""Feature extraction for the trained confidence layer.

Turns a wedge's own transparent, already-computed signal fields into a numeric vector.
Every input here is a value the deterministic wedge itself already produced (never raw
borrower PII) — the trained layer calibrates confidence over the SAME signal dimensions
a human reviewer can already see, it doesn't introduce a new, opaque input.
"""

from __future__ import annotations

from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorExposure
from zacca_dcs.wedges.contradiction.detector import ContradictionFlag
from zacca_dcs.wedges.fraud_ring.graph import RingFlag

_SEVERITY_ORDINAL = {"low": 0, "watch": 1, "elevated": 2, "high": 3}

# Deliberately excludes `severity` / `severity_score` — those are already an aggregate of
# these same underlying dimensions (see graph.py's `_ring_severity`); training against
# the raw dimensions instead of the wedge's own pre-aggregated score is what makes this a
# genuine second opinion rather than a restatement of the deterministic band.
FRAUD_RING_FEATURE_NAMES = (
    "distinct_applicants",
    "avg_shared_signals",
    "algebraic_connectivity",
    "density",
    "has_fanout",
)


def fraud_ring_features(ring: RingFlag) -> list[float]:
    return [
        float(ring.distinct_applicants),
        ring.avg_shared_signals,
        ring.algebraic_connectivity,
        ring.density,
        1.0 if ring.fanout_values else 0.0,
    ]


GUARANTOR_EXPOSURE_FEATURE_NAMES = (
    "exposure_ratio",
    "distinct_borrowers",
    "sole_guarantor_loans",
    "single_point_of_failure",
)

_EXPOSURE_RATIO_CAP = 100.0  # infinite exposure ratio (zero savings) is capped, not left as inf


def guarantor_exposure_features(exposure: GuarantorExposure) -> list[float]:
    ratio = exposure.exposure_ratio
    capped_ratio = min(ratio, _EXPOSURE_RATIO_CAP) if ratio != float("inf") else _EXPOSURE_RATIO_CAP
    return [
        capped_ratio,
        float(exposure.distinct_borrowers),
        float(exposure.sole_guarantor_loans),
        1.0 if exposure.single_point_of_failure else 0.0,
    ]


CONTRADICTION_FEATURE_NAMES = ("n_flags", "max_severity_ordinal", "n_distinct_reason_codes")


def contradiction_features(flags: list[ContradictionFlag]) -> list[float]:
    if not flags:
        return [0.0, 0.0, 0.0]
    max_severity = max(_SEVERITY_ORDINAL[flag.severity] for flag in flags)
    return [
        float(len(flags)),
        float(max_severity),
        float(len({flag.reason_code for flag in flags})),
    ]
