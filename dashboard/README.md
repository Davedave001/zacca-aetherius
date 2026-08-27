# Zacca-DCS Dashboard

Local-agent mode's dashboard — the one new UI surface a lender sees (see
`../src/zacca_dcs/deployment/dashboard/README.md` for what it's meant to show and why).

**Status: UI-fidelity first pass, front-end only.** Built ahead of Build Phase 4's default
sequencing at explicit user direction — Phase 4 is otherwise gated on a validated
hosted-mode pilot (see `../PHASES.md`). Nothing here is wired to a backend yet.

## What's here

A single self-contained file, no build step, no dependencies beyond a Google Fonts link
(IBM Plex Sans / IBM Plex Mono):

```
dashboard/
  index.html   # the entire console: markup, styles, and interaction logic inline
```

Open it directly in a browser (`file://.../dashboard/index.html`) or serve it statically —
nothing else is required.

## What's real vs. mocked

- **Real, matches the shipped backend's shape:** the Queue screen's data fields (ring
  severity/score, contradiction reason codes, cascade exposure, portfolio risk metrics)
  mirror the exact response shapes of `deployment/api/app.py`'s endpoints
  (`/v1/wedges/fraud-ring/detect`, `/v1/wedges/cascade-risk/analyze`,
  `/v1/wedges/contradiction/detect`, `/v1/portfolio-risk/simulate`).
- **Hardcoded for this pass:** all displayed values are static, matching the reference
  mock exactly — nothing calls the hosted API yet.
- **Mocked interaction:** the chat panel appends messages locally and replies with a
  canned "not wired yet" response after a short delay (see the `sendChatMessage`
  function's `TODO`). There is no generic chat/agent endpoint in `deployment/api/app.py`
  yet — only the three wedge-specific ones — so this is the honest gap: a hosted
  `/v1/agent/chat` surface over `core/agent.py`'s `Agent.run()` would need to exist before
  this panel can be real.
- **Unbuilt tabs:** Clusters / Cascades / Contradictions / Portfolio / Admin show a
  placeholder panel rather than invented screens — only the Queue view (the one in the
  reference image) was built to exact fidelity.

## Next steps, in order

1. Wire the Queue/Detail panels to the three existing `/v1/wedges/...` endpoints and the
   Portfolio strip to `/v1/portfolio-risk/simulate` (all already built and tested).
2. Add a generic chat/agent endpoint to `deployment/api/app.py` before the chat panel can
   be anything more than a mock.
3. Design and build the Clusters / Cascades / Contradictions / Portfolio full-page views
   (today only the unified Queue screen exists).
