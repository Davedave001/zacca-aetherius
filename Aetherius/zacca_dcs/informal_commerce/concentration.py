"""Repeat-customer & revenue-concentration tool (Build Phase 6d,
docs/agentic-tool-platform-plan.md).

Computes customer repeat-rate and revenue concentration — the Herfindahl-Hirschman
Index, a standard, transparent, reconstructable economic concentration measure, not an
invented one — directly from `(customer_id, amount)` pairs. Source-agnostic:
`customer_id` is whatever pseudonymous token the caller supplies (a WhatsApp
`sender_name` already redacted by `governance.pii.redact()`, an M-Pesa counterparty
token from `retrieve_mpesa_history`, an invoice's `bill_to_name`) — this module never
sees or needs a real identity, only a stable token to count repeats against.

Signal, not verdict (CLEANROOM.md §3): concentration is a descriptive statistic about a
business's own customer base — a fragility signal for a reviewer (heavy reliance on one
customer is a real risk factor worth surfacing) — never a credit score or an
approve/deny signal itself.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


@dataclass
class CustomerConcentration:
    distinct_customers: int
    repeat_customer_count: int
    repeat_customer_rate: float
    top_customer_share: float
    # 0..1 — sum of squared revenue shares. 1/n for perfectly even distribution across
    # n customers, 1.0 when revenue comes entirely from one customer.
    herfindahl_index: float


def compute_customer_concentration(transactions: list[tuple[str, float]]) -> CustomerConcentration:
    """`transactions` is a list of (customer_id, amount) pairs — already-pseudonymised
    identifiers, one entry per transaction (not pre-aggregated by customer)."""
    if not transactions:
        return CustomerConcentration(
            distinct_customers=0,
            repeat_customer_count=0,
            repeat_customer_rate=0.0,
            top_customer_share=0.0,
            herfindahl_index=0.0,
        )

    by_customer: dict[str, list[float]] = defaultdict(list)
    for customer_id, amount in transactions:
        by_customer[customer_id].append(amount)

    totals = {c: sum(amounts) for c, amounts in by_customer.items()}
    grand_total = sum(totals.values())
    distinct_customers = len(by_customer)
    repeat_count = sum(1 for amounts in by_customer.values() if len(amounts) >= 2)

    shares = [t / grand_total for t in totals.values()] if grand_total > 0 else []
    herfindahl = round(sum(s * s for s in shares), 4) if shares else 0.0
    top_share = round(max(shares), 4) if shares else 0.0

    return CustomerConcentration(
        distinct_customers=distinct_customers,
        repeat_customer_count=repeat_count,
        repeat_customer_rate=round(repeat_count / distinct_customers, 4),
        top_customer_share=top_share,
        herfindahl_index=herfindahl,
    )
