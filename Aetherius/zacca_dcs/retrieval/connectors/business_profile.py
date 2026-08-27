"""`retrieve_business_profile` — MSME operating-context connector.

Grounds the DCS in real MSME operating conditions (Zacca AI MSME Operations & Finance
Study, 100 MSMEs, Kajiado County, 27 Feb - 7 Mar 2026): business type, location, how the
business keeps records, theft/insurance history, and seasonal cash-flow pattern. This is
context for interpreting other signals (wedges/contradiction/detector.py's seasonal
adjustment) — never an input to a score.

Confidence reflects the field study's own record-keeping finding, not the underwriting
outcome: 83% of surveyed MSMEs keep *some* record, but the study explicitly flags
notebook records (76% of those who keep any) as having "limited accuracy... for credit
decisions" versus POS/app records. That reliability gap is encoded directly in the
returned confidence, so a downstream escalation-gate decision reflects it.
"""

from __future__ import annotations

from typing import Any

from zacca_dcs.core.tools import ToolResult
from zacca_dcs.retrieval.connectors.base import ReadOnlyConnector

# Field-study-informed reliability of each record-keeping method as a data source —
# higher confidence for records less prone to omission/inaccuracy.
_RECORD_KEEPING_CONFIDENCE = {
    "pos": 0.9,
    "app": 0.9,
    "phone_notes": 0.7,
    "notebook": 0.5,
    "none": 0.2,
}


class BusinessProfileConnector(ReadOnlyConnector):
    name = "retrieve_business_profile"
    description = "Retrieve an MSME's operating context (type, location, record-keeping, seasonality)."
    data_category = "business_profile"

    def __init__(self, profiles: dict[str, dict[str, Any]]) -> None:
        """`profiles` is the lender-collected (or field-survey-sourced) business context,
        keyed by application/borrower id — the fields of `wedges.contradiction.schema.
        BusinessProfile` as a plain dict."""
        self._profiles = profiles

    def _fetch(self, *, application_id: str) -> ToolResult:
        profile = self._profiles.get(application_id)
        if profile is None:
            return ToolResult(
                payload={"application_id": application_id},
                confidence=0.0,
                source="business_profile",
                metadata={"found": False},
            )
        method = str(profile.get("record_keeping_method", "none")).lower()
        confidence = _RECORD_KEEPING_CONFIDENCE.get(method, 0.2)
        return ToolResult(
            payload={"application_id": application_id, **profile},
            confidence=confidence,
            source="business_profile",
            metadata={"found": True, "record_keeping_method": method},
        )
