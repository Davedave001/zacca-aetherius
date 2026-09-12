# Deploying to Coolify (Hostinger VPS)

Read this before deploying — three things below are decisions I made or found while
preparing this, not defaults you should assume are someone else's problem.

## Architecture: one container, one product

Aetherius and the Zacca-DCS console are one product, not two — the console is the
front door, Aetherius's engine is what powers it. Still **one container, one process,
one port (7860)**: `api_app` (FastAPI) owns the routes below, and the full Gradio tab
interface is mounted onto that same app at `/gradio` (`gr.mount_gradio_app`), not run as
a separate server. There is no independently deployable "API-only" build — deploy
**one** Coolify application and attach **both** domains to it, same as before.

| Route | Serves |
|---|---|
| `GET /` | the console (`web/index.html`) — the primary UI |
| `POST /v1/chat` | real chat — calls `runtime.chat_and_update()`, the same function the Gradio Chat tab uses |
| `GET /v1/console/data` | Queue/Clusters/Cascades/Contradictions/Portfolio data — computed by actually running the `zacca_dcs` wedges in-process (see below), not hardcoded |
| `POST /v1/console/upload` | ingest a case file (the chat panel's paperclip button) — consent-checked, see "Uploading a real case" below |
| `POST /v1/console/consent/grant` | grant/replace a subject's consent record — required before their first upload |
| `POST /v1/console/portfolio/estimate-pd` | learned layer: estimate a segment's mean PD on demand (Admin tab's "Try a Segment" form) — segment-level only, no consent involved (not borrower data) |
| `POST /v1/console/decision` | record the underwriter's decision for the current case (Build Phase 6g) — structurally separate from every case-book section above, stored in its own file; an "escalate" decision fires a workflow-native Slack/Teams/generic-webhook notification if `ZACCA_NOTIFICATION_WEBHOOK_URL` is set (see `.env.example`) |
| `GET /v1/console/decision` | the current case's last recorded decision, `null` if none yet |
| `GET /v1/console/evidence/export` | one-click PROV-O evidence export (Build Phase 6g) — the case's current evidence plus the underwriter's decision (if any), causally linked; downloads as `zacca-evidence.json` |
| `GET /widget/zacca-widget.js` | the embeddable evidence widget (Build Phase 6f) — a lender drops `<script src=".../widget/zacca-widget.js" data-target="...">` into their own LOS page; it calls `GET /v1/console/data` from there, which is why that route now has CORS enabled (`ZACCA_WIDGET_ALLOWED_ORIGINS`, see `.env.example`) |
| `/gradio` | the full original Gradio tab interface (chat, telemetry, chess, creative suite, memory explorer, control panel, CDDA, etc.) — unchanged, just no longer the default landing page |
| `/substrate/*` | the Substrate bridge endpoints (heartbeat/memory/register/think/status), gated by `SUBSTRATE_SECRET` |

| Domain | Points to |
|---|---|
| `aetherius.zacca.ai` | this container, port 7860 → the console at `/` |
| `api-aetherius.zacca.ai` | the same container, same port — today this resolves to the same console at `/`, since it's one app. If you want this domain to serve *only* `/v1/chat` and `/substrate/*` and nothing else, that needs a path-based rule in Coolify's proxy — tell me if you want that; I didn't add it unasked. |

## The wedges run live, in this process — with one honest caveat

`zacca_dcs/` (a copy of `src/zacca_dcs/`, not a fork — see `sync_zacca_dcs.sh`) is
imported directly by `console_data.py`, which actually calls
`FraudRingGraph.detect_rings()`, `simulate_default()`, `detect()` (contradiction), and
`simulate_portfolio_losses()` on every request to `/v1/console/data`. Verified end to end
before pushing — ran the exact copy through Python and confirmed the computed severity
bands, cascade numbers, and portfolio VaR figures, not just that it imports cleanly.

`fraud_ring`'s response also carries the raw graph structure the ring rollup was computed
from — `nodes` (every application in the case) and `edges` (from `FraudRingGraph.edges()`,
the shared-identifier links) — for the Queue tab's "Network Snapshot" strip and the
Clusters tab's full connectivity graph: a force-directed canvas visualization (no
external graphing library — a ~60-line hand-rolled spring-embedder), colored by the
worst detected-ring severity each application belongs to. Same data as the `rings` list
already shown as flag cards, just visualized instead of only tabulated.

**The caveat:** by default, the *input* to those computations is a fixed example case
book (`console_data.py`'s `_default_*` functions), not a live lender data feed. Uploading
a real case file (below) replaces this, section by section — but there is still no
automated connector to a lender's live system (Build Phase 1's own "real per-pilot data
source" gap, see `PHASES.md`); every case currently gets in via a human uploading a file.
The console's JS fetches `/v1/console/data` on page load and overwrites the static
example markup with it; if the fetch fails for any reason (e.g. viewing `web/index.html`
outside this container, with no backend behind it), the original static markup stays
visible as a fallback.

## Uploading a real case

Click the paperclip in the Chat panel and pick a `.json` file shaped like
`example_case_upload.json` (included in this directory — a genuine, verified-computing
contradiction case, not a placeholder). The payload is one JSON object with any of these
top-level keys; sections you omit keep whatever they were before (the example, or a
prior upload) rather than resetting:

```json
{
  "fraud_ring":     { "applications": [...], "signals": [...] },
  "cascade_risk":   { "members": [...], "loans": [...], "links": [...], "origin_member_id": "M1" },
  "contradiction":    { "stated": {...}, "observed": {...}, "business_context": {...}, "livelihood": [{...}, ...] },
  "portfolio_risk":   { "assumptions": {...}, "macro": {...}, "segment": {...}, "events": {...} },
  "output_forecast":  { "herd": {...}, "horizon_months": 24 }
}
```

Field names match the Pydantic schemas exactly — `zacca_dcs/wedges/*/schema.py` and
`zacca_dcs/portfolio_risk/schema.py` are the source of truth; a field typo returns a 400
naming which section and field failed, not a silent wrong answer. `cascade_risk`'s
`origin_member_id` and `portfolio_risk`'s `macro` are both optional: omit the origin and
the console simulates the single most fragile member's default automatically
(`most_fragile()`); omit `macro` and the portfolio simulation runs on the raw, unadjusted
`mean_pd`.

`fraud_ring`'s `signals` entries accept two more optional fields, `source` and
`agent_id` (Build Phase 6b — `docs/agentic-tool-platform-plan.md`): a signal declaring
`"source": "authorized_agent"` marks it as coming from a known bookkeeping bot or
aggregator rather than an unrelated device. A shared identifier is excluded from
fraud-ring graph-building entirely only when *every* signal referencing it declares
`authorized_agent` — a mix still gets flagged in full. Omit both fields and behaviour is
identical to today (`source` defaults to `"unknown"`).

`contradiction`'s `livelihood` is optional and, when present, takes over from a
hand-authored `business_context` (both describe the same thing — the seasonal-tolerance
context — `livelihood` is just the more complete way to state it, as several concurrent
activities instead of one). Each entry is an `IncomeActivity`:

```json
{
  "livelihood": [
    { "activity_type": "formal_employment", "expected_monthly_contribution": 45000 },
    { "activity_type": "dairy_farming", "expected_monthly_contribution": 20000, "input_cost_monthly": 2000, "low_season_months": [1, 2], "low_season_factor": 0.5 }
  ]
}
```

`combined_business_context()` blends every activity's normal-vs-this-month net
contribution (gross minus `input_cost_monthly`) into one seasonal-tolerance factor, so a
large stable stream (the salary above) dampens a small seasonal one instead of either
being judged in isolation — see `zacca_dcs/wedges/contradiction/livelihood.py`.

`output_forecast` is optional and independent of `contradiction` — it's for applicants
with a livestock asset base worth projecting forward (a multi-year agricultural loan),
absent for everyone else. `herd` is a `HerdProfile`:

```json
{
  "output_forecast": {
    "herd": {
      "application_id": "F2201",
      "mature_female_count": 6,
      "immature_female_count": 2,
      "expectant_count": 3,
      "avg_monthly_milk_yield_per_mature": 250,
      "milk_price_per_litre": 45,
      "annual_calving_rate": 0.8,
      "annual_mortality_rate": 0.04
    },
    "horizon_months": 24
  }
}
```

`expectant_count` — animals already confirmed pregnant — calve on their own
already-elapsed gestation timeline; `annual_calving_rate`/`annual_mortality_rate` model
everything else going forward. The output is a deterministic month-by-month projection
(births minus deaths, compounded, not a trained model) of herd size and milk
output/income — physical-asset context for an underwriter, never a credit signal. See
`zacca_dcs/output_forecast/livestock.py` for the exact arithmetic and every modelling
assumption it states explicitly. `Aetherius/example_case_upload_livestock.json` is a
full worked example combining this with a `livelihood` profile.

Persisted at `/data/console_case_book.json` — survives a container restart, resets only
if you upload a new value for that section or the volume is wiped.

Every upload requires a `"consent"` block naming the subject it's about:

```json
{ "consent": { "subject_pseudo_id": "C0450" }, "contradiction": { ... } }
```

`save_case_book` looks that subject up in a real, persistent `ConsentStore`
(`zacca_dcs/governance/consent_store.py`, SQLite, `/data/consent_store.sqlite3`) and
refuses the upload with a `403` if there's no granted, in-scope, unexpired record
covering every section in the payload — the exact same `require_consent` every
`ReadOnlyConnector` uses, not a separate or weaker check for this path. `C0450` (the
bundled example's subject) is seeded automatically on first use so the sample works out
of the box; every other subject needs consent granted first:

```bash
curl -X POST https://aetherius.zacca.ai/v1/console/consent/grant \
  -H "Content-Type: application/json" \
  -d '{"subject_pseudo_id": "your-subject-id", "scope": ["contradiction", "cascade_risk"]}'
```

`scope` defaults to all four sections if omitted; `lawful_basis` defaults to `"consent"`
(the other DPA 2019 basis this system recognises is `"contract"`); `expires_at` is
optional (ISO 8601). **No auth in front of this endpoint** — same explicit "no auth on
this deployment" decision as everywhere else here (see the licensing/access-control
history in this file) — so treat the grant endpoint itself as sensitive until that
changes, not as a detail to overlook.

## Automated ingestion — no human has to click anything

`case_ingestion_poller.py` runs a background thread (started in `app.py`'s `__main__`,
same pattern as `initialize_mind`) that watches a directory — `/data/incoming` by
default, override with `CASE_INGESTION_DIR` — every `CASE_INGESTION_POLL_SECONDS`
(default 15) for `*.json` files shaped exactly like a manual upload (consent block
included). Each file is ingested through the **same** `save_case_book()` the paperclip
button calls — identical consent enforcement and validation, no separate or weaker
automated path — then moved to `processed/` on success or `rejected/` on failure, each
with a `.result.json` sidecar recording what happened, so nothing is silently reprocessed
or silently dropped.

**What's real vs. simulated, stated plainly:** the ingestion, validation, and consent
enforcement are real — verified end to end (a valid drop gets ingested and moved to
`processed/`; an unconsented drop gets rejected and moved to `rejected/` with the reason)
before this was wired in. What's simulated is the *source*: there is no real lender API
this polls — "the lender's system" is a directory on this container's own volume. Point
`CASE_INGESTION_DIR` at a real mounted export location (an SFTP mount, an S3 sync
target) once one exists, and nothing else about this module needs to change — it only
ever reads files already sitting in a directory, it never reaches out to a network
endpoint on its own.

## Learned layer — segment-level PD estimation

Explicit product decision (not a default extension): the trained/learned layer now also
covers `portfolio_risk`, alongside the deterministic wedges, via
`zacca_dcs/portfolio_risk/learned_pd.py`. It estimates a **segment's** mean PD — an
institution type (SACCO / digital lender / MFI) plus its portfolio profile (avg loan
size/tenure, historical late-payment rate, book growth) — from a hand-rolled logistic
regression trained on synthetic loan-level scenarios. This is the same boundary
`simulation.py` already enforces: the unit of analysis is a segment, never an individual
borrower. `SegmentProfile` (`zacca_dcs/portfolio_risk/schema.py`) has no borrower-level
field, structurally and by test (`test_learned_pd.py`).

The estimate is additive, not a replacement: `portfolio_risk`'s `mean_pd` stays a
lender-supplied assumption exactly as before, and the optional `"segment"` block in an
uploaded case (see the JSON shape above) produces a *second*, side-by-side risk profile
computed at the learned PD instead — the Portfolio tab renders both. Query it ad hoc via
`POST /v1/console/portfolio/estimate-pd`:

```bash
curl -X POST https://aetherius.zacca.ai/v1/console/portfolio/estimate-pd \
  -H "Content-Type: application/json" \
  -d '{"segment": {"institution_type": "digital_lender", "avg_loan_size": 15000, "avg_tenure_months": 3, "historical_late_payment_rate": 0.15, "portfolio_growth_rate_pct": 40.0}}'
```

Synthetic-only until a pilot lender's real segment history exists, stated in
`learned_pd.py`'s own docstring — same honesty pattern as the confidence layer's
`training.py`. Nothing downstream needs to change when real data replaces it.

## Real-time event layer — weather/election/market shocks

`zacca_dcs/portfolio_risk/events.py` is the "Palantir-style real-time decisioning" piece
of the product framework: `MacroIndicators` moves quarterly, but a declared drought, an
election period, or a fuel-price spike can shift a specific sector's risk within days.
An `EventShock` is a dated, sector/region-scoped, already-assigned PD adjustment;
`real_time_adjusted_pd()` layers active shocks on top of the existing macro baseline
WITHOUT changing `macro_adjusted_pd()` itself — pure composition. Same boundary as
everything else here: it moves a portfolio-segment baseline, never an individual
borrower's score.

**Stated plainly, same honesty pattern as the automated-ingestion caveat above:**
`EventFeedConnector` is the pluggable interface a real news/weather/election API would
implement — today it's backed by a manually curated event list passed in at
construction, not a live feed. Point it at a real source later (a weather-agency API, an
election-calendar feed) and nothing downstream changes.

Add an `"events"` block to `portfolio_risk` in an uploaded case — additive to the macro
layer, producing a *third* side-by-side risk profile the Portfolio tab renders next to
the lender-supplied and learned-PD ones:

```json
{
  "portfolio_risk": {
    "assumptions": { "n_loans": 1000, "avg_loan_size": 40000, "mean_pd": 0.10 },
    "events": {
      "shocks": [
        {
          "event_type": "weather",
          "description": "Drought declared in Kajiado County",
          "sector": "agriculture",
          "region": "Kajiado",
          "pd_multiplier_addon": 0.15,
          "start_date": "2026-03-01",
          "end_date": "2026-06-30"
        }
      ],
      "as_of": "2026-04-01",
      "sector": "agriculture",
      "region": "Kajiado"
    }
  }
}
```

`sector`/`region` on the query narrow which events apply — an event with `sector: null`
(or `region: null`) applies regardless of what's queried; a sector-scoped event only
applies when the query's sector matches or is itself unspecified. Only events whose
`start_date`/`end_date` window contains `as_of` are active. The bundled default example
(no upload needed) shows a nationwide election-period shock active around August 2026.

**Keeping the zacca_dcs copy in sync:** `zacca_dcs/` here is a plain file copy of
`../src/zacca_dcs`, made necessary because Coolify's Docker build context is
`Aetherius/` only and Docker cannot `COPY` from outside its build context. Run
`./sync_zacca_dcs.sh` after any change to `src/zacca_dcs/` and commit the result — it
will silently drift otherwise.

## Coolify setup steps

1. **New Resource → Application → Dockerfile** (or "Docker Compose" if you'd rather use
   `docker-compose.yml` directly — both work; the Dockerfile path is what Coolify's own
   domain/SSL management integrates with most directly).
2. **Repository:** `https://github.com/Davedave001/zacca-aetherius`, branch `main`.
3. **Base directory / build context:** `Aetherius/` — this is a monorepo; point Coolify
   at this subdirectory specifically, not the repo root.
4. **Dockerfile path:** `Aetherius/Dockerfile`.
5. **Port:** `7860` (matches `EXPOSE 7860` / Gradio's `server_port` in `app.py`).
6. **Domains:** add both `aetherius.zacca.ai` and `api-aetherius.zacca.ai`, both pointed
   at port 7860 (see the table above). Coolify issues Let's Encrypt certs for each
   automatically once DNS for both points at the VPS.
7. **Persistent storage:** mount a volume at `/data`. The app hard-checks for this at
   boot (`app.py` line 6-8) and exits immediately if it's missing — this isn't optional.
   **Leave the volume empty on first deploy** — that was an explicit decision on this
   deployment (see "What's deliberately excluded" below), not a default.
8. **Environment variables:** copy every entry from `.env.example` into Coolify's env
   panel for this application, filling in real values. `GEMINI_API_KEY` is the one that
   matters most — without it the app boots but logs "CRITICAL WARNING... The AI will
   crash" and chat won't work.
9. Deploy. First boot will take a while — even the CPU-only `torch`/`transformers`
   install is a real download; watch the build logs.

## What's deliberately excluded from this deployment

- **`My_AI_Library/`** (~20 copyrighted algebra textbooks — Axler's *Linear Algebra Done
  Right* among them, confirmed present via `find`/`du` while preparing this) — excluded
  from the Docker image via `.dockerignore` and never added to the `/data` volume.
  `LICENSE-THIRD-PARTY.md` at the repo root documents this exact content as something
  that must never travel into the product; that rule applies here with more force than
  where it was originally written (a sibling `Aetherius-reference/` folder), since this
  is the full app, not a curated slice.
- **A seeded memory/genesis library.** The `/data` volume starts empty on this
  deployment — no `seed_memories.zip`, no copied-in export. `LICENSE-THIRD-PARTY.md`
  documents the real Aetherius memory library as containing confirmed raw PII and the
  textbook content above; starting empty avoids the Memory Explorer tab (which browses
  and serves downloads from `/data/Memories` with **no authentication**) exposing any of
  that. If you later want real memory content loaded, tell me what and I'll check it
  against that same document first.
- **Authentication.** Confirmed and accepted as intentional for this deployment: chat,
  the memory file browser/downloader, and system controls (boot/stop/reset/"Run
  Assimilation Protocol") are reachable by anyone with the URL. If that changes, the
  right layer is Coolify's own basic-auth middleware or a reverse-proxy rule in front of
  both domains — ask and I'll wire it up.
- **GPU / local model inference.** `SPACES_ZERO_GPU` is intentionally left unset.
  `services/local_inference.py` gates the local 32B model behind that variable; unset,
  `run_inference()` always returns `None` and the app runs on the Gemini API path
  instead (already fully wired in `services/config.py`). Setting `SPACES_ZERO_GPU` on a
  VPS with no actual GPU would not add capability — the local-model code still expects
  real CUDA hardware most Hostinger VPS plans don't have.

## The standing licensing note, stated once more plainly

This app (`Aetherius/`) is the actual Aetherius reference engine — dual-licensed CC
BY-NC-SA (non-commercial) + AGPL-3.0 (network-use copyleft), per
`LICENSE-THIRD-PARTY.md` §1, which also documents the IP contribution into the parent
corporation as **not yet executed** as of that document. Deploying it live under a
company domain puts real AGPL/non-commercial exposure into effect the moment it's
reachable over the network — this repo's own `.gitignore` already encodes "never commit
until the IP contribution is executed" for a smaller, curated sibling folder
(`Aetherius-reference/`); the same reasoning covers this folder, which is larger and
carries more surface area (including the textbook library above). I'm building and
pushing this because it was explicitly requested after I raised this twice — flagging it
here a third time, plainly, because it's now about to become a live, public deployment
rather than code sitting in a private repo, which is a materially different point of
exposure. If the IP contribution has since been executed, this is moot and you can
ignore this section.
