"""Learned, segment-level PD estimation — Build Phase 3 extension.

THE LOAD-BEARING BOUNDARY (CLEANROOM.md §3, the same one `simulation.py` enforces): this
model estimates a mean PD for a SEGMENT — an institution type plus a portfolio-level
product/performance profile (`schema.SegmentProfile`) — never for an individual borrower.
Its output plugs into `simulate_portfolio_losses` in exactly the place a lender-supplied
`PortfolioAssumptions.mean_pd` would go; `estimate_segment_pd()` is a way to ESTIMATE that
one assumption from segment history instead of requiring the lender to supply it manually,
not a new kind of output. If a future change threads an individual borrower id or a
per-borrower feature into this module, that is a defect: reject it in review, same
standing rule as every other wedge and as `simulation.py` itself.

Framing note: predicting "does a representative loan in this segment default" via logistic
regression trained on loan-level (features, outcome) pairs IS the standard statistical
formulation of PD modelling — the predicted probability for a given covariate pattern is
the estimated PD for that pattern. That is what this module does, reusing the exact same
`LogisticRegressionModel` the confidence layer already uses (it is a generic primitive, not
fraud-specific) rather than inventing a second training algorithm.

CLEANROOM.md §2 (verify, don't assume) applies here too: like `confidence/training.py`,
this is a SYNTHETIC-ONLY bootstrap — every scenario in `_SEGMENT_SCENARIOS` is a fabricated,
documented illustrative relationship (drawn from general microfinance credit-risk literature
patterns — e.g. digital lenders' short-tenure, high-growth products historically running
higher PD than seasoned SACCO books), not fitted to any real dataset. Swap
`segment_pd_training_set()` for a real historical-segment-outcomes loader once a pilot
lender's data exists; nothing downstream (the model class, `estimate_segment_pd()`, its
callers) needs to change.
"""

from __future__ import annotations

import random

from zacca_dcs.confidence.logistic_model import LogisticRegressionModel
from zacca_dcs.portfolio_risk.schema import SegmentProfile

# (institution_type, avg_loan_size, avg_tenure_months, historical_late_payment_rate,
#  portfolio_growth_rate_pct, "true" scenario PD used only to label synthetic loans below)
_SEGMENT_SCENARIOS: list[tuple[str, float, float, float, float, float]] = [
    ("sacco", 30_000.0, 6.0, 0.03, 2.0, 0.03),
    ("sacco", 50_000.0, 12.0, 0.05, 5.0, 0.04),
    ("sacco", 80_000.0, 18.0, 0.08, 10.0, 0.06),
    ("sacco", 100_000.0, 24.0, 0.10, 15.0, 0.08),
    ("mfi", 20_000.0, 4.0, 0.18, 25.0, 0.20),
    ("mfi", 40_000.0, 9.0, 0.12, 15.0, 0.15),
    ("mfi", 60_000.0, 12.0, 0.09, 8.0, 0.10),
    ("mfi", 80_000.0, 18.0, 0.07, 5.0, 0.08),
    ("digital_lender", 8_000.0, 1.0, 0.25, 60.0, 0.30),
    ("digital_lender", 15_000.0, 3.0, 0.15, 40.0, 0.18),
    ("digital_lender", 25_000.0, 6.0, 0.10, 20.0, 0.12),
    ("digital_lender", 35_000.0, 9.0, 0.08, 10.0, 0.09),
]

_DIGITAL_LENDER_INDEX = 0
_MFI_INDEX = 1
_LOAN_SIZE_SCALE = 100_000.0
_TENURE_SCALE = 24.0
_GROWTH_SCALE = 100.0


def segment_features(segment: SegmentProfile) -> list[float]:
    """Dummy-encode institution type ("sacco" as the reference category — a standard
    encoding choice, not a value judgement) and scale the continuous fields to
    comparable magnitudes so gradient descent converges evenly across features."""
    is_digital_lender = 1.0 if segment.institution_type == "digital_lender" else 0.0
    is_mfi = 1.0 if segment.institution_type == "mfi" else 0.0
    return [
        is_digital_lender,
        is_mfi,
        segment.avg_loan_size / _LOAN_SIZE_SCALE,
        segment.avg_tenure_months / _TENURE_SCALE,
        segment.historical_late_payment_rate,
        segment.portfolio_growth_rate_pct / _GROWTH_SCALE,
    ]


def segment_pd_training_set(
    *, loans_per_scenario: int = 300, seed: int = 1234
) -> tuple[list[list[float]], list[int]]:
    """Synthetic loan-level (segment_features, defaulted) pairs: for each documented
    scenario above, draw `loans_per_scenario` Bernoulli outcomes at that scenario's
    labelled PD. This gives the logistic regression a noisy, non-degenerate training
    signal (not one label per unique feature vector) — the same structure real
    loan-level default data would have."""
    rng = random.Random(seed)
    X: list[list[float]] = []
    y: list[int] = []
    for institution_type, avg_loan_size, avg_tenure, late_rate, growth, true_pd in _SEGMENT_SCENARIOS:
        segment = SegmentProfile(
            institution_type=institution_type,
            avg_loan_size=avg_loan_size,
            avg_tenure_months=avg_tenure,
            historical_late_payment_rate=late_rate,
            portfolio_growth_rate_pct=growth,
        )
        features = segment_features(segment)
        for _ in range(loans_per_scenario):
            X.append(features)
            y.append(1 if rng.random() < true_pd else 0)
    return X, y


def train_segment_pd_model() -> LogisticRegressionModel:
    X, y = segment_pd_training_set()
    model = LogisticRegressionModel()
    model.fit(X, y, epochs=1500)
    return model


def estimate_segment_pd(segment: SegmentProfile, *, model: LogisticRegressionModel | None = None) -> float:
    """Estimate a segment's mean PD from its profile, for use as
    `PortfolioAssumptions.mean_pd`. Pass a pre-trained `model` (e.g. cached at process
    start) to avoid retraining on every call — training is cheap (a few thousand
    synthetic rows) but there is no reason to repeat it per request."""
    model = model or train_segment_pd_model()
    return model.predict_proba(segment_features(segment))
