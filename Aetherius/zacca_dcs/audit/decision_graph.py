"""Decision-graph audit trail (Build Phase 2; Semantica pattern, plan §4/§5).

`record_decision()`-style nodes with causal links answer "why was this flag raised?" and
double as the local-agent's action log (Phase 4). Every agent step, tool read, and flag is
a node; edges (`caused_by`) capture causality.

Two disciplines are enforced here, not assumed (CLEANROOM.md §2/§3):
  • PII is redacted on the way IN (`governance.pii.redact`) — the audit trail can never
    become a place raw borrower PII accumulates. The reference implementation's failure was
    exactly this: "safe"-labelled records that still held PII.
  • The graph is append-only and content-hashable, so it can be anchored tamper-evidently
    (audit.anchor) — you can prove a decision chain wasn't back-edited.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from zacca_dcs.governance.pii import redact


@dataclass
class DecisionNode:
    node_id: str
    kind: str                                   # e.g. "tool_read", "flag", "escalation"
    payload: dict[str, Any]                     # already PII-redacted
    caused_by: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class DecisionGraph:
    """Append-only causal graph of one agent run. Persist-then-anchor (audit.anchor)."""

    def __init__(self) -> None:
        self._nodes: list[DecisionNode] = []
        self._by_id: dict[str, DecisionNode] = {}

    def record_decision(
        self,
        kind: str,
        payload: dict[str, Any],
        *,
        caused_by: list[str] | None = None,
    ) -> DecisionNode:
        """Append a node, redacting its payload first and validating causal links."""
        causes = list(caused_by or [])
        unknown = [c for c in causes if c not in self._by_id]
        if unknown:
            raise ValueError(f"caused_by references unknown node(s): {unknown}")

        node = DecisionNode(
            node_id=f"n{len(self._nodes) + 1:04d}",
            kind=kind,
            payload=redact(dict(payload)),   # ALWAYS redact before storing (CLEANROOM.md §2)
            caused_by=causes,
        )
        self._nodes.append(node)
        self._by_id[node.node_id] = node
        return node

    def nodes(self) -> list[DecisionNode]:
        return list(self._nodes)

    def get(self, node_id: str) -> DecisionNode:
        return self._by_id[node_id]

    def content_hash(self) -> str:
        """Deterministic SHA-256 of the decision *content* chain (node ids, kinds, redacted
        payloads, causal links) — excludes wall-clock time so it is reproducible. This is
        what audit.anchor submits to Hedera HCS for tamper-evidence."""
        canonical = json.dumps(
            [
                {
                    "node_id": n.node_id,
                    "kind": n.kind,
                    "payload": n.payload,
                    "caused_by": n.caused_by,
                }
                for n in self._nodes
            ],
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
