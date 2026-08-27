# Dashboard — the only new UI surface (Build Phase 4)

In local-agent mode the dashboard is the *single* new interface the lender sees; the
engine otherwise works through their existing CRM/ERP/email. It surfaces:

- **Flagged applications** (from the wedges)
- **Clusters** (fraud-ring graph, 3a)
- **Cascades** (SACCO/chama simulation, 3b)
- **Contradictions** (stated vs observed, 3c)

Every item links to its **decision-graph audit trail** (Phase 2) so a reviewer can see
*why* a flag was raised. Nothing here shows or implies an approve/deny — signal only.

Stack: a thin, self-contained static web UI (no build step) — kept out of the Python
package, per this file's own rule. The implementation lives at `/dashboard/index.html`
(repo root), not under `src/`. See `/dashboard/README.md` for its current state: this is
a UI-fidelity first pass at the user's explicit direction, ahead of the phase's own
default sequencing (Build Phase 4 is otherwise gated on a validated hosted-mode pilot —
see `PHASES.md`). It is not wired to the hosted API yet.
