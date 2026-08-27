"""Minimal, dependency-free logistic regression — the "trained" calibration layer.

THE LOAD-BEARING BOUNDARY (CLEANROOM.md §3): this model's output is a probability that
feeds the EXISTING confidence-gated escalation gate (`core.escalation.evaluate`) as a
`ToolResult.confidence` value — proceed / tighten / escalate-to-human. It is never a
creditworthiness score, never persisted as a borrower attribute, and never itself an
approve/deny signal. If a future caller starts treating this output as anything other
than an escalation-gate confidence, that is a defect.

Hand-rolled rather than reaching for scikit-learn: this codebase already builds its own
small, auditable primitives from scratch when the alternative is a heavy dependency for a
handful of features on a few hundred training rows (see the Weisfeiler-Lehman graph
fingerprint in `aetherius/reference_engine.py`). A logistic regression fit by batch
gradient descent is a few dozen lines and fully inspectable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def _sigmoid(z: float) -> float:
    # Numerically stable for large |z| in either direction.
    if z >= 0:
        e = math.exp(-z)
        return 1.0 / (1.0 + e)
    e = math.exp(z)
    return e / (1.0 + e)


@dataclass
class LogisticRegressionModel:
    """Binary logistic regression fit by batch gradient descent with L2 regularisation.

    Deterministic: weights start at zero, so identical training data always produces an
    identical model — no random seed to track or reproduce.
    """

    weights: list[float] = field(default_factory=list)
    bias: float = 0.0
    n_features: int = 0
    fitted: bool = False

    def fit(
        self,
        X: list[list[float]],
        y: list[int],
        *,
        learning_rate: float = 0.1,
        epochs: int = 500,
        l2: float = 0.01,
    ) -> None:
        if not X:
            raise ValueError("cannot fit on an empty training set")
        if len(X) != len(y):
            raise ValueError(f"X has {len(X)} rows but y has {len(y)} labels")
        n_features = len(X[0])
        if any(len(row) != n_features for row in X):
            raise ValueError("all feature rows must have the same length")

        weights = [0.0] * n_features
        bias = 0.0
        n = len(X)

        for _ in range(epochs):
            grad_w = [0.0] * n_features
            grad_b = 0.0
            for row, label in zip(X, y):
                z = bias + sum(w * x for w, x in zip(weights, row))
                error = _sigmoid(z) - label
                for i, x in enumerate(row):
                    grad_w[i] += error * x
                grad_b += error
            for i in range(n_features):
                weights[i] -= learning_rate * (grad_w[i] / n + l2 * weights[i])
            bias -= learning_rate * (grad_b / n)

        self.weights = weights
        self.bias = bias
        self.n_features = n_features
        self.fitted = True

    def predict_proba(self, x: list[float]) -> float:
        if not self.fitted:
            raise RuntimeError("model has not been fit yet — call fit() first")
        if len(x) != self.n_features:
            raise ValueError(f"expected {self.n_features} features, got {len(x)}")
        z = self.bias + sum(w * xi for w, xi in zip(self.weights, x))
        return _sigmoid(z)
