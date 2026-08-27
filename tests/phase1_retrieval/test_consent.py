"""Phase 1 gate — DPA/ODPC consent. The deny paths are the point of the test.

The hard rule: no real borrower data is read without a valid, in-scope, unexpired consent
record. Each refusal must name its reason so it's explainable downstream.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from zacca_dcs.governance.consent import ConsentError, ConsentRecord, require_consent

_NOW = datetime(2026, 8, 20, tzinfo=timezone.utc)


def _record(**overrides) -> ConsentRecord:
    base = dict(
        subject_pseudo_id="borrower-001",
        lawful_basis="consent",
        scope=["mpesa", "ledger"],
        granted=True,
        expires_at=None,
    )
    base.update(overrides)
    return ConsentRecord(**base)


def test_valid_consent_permits_access() -> None:
    require_consent(_record(), data_category="mpesa", now=_NOW)  # no raise = permitted


def test_missing_record_is_denied() -> None:
    with pytest.raises(ConsentError, match="no consent record"):
        require_consent(None, data_category="mpesa", now=_NOW)


def test_revoked_consent_is_denied() -> None:
    with pytest.raises(ConsentError, match="revoked"):
        require_consent(_record(granted=False), data_category="mpesa", now=_NOW)


def test_out_of_scope_category_is_denied() -> None:
    with pytest.raises(ConsentError, match="outside the consented scope"):
        require_consent(_record(scope=["ledger"]), data_category="mpesa", now=_NOW)


def test_unrecognised_lawful_basis_is_denied() -> None:
    with pytest.raises(ConsentError, match="lawful basis"):
        require_consent(_record(lawful_basis="legitimate_interest"), data_category="mpesa", now=_NOW)


def test_expired_consent_is_denied() -> None:
    expired = _record(expires_at=_NOW - timedelta(days=1))
    with pytest.raises(ConsentError, match="expired"):
        require_consent(expired, data_category="mpesa", now=_NOW)


def test_unexpired_consent_permits_access() -> None:
    valid = _record(expires_at=_NOW + timedelta(days=1))
    require_consent(valid, data_category="mpesa", now=_NOW)  # no raise
