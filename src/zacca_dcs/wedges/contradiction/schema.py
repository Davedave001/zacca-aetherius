"""Data schema — application-vs-behavior contradiction wedge (3c)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class StatedApplication(BaseModel):
    application_id: str
    stated_income_monthly: float
    stated_employer: str


class ObservedBehavior(BaseModel):
    application_id: str
    mpesa_inflow_monthly: float       # observed, from the consented M-Pesa connector
    payroll_reference_present: bool
    counterparty_consistency: float   # 0..1
    evaluation_month: int | None = None  # 1-12, the month this inflow snapshot covers


class BusinessProfile(BaseModel):
    """MSME operating context (Zacca AI MSME Operations & Finance Study, 100 MSMEs,
    Kajiado County, 27 Feb - 7 Mar 2026). Context for interpreting behaviour, never an
    input to a score — e.g. a seasonal cash dip is normal, not a contradiction.
    """

    application_id: str
    business_type: str          # e.g. "food_vendor", "retail_kiosk", "mama_mboga", "salon"
    location: str                # e.g. sub-county / market area
    record_keeping_method: str = "none"  # "notebook" | "pos" | "phone_notes" | "app" | "none"
    theft_history: bool = False
    insured: bool = False
    # Months (1-12) where reduced inflow is NORMAL for this business, not a red flag —
    # field finding: 73% of surveyed MSMEs report regular cash shortages, frequently
    # coinciding with predictable low-demand periods or recurring personal-emergency draws.
    low_season_months: list[int] = Field(default_factory=list)
    # Expected inflow during a low-season month, as a fraction of the normal month's
    # inflow (e.g. 0.6 = a 40% dip is within normal seasonal variation for this business).
    low_season_factor: float = Field(0.6, gt=0.0, le=1.0)
