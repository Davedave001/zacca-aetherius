"""Build Phase 3 extension — the hand-rolled logistic regression underlying the trained
confidence layer. Pure unit tests of the model itself, independent of any wedge.
"""

from __future__ import annotations

import pytest

from zacca_dcs.confidence.logistic_model import LogisticRegressionModel


def test_fits_a_linearly_separable_dataset() -> None:
    # A single feature: negative -> class 0, positive -> class 1.
    X = [[-3.0], [-2.0], [-1.0], [1.0], [2.0], [3.0]]
    y = [0, 0, 0, 1, 1, 1]
    model = LogisticRegressionModel()
    model.fit(X, y, epochs=1000)

    assert model.predict_proba([-2.5]) < 0.5
    assert model.predict_proba([2.5]) > 0.5


def test_predictions_are_monotonic_in_a_positively_weighted_feature() -> None:
    X = [[0.0], [1.0], [2.0], [3.0], [4.0], [5.0]]
    y = [0, 0, 0, 1, 1, 1]
    model = LogisticRegressionModel()
    model.fit(X, y, epochs=1000)

    probs = [model.predict_proba([x]) for x in [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]]
    assert probs == sorted(probs)


def test_fit_is_deterministic() -> None:
    X = [[0.0, 1.0], [1.0, 0.0], [2.0, 2.0], [-1.0, -1.0]]
    y = [0, 1, 1, 0]
    a = LogisticRegressionModel()
    a.fit(X, y)
    b = LogisticRegressionModel()
    b.fit(X, y)
    assert a.weights == b.weights
    assert a.bias == b.bias


def test_predict_before_fit_raises() -> None:
    model = LogisticRegressionModel()
    with pytest.raises(RuntimeError, match="not been fit"):
        model.predict_proba([1.0])


def test_fit_rejects_empty_training_set() -> None:
    model = LogisticRegressionModel()
    with pytest.raises(ValueError, match="empty"):
        model.fit([], [])


def test_fit_rejects_mismatched_row_lengths() -> None:
    model = LogisticRegressionModel()
    with pytest.raises(ValueError, match="same length"):
        model.fit([[1.0, 2.0], [1.0]], [0, 1])


def test_predict_rejects_wrong_feature_count() -> None:
    model = LogisticRegressionModel()
    model.fit([[1.0, 2.0], [3.0, 4.0]], [0, 1])
    with pytest.raises(ValueError, match="expected 2 features"):
        model.predict_proba([1.0])


def test_predict_proba_is_always_a_valid_probability() -> None:
    model = LogisticRegressionModel()
    model.fit([[100.0], [-100.0], [50.0], [-50.0]], [1, 0, 1, 0], epochs=1000)
    for x in (-1000.0, -1.0, 0.0, 1.0, 1000.0):
        p = model.predict_proba([x])
        assert 0.0 <= p <= 1.0
