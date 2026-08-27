"""A persistent, queryable consent-record store — the real backing behind
`governance.consent`'s `ConsentRecord`.

`require_consent()` stays a pure function over a `ConsentRecord` handed to it (unchanged,
still directly testable with no I/O — see `test_consent.py`). What was missing is where
that record comes from: every caller had to construct one from nowhere. This store is
that source of truth — grant/revoke/look-up, backed by SQLite (stdlib, no new
dependency — consistent with this codebase's practice of not reaching for a dependency
a few dozen lines of stdlib code covers) so concurrent reads/writes from multiple
requests don't race the way a hand-rolled read-modify-write JSON file would.

Every grant and revoke is also written to an append-only event log
(`consent_events`) — never overwritten, so "what did subject X consent to, and when"
is answerable after the fact, which is exactly what an adverse-action notice or a DPA/
ODPC audit needs (docs/regulatory-checkpoints.md).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from zacca_dcs.governance.consent import ConsentRecord

_DEFAULT_DB_PATH = "consent_store.sqlite3"


@dataclass
class ConsentEvent:
    subject_pseudo_id: str
    action: str  # "grant" | "revoke"
    lawful_basis: str | None
    scope: list[str] | None
    expires_at: datetime | None
    at: datetime


class ConsentStore:
    """One row per subject in `consent_records` (the current state); every grant/revoke
    additionally appended to `consent_events` (the durable history)."""

    def __init__(self, db_path: str | Path = _DEFAULT_DB_PATH) -> None:
        # Deliberately no filesystem access here — constructing a ConsentStore must be
        # safe at module-import time even when the target directory (e.g. a /data mount
        # that only exists inside the deployed container) isn't present yet. The schema
        # is created lazily, on the first real connection.
        self._db_path = str(db_path)
        self._schema_ready = False

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            if not self._schema_ready:
                self._init_schema(conn)
                self._schema_ready = True
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        """Called once per process, from inside `_connect()`'s already-open connection
        (not a fresh one — avoids a recursive `_connect()` call)."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS consent_records (
                subject_pseudo_id TEXT PRIMARY KEY,
                lawful_basis TEXT NOT NULL,
                scope TEXT NOT NULL,
                granted INTEGER NOT NULL,
                expires_at TEXT,
                granted_at TEXT NOT NULL,
                revoked_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS consent_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_pseudo_id TEXT NOT NULL,
                action TEXT NOT NULL,
                lawful_basis TEXT,
                scope TEXT,
                expires_at TEXT,
                at TEXT NOT NULL
            )
            """
        )

    # ── writes ───────────────────────────────────────────────────────────────────────

    def grant(
        self,
        subject_pseudo_id: str,
        *,
        lawful_basis: str,
        scope: list[str],
        expires_at: datetime | None = None,
    ) -> ConsentRecord:
        """Record (or replace) a subject's consent. A second grant for the same subject
        overwrites the current record — matching real consent semantics: what's on file
        is whatever was granted most recently, not an accumulation."""
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO consent_records
                    (subject_pseudo_id, lawful_basis, scope, granted, expires_at, granted_at, revoked_at)
                VALUES (?, ?, ?, 1, ?, ?, NULL)
                ON CONFLICT(subject_pseudo_id) DO UPDATE SET
                    lawful_basis = excluded.lawful_basis,
                    scope = excluded.scope,
                    granted = 1,
                    expires_at = excluded.expires_at,
                    granted_at = excluded.granted_at,
                    revoked_at = NULL
                """,
                (
                    subject_pseudo_id,
                    lawful_basis,
                    json.dumps(scope),
                    expires_at.isoformat() if expires_at else None,
                    now.isoformat(),
                ),
            )
            conn.execute(
                """
                INSERT INTO consent_events (subject_pseudo_id, action, lawful_basis, scope, expires_at, at)
                VALUES (?, 'grant', ?, ?, ?, ?)
                """,
                (subject_pseudo_id, lawful_basis, json.dumps(scope), expires_at.isoformat() if expires_at else None, now.isoformat()),
            )
        return ConsentRecord(
            subject_pseudo_id=subject_pseudo_id,
            lawful_basis=lawful_basis,
            scope=list(scope),
            granted=True,
            expires_at=expires_at,
        )

    def revoke(self, subject_pseudo_id: str) -> None:
        """Mark a subject's consent revoked. Does nothing silently if the subject has no
        record at all — `get()` already returns None for that case, which
        `require_consent` treats identically to a revoked one."""
        now = datetime.now(timezone.utc)
        with self._connect() as conn:
            conn.execute(
                "UPDATE consent_records SET granted = 0, revoked_at = ? WHERE subject_pseudo_id = ?",
                (now.isoformat(), subject_pseudo_id),
            )
            conn.execute(
                "INSERT INTO consent_events (subject_pseudo_id, action, at) VALUES (?, 'revoke', ?)",
                (subject_pseudo_id, now.isoformat()),
            )

    # ── reads ────────────────────────────────────────────────────────────────────────

    def get(self, subject_pseudo_id: str) -> ConsentRecord | None:
        """The current record for a subject, or None if there has never been one —
        `require_consent(None, ...)` already raises a clear error for that case."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM consent_records WHERE subject_pseudo_id = ?", (subject_pseudo_id,)
            ).fetchone()
        if row is None:
            return None
        return ConsentRecord(
            subject_pseudo_id=row["subject_pseudo_id"],
            lawful_basis=row["lawful_basis"],
            scope=json.loads(row["scope"]),
            granted=bool(row["granted"]),
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
        )

    def history(self, subject_pseudo_id: str) -> list[ConsentEvent]:
        """The full append-only grant/revoke history for a subject, oldest first —
        never overwritten, unlike `consent_records`' current-state row."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM consent_events WHERE subject_pseudo_id = ? ORDER BY at ASC",
                (subject_pseudo_id,),
            ).fetchall()
        return [
            ConsentEvent(
                subject_pseudo_id=row["subject_pseudo_id"],
                action=row["action"],
                lawful_basis=row["lawful_basis"],
                scope=json.loads(row["scope"]) if row["scope"] else None,
                expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
                at=datetime.fromisoformat(row["at"]),
            )
            for row in rows
        ]
