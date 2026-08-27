# Architecture Summary (cross-referenced, not re-derived)

Pattern sources per implementation plan §4. Each is a **pattern to build independently**
(CLEANROOM.md), never a fork.

| Component | Package | Pattern source | What it does |
|---|---|---|---|
| Layered memory | `core/` + `audit/` | Aetherius | Per-borrower memory graph, continuously updated — the substrate for continuous-monitoring |
| Confidence-gated escalation | `core/escalation.py` | Aetherius | Drop temperature / tighten rules / escalate to human when confidence is low |
| Drift auditor | `governance/` (TODO) | Aetherius — **build independently** | Bias/drift monitoring on the engine itself (reference impl returned hardcoded literals — do not trust it) |
| Telemetry / audit anchor | `audit/anchor.py` | Aetherius + Hedera HCS | Observability anchored on-chain for tamper-evidence |
| Model-agnosticism | `core/llm.py` | Aetherius | Local/quantized model support — precondition for local-agent mode |
| Decision-graph audit trail | `audit/decision_graph.py` | Semantica pattern | `record_decision()` nodes, causal links, PROV-O export; doubles as local-agent action log |
| RAG retrieval layer | `retrieval/` | RAG rails doc | Ledger, M-Pesa, bureau, VBR, prior-decision precedent — each a callable tool |
| Three-tier embedding | `retrieval/embeddings.py` | RAG rails doc | Read-only connector → shadow overlay → embedded decisioning |

## Deployment shapes (plan §2 / §6)

- **Hosted mode** (`deployment/api/`) — callable API, per-call/subscription pricing.
- **Local-agent mode** (`deployment/local_agent/`) — runs on lender infra, scoped
  CRM/ERP/email tool layer, dashboard as the only new UI, CLI for lender IT. Enterprise
  license pricing (real integration cost). Build Phases 0–3 produce the shared engine;
  Phase 4 is the local-agent wrapper.

## Pilot progression (plan §6)

Read-only connector → shadow-mode overlay (produces "% agreement with existing process"
— read that metric *skeptically*; agreement isn't automatically a win) → embedded
decisioning only once trust is established. Top pilot target: **BlockCoop SACCO**
(digital-native, stated appetite, direct match for wedge 3b).
