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
package, per this file's own rule.

**Product decision (supersedes the paragraph above being the whole story):** Aetherius
(the reference engine, `Aetherius/`) and this console are one product now, not two
separate systems. The console's canonical implementation moved to
`Aetherius/web/index.html` and is served directly by Aetherius's own FastAPI app at `/`
(see `Aetherius/app.py` and `Aetherius/DEPLOYMENT.md`) — Aetherius's full Gradio tab
interface is preserved at `/gradio`, not deleted. The chat panel calls a real endpoint
(`POST /v1/chat`) backed by `runtime.chat_and_update()`.

This Zacca-DCS-side copy under `src/zacca_dcs/deployment/dashboard/` is a placeholder
only — Build Phase 4's own default sequencing (gated on a validated hosted-mode pilot,
see `PHASES.md`) still applies to wiring the *DCS wedge* data (flagged applications,
clusters, cascades, contradictions) into that console live; only the chat panel is
backed by a real engine today.
