"""Local-agent connector layer (Build Phase 4; plan §6).

Runs on the lender's own infrastructure and reads (and, where explicitly configured,
writes to) their existing CRM / ERP / email through a SCOPED tool layer — borrower data
never leaves the lender's governed environment. This is real per-lender integration
engineering, not a config toggle on the hosted product; sequence it AFTER a hosted-mode
pilot is validated end-to-end.

Every action taken here is logged to the decision graph (Phase 2) — the audit trail
doubles as the local-agent's action log.
"""

from __future__ import annotations

import abc
from typing import Any


class ScopedConnector(abc.ABC):
    """A permissioned adapter to one lender system. Scope is least-privilege by default."""

    system: str                     # "crm" | "erp" | "email"
    writable: bool = False          # writes require explicit per-lender configuration

    @abc.abstractmethod
    def read(self, **query: Any) -> Any: ...

    def write(self, **payload: Any) -> None:
        # TODO(Phase 4): only if self.writable; log every write to the decision graph.
        raise NotImplementedError("Build Phase 4 — see PHASES.md")
