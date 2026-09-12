"""Data schema — loan-stacking / fraud-ring wedge (3a). See data/schemas/fraud_ring.md.

Pseudonymised at source; hashed identifiers only. These are the linkage signals the
relationship graph is built from.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class Application(BaseModel):
    application_id: str
    applicant_pseudo_id: str
    apply_date: date
    device_id: str          # pseudonymised
    sim_hash: str
    requested_amount: float


class LinkageSignal(BaseModel):
    """An observed overlap between two applications — an edge candidate in the graph."""

    application_id: str
    signal_type: str        # "device" | "sim" | "mpesa_ref" | "guarantor" | "text_dup"
    value_hash: str         # hashed shared value (never cleartext)
    # Who/what submitted this specific signal — "unknown" (default) preserves today's
    # behaviour exactly. "authorized_agent" is the one value that changes graph
    # behaviour (see FraudRingGraph.ingest()): a legitimate bookkeeping bot or
    # aggregator naturally reuses its own device/reference id across every real,
    # distinct client it serves, which otherwise reads identically to a fan-out
    # fraud pattern. Authenticity of `agent_id` itself is NOT verified here — that's
    # a stated future extension (a registry an institution maintains), not built yet.
    source: str = "unknown"  # "human" | "authorized_agent" | "unverified_automated" | "unknown"
    agent_id: str | None = None  # pseudonymous identifier for the specific agent, when source == "authorized_agent"
