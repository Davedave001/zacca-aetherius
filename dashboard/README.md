# Moved

This console now lives at **`Aetherius/web/index.html`** and is served directly by the
Aetherius engine's own FastAPI app at `/` (see `Aetherius/app.py`).

**Why it moved:** Aetherius (the reference engine) and this console are one product now,
not two separate things — the console is the front door; Aetherius's full Gradio tab
interface (chess, memory explorer, control panel, telemetry, etc.) is still fully
present, just relocated to `/gradio` instead of `/`. See `Aetherius/DEPLOYMENT.md` for
the merged architecture and route map.

The chat panel now calls a real endpoint (`POST /v1/chat`) backed by
`runtime.chat_and_update()` — the same function Aetherius's own Gradio Chat tab uses —
instead of the earlier front-end-only mock.
