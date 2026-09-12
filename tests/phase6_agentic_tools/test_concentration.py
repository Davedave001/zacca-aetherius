"""Build Phase 6d — repeat-customer & revenue-concentration tool
(docs/agentic-tool-platform-plan.md).

Herfindahl-Hirschman Index is a standard, reconstructable formula (sum of squared
revenue shares) -- verified here against hand-computed values, not just internal
consistency.
"""

from __future__ import annotations

import pytest

from zacca_dcs.informal_commerce.concentration import compute_customer_concentration


def test_empty_transactions_returns_zeroed_result() -> None:
    result = compute_customer_concentration([])
    assert result.distinct_customers == 0
    assert result.herfindahl_index == 0.0


def test_single_customer_has_maximum_concentration() -> None:
    result = compute_customer_concentration([("cust_a", 1000.0), ("cust_a", 500.0)])
    assert result.distinct_customers == 1
    assert result.herfindahl_index == pytest.approx(1.0)
    assert result.top_customer_share == pytest.approx(1.0)
    assert result.repeat_customer_count == 1
    assert result.repeat_customer_rate == pytest.approx(1.0)


def test_evenly_split_customers_have_herfindahl_equal_to_one_over_n() -> None:
    """Four customers, equal revenue each -> HHI = 4 * (0.25)^2 = 0.25 = 1/4, the
    textbook even-distribution case, verified by hand."""
    transactions = [(f"cust_{i}", 100.0) for i in range(4)]
    result = compute_customer_concentration(transactions)
    assert result.herfindahl_index == pytest.approx(0.25)
    assert result.top_customer_share == pytest.approx(0.25)


def test_hand_computed_herfindahl_with_uneven_shares() -> None:
    """Revenue: A=600, B=300, C=100 (total 1000) -> shares 0.6/0.3/0.1 ->
    HHI = 0.36 + 0.09 + 0.01 = 0.46, computed by hand."""
    transactions = [("A", 600.0), ("B", 300.0), ("C", 100.0)]
    result = compute_customer_concentration(transactions)
    assert result.herfindahl_index == pytest.approx(0.46)
    assert result.top_customer_share == pytest.approx(0.6)


def test_repeat_customer_rate_counts_customers_with_two_or_more_transactions() -> None:
    transactions = [
        ("A", 100.0), ("A", 100.0),  # repeat
        ("B", 100.0), ("B", 100.0), ("B", 100.0),  # repeat
        ("C", 100.0),  # one-off
    ]
    result = compute_customer_concentration(transactions)
    assert result.distinct_customers == 3
    assert result.repeat_customer_count == 2
    assert result.repeat_customer_rate == pytest.approx(2 / 3, abs=1e-4)


def test_all_one_off_customers_has_zero_repeat_rate() -> None:
    transactions = [("A", 100.0), ("B", 100.0), ("C", 100.0)]
    result = compute_customer_concentration(transactions)
    assert result.repeat_customer_count == 0
    assert result.repeat_customer_rate == 0.0
