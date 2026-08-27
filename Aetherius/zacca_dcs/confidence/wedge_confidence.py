"""Per-wedge trained confidence estimators.

Each class wraps a `LogisticRegressionModel` (default: trained on this session's
synthetic labelled book, see `training.py`) behind a `confidence_for(...)` method that
takes the wedge's own flag/exposure dataclass and returns a float in [0, 1] — a drop-in
`ToolResult.confidence` / `core.escalation.evaluate(confidence, ...)` input.

This is the "trained layer" sitting ALONGSIDE the deterministic wedges (plan §4's
"Model-agnosticism" and "Confidence-gated escalation" rows), not replacing them: the
wedge still computes its own transparent severity band regardless of what this model
says. A caller free to ignore this module entirely and use a fixed severity->confidence
mapping instead; this exists for when a smoother, retrainable confidence is wanted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from zacca_dcs.confidence.logistic_model import LogisticRegressionModel
from zacca_dcs.confidence.training import (
    train_contradiction_confidence_model,
    train_fraud_ring_confidence_model,
    train_guarantor_exposure_confidence_model,
)
from zacca_dcs.confidence.wedge_features import (
    contradiction_features,
    fraud_ring_features,
    guarantor_exposure_features,
)
from zacca_dcs.wedges.cascade_risk.guarantor_graph import GuarantorExposure
from zacca_dcs.wedges.contradiction.detector import ContradictionFlag
from zacca_dcs.wedges.fraud_ring.graph import RingFlag


@dataclass
class FraudRingConfidenceModel:
    model: LogisticRegressionModel = field(default_factory=train_fraud_ring_confidence_model)

    def confidence_for(self, ring: RingFlag) -> float:
        return self.model.predict_proba(fraud_ring_features(ring))


@dataclass
class GuarantorExposureConfidenceModel:
    model: LogisticRegressionModel = field(default_factory=train_guarantor_exposure_confidence_model)

    def confidence_for(self, exposure: GuarantorExposure) -> float:
        return self.model.predict_proba(guarantor_exposure_features(exposure))


@dataclass
class ContradictionConfidenceModel:
    model: LogisticRegressionModel = field(default_factory=train_contradiction_confidence_model)

    def confidence_for(self, flags: list[ContradictionFlag]) -> float:
        return self.model.predict_proba(contradiction_features(flags))
