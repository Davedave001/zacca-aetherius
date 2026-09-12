# Agentic Tool Platform & Informal Commerce Signal — Brainstorm-to-Plan

*Captures a multi-session brainstorming thread end to end: the problem restatement, the
Affirm/Spreedly research that shaped it, the new tool family it produced, the
distribution model, and the UI/UX implications — turned into a dependency-ordered build
plan. This is a companion to [`../PHASES.md`](../PHASES.md) (the execution tracker) and
[`../CLEANROOM.md`](../CLEANROOM.md) (the non-negotiable discipline every item below
still answers to) — not a replacement for either.*

---

## 1. The problem, restated precisely

MSMEs conduct real, provable economic activity that formal credit infrastructure cannot
see, because it lives in paper ledgers, WhatsApp threads, invoices, and chama/SACCO group
books instead of a bank statement or POS export. The measurable consequences: exorbitant
interest rates (risk priced blind), credit-shaming (a normal seasonal dip misread as
distress), no non-collateralized loans (no legible evidence to substitute for physical
collateral), and loan sizes capped far below what the underlying business could actually
service.

Every item in this plan exists to close that visibility gap — never to build a second,
faster way to say yes or no. **The constraint is fixed, not up for renegotiation as this
plan grows**: every new tool, connector, and surface below still emits a flag, a graph,
a risk map, or a metric — never a score or an approve/deny decision (CLEANROOM.md §3).

## 2. What shaped this direction

Two industry reference points, researched directly (PYMNTS interviews + Spreedly's own
site), not assumed:

- **Affirm (transaction-level underwriting, "honest finance")** — the transferable idea
  is *philosophy*, not mechanism: price/evaluate the specific decision in front of you
  using current context (cash flow, timing, season), and make the reasoning visible
  before a decision is acted on. The mechanism itself — Affirm auto-prices and
  auto-declines a purchase in real time — is explicitly **not** transferable; that is
  exactly the auto-decisioning CLEANROOM.md §3 rules out. What we borrow: tie the
  existing real-time event layer (`src/zacca_dcs/portfolio_risk/events.py`) and the
  seasonal cash-flow modelling (`src/zacca_dcs/wedges/contradiction/livelihood.py`) to
  the *specific* loan request in front of an underwriter, not only the portfolio.
- **Spreedly (payment orchestration, "Agentic" product)** — researched directly at
  spreedly.com: it is **not** an agent-orchestration or UI reference architecture. It is
  a tokenization/routing platform whose "Agentic" product is a thin adapter layer onto
  *other companies'* emerging standards (OpenAI ACP, Google UCP/ECP/AP2, Visa TAP/VIC,
  Mastercard Agent Pay) — no published API/UI/human-review details, and explicitly no
  human-in-the-loop step (their whole pitch is removing friction from a transaction).
  What transfers: the **adapter-not-engine distribution pattern** (meet the agent
  wherever it already lives, rather than building one proprietary protocol), the
  **"merchant of record" → "lender of record" trust framing** (whichever channel
  surfaces Zacca's evidence, the lender remains the decision-maker of record), and the
  **portable-token → portable-audit-trail parallel** (the existing PROV-O export,
  `src/zacca_dcs/audit/decision_graph.py`, already gives lenders evidence that isn't
  locked into Zacca's own UI). What explicitly does **not** transfer: there is no
  human-in-the-loop pattern to borrow, because Spreedly doesn't have one — their problem
  (frictionless checkout) is the mirror image of ours (friction-preserving human
  underwriting). This is a deliberate stopping point for the analogy, not a gap in the
  research.

## 3. New tool family: Informal Commerce Signal

Turns the records MSMEs actually keep into the same structured evidence a POS system
would produce automatically. Every row below traces to a stated pain point from §1.

| Tool | Raw source | Output | Hooks into |
|---|---|---|---|
| **Sales velocity** | Handwritten ledger (pre-OCR'd text), WhatsApp order confirmations | Transactions/day, revenue trend, days-since-last-sale | `livelihood.IncomeActivity.expected_monthly_contribution` — derived from evidence instead of lender-declared |
| **Stock movement / turnover** | Handwritten stock book, purchase invoices (= restock events) | Turnover ratio, days-inventory-outstanding, stockout frequency | New schema; same family as sales velocity |
| **Seasonality detector** | ≥1 year of dated sales/inventory records | Month-by-month seasonal index | Automates `wedges/contradiction/schema.py`'s `BusinessProfile.low_season_months`/`low_season_factor` — today hand-entered by a lender, this derives them from real history |
| **Repeat-customer / concentration** | WhatsApp order threads, M-Pesa counterparty patterns, invoice customer names | Repeat-customer rate, order frequency, revenue-concentration risk | Extends `retrieval/connectors/mpesa.py`'s existing counterparty pseudonymization; a new fragility flag parallel to `fraud_ring`'s fan-out concept, but for customer concentration instead of applicant fan-out |
| **Sales turnover extraction** | WhatsApp payment confirmations, invoices, ledgers | The `mpesa_inflow_monthly`-style number, sourced from messy inputs instead of assumed clean | `wedges/contradiction/schema.py`'s `ObservedBehavior.mpesa_inflow_monthly` |
| **Chama/SACCO contribution consistency** | Group contribution/savings records | Contribution consistency rate, standing within group | Complements `wedges/cascade_risk/schema.py`'s `Member.savings_balance` — the positive discipline signal, where cascade-risk is the negative exposure signal |

### 3a. New connector family for informal sources

Zacca does not build OCR or document-AI in-house — that's a solved problem elsewhere,
and reinventing it would be exactly the kind of unverified assumption CLEANROOM.md §2
warns against. Each connector consumes **already-extracted text** from an existing
OCR/document-extraction step; Zacca's own scope is structuring that text into
transactions, not reading the image.

- `retrieval/connectors/informal_sources/handwritten_ledger.py`
- `retrieval/connectors/informal_sources/whatsapp_export.py` (standard WhatsApp
  chat-export `.txt` format)
- `retrieval/connectors/informal_sources/invoice_extractor.py`
- `retrieval/connectors/informal_sources/chama_ledger.py`

### 3b. Reliability handling — reuses an existing mechanism, doesn't invent one

`retrieval/connectors/business_profile.py` already ties confidence to record-keeping
method (notebook vs. POS vs. app), per the MSME field study's own reliability finding.
Every new informal source plugs into that **same** dial — a handwritten-ledger-derived
sales-velocity figure gets a lower confidence than a POS export, and that confidence
flows straight into `core/escalation.py`'s existing PROCEED/TIGHTEN/HUMAN REVIEW gate.
No new trust mechanism is needed; this is additive data feeding an existing gate.

## 4. Distribution: agent-callable tool packaging

**Current state**: the `Tool` contract already exists and is already used internally —
`core/tools.py`'s `Tool`/`ToolRegistry`, `aetherius/tools.py`'s `SignatureTool` /
`AnalogyTool` / `ContradictionTool`, and `retrieval/connectors/base.py`'s `ConnectorTool`
adapter. Today these are only reachable by Zacca's own internal agent loop
(`core/agent.py`).

**Target state**, applying the adapter-not-engine pattern from §2: the same tools,
reachable externally through multiple thin adapters instead of one proprietary protocol —

- an MCP server (Anthropic/Claude ecosystem),
- an OpenAI-style function-calling schema,
- a generic REST/webhook fallback for lenders with custom-built copilots.

Every adapter wraps the **same** enforced path — `ReadOnlyConnector.retrieve()`'s
consent gate and audit-trail write — regardless of which external caller invokes it.
The response is always a `ToolResult` (flag/graph/risk map + confidence), never a score
or decision; the adapter changes *who* can call the tool, never *what* it's allowed to
return.

**Model-agnostic / offline-capable**: `core/llm.py`'s existing local/Anthropic/
OpenAI-compatible adapter pattern already means the orchestrating model is swappable.
The tool layer must stay agnostic to that choice — a SACCO running a local model router
against on-prem data calls the same tools the same way a cloud-hosted lender copilot
does.

**Stated trust principle** (make explicit, the way Spreedly states token portability):
*"Whichever agent or channel surfaces Zacca's evidence, the lender remains the
decision-maker of record."*

## 5. UI/UX: three surfaces, one evidence layer

"Seamless" means Zacca shows up where an underwriter already works, not one more tab.

1. **The console** (`Aetherius/web/index.html`, already built) — for institutions
   without their own loan-origination system (LOS) or copilot.
2. **An embeddable widget** — the existing flag-card and connectivity-graph components,
   packaged as a standalone panel a lender's IT team can drop into their own LOS with
   one script tag, backed by the same `/v1/console/data`-style API.
3. **Agent tool calls** (§4) — no UI at all; evidence surfaces inside whatever
   interface the underwriter's own copilot already provides.

Design principles carried across all three:

- Progressive disclosure, verdict-free headline first — extends the existing
  Queue → Detail pattern, not a redesign of it.
- Explainability visible without a click — reason codes and evidence readable at a
  glance.
- **Confidence as a first-class visual language**, not a footnote — now that informal
  sources (§3) bring genuinely variable reliability into the picture, confidence needs
  visual weight on par with severity.
- **The human-in-the-loop boundary drawn on screen, not just enforced in code** — a
  structurally separate "Zacca's evidence" panel next to (never merged into) an explicit
  "Underwriter decision" field.
- One-click evidence export into the case file, using the existing PROV-O trail.
- Workflow-native notifications (Slack/Teams/email) deep-linking back to the relevant
  view, instead of relying on underwriters to poll a dashboard.
- Zero-friction first touch — a bundled "sample case" mode so the upload-to-flags promise
  is demonstrable in a sales conversation without real data on hand.
- White-label option for larger institutions, reinforcing "portable, not locked in."

## 6. Boundary restatement, applied line by line

Every row in §3's table outputs a rate, an index, a ratio, or a flag — never a score.
Every adapter in §4 returns a `ToolResult`, never a decision. Every UI surface in §5
visually separates Zacca's evidence from the lender's decision rather than merging them
into one recommendation. If any future change to this plan produces a function that
returns approve/deny or a numeric creditworthiness score, that is a defect per
CLEANROOM.md §3 — reject it in review, regardless of which section of this plan it
came from.

## 7. Proposed build order

Dependency-ordered; each item ships with its own test suite before being trusted
(CLEANROOM.md §2), same discipline as every Build Phase in `PHASES.md`.

- [x] **6a. Seasonality detector** (`src/zacca_dcs/wedges/contradiction/seasonality.py`)
  — `detect_seasonality()` derives `low_season_months`/`low_season_factor` from raw
  monthly history instead of a lender hand-entering them; classification uses the
  overall mean, but the reported factor is recomputed against the mean of the
  *non*-low-season months specifically (the low months would otherwise drag their own
  baseline down and understate the dip — caught by a failing test before this shipped).
  `apply_to_business_profile()`/`apply_to_income_activity()` return an updated copy.
  Recovers the exact `low_season_months=[4, 11]`, `low_season_factor≈0.6` already used
  as the bundled example's hand-authored fixture, from raw observations — a real
  cross-check, not just a unit test in isolation. Wired into `console_data.py`: an
  uploaded case's `contradiction.seasonality_observations` (a list of `[month, value]`
  pairs) overrides whatever `business_context` was given; the Contradictions tab renders
  the full per-month ratio table when present. 10 new tests, all passing; full suite at
  225.
- [x] **6b. Provenance / "known agent" field** (`wedges/fraud_ring/schema.py`'s
  `LinkageSignal.source`/`agent_id`) — closes the real gap Spreedly's "good bots"
  framing surfaced: a legitimate bookkeeping bot/aggregator naturally reuses its own
  device/reference id across every real, distinct client it serves, which otherwise
  reads identically to a coordinated fan-out ring. `FraudRingGraph.ingest()` now
  excludes a shared-identifier group from graph-building entirely only when EVERY
  signal in it declares `source="authorized_agent"`; a mixed group is still flagged in
  full, since that mismatch is itself worth a human's attention. Excluded groups are
  retained (`agent_explained_groups()`), not dropped, for reviewer transparency.
  `source` defaults to `"unknown"`, so every existing caller/test is unaffected — 6 new
  tests, full suite at 231. **Deferred, stated plainly rather than silently skipped**:
  feeding this into the trained `confidence/` layer and the PROV-O decision-graph
  export is not built — the wedges aren't currently invoked through the
  `ReadOnlyConnector`/decision-graph path in `console_data.py` at all, so wiring that in
  is a bigger, separate change than "small and additive" called for here. Wired into
  `console_data.py` (`fraud_ring.agent_explained_groups`) and the Clusters tab today.
- [~] **6c. Informal-source connectors** (§3a) — staged individually.
  - [x] **WhatsApp export** (`retrieval/connectors/informal_sources/whatsapp_export.py`)
    — parses both real WhatsApp export line formats (iOS bracketed, Android
    dash-separated), folding an unrecognised line into the previous message as a
    continuation (exactly how WhatsApp itself wraps a multi-line message) rather than
    dropping or misparsing it. `extract_transactions()` then classifies amount-bearing
    messages by transparent keyword match ("order"/"payment"/"mention" — never an
    opaque NLP judgement), always returning `matched_keywords` so the classification is
    reconstructable. PII discipline: sender identifiers are personal by construction, so
    every record names the field `sender_name` specifically to trigger
    `governance.pii.redact()`'s existing field-name heuristic automatically — and
    because that redaction hashes deterministically, the same real sender collapses to
    the same token across messages, so a future 6d repeat-customer tool can still count
    distinct senders without ever seeing a real name (verified directly, not assumed).
    Confidence is the same binary "found" signal `MacroIndicatorsConnector` already
    uses — no fabricated precision about how *well* something parsed. 15 new tests, full
    suite at 246. **Deliberately not yet wired into `console_data.py`/the console UI**:
    a bare parsed-message dump isn't the finished, demonstrable feature this codebase's
    own UI-wiring convention calls for — that lands once a 6d tool (sales velocity,
    turnover) actually consumes this connector's output.
  - [x] **Invoice extractor** (`retrieval/connectors/informal_sources/invoice_extractor.py`)
    — structures header fields (invoice number/date/vendor/bill-to via labeled-line
    matching, careful to require a specific token like "no./#/number" so "Invoice
    Date:" is never mistaken for the invoice_number field) plus line items
    (description + trailing amount) and a subtotal/tax/total summary block. Exposes a
    `total_matches_line_items` reconciliation signal — true/false/`None` when there's
    nothing to reconcile against — as a number for a reviewer to interpret, never
    itself a fraud flag. Honest scope: handles the common linear invoice shape (one
    line item per line); a genuine multi-column Qty/Unit-Price/Total table degrades
    gracefully (those numbers fold into the description) rather than failing outright
    — verified directly that the final per-line total is still captured correctly even
    then. Confidence is a continuous "fraction of lines structured" measure, unlike
    the WhatsApp connector's binary found/not-found, since invoice structure quality
    genuinely varies more than a chat export's rigid format. Same PII discipline as
    every connector here (`vendor_name`/`bill_to_name` trigger the field-name
    heuristic; descriptions go through content-scan). 13 new tests, full suite at 259.
  - [x] **Handwritten ledger** (`retrieval/connectors/informal_sources/handwritten_ledger.py`)
    — the least structured of the three sources built so far: no labels the way an
    invoice has, no rigid line grammar the way a WhatsApp export has. Supports the one
    convention observed across real trader notebooks — `<date> <description> <amount>`
    per line — and leaves anything else unstructured rather than guessing. Dates are
    written without a year in practice, so the caller supplies `ledger_year` explicitly;
    this module never assumes "this year" from wall-clock time for data that could cover
    any past period. Income/expense direction is classified transparently: an explicit
    leading `-` always wins over a keyword, a keyword wins over nothing, and an amount
    with neither is `"unclassified"` rather than guessed at — verified directly with a
    dedicated test that a `-`-marked "sold... returned" line is NOT misclassified as
    income despite the income keyword being present. Confidence is the same continuous
    "fraction of lines structured" measure the invoice extractor uses. PII limitation
    stated plainly: a bare personal name written inline ("Sold to Peter") has no
    dedicated field the way `sender_name`/`vendor_name` do, so it isn't caught by
    redaction — the same acknowledged content-scan gap `whatsapp_export.py`'s message
    text already carries, not a new one. 17 new tests, full suite at 276.
  - [x] **Chama/SACCO ledger** (`retrieval/connectors/informal_sources/chama_ledger.py`)
    — structurally different from the other three: a GROUP record (multiple members
    across multiple meetings), not one person's transactions. Supports both real input
    shapes (a CSV export, a treasurer's free-text `Meeting: <date>` block), freely
    mixed. Deliberately goes one step further than the other informal-source
    connectors: it computes per-member contribution consistency directly rather than
    stopping at parsing, since the plan's own tool table (§3) names "contribution
    consistency" as ONE tool for this source, not a separate parse-then-analyse pair —
    the aggregate (attended / total meetings) is exactly as transparent and low-risk as
    the counts `MpesaHistoryConnector` already returns directly. Verified directly with
    a dedicated test that a member simply MISSING from a meeting's records (no explicit
    "absent" line) is scored identically to one explicitly marked absent — both mean
    they didn't contribute that round, and the group's total meeting count comes from
    every member's dates combined, not just one member's own records. Same
    deterministic-redaction property already verified for `whatsapp_export.py`
    (`member_name` collapses to the same token across meetings, so consistency counting
    survives redaction with no bespoke pseudonymiser). 17 new tests, full suite at 293.
    **Build Phase 6c is now complete** — all four informal-source connectors (WhatsApp,
    invoice, handwritten ledger, chama ledger) are built and tested; none are yet wired
    into `console_data.py`/the console UI, stated plainly throughout this section — that
    lands with 6d's analytics tools.
- [x] **6d. Remaining Informal Commerce Signal tools** — analytics built and tested;
  console/UI wiring now complete too.
  - [x] **`src/zacca_dcs/informal_commerce/`** (new top-level package, parallel to
    `portfolio_risk/`/`output_forecast/`) — `velocity.py` (sales cadence + revenue,
    `as_of` always explicit, never wall-clock), `inventory.py` (restock cadence + a
    sales-to-restock-spend ratio explicitly labelled a PROXY for turnover, since a
    textbook inventory-turnover ratio needs a valuation these sources don't provide —
    stated plainly rather than overreaching), `concentration.py` (repeat-customer rate
    + Herfindahl-Hirschman revenue concentration — a standard formula, verified against
    hand-computed values, not an invented metric). Chama contribution consistency was
    already built directly inside `chama_ledger.py` (6c); the seasonality detector was
    6a. Every module is source-agnostic by design — plain `(date, amount)` or
    `(customer_id, amount)` pairs in, so the same function works whether the pairs came
    from a WhatsApp export, a handwritten ledger, or an invoice. 18 new tests, full
    suite at 311.
  - [x] **Wiring into `console_data.py`/the console UI** — a new `informal_commerce`
    case-book section (`Aetherius/console_data.py`) calls the four 6c connectors' own
    module-level parse functions directly (the same "call the wedge logic in-process"
    pattern every other section in that file already uses — none of them go through
    `ReadOnlyConnector.retrieve()`'s consent/audit path either, per 6b's own note on why
    that's a separate, larger change), classifies WhatsApp order/payment messages and a
    handwritten ledger's income lines as sales, the ledger's expense lines and invoices'
    stated totals as restock events, and WhatsApp senders as customers for
    concentration — then feeds all three into the 6d analytics tools. A caller may
    supply any subset of the four sources; the section is `None` (not a zeroed result)
    when none are supplied, the same "not uploaded" vs. "uploaded but empty" distinction
    `_compute_output_forecast` already draws. Every value shown is redacted
    (`governance.pii.redact()`) before it leaves the compute function, including using
    the redacted, deterministically-hashed sender/member token as the concentration
    tool's own customer-id grouping key — real names never reach the console. A real bug
    surfaced while building the bundled example: `whatsapp_export.py` parses dates
    day-first (D/M/Y), and the first draft of the example text used month-first
    (M/D/Y), which silently produced a negative `days_since_last_sale` — caught by
    actually running the pipeline end to end and inspecting the output, not assumed
    correct (CLEANROOM.md §2), then fixed by rewriting the example dates day-first.
    New "Informal Commerce" tab in `Aetherius/web/index.html`, following the existing
    Queue/Clusters/Cascades/Contradictions/Portfolio tab pattern exactly (topnav link,
    sidebar button, `page-view`/`-content` div pair, `VIEW_ID_BY_TAB`/`TAB_LABELS`
    entries, a new `informal` ledger-icon glyph) — shows records-provided status,
    velocity/inventory/concentration metric tiles, and chama consistency rows when
    present, plus an explicit "not uploaded yet" empty state. Verified with a Node `vm`
    + DOM-stub render test (both the populated and empty-state paths) and again against
    the real `build_console_data()` JSON output, the same discipline used for every
    other UI change this session. Consent: `informal_commerce` added to
    `_SECTION_NAMES` (so it's covered by the demo-consent seed and by
    `require_consent`) and to the Admin tab's consent-grant scope checkboxes.
- [x] **6e. External tool packaging** (§4) — MCP server, the OpenAI-style/generic-REST
  adapter, and the wedge tools are all done; both external adapters now expose all ten
  agent-callable tools this codebase has.
  - [x] **Agent-callable `Tool` wrappers for the 6d analytics**
    (`src/zacca_dcs/informal_commerce/tools.py`) — `velocity.py`/`inventory.py`/
    `concentration.py` were plain functions with no `Tool`-shaped interface at all
    (`core.tools.ToolRegistry`/an MCP server had no way to call them); `SalesVelocityTool`/
    `RestockActivityTool`/`CustomerConcentrationTool` now wrap each with a JSON-safe
    signature (ISO date strings, dict rows instead of tuples) and a hand-written
    `parameters` JSON Schema, the same `Tool` protocol `aetherius/tools.py`'s
    `SignatureTool`/`AnalogyTool`/`ContradictionTool` already use. Registered into a
    real `ToolRegistry` and cross-checked against the underlying functions directly, not
    just isinstance duck-typing. 5 new tests.
  - [x] **MCP server** (`src/zacca_dcs/deployment/mcp/server.py`,
    `create_server()`) — exposes seven tools: the four Build Phase 6c connectors
    (`retrieve_whatsapp_export`/`retrieve_invoice_extraction`/
    `retrieve_handwritten_ledger`/`retrieve_chama_ledger`, each still gated by the SAME
    `ReadOnlyConnector.retrieve()` consent check every other caller uses — a
    `subject_pseudo_id` argument is looked up in a `governance.consent_store.ConsentStore`,
    the same store `Aetherius/console_data.py` already uses) and the three analytics
    tools above (no consent needed — already-structured, non-PII rows). Scope stated
    plainly: the existing wedge tools (fraud_ring/cascade_risk/contradiction) are
    already agent-callable internally and are a natural next addition, not included in
    this first pass — the same "stage it, don't silently expand" discipline 6c's four
    connectors used. Uses the `mcp` package (pinned `mcp>=2.2,<3` — its own v1→v2
    release renamed `FastMCP` to `MCPServer` with a breaking API change, verified
    directly against the installed package rather than assumed from memory);
    importable without the extra installed, same "optional dependency" discipline
    `deployment/api/app.py` already uses for fastapi.
    **A real bug caught by actually calling the server, not assumed correct**: a bare
    `ConsentError` escaping a tool function becomes the MCP SDK's own
    `UnexpectedToolError`, which by the SDK's own documented design hides the original
    exception message from the calling agent entirely — directly defeating
    `governance/consent.py`'s stated principle that "every refusal names its reason, so
    the denial is explainable." Fixed by catching `ConsentError` in each connector
    wrapper and re-raising as the SDK's own anticipated `ToolError(str(e))`, verified by
    a dedicated test that asserts the raised type is `ToolError` and NOT
    `UnexpectedToolError`, and that the original message text survives. 6 new tests
    (skipped cleanly via `pytest.importorskip("mcp")` if the extra isn't installed) using
    plain `asyncio.run()` rather than adding a `pytest-asyncio` dependency for a few
    lines of async-calling need. `mcp` added as a new `pip install -e ".[mcp]"` extra in
    `pyproject.toml` (and `make install` now installs it, so its tests run instead of
    silently skipping in a fresh dev setup).
  - [x] **Tool wrappers for the four 6c connectors**
    (`src/zacca_dcs/retrieval/connectors/informal_sources/tools.py`) —
    `WhatsAppExportTool`/`InvoiceExtractionTool`/`HandwrittenLedgerTool`/
    `ChamaLedgerTool`, the same `Tool` protocol `informal_commerce/tools.py` already
    uses for the analytics side of this family. Not a `ConnectorTool` (that adapter
    assumes a connector pre-configured at construction; here `raw_text` and the
    ledger/chama year are call-time arguments, a different upload each call), so each
    wrapper constructs its connector fresh inside `__call__`. Consent enforced through
    the connector's own `retrieve()`, uncaught on failure — the same behaviour
    `aetherius/tools.py`'s existing tools already have. 6 new tests.
  - [x] **OpenAI-style function-calling schema + generic REST fallback, unified**
    (`src/zacca_dcs/deployment/tools_registry.py`'s `build_tool_registry()`,
    wired into `deployment/api/app.py`'s `GET /v1/tools` and `POST /v1/tools/call`) —
    the plan's §4 list names these as two separate adapters, but `/v1/tools`'s response
    IS already `core.tools.ToolRegistry.specs()`'s OpenAI `tools=[...]` shape, so it
    serves both roles at once rather than standing up two functionally identical
    endpoints just to check each box separately, stated here plainly as a deliberate
    consolidation, not a shortcut. `create_app()` gained an injectable `consent_store`
    parameter (mirroring `create_server()`'s own pattern) specifically so tests never
    touch the real default `consent_store.sqlite3` path — the exact stray-file pitfall
    this session hit twice earlier with ad-hoc verification scripts, this time avoided
    by construction rather than by remembering to clean up afterward. `ConsentError` →
    HTTP 403 with the original message (the same fix applied to the MCP server, now
    applied here too, since `Agent.run`/the internal loop is not this route's caller and
    a bare exception would otherwise become an unhelpful 500); unknown tool name → 404;
    bad arguments → 422. A real, narrow mypy finding surfaced by this pass (documented
    inline in `tools_registry.py`, not silently suppressed): a `Tool` implementation
    narrowing `__call__(**kwargs: Any)` to specific keyword-only parameters — exactly
    what every `Tool` in this codebase already does — reads as a structural-typing
    violation under strict mypy the moment one is actually registered into a
    `ToolRegistry`, which nothing had done under `mypy --strict` before this file. 8 new
    tests (2 for the registry builder, 6 for the routes).
  - [x] **Wedge tools — closing the stated gap** (`wedges/fraud_ring/tools.py`'s
    `FraudRingTool`, `wedges/cascade_risk/tools.py`'s `CascadeRiskTool`,
    `wedges/contradiction/tools.py`'s `ContradictionDetectionTool`) — the gap named
    explicitly when 6e's first pass shipped ("the wedge tools aren't yet exposed on
    either external adapter"), now closed on both. `FraudRingTool`/`CascadeRiskTool`
    operate on a BATCH of already-lender-supplied application/member/loan/link records
    (a relationship graph across many applicants, not one subject's raw retrieval) —
    matching that exact shape, and enforcing no per-subject consent gate, the same
    precedent `deployment/api/app.py`'s original `/v1/wedges/fraud-ring/detect` and
    `/v1/wedges/cascade-risk/analyze` REST endpoints already set since Build Phase 4:
    relationship structure over data the lender already owns and supplied directly, not
    a read from an external raw source needing DPA/ODPC consent. `ContradictionDetectionTool`
    is a NEW wrapper, not a reuse of `aetherius/tools.py`'s existing `ContradictionTool`
    — that one takes a single `ConsentRecord` baked in at construction, fitting
    `core.agent.Agent.run`'s one-task-one-applicant usage; the external adapters here
    instead hold one long-lived registry serving many different applicants across many
    calls, so this wrapper resolves consent per call from a shared `ConsentStore` +
    `subject_pseudo_id`, the same shape every informal-source connector tool already
    uses — both wrappers call the identical `wedges.contradiction.detector.detect`,
    only the consent-resolution convention differs. `deployment/tools_registry.py`'s
    builder renamed `build_informal_commerce_registry()` → `build_tool_registry()`
    (ten tools now, not seven) since nothing outside this session had adopted the old
    name yet; `deployment/mcp/server.py` gained matching `detect_fraud_ring`/
    `analyze_cascade_risk`/`detect_contradiction` wrappers (its own server `name`
    updated from `zacca-informal-commerce` to `zacca-dcs-tools` to reflect the wider
    scope) reusing the SAME `ConsentError` → anticipated `ToolError` fix already applied
    to the four connector tools. All three tool families verified end to end against
    the real running MCP server and the real FastAPI `TestClient`, not just at the
    Python-function level, before writing the corresponding pytest coverage — 17 new
    tests split across `tests/phase3_wedges/` (the wrapper logic itself, 9 tests) and
    the two adapters' existing test files (8 more). Full suite at 353; lint and mypy
    both confirmed at their pre-existing baseline count (verified via `git stash`/
    re-run, not assumed) — zero new findings.
- [x] **6f. Embeddable widget packaging** (§5.2) — `Aetherius/web/zacca-widget.js`, a
  self-contained (no external CSS/font/script dependency — the "one script tag"
  promise would break with a second include) panel a lender drops into their own LOS:
  `<div id="zacca-panel"></div><script src=".../widget/zacca-widget.js"
  data-target="zacca-panel"></script>` auto-mounts; `ZaccaWidget.mount(target,
  {apiBase})` is also exposed for manual control (several panels on one page, or
  mounting after other async setup). Backed by the same `GET /v1/console/data` the
  console itself uses, per the plan's own §5.2 wording — not the Build Phase 6e
  tool-calling API, a deliberate scope line, not an oversight. All CSS is scoped under
  a `.zacca-widget` root with its OWN custom properties (`--zw-*`), never inherited
  from the host page, since an embedded widget cannot assume anything about a
  third-party page's styles; supports `prefers-color-scheme` for light/dark. Renders
  the same flag-card list the Contradictions tab does (identical severity → tone
  mapping: high → danger/"HUMAN REVIEW", elevated → warning/"TIGHTEN", else →
  success/"PROCEED") and a connectivity graph from `fraud_ring.nodes/edges/rings`.
  **Honest scope note, stated plainly rather than silently overreaching**: the graph
  is a DELIBERATELY simplified fixed circular layout, not a byte-for-byte port of the
  console's own force-directed one (`index.html`'s `renderConnectivityGraph`), which
  depends on several console-only helper functions (`computeForceLayout`, minimap,
  chrome, starfield) this standalone file does not duplicate — same nodes/edges/ring-
  severity colouring, a plainer arrangement. The human-in-the-loop boundary from §5's
  design principles is on screen here too, not just enforced in code: a fixed header
  line reads "Zacca's evidence, not a decision — the lender remains the decision-maker
  of record."

  CORS: `Aetherius/app.py`'s `api_app` gained `CORSMiddleware` (origins configurable
  via `ZACCA_WIDGET_ALLOWED_ORIGINS`, `.env.example`, default `"*"` for the demo mode)
  — needed because the widget runs on a DIFFERENT origin than this API when embedded
  on a lender's own domain, and a browser blocks that fetch without CORS headers by
  default. Verified by reading every route in `app.py` that none carries any
  authentication (no API key, no session cookie) today, so this widens who can
  legally `fetch()` data that was already publicly readable via `curl`/server-to-
  server — not a new exposure, stated as a real scope note for a future pilot to
  tighten rather than left implicit. `GET /widget/zacca-widget.js` serves the file
  itself (`FileResponse`, `application/javascript`); both additions documented in
  `DEPLOYMENT.md`'s route table.

  Verified with the same Node `vm` + DOM/canvas-stub discipline used for every other
  UI change this session, fed the REAL `build_console_data()` JSON (not a fixture):
  the populated render (header, flag list, one `arc()` per graph node, one `stroke()`
  per edge — counted directly against the real 5-node/10-edge example fraud ring, not
  assumed), the empty-state render (no flags, no nodes — the graph's own text
  fallback), and the fetch-rejection error path all pass. `app.py` itself is NOT
  imported or executed anywhere in this verification — it performs kernel-level file-
  descriptor redirection and an unconditional `sys.exit(1)` at module import time if
  `/data` doesn't exist (this dev machine's `/data` resolves unpredictably — see the
  session's earlier stray-file notes), so the edit was verified by careful reading
  plus `ast.parse` for a syntax check, a deliberate, stated exception to this
  project's normal "run it, don't just read it" verification discipline.
- [x] **6g. UI refinements** (§5 design principles) — staged individually, matching
  6c's own precedent; all four sub-items done.
  - [x] **Confidence as a first-class visual language** — closed a real inconsistency
    while building it: `Aetherius/console_data.py`'s `_compute_informal_commerce`
    calls the WhatsApp/handwritten-ledger/invoice/chama parse functions directly
    rather than through their connectors, so it has to compute each source's own
    confidence itself rather than inherit it from `ReadOnlyConnector._fetch()` — the
    handwritten-ledger and chama sections already did this (Build Phase 6d), but the
    WhatsApp and invoice sections silently didn't, an oversight caught by re-reading
    the function while designing this UI, not by a bug report. Fixed by adding the
    SAME confidence calculation each connector's own `_fetch()` uses (WhatsApp:
    binary "anything found"; invoice: `lines_structured / lines_scanned`) at this call
    site too, plus a NEW confidence value for the three analytics tools themselves
    (`velocity`/`inventory`/`concentration`, which had none at all before — the same
    "was there anything to compute over" measure `informal_commerce.tools`'s Tool
    wrappers already use, computed inline here since this call site invokes the bare
    functions rather than through those wrappers, to avoid a wasteful dict round-trip).
    UI: a new `confidenceBadge(value)` helper (`Aetherius/web/index.html`) — three
    bands (>=0.8 high/success, >=0.5 medium/warning, else low/danger) using the SAME
    tone colours severity flags already use, so confidence gets equal visual weight,
    not a footnote — placed in every Informal Commerce Signal section header and next
    to each source's provided/not-provided row. Verified with the same Node `vm`
    discipline as every other UI change: the real `build_console_data()` payload (all
    four sources at 100% confidence for the bundled example), a synthetic
    zero-confidence payload (renders the low/danger band), and the three raw badge
    thresholds (0.95/0.65/0.2/`null`) checked directly.
  - [x] **Human-in-the-loop panel + one-click evidence export** — built together,
    since the decision panel's own "record" action is naturally what the export ties
    back to (§5's `wasInformedBy` relation applied literally, not two disconnected
    features). New `Aetherius/console_data.py` functions:
    `record_underwriter_decision()`/`get_underwriter_decision()` persist to their own
    file (`/data/underwriter_decision.json`), deliberately never folded into the
    case-book file the evidence sections live in — structurally separate on disk, not
    just on screen. `build_evidence_decision_graph()` snapshots the CURRENT case's
    computed evidence (fraud_ring rings, cascade_risk over-exposed members,
    contradiction flags, informal_commerce's three analytics results — only sections
    that actually have something to show, so an empty case doesn't produce a graph
    full of empty nodes) into a fresh `audit.decision_graph.DecisionGraph`, then adds
    the recorded decision (if any) as its OWN node `caused_by` every evidence node
    present at export time — PROV-O's `wasInformedBy` relation applied literally:
    "this decision was informed by this evidence," never merged into it.
    `export_evidence_prov_o()` renders that graph with the EXISTING
    `audit.prov_export.to_prov_o()` (Build Phase 2, not a new export format invented
    for this). Three new routes on `Aetherius/app.py`: `POST /v1/console/decision`,
    `GET /v1/console/decision`, `GET /v1/console/evidence/export` (a real file
    download via `Content-Disposition: attachment`, not a JSON response a browser
    would just navigate to). UI: a second, sibling `.panel` on the Contradictions tab
    (`Aetherius/web/index.html`) — a decision `<select>` (approve/decline/request-
    more-info/escalate), a notes field, "Record decision", and "Export evidence
    (PROV-O)" — genuinely a separate bordered box in the DOM, not a CSS-only visual
    distinction, matching §5's explicit "never merged into" requirement at the
    structural level, not just styling. Honest scope, stated plainly: this graph is
    built freshly from already-computed section data at export/read time — it is NOT
    wired into the wedges' own computation functions, so it cannot show the
    intermediate reasoning steps a live `core.agent.Agent` run would record; a future
    pass that threads a persistent `DecisionGraph` through every wedge computation
    would supersede this, not just extend it. Verified directly (not assumed): the
    full record → read-back → invalid-decision-rejected → evidence-graph → PROV-O
    export chain against real `build_console_data()` output (confirms the causal
    `caused_by` link lands on the decision node, and the exported JSON-LD's
    `@graph` has the expected node count/kinds); the UI's record/export/status flow
    verified with the same Node `vm` discipline as every other change this session.
    `app.py`'s own edits verified by reading plus `ast.parse` only, the same stated
    exception as 6f's CORS change, for the same reason (the file's own destructive
    import-time side effects).
  - [x] **Workflow-native notifications** (Slack/Teams deep-linking) — resolved the
    "needs a real webhook target to build against honestly" concern by testing
    against a REAL local HTTP server (stdlib `http.server`, loopback, an OS-assigned
    port) rather than a mocked `urlopen` — genuine network I/O, the same "verify by
    running" discipline as everything else this session, without needing live Slack/
    Teams credentials to do it honestly. New `src/zacca_dcs/notifications/webhook.py`
    — stdlib-only HTTP (`urllib.request`, no new dependency, the same practice
    `governance/consent_store.py`'s own docstring states for its SQLite choice) with
    real retry/timeout handling and three payload formats: Slack (incoming-webhook
    `{"text": ...}` with a `<url|label>` mrkdwn deep link), Teams (`MessageCard` with
    an `OpenUri` action), and `"generic"` (a plain `{"text", "deep_link"}` body for a
    lender's own custom receiver). **A real bug caught by that real server, not a
    logic error visible from reading the code**: the first draft of the retry test
    reassigned `server._responses = [...]` after construction to script a
    failure-then-success sequence, but the request handler had captured the ORIGINAL
    list object in its closure at `__init__` time — reassigning the attribute
    afterward silently had no effect on already-running requests, so the "retries
    then succeeds" test recorded only one request and no error, and the
    "raises after exhausting retries" test didn't raise at all. Fixed by constructing
    a fresh server with its `responses` sequence supplied up front instead of mutating
    it after the fact — a test-harness bug, not a bug in `webhook.py` itself, but one
    that would have made a real retry-logic regression invisible had it shipped
    unnoticed. 10 new tests (payload shapes, real delivery, retry-then-succeed,
    exhausted-retries failure, unreachable host, end-to-end `notify_escalation`,
    unknown-platform rejection).

    Wired into the ONE place in this codebase that can actually fire it today: an
    "escalate" decision on the Contradictions tab's Underwriter Decision panel (the
    prior sub-item) calls a new `_notify_escalation_if_configured()` in
    `Aetherius/console_data.py` — silent (not an error) when
    `ZACCA_NOTIFICATION_WEBHOOK_URL` isn't set (the default; recording a decision
    never requires this), and best-effort when it is: a failed notification is logged
    and never unwinds into the caller, since the decision is already durably written
    to disk by the time the notification attempt runs — a Slack outage must never
    look like a lost decision. Deliberately NOT wired into `core.agent.Agent.run()`'s
    own `HUMAN_REVIEW` escalation path (§0's internal agent loop) — nothing in this
    deployment currently drives a case through that loop, so a hook there would be
    unexercised scaffolding rather than a real integration; stated as a natural next
    addition if/when the agent loop is wired into a live deployment, not silently
    skipped.

    The OTHER half of "deep-linking back to the relevant view" — the link has to
    actually resolve to something — required a genuinely new console capability that
    didn't exist before this pass: URL-hash tab routing. `Aetherius/web/index.html`'s
    `setActiveTab()` now reflects the active tab into `location.hash` via
    `history.replaceState` (chosen specifically over `location.hash =` to avoid
    spamming browser history on every tab click), and a new `applyTabFromHash()` runs
    on load and on `hashchange` to open whatever tab a link names — silently falling
    back to the page's own static default for an unrecognised or empty hash, rather
    than guessing. `https://<console-host>/#contradictions` now genuinely opens
    directly to that tab; before this pass every deep link in this plan's §5 wording
    would have landed on the homepage regardless of which tab it named. Verified with
    the same Node `vm` discipline: both directions (`setActiveTab` → hash,
    hash → `setActiveTab`), the `"chat"` special case (which reassigns the local `tab`
    variable to `"queue"` for view-switching purposes but must keep its OWN distinct
    hash, not collapse into `"#queue"`), and an unrecognised hash being silently
    ignored.

**§7's build order is now complete end to end (6a through 6g).** The three §8
questions below were never actually forced to a decision by real pilot-lender
feedback — see each one's own note on what got built instead and why that isn't the
same thing as the question being resolved.

## 8. Open questions — decisions needed before building, not engineering guesses

- Which informal-source connector should actually go first: WhatsApp, invoice,
  handwritten ledger, or chama ledger? (Plan above guesses WhatsApp on prevalence: worth
  confirming against real pilot-lender demand.) **What got built**: all four, staged
  individually across 6c — the "which first" question stopped mattering once building
  each one turned out to take about the same effort; still open which one a REAL pilot
  lender would actually supply first.
- MCP, OpenAI function-calling, or both, for the first external adapter? Depends on
  which lenders/partners are actually building copilots today. **What got built**:
  both (6e) — MCP first, then a unified OpenAI-style/generic-REST endpoint pair, since
  building the second turned out to mostly reuse the first's underlying `Tool`
  objects. Still genuinely unknown which one any given pilot partner's own copilot
  stack actually needs.
- Embeddable widget: iframe vs. web component — depends on the target LOS platforms
  pilot lenders actually run, which isn't known without a specific pilot engagement.
  **What got built**: neither, strictly — a plain `<script>` tag that injects scoped
  CSS and DOM directly into the host page (6f), sidestepping the iframe-vs-web-
  component choice entirely rather than answering it. That works for a lender willing
  to trust a third-party script running in their own page's context; an iframe would
  be the safer default for a lender who isn't, which is exactly the kind of
  requirement only a real pilot engagement would surface.

## 9. Explicit non-goals

- No OCR or document-AI built in-house — always consumes pre-extracted text.
- No frictionless, no-human-review transaction flow of the kind Spreedly's Agentic
  product implements — deliberately rejected, not merely unbuilt.
- No function anywhere in this plan that returns a score, an approval, or a decision.
