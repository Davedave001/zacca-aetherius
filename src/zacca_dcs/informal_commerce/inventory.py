"""Stock movement / restock-cadence tool (Build Phase 6d,
docs/agentic-tool-platform-plan.md).

Honest scope, stated plainly rather than overreaching: a textbook inventory-turnover
RATIO (COGS / average inventory value) needs an inventory valuation these informal
sources don't provide — none of the Build Phase 6c connectors extract stock quantity or
a running inventory balance, only transaction dates and KES amounts. What IS computable
from that: how often and how much an MSME restocks (from purchase/expense-classified
transactions), plus a revenue-to-restock-spend ratio as an explicitly labelled PROXY for
turnover — never presented as the accounting ratio itself.

Signal, not verdict (CLEANROOM.md §3): every output is a descriptive statistic about
observed restocking behaviour — never a credit signal, PD, or score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class RestockActivity:
    restock_count: int
    restock_spend_total: float
    span_days: int
    days_between_restocks: float | None  # None when fewer than 2 restocks were observed
    days_since_last_restock: int | None
    # PROXY for inventory turnover, NOT the accounting ratio — see module docstring.
    # None when there is no restock spend to divide by.
    sales_to_restock_ratio: float | None


def compute_restock_activity(
    restock_transactions: list[tuple[date, float]], *, sales_revenue_total: float, as_of: date
) -> RestockActivity:
    """`restock_transactions` is a list of (date, amount) pairs for expense/purchase-
    classified transactions — e.g. a handwritten ledger's "expense" entries. Filtering
    to that classification is the caller's job. `sales_revenue_total` is the SAME-period
    sales revenue (e.g. from `velocity.compute_sales_velocity().revenue_total`),
    supplied by the caller rather than recomputed here, so this module doesn't need to
    know where sales data came from either.
    """
    if not restock_transactions:
        return RestockActivity(
            restock_count=0,
            restock_spend_total=0.0,
            span_days=0,
            days_between_restocks=None,
            days_since_last_restock=None,
            sales_to_restock_ratio=None,
        )

    dates = sorted(d for d, _ in restock_transactions)
    amounts = [a for _, a in restock_transactions]
    span_days = (dates[-1] - dates[0]).days + 1
    restock_spend_total = round(sum(amounts), 2)

    if len(dates) >= 2:
        gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
        days_between: float | None = round(sum(gaps) / len(gaps), 2)
    else:
        days_between = None

    return RestockActivity(
        restock_count=len(restock_transactions),
        restock_spend_total=restock_spend_total,
        span_days=span_days,
        days_between_restocks=days_between,
        days_since_last_restock=(as_of - dates[-1]).days,
        sales_to_restock_ratio=(
            round(sales_revenue_total / restock_spend_total, 4) if restock_spend_total > 0 else None
        ),
    )
