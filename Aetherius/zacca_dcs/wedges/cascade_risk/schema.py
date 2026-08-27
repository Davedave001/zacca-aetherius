"""Data schema — SACCO/chama cascade-risk wedge (3b). See data/schemas/cascade_risk.md.

The group hands over the relationship graph directly (no cold-start inference) — this is
why 3b is the strongest *fit*. `guarantor_links` is the load-bearing table.
"""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel


class LoanStatus(str, Enum):
    CURRENT = "current"
    LATE = "late"
    DEFAULT = "default"


class Member(BaseModel):
    member_id: str
    join_date: date
    sub_group: str            # route / stage (matatu SACCO) or cell (chama federation)
    savings_balance: float    # basis of guarantee capacity


class Contribution(BaseModel):
    member_id: str
    period: date
    amount_expected: float
    amount_paid: float        # the gap is the health signal


class Loan(BaseModel):
    loan_id: str
    borrower_id: str
    amount: float
    outstanding: float
    status: LoanStatus


class GuarantorLink(BaseModel):
    """The edge that makes cascade analysis possible."""

    loan_id: str
    guarantor_id: str
    guaranteed_amount: float   # this guarantor's exposure on this loan
