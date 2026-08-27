"""Build Phase 1 extension — the persistent consent-record store.

`require_consent()` itself is already tested as a pure function (test_consent.py); these
tests cover the store that actually produces a real `ConsentRecord` for it, backed by
SQLite so grant/revoke/history survive a restart and don't race under concurrent access.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from zacca_dcs.governance.consent import ConsentError, require_consent
from zacca_dcs.governance.consent_store import ConsentStore

_NOW = datetime(2026, 8, 27, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path) -> ConsentStore:
    return ConsentStore(db_path=tmp_path / "consent.sqlite3")


def test_unknown_subject_returns_none(store: ConsentStore) -> None:
    assert store.get("never-granted") is None


def test_grant_then_get_round_trips(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa", "ledger"])
    record = store.get("b1")
    assert record is not None
    assert record.subject_pseudo_id == "b1"
    assert record.lawful_basis == "consent"
    assert record.scope == ["mpesa", "ledger"]
    assert record.granted is True
    assert record.expires_at is None


def test_granted_record_passes_require_consent(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    require_consent(store.get("b1"), data_category="mpesa", now=_NOW)  # no raise


def test_out_of_scope_category_still_denied_through_the_store(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["ledger"])
    with pytest.raises(ConsentError, match="outside the consented scope"):
        require_consent(store.get("b1"), data_category="mpesa", now=_NOW)


def test_revoke_makes_the_record_fail_require_consent(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    store.revoke("b1")
    record = store.get("b1")
    assert record.granted is False
    with pytest.raises(ConsentError, match="revoked"):
        require_consent(record, data_category="mpesa", now=_NOW)


def test_second_grant_replaces_not_accumulates(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    store.grant("b1", lawful_basis="contract", scope=["ledger", "bureau"])
    record = store.get("b1")
    assert record.lawful_basis == "contract"
    assert record.scope == ["ledger", "bureau"]  # not merged with the first grant's scope


def test_regrant_after_revoke_restores_access(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    store.revoke("b1")
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    record = store.get("b1")
    assert record.granted is True
    require_consent(record, data_category="mpesa", now=_NOW)  # no raise


def test_expiry_is_persisted_and_enforced(store: ConsentStore) -> None:
    expires = _NOW + timedelta(days=1)
    store.grant("b1", lawful_basis="consent", scope=["mpesa"], expires_at=expires)
    record = store.get("b1")
    assert record.expires_at == expires

    require_consent(record, data_category="mpesa", now=_NOW)  # still valid
    with pytest.raises(ConsentError, match="expired"):
        require_consent(record, data_category="mpesa", now=expires + timedelta(seconds=1))


def test_history_is_append_only_and_never_overwritten(store: ConsentStore) -> None:
    store.grant("b1", lawful_basis="consent", scope=["mpesa"])
    store.revoke("b1")
    store.grant("b1", lawful_basis="consent", scope=["mpesa", "ledger"])

    events = store.history("b1")
    assert [e.action for e in events] == ["grant", "revoke", "grant"]
    assert events[0].scope == ["mpesa"]
    assert events[2].scope == ["mpesa", "ledger"]
    # Chronological order preserved even though the current-state row was overwritten.
    assert events[0].at <= events[1].at <= events[2].at


def test_history_for_unknown_subject_is_empty_not_an_error(store: ConsentStore) -> None:
    assert store.history("never-granted") == []


def test_store_persists_across_instances_sharing_the_same_db_path(tmp_path) -> None:
    db_path = tmp_path / "shared.sqlite3"
    ConsentStore(db_path=db_path).grant("b1", lawful_basis="consent", scope=["mpesa"])

    reopened = ConsentStore(db_path=db_path)
    record = reopened.get("b1")
    assert record is not None
    assert record.scope == ["mpesa"]
