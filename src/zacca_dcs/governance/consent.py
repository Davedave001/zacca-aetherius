"""DPA 2019 / ODPC consent gate (cross-cutting; blocks Build Phase 1).

Hard gate: no connector may retrieve real lender/borrower data without a recorded lawful
basis + consent that covers the specific data category being read. Contact-list scraping
(or anything resembling what penalised Kenyan digital lenders) is ruled out by design —
there is no code path for it here.

Every refusal names its reason, so the denial is explainable in the audit trail and in an
adverse-action notice. See docs/regulatory-checkpoints.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


class ConsentError(RuntimeError):
    """Raised when data access is attempted without a valid consent basis."""


# DPA 2019 lawful bases accepted for reading borrower data in this product:
# consent (behavioural / M-Pesa data) and contract (loan-servicing data).
_ALLOWED_BASES = frozenset({"consent", "contract"})


@dataclass
class ConsentRecord:
    subject_pseudo_id: str
    lawful_basis: str          # "consent" | "contract"
    scope: list[str]           # data categories permitted, e.g. ["mpesa", "ledger"]
    granted: bool              # False means never granted or since revoked
    expires_at: datetime | None = None  # None = no expiry recorded


def require_consent(
    record: ConsentRecord | None,
    *,
    data_category: str,
    now: datetime | None = None,
) -> None:
    """Raise ConsentError unless a valid, in-scope, unexpired record covers `data_category`.

    Returns None (access permitted) only when every check passes. `now` is injectable so
    expiry is testable deterministically.
    """
    now = now or datetime.now(timezone.utc)

    if record is None:
        raise ConsentError(f"no consent record on file for data_category '{data_category}'")
    if not record.granted:
        raise ConsentError(
            f"consent not granted or revoked for subject '{record.subject_pseudo_id}'"
        )
    if record.lawful_basis not in _ALLOWED_BASES:
        raise ConsentError(
            f"unrecognised lawful basis '{record.lawful_basis}' "
            f"(expected one of {sorted(_ALLOWED_BASES)})"
        )
    if data_category not in record.scope:
        raise ConsentError(
            f"data_category '{data_category}' is outside the consented scope {record.scope}"
        )
    if record.expires_at is not None and now >= record.expires_at:
        raise ConsentError(
            f"consent for subject '{record.subject_pseudo_id}' expired at "
            f"{record.expires_at.isoformat()}"
        )
    # All checks passed — access permitted.
