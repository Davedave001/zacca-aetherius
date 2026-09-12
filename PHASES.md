# Build Phases — Execution Tracker

Technical build order (dependency order), from the implementation plan §5. These are
**Build Phases**, distinct from the execution roadmap's *calendar* phases — don't
conflate the numbering. Check items off as they land with a passing, independent test
suite (per `CLEANROOM.md` §2).

---

## Build Phase 0 — Agentic tool-calling core  ·  `src/zacca_dcs/core/`
*Status: complete. Reference prototype: Team1 Kenya Mini Hack two-tool agent.*

- [x] Tool-calling loop: plan → execute → confidence-gate → audit-record, bounded by `max_steps`, never returns a score/verdict (`core/agent.py`)
- [x] Confidence-gated escalation: proceed / tighten / human-review with explicit boundary + audit reason (`core/escalation.py`)
- [x] Tool registry + base `Tool` contract — register/get/OpenAI-shape specs (`core/tools.py`)
- [x] Model-agnostic LLM interface — local (llama.cpp) / anthropic / openai-compatible adapters, settings-driven factory (`core/llm.py`)
- [x] Independent test suite (`tests/phase0_core/`) — registry, adapters (incl. dependency-free HTTP round-trip), and the full loop (proceed/tighten/escalate/max-steps/graph-chaining) via fake LLM + tool doubles

## Build Phase 1 — RAG retrieval layer  ·  `src/zacca_dcs/retrieval/`
*Highest-priority build item. Read-only connector shape: retrieves, writes back nothing
but the decision. **Gated by the DPA/ODPC checkpoint — see regulatory-checkpoints.md.***
*Engine-complete against lender-exported/synthetic data; wiring a real per-pilot data
source (live export format, file drop, DB view) is still open and lender-specific.*

- [x] Enforced read-only connector base — consent gate + PII-redacted audit on every read; subclasses supply only `_fetch` and can't bypass either (`retrieval/connectors/base.py`)
- [x] `ConnectorTool` — adapts a connector onto `core.tools.Tool` so it plugs into the Phase 0 agent loop's registry without weakening consent/audit (`retrieval/connectors/base.py`)
- [x] `retrieve_ledger_history` (`retrieval/connectors/ledger.py`) — normalizes exported ledger entries into inflow/outflow/net cash flow
- [x] `query_credit_bureau` (`retrieval/connectors/bureau.py`) — passes through the lender-supplied CRB report; never computes a score itself
- [x] `retrieve_mpesa_history` (`retrieval/connectors/mpesa.py`) — pseudonymises counterparties (one-way, deterministic)
- [x] `find_similar_decisions` retriever (`retrieval/retriever.py`) — `PrecedentStore` + embedding search, consent-gated like every other connector
- [x] Three-tier embedding pattern (`retrieval/embeddings.py`) — dependency-free hashing embedding + cosine similarity (swap for a learned model later behind the same signature)
- [x] Independent test suite (`tests/phase1_retrieval/`) — consent enforcement, each connector's normalization, embeddings, precedent ranking, and the connector→agent-loop integration seam

## Build Phase 2 — Decision-graph audit trail  ·  `src/zacca_dcs/audit/`
*`record_decision()` chain. Dual-purpose: compliance audit trail + local-agent action log.*

- [x] Decision-graph nodes + causal links, PII-redacted on record, deterministic content hash for anchoring (`audit/decision_graph.py`)
- [x] W3C PROV-O export — nodes → `prov:Activity`, `caused_by` → `prov:wasInformedBy`, content-hash cross-referenced for the anchor (`audit/prov_export.py`)
- [ ] Hedera HCS tamper-evident anchor (`audit/anchor.py`) — **intentionally still stubbed**: needs the Hedera relationship's real account/topic (execution roadmap Phase 0) before it can be built against a real target; non-blocking per the module's own sequencing note
- [x] **PII redaction + the confirmed reference-impl failure mode** (`governance/pii.py`, `tests/phase2_audit/test_pii_redaction.py`) — field-name + content-scan, idempotent, catches PII hidden in free-text

## Build Phase 3 — The three underwriting wedges  ·  `src/zacca_dcs/wedges/`
*Built on Phases 0–2, using the exact pilot data schemas in `data/schemas/`.*

- [x] **3a. Loan-stacking / fraud-ring** — weighted linkage graph, ranked severity-banded rings + single-value fan-out flags, engine-backed neighbourhood/path (`wedges/fraud_ring/`)
- [x] **3b. SACCO/chama cascade-risk** — guarantor graph, over-exposure + single-points-of-failure, capacity-aware cascade simulation, capital-readiness artifact (`wedges/cascade_risk/`)
- [x] **3c. Application-vs-behavior contradiction** — stated vs observed with reason codes + severity (`wedges/contradiction/`)
- [x] Agent-callable tools over the Aetherius engine slice — `SignatureTool` / `AnalogyTool` (consent-gated, verified-output) / `ContradictionTool` (routes to the DCS's own 3c detector, not the engine, which provides none) (`aetherius/tools.py`)
- [x] Calibrate 3a/3b/3c threshold constants against a synthetic labelled book (`tests/phase3_wedges/test_calibration.py`) — planted rings/fan-outs/fragile-guarantor-chains/contradictions all recalled at/above the escalation floor with zero false positives on the clean background, at current defaults, across multiple seeds. **Caveat, stated in that file's own docstring: this is synthetic-only calibration, not the real-data pilot back-test (plan §9) — that still needs a pilot lender's actual historical outcomes.**
- [ ] Regulatory gates cleared: CRB positioning (3a/3b), SASRA (3b) — legal/compliance work, not a code task; still open
- [ ] *Excluded, later-stage:* cross-lender loan-hopping (needs a consortium graph; build the within-book back-test first — schema in `data/schemas/loan_hopping.md`)

### 3d. MSME real-world grounding + a trained calibration layer (this session's extension)
*Sourced from: Zacca AI MSME Operations & Finance Study (100 MSMEs, Kajiado, Feb-Mar
2026), the Zacca Credit Intelligence & Forecasting Engine brief, and internal credit-
scoring methodology notes. See the session decision on where each piece belongs — the
individual-borrower DCS/PD/credit-limit chain from the forecasting brief stays OUT of
this repo; only its portfolio-level and calibration-layer ideas came in.*

- [x] **Business-profile context** — `wedges/contradiction/schema.py`'s `BusinessProfile` + `retrieval/connectors/business_profile.py`, confidence tied to the study's own record-keeping-reliability finding (notebook vs POS/app)
- [x] **Seasonality-aware contradiction detection** — `detector.detect(..., business_context=...)` widens the income-vs-inflow tolerance during a business's known low season instead of misreading a normal seasonal dip as overstatement; fully backward-compatible (omit the parameter, behaviour is unchanged)
- [x] **Multi-activity livelihood visibility** (`src/zacca_dcs/wedges/contradiction/livelihood.py`) — explicit product framework decision (session-defined "MSME Data-as-Collateral Signal Architecture": a lender that only sees a salaried applicant's formal job is seeing a fraction of real repayment capacity when that person also farms, keeps livestock, or runs a stall). `IncomeActivity`/`LivelihoodProfile` (`schema.py`) let a case describe SEVERAL concurrent income activities, each with its own seasonality and recurring input costs (fertilizer, pesticides, stall rent); `combined_business_context()` blends them into the single `BusinessProfile` shape `detector.detect()` already consumes, so a large stable stream mathematically dampens a small seasonal one (and vice versa) — an adapter, not a change to `detect()` itself, so every existing caller and test is untouched. Tested directly (`test_livelihood.py`: dampening, compounding concurrent low seasons, zero-contribution and cost-exceeds-gross edge cases, full `detect()` integration). Wired into `console_data.py`: an uploaded case's `contradiction.livelihood` (a list of activities) derives the seasonal context automatically instead of requiring a hand-authored `business_context`; the Contradictions tab renders the full per-activity breakdown when present.
- [x] **Portfolio-level, macro-adjusted Monte Carlo risk forecasting** (`src/zacca_dcs/portfolio_risk/`) — generalizes `cascade_sim.capital_readiness()` from one SACCO to any lending book: `macro.py` (World Bank/IMF/CBK/KNBS-sourced `MacroIndicatorsConnector` + transparent, banded `macro_adjusted_pd()`) and `simulation.py` (single-factor Monte Carlo loss simulation — expected loss/VaR95/VaR99). Exposed at `/v1/portfolio-risk/simulate`. **Every input is a portfolio aggregate or public macro data — no individual borrower PD, score, or credit limit anywhere in this module; that boundary is enforced structurally and tested (`test_portfolio_risk.py`).**
- [x] **Real-time event-shock layer** (`src/zacca_dcs/portfolio_risk/events.py`) — the product framework's "Palantir-style real-time decisioning" thread: `MacroIndicators` moves quarterly, but a declared drought, an election period, or a fuel-price spike can shift a specific sector's risk within days. `EventShock` (dated, sector/region-scoped, an already-assigned transparent PD add-on) and `apply_event_shocks()`/`real_time_adjusted_pd()` layer active shocks on top of the existing `macro_adjusted_pd()` baseline WITHOUT modifying it — pure composition, same clamp-to-a-valid-probability discipline. `EventFeedConnector` mirrors `MacroIndicatorsConnector`'s exact shape (`ReadOnlyConnector`, consent-gated as `data_category="event_feed"`). **Honest gap, stated in the module docstring, same discipline as `case_ingestion_poller.py`'s "the lender's system is a directory" caveat: the connector is backed by a manually curated event list today, not a live news/weather/election API — swap the source later and nothing downstream changes.** Same boundary as `macro.py`/`simulation.py`: every adjustment moves a portfolio-segment baseline, scoped by sector/region, never an individual borrower; tested directly (`test_events.py`: window/scope filtering, additive stacking, clamping, composition with the macro layer, the boundary check). Wired into `console_data.py`'s `portfolio_risk` section as an optional, additive `events` block (default example: a nationwide election-period shock) surfaced in `GET /v1/console/data`'s `portfolio_risk.real_time_adjustment`; the Portfolio tab renders it alongside the macro-only and learned-PD profiles.
- [x] **Learned, segment-level PD estimation** (`src/zacca_dcs/portfolio_risk/learned_pd.py`) — explicit product decision (session AskUserQuestion: "Segment/portfolio-level learned PD" over an individual-borrower option, which was rejected) to extend the trained layer to `portfolio_risk` itself: a `LogisticRegressionModel` (reused as-is from `confidence/`, it's a generic primitive) trained on synthetic loan-level outcomes across SACCO/digital-lender/MFI segment scenarios (`_SEGMENT_SCENARIOS`), estimating a segment's mean PD from its `SegmentProfile` (institution type, avg loan size/tenure, historical late-payment rate, book growth) — a drop-in alternative to a lender-supplied `PortfolioAssumptions.mean_pd`, computed additively alongside it, never replacing it silently. **Same boundary as `simulation.py`: the unit of analysis is a SEGMENT, never an individual borrower — `SegmentProfile` structurally has no borrower-level field, enforced and tested (`test_learned_pd.py`).** Synthetic-only until a pilot lender's real segment history exists (stated in the module docstring, same honesty pattern as `confidence/training.py`). Wired end to end: `Aetherius/console_data.py` trains the model once at import and surfaces it in `GET /v1/console/data`'s `portfolio_risk.learned_pd` block; `POST /v1/console/portfolio/estimate-pd` lets the Admin tab's "Try a Segment" form query it on demand; the Portfolio tab renders both the lender-supplied and learned risk profiles side by side. Verified by direct Python execution (model discrimination, determinism, simulation integration) and a Node `vm` DOM-stub run of the new render/handler functions.
- [x] **Livestock output/asset-growth forecasting** (`src/zacca_dcs/output_forecast/`) — "how many cows will this farmer have in two years" from the same product framework: an `HerdProfile` (current mature/immature/**already-expectant** counts, milk yield/price, assumed calving/mortality rates) and `livestock.forecast_herd()`, a deterministic month-by-month cohort projection (births minus deaths, compounded) — no synthetic training bootstrap needed or used, herd growth is closed-form arithmetic, not a pattern to infer. Grounds the "expectant cows" field literally: known-pregnant animals calve on their own already-elapsed gestation timeline, separate from an assumed ongoing breeding rate applied to the rest of the herd. **Physical-asset context, not a credit signal — same category as `ObservedBehavior`/`BusinessProfile`, never a PD/score/approve-deny output; `HerdProfile` structurally has no such field, enforced and tested (`test_output_forecast.py`: calving/maturation timing, mortality/calving-rate discrimination, milk-income formula, the boundary check).** New top-level package (parallel to `portfolio_risk/`/`confidence/`, not nested in `wedges/`) since it's a distinct signal type — forward multi-year asset trend, not a within-year seasonal blend (`livelihood.py`) or a stated-vs-observed check. Wired into `console_data.py` as a fifth, independent case-book section (`output_forecast`, absent by default — only populated when a case actually reports livestock); the Contradictions tab renders a growth-milestone summary when present. `Aetherius/example_case_upload_livestock.json` is a full worked example (salaried-plus-dairy-farming applicant with both `livelihood` and `output_forecast` populated) — verified end to end via direct execution, not just import-checked.
- [x] **Trained confidence layer** (`src/zacca_dcs/confidence/`) — a hand-rolled logistic regression (`logistic_model.py`) per wedge, trained on a synthetic labelled book (`training.py`) over each wedge's own transparent feature dimensions (never `severity`/`severity_score` directly), producing a `confidence_for(...)` float that's a drop-in `core.escalation.evaluate()` input. Explicitly a calibration layer sitting ALONGSIDE the deterministic wedges, not a replacement — and explicitly synthetic-only for now (see `training.py`'s docstring): swap the training-set generator for real pilot outcomes later without touching the model class or the wedges.

## Build Phase 4 — Local-agent deployment mode  ·  `src/zacca_dcs/deployment/`
*Real per-lender integration, not a config toggle. The local-agent items below are
sequenced AFTER one hosted-mode pilot (plan §9) — the hosted API is not: a hosted pilot
needs it to exist in the first place, per app.py's own docstring.*

- [x] Hosted-mode API (`deployment/api/app.py`) — thin FastAPI surface over the fraud-ring/cascade-risk/contradiction wedges (`/v1/wedges/...`), each response carrying an audit-trail id, never a score; fastapi imported lazily so the module stays importable without the `api` extra
- [ ] Scoped CRM/ERP/email connector layer (`deployment/local_agent/connectors.py`) — **gated**: sequence after a validated hosted-mode pilot
- [ ] Operator CLI (`deployment/local_agent/cli.py`) — **gated**: sequence after a validated hosted-mode pilot
- [~] Dashboard — the only new UI surface. **Gate lifted at explicit user direction**, and its scope changed again by explicit product direction: Aetherius (`Aetherius/`) and this console are now one product, not two. Canonical implementation relocated to `Aetherius/web/index.html`, served at `/` by Aetherius's own FastAPI app (`/gradio` keeps the full Gradio tab interface, unchanged); chat panel is real (`POST /v1/chat` → `runtime.chat_and_update()`). Queue/Clusters/Cascades/Contradictions/Portfolio panels are now **computed live** — `Aetherius/console_data.py` imports a synced copy of `zacca_dcs/` (`Aetherius/sync_zacca_dcs.sh`) and actually calls `detect_rings()`/`simulate_default()`/`detect()`/`simulate_portfolio_losses()` on every `GET /v1/console/data` request; verified end to end (not just import-checked) before pushing. The Chat panel's paperclip ingests a real case file (`POST /v1/console/upload`, one or more of `fraud_ring`/`cascade_risk`/`contradiction`/`portfolio_risk` sections validated against the exact `zacca_dcs` Pydantic schemas, persisted at `/data/console_case_book.json`) — see `example_case_upload.json` and `Aetherius/DEPLOYMENT.md` for the shape. **Consent is now real, not a stated gap:** `zacca_dcs/governance/consent_store.py` is a persistent, SQLite-backed `ConsentStore` (grant/revoke/get/history, append-only event log) — `save_case_book` requires a `"consent"` block and calls the exact same `require_consent` every `ReadOnlyConnector` uses, refusing with a 403 on missing/expired/out-of-scope consent, not a bypass or a placeholder. Grant via `POST /v1/console/consent/grant`. **Ingestion is now automated too:** `Aetherius/case_ingestion_poller.py` runs a background thread watching `/data/incoming` (`CASE_INGESTION_DIR`) for dropped case files, processing each through the identical consent-checked `save_case_book()` the manual upload uses — no human has to click anything per file. Verified end to end for both (grant→upload succeeds, missing/wrong-scope consent correctly 403s, a valid file drop gets ingested and moved to `processed/`, an invalid one to `rejected/` with the reason) before pushing. **Remaining gap, stated plainly:** the poller's *source* is still simulated — a directory on this container's own volume, not a real lender API; "automated" describes the ingestion pipeline, not a live connection to any lender's actual system, which doesn't exist to connect to yet (Build Phase 1's own "real per-pilot data source" item). Phase 4's default gate (validate underwriting logic before layering deployment-mode complexity) still applies to the CRM/ERP connector work below.
- [x] **Connectivity graph visualization** (Queue + Clusters tabs) — a force-directed node-link canvas showing every application in the current fraud-ring case (nodes) and their shared-identifier links (edges from `FraudRingGraph.edges()`), colored/sized by the worst detected-ring severity that application belongs to (gray/small = not in any ring). Pure canvas + a hand-rolled Fruchterman-Reingold-style spring-embedder layout (`computeForceLayout()`, ~60 lines, no external graphing library), seeded from a hash of the node-id list so the layout is stable across re-renders of the same data rather than jittering on every refresh. `console_data.py`'s `_compute_fraud_ring()` exposes the raw `nodes`/`edges` alongside the existing `rings` rollup — the same data, not a new computation, so there's nothing new to validate beyond the already-tested `FraudRingGraph.edges()`. A compact version sits in a new "Network Snapshot" strip on the Queue tab; the full-size version anchors the Clusters tab above the existing ring list, sharing one legend/color scheme so a dot's color always means the same severity everywhere in the console. Verified via a Node `vm` + canvas-2d-context-stub run against real `console_data.py` output (edge/node counts, severity coloring, the empty-case fallback, the whole render pipeline end to end) — not just visually eyeballed.

## Build Phase 5 — Track 2 settlement tie-in  ·  `src/zacca_dcs/settlement/`
*Lowest priority, explicitly non-blocking. Gated by VASP-Act classification.*

- [ ] Stablecoin disbursement hook (`settlement/stablecoin.py`)

## Build Phase 6 — Agentic tool platform & informal commerce signal
*Full brainstorm, distribution model, and dependency-ordered build list live in
[`docs/agentic-tool-platform-plan.md`](docs/agentic-tool-platform-plan.md) — this section
just tracks status, same as every other Build Phase here.*

- [x] **6a. Seasonality detector** (`src/zacca_dcs/wedges/contradiction/seasonality.py`)
  — derives `low_season_months`/`low_season_factor` from raw monthly history instead of
  a lender hand-entering them; recovers the bundled example's exact hand-authored
  fixture from raw observations as a cross-check. Wired into `console_data.py`
  (`contradiction.seasonality_observations`) and the Contradictions tab.
- [x] **6b. Provenance / "known agent" field** (`src/zacca_dcs/wedges/fraud_ring/schema.py`'s
  `LinkageSignal.source`/`agent_id`) — closes the exact gap Spreedly's "good bots"
  framing surfaced: a legitimate bookkeeping bot/aggregator naturally reuses its own
  device/reference id across every real, distinct client it serves, which otherwise
  reads identically to a coordinated fan-out ring. `FraudRingGraph.ingest()` excludes a
  shared-identifier group from graph-building entirely only when EVERY signal in it
  declares `source="authorized_agent"` — a mixed group (some agent-sourced, some not)
  is NOT excused, since that mismatch is exactly the ambiguity worth flagging for
  review. Excluded groups are kept, not dropped (`agent_explained_groups()`), so a
  reviewer can see what was filtered and why — same transparency discipline as every
  other wedge. `source` defaults to `"unknown"`, so every existing caller and test is
  unaffected. Wired into `console_data.py` (`fraud_ring.agent_explained_groups` in the
  API response) and the Clusters tab. 6 new tests, full suite at 231.
- [x] 6c. Informal-source connectors — **complete**: [x] WhatsApp export
  (`retrieval/connectors/informal_sources/whatsapp_export.py`, 15 tests), [x] invoice
  extractor (`.../invoice_extractor.py`, 13 tests), [x] handwritten ledger
  (`.../handwritten_ledger.py`, 17 tests), [x] chama/SACCO ledger
  (`.../chama_ledger.py`, 17 tests — also computes per-member consistency directly,
  unlike the other three parser-only connectors, per the plan's own tool table). 293
  tests passing overall. None of the four are yet wired into `console_data.py`/the
  console UI — stated plainly in the plan doc; that lands with 6d's analytics tools.
- [x] 6d. Remaining Informal Commerce Signal tools — [x] analytics built
  (`src/zacca_dcs/informal_commerce/`: velocity, inventory/restock proxy, concentration
  — 18 tests, source-agnostic; chama consistency was already in 6c), [x] wiring into
  `console_data.py`/the console UI — a new `informal_commerce` case-book section calls
  the 6c connectors' parse functions directly and feeds the 6d tools; new "Informal
  Commerce" console tab (metric tiles + chama consistency rows + an explicit
  not-uploaded-yet empty state), redacted throughout, added to consent scope. See the
  plan doc for the full trace, including a real day-first/month-first date bug caught
  by actually running the pipeline.
- [x] 6e. External tool packaging — [x] `Tool` wrappers for the 6d analytics
  (`src/zacca_dcs/informal_commerce/tools.py`, 5 tests) and an MCP server
  (`src/zacca_dcs/deployment/mcp/server.py`, new `mcp` extra) exposing all four 6c
  connectors (consent-gated, same `ReadOnlyConnector.retrieve()` path) plus the three
  analytics tools; caught and fixed a real bug where a bare `ConsentError` was silently
  hidden by the MCP SDK's own crash-handling instead of reaching the calling agent as
  an explained refusal. [x] `Tool` wrappers for the four 6c connectors
  (`src/zacca_dcs/retrieval/connectors/informal_sources/tools.py`) and an
  OpenAI-style/generic-REST adapter unified into one `GET /v1/tools` +
  `POST /v1/tools/call` pair on the existing hosted API (`deployment/api/app.py`,
  `deployment/tools_registry.py`) — `/v1/tools` is already the OpenAI function-calling
  `tools=[...]` shape, so one endpoint pair serves both roles the plan names
  separately, stated as a deliberate consolidation. [x] wedge tools — `FraudRingTool`/
  `CascadeRiskTool` (`wedges/fraud_ring/tools.py`, `wedges/cascade_risk/tools.py`, no
  per-subject consent, matching the precedent the original `/v1/wedges/*` REST
  endpoints already set for batch relationship data) and `ContradictionDetectionTool`
  (`wedges/contradiction/tools.py`, a new consent-store-per-call wrapper alongside —
  not a replacement for — `aetherius/tools.py`'s existing per-applicant
  `ContradictionTool`), now on both adapters (ten tools total), closing the gap stated
  when 6e's first pass shipped. `build_informal_commerce_registry()` renamed
  `build_tool_registry()`. Full suite at 353 (up from 293 at the start of Build Phase
  6); lint and mypy confirmed at their pre-existing baseline count throughout — see the
  plan doc for the full trace, including a narrow mypy finding documented inline
  rather than silently suppressed.
- [x] 6f. Embeddable widget packaging — `Aetherius/web/zacca-widget.js`, a
  self-contained (no external CSS/font/script dependency) panel a lender drops into
  their own LOS with one script tag, auto-mounting via `data-target` or manually via
  `ZaccaWidget.mount()`. Backed by the same `GET /v1/console/data` the console uses
  (not the 6e tool-calling API — a deliberate scope line per the plan's own §5.2
  wording). Renders the same flag-card list the Contradictions tab does plus a
  connectivity graph — a deliberately simplified fixed circular layout, not a
  byte-for-byte port of the console's own force-directed one, stated plainly. All CSS
  scoped under its own `.zacca-widget` root, never inherited from the host page.
  `Aetherius/app.py` gained `CORSMiddleware` on `api_app` (origins via the new
  `ZACCA_WIDGET_ALLOWED_ORIGINS` env var) since the widget calls this API from a
  different origin when embedded elsewhere — verified no route in `app.py` carries
  any auth today, so this widens reachability of already-public data, not a new
  exposure. Verified with the same Node `vm`/DOM-stub discipline as every other UI
  change, fed the real `build_console_data()` JSON (arc/stroke counts checked
  directly against the real fraud-ring node/edge counts); `app.py` itself was not
  imported/run (it does kernel-level fd redirection and an unconditional `sys.exit(1)`
  at import time if `/data` is missing) — verified by careful reading plus
  `ast.parse` instead, a stated exception to the usual "run it" discipline. See the
  plan doc for the full trace.
- [x] 6g. UI refinements — [x] confidence as a first-class visual language: fixed a
  real gap where two of four informal-commerce sources (WhatsApp, invoice) and all
  three analytics tools had no confidence value computed at all; added a
  `confidenceBadge()` three-band (high/medium/low) UI treatment using the same tone
  colours severity flags already use, in every Informal Commerce Signal section
  header. [x] human-in-the-loop panel + one-click evidence export, built together —
  `console_data.py`'s `record_underwriter_decision()`/`get_underwriter_decision()`
  persist to their own file, deliberately never folded into the case-book file the
  evidence lives in; `build_evidence_decision_graph()` snapshots the case's current
  evidence into a fresh `DecisionGraph` and adds the recorded decision as its own
  node `caused_by` every evidence node present (PROV-O's `wasInformedBy`, applied
  literally); `export_evidence_prov_o()` renders it with the existing
  `audit.prov_export.to_prov_o()`. Three new routes (`POST/GET /v1/console/decision`,
  `GET /v1/console/evidence/export` — a real file download). UI: a second, sibling
  `.panel` on the Contradictions tab — genuinely separate in the DOM, not just styled
  differently. [x] workflow notifications — new `src/zacca_dcs/notifications/
  webhook.py` (stdlib-only HTTP, no new dependency; Slack/Teams/generic payloads,
  real retry/timeout), tested against a REAL local HTTP server (not a mocked
  `urlopen`) — a real bug in the test harness itself (a stale closure over a
  reassigned list) was caught and fixed this way. Wired into the Underwriter
  Decision panel: an "escalate" decision fires a best-effort notification if
  `ZACCA_NOTIFICATION_WEBHOOK_URL` is configured, never blocking the decision
  recording itself. The deep-link half of this required a genuinely new console
  capability — URL-hash tab routing (`setActiveTab`/`applyTabFromHash` in
  `index.html`) — so `#contradictions`-style links actually open that tab instead of
  landing on the homepage, which was true of every prior "deep link" in this plan
  before this pass. **Build Phase 6's full plan (§7, 6a–6g) is now complete.** See the
  plan doc for the full trace, including which §8 open questions got sidestepped by
  building every option rather than actually resolved by pilot-lender feedback.

---

## Success criteria (implementation plan §9)

- [ ] Phase 0–1 produce a demo real enough to run against a prospect's actual data
- [ ] ≥1 Phase 3 wedge running shadow-mode against a real pilot lender
- [ ] Pilot success bars met **in a back-test** before any forward claim:
      +8 Gini points & ≥60% of defaulters flagged ≥30 days early (SME/SACCO);
      ≥70% of confirmed re-applicant defaulters caught at ≤2% false-flag (loan-hopping, if pursued)
- [ ] Phase 2 drift-auditor & PII-check pass tests for the known reference-impl failure modes
- [ ] Phase 4 not started until ≥1 hosted-mode pilot validated end-to-end
