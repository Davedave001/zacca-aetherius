"""PII-redaction tests — THE component with a confirmed reference-impl failure.

CLEANROOM.md §2 / PHASES.md success criteria: this must test the KNOWN failure modes,
not just the happy path. The Aetherius reference PII check reported "safe" on records that
still held raw PII (confirmed by our own audit); a Zacca build is not trusted until it
catches them here.

All fixtures below are SYNTHETIC — invented values, never real people.
"""

from __future__ import annotations

import pytest

from zacca_dcs.governance.pii import redact


@pytest.mark.parametrize(
    "field, value",
    [
        ("national_id", "12345678"),          # Kenyan national ID
        ("phone", "+254700000000"),           # MSISDN
        ("phone_local", "0700000000"),        # local-format MSISDN — a classic miss
        ("full_name", "Jane Wanjiku Otieno"),
        ("mpesa_ref", "QGR7XYZ123"),          # M-Pesa transaction id
        ("address", "House 12, Kawangware, Nairobi"),
    ],
)
def test_redacts_known_pii_categories(field: str, value: str) -> None:
    """Every category above must be redacted, and non-PII must survive unchanged."""
    out = redact({field: value, "amount": 5000})
    assert value not in str(out)   # the raw PII must not survive anywhere
    assert out["amount"] == 5000   # non-PII passes through untouched


def test_pii_hidden_in_free_text_is_caught() -> None:
    """The reference's actual failure mode: PII inside an innocuously-named field."""
    out = redact({"notes": "call me at 0722123456 or jane@example.com re: the loan"})
    assert "0722123456" not in str(out)
    assert "jane@example.com" not in str(out)
    assert "re: the loan" in out["notes"]  # the non-PII text is preserved


def test_non_pii_passes_through() -> None:
    out = redact({"sector": "agri-trade", "requested_amount": 50000, "tenor_days": 30})
    assert out == {"sector": "agri-trade", "requested_amount": 50000, "tenor_days": 30}


def test_nested_structures_are_redacted() -> None:
    out = redact({"applicant": {"full_name": "John Doe", "county": "Kisii"}})
    assert "John Doe" not in str(out)
    assert out["applicant"]["county"] == "Kisii"


def test_redaction_is_idempotent() -> None:
    payload = {
        "full_name": "Jane Wanjiku Otieno",
        "notes": "reach me on 0722123456",
        "amount": 5000,
    }
    once = redact(payload)
    twice = redact(once)
    assert once == twice  # re-redacting an already-redacted payload changes nothing
