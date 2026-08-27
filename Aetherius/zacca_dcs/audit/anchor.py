"""Tamper-evident anchoring of the audit trail on Hedera HCS (Build Phase 2).

Publishes a hash of each decision-graph checkpoint to a Hedera Consensus Service topic
so the audit trail is provably un-backdated. Anchor the *hash*, never the data.

Sequence note: wire this once the Hedera relationship (execution roadmap Phase 0)
produces a working demo target. Non-blocking for the rest of Phase 2.
"""

from __future__ import annotations


def anchor_checkpoint(checkpoint_hash: str) -> str:
    """Submit a checkpoint hash to HCS; return the consensus message id. TODO(Phase 2).

    Never submit borrower data or PII — only the hash.
    """
    raise NotImplementedError("Build Phase 2 — see PHASES.md")
