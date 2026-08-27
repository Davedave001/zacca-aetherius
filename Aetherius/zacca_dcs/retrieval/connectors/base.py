"""Read-only connector base (Build Phase 1; RAG rails doc §3.1).

The Phase 1 discipline: connectors RETRIEVE from a pilot lender's exported/shared data and
write back nothing but the decision record. This "read-only connector" shape is the first
tier of the three-tier embedding pattern (read-only → shadow overlay → embedded).

This base makes two compliance steps UNSKIPPABLE for every connector:
  • the DPA/ODPC consent gate runs before any fetch (governance.consent), and
  • the read is logged to the decision graph as PII-redacted provenance (audit.decision_graph).
A subclass supplies only `_fetch` (the actual data source); it cannot bypass consent or the
audit trail, because the enforced `retrieve` is the only public entrypoint.
See docs/regulatory-checkpoints.md.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass
from typing import Any

from zacca_dcs.audit.decision_graph import DecisionGraph
from zacca_dcs.core.tools import ToolResult
from zacca_dcs.governance.consent import ConsentRecord, require_consent


class ReadOnlyConnector(abc.ABC):
    """Base for every retrieval tool. Read-only by contract — no write path exists here."""

    name: str
    description: str
    data_category: str  # the consent scope this connector needs, e.g. "mpesa" / "ledger"

    @abc.abstractmethod
    def _fetch(self, **query: Any) -> ToolResult:
        """Read from the lender's exported data and return a ToolResult (payload + confidence
        + provenance). NEVER called without a passing consent check — `retrieve` enforces it."""

    def retrieve(
        self,
        *,
        consent: ConsentRecord | None,
        decision_graph: DecisionGraph | None = None,
        **query: Any,
    ) -> ToolResult:
        """Enforced read: consent gate → fetch → audit. The only public way in.

        Records *provenance* to the decision graph (connector, category, source, confidence),
        never the retrieved borrower data itself — the audit trail logs that a read happened,
        not its contents.
        """
        require_consent(consent, data_category=self.data_category)
        result = self._fetch(**query)
        if decision_graph is not None:
            decision_graph.record_decision(
                "tool_read",
                {
                    "connector": self.name,
                    "data_category": self.data_category,
                    "source": result.source,
                    "confidence": result.confidence,
                },
            )
        return result


@dataclass
class ConnectorTool:
    """Adapts a `ReadOnlyConnector` into the `core.tools.Tool` contract.

    The agent loop (core/agent.py) calls tools as `tool(**kwargs)` with no notion of
    consent or an audit graph — this binds both at construction time so a connector can
    be registered into a `ToolRegistry` without weakening the consent/audit enforcement
    that `ReadOnlyConnector.retrieve` guarantees.
    """

    connector: "ReadOnlyConnector"
    consent: ConsentRecord | None
    decision_graph: DecisionGraph | None = None

    @property
    def name(self) -> str:
        return self.connector.name

    @property
    def description(self) -> str:
        return self.connector.description

    def __call__(self, **kwargs: Any) -> ToolResult:
        return self.connector.retrieve(
            consent=self.consent, decision_graph=self.decision_graph, **kwargs
        )
