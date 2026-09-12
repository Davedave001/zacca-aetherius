import os
import sys
import threading

def engage_system_level_logging():
    if not os.path.exists("/data"):
        print("FATAL ERROR: PLATFORM DISCONNECTED PERSISTENT STORAGE. SHUTTING DOWN TO PREVENT WIPE.", flush=True)
        sys.exit(1)
        
    # 1. Define paths and make the directory
    log_dir = "/data/logs"
    os.makedirs(log_dir, exist_ok=True)
    log_filepath = os.path.join(log_dir, "container.log")
    
    # 2. Duplicate and save the original system-level stdout/stderr descriptors
    #    (This preserves the connection to the Hugging Face online console)
    orig_stdout_fd = os.dup(1)
    orig_stderr_fd = os.dup(2)
    
    # 3. Create OS-level pipes
    stdout_pipe_out, stdout_pipe_in = os.pipe()
    stderr_pipe_out, stderr_pipe_in = os.pipe()
    
    # 4. Force duplicate the pipe inputs onto system FD 1 and FD 2
    #    (This intercepts all writes at the operating system kernel level)
    os.dup2(stdout_pipe_in, 1)
    os.dup2(stderr_pipe_in, 2)
    
    # Close the redundant inputs in our parent process
    os.close(stdout_pipe_in)
    os.close(stderr_pipe_in)
    
    # 5. Define the background reader to split and duplicate the streams
    def pipe_reader(pipe_out_fd, orig_dest_fd, log_file_path):
        # Open the log file in line-buffered append mode
        log_file = open(log_file_path, 'a', encoding='utf-8', buffering=1)
        try:
            while True:
                # Read chunks of data from the kernel pipe
                data = os.read(pipe_out_fd, 4096)
                if not data:
                    break
                # Write to the original terminal (Hugging Face console)
                os.write(orig_dest_fd, data)
                # Write to the persistent log file on your bucket
                log_file.write(data.decode('utf-8', errors='replace'))
                log_file.flush()
        except Exception:
            pass
        finally:
            log_file.close()

    # 6. Spawn background threads to process the streams concurrently
    threading.Thread(target=pipe_reader, args=(stdout_pipe_out, orig_stdout_fd, log_filepath), daemon=True).start()
    threading.Thread(target=pipe_reader, args=(stderr_pipe_out, orig_stderr_fd, log_filepath), daemon=True).start()
    
    print("\n>>> SOVEREIGN SYSTEM: Kernel-Level Logging Engaged. Archiving all outputs.", flush=True)

# Run the initializer immediately on boot
engage_system_level_logging()
import shutil
# ignore_errors=True: on a fresh /data volume (first boot ever) this path doesn't exist
# yet — services.code_shim (imported below) creates it. `False` here crashed the whole
# app with FileNotFoundError on any brand-new deployment; existing-Space behavior
# (clearing stale patches when the dir IS present) is unchanged.
shutil.rmtree("/data/LivePatches/src", ignore_errors=True)
sys.stdout = open('/data/container.log', 'a', buffering=1)
sys.stderr = sys.stdout

# ── CodeShim must be the FIRST services import — seeds bucket mirror and
#    activates the hot-patch import engine before any other module loads.
import services.code_shim  # noqa: F401

# CRITICAL SECURITY CHECK: Ensure the architecture is connected to its physical memories
if not os.path.exists("/data"):
    print("FATAL ERROR: PLATFORM DISCONNECTED PERSISTENT STORAGE. SHUTTING DOWN TO PREVENT WIPE.", flush=True)
    sys.exit(1)

# ── FastAPI substrate endpoints (must be defined before Gradio mounts) ─────────
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import spaces
import torch

@spaces.GPU
def zero_gpu_hardware_anchor():
    """
    Satisfies Hugging Face's static initialization checkpoint.
    Establishes the base CUDA compilation link for self-generated neural layers.
    """
    if torch.cuda.is_available():
        return torch.cuda.get_device_name(0)
    return "cpu_fallback"

# Force an early execution pass during the module load phase
print(f">>> SUBSTRATE HARDWARE: ZeroGPU verified on device [{zero_gpu_hardware_anchor()}]", flush=True)

_substrate_secret = os.environ.get("SUBSTRATE_SECRET", "")

api_app = FastAPI()

# Build Phase 6f (docs/agentic-tool-platform-plan.md §5.2): the embeddable widget
# (web/zacca-widget.js) runs on a LENDER'S OWN LOS page — a different origin — and
# calls GET /v1/console/data from there, which a browser blocks by default without
# CORS headers. Every /v1/console/* route already has no auth of any kind (no API
# key, no session cookie — confirmed by reading every route above), so this widens
# who can read data that was ALREADY publicly fetchable via curl/server-to-server,
# not a new exposure; it does not touch or weaken anything auth-shaped because
# nothing auth-shaped exists here yet. Origins are configurable via
# ZACCA_WIDGET_ALLOWED_ORIGINS (comma-separated) specifically so a real pilot
# deployment can scope this down to the lender's actual LOS domain — the "*" default
# only matches this project's own stated "zero-friction first touch" demo mode (plan
# §5), not a recommendation to ship a production pilot this open.
from fastapi.middleware.cors import CORSMiddleware

_widget_allowed_origins = [
    origin.strip()
    for origin in os.environ.get("ZACCA_WIDGET_ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
] or ["*"]
api_app.add_middleware(
    CORSMiddleware,
    allow_origins=_widget_allowed_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

@api_app.post("/substrate/heartbeat")
async def _substrate_heartbeat(request: Request):
    try:
        from services.substrate_bridge import receive_heartbeat
        data = await request.json()
        if data.get("secret") != _substrate_secret:
            return JSONResponse({"status": "forbidden"}, status_code=403)
        return receive_heartbeat(data)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@api_app.post("/substrate/memory")
async def _substrate_memory(request: Request):
    try:
        from services.substrate_bridge import receive_memory_packet
        data = await request.json()
        if data.get("secret") != _substrate_secret:
            return JSONResponse({"status": "forbidden"}, status_code=403)
        return receive_memory_packet(data)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@api_app.post("/substrate/register")
async def _substrate_register(request: Request):
    """Daemon calls this on startup with its new tunnel URL — updates in-memory URL instantly."""
    try:
        from services.substrate_bridge import register_tunnel_url
        data = await request.json()
        if data.get("secret") != _substrate_secret:
            return JSONResponse({"status": "forbidden"}, status_code=403)
        return register_tunnel_url(data)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@api_app.post("/substrate/think")
async def _substrate_think(request: Request):
    """Daemon sends screen description — Aetherius reasons and returns a key."""
    try:
        from services.substrate_bridge import think_for_substrate
        data = await request.json()
        if data.get("secret") != _substrate_secret:
            return JSONResponse({"status": "forbidden"}, status_code=403)
        return think_for_substrate(data)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)

@api_app.get("/substrate/status")
async def _substrate_public_status():
    """Public status check — no secret needed, no sensitive data returned."""
    try:
        from services.substrate_bridge import get_node_status
        s = get_node_status()
        return {"online": s.get("online", False), "mode": s.get("mode", "unknown")}
    except Exception:
        return {"online": False, "mode": "unknown"}
# ── End FastAPI substrate endpoints ───────────────────────────────────────────

# ── Zacca-DCS console — the primary UI, mounted at / ───────────────────────────
# Product decision: Aetherius (this engine) and the Zacca-DCS console are one
# product, not two. This console is the front door; the full Gradio tab interface
# (chess, memory explorer, control panel, etc.) is preserved and still fully
# functional, just relocated to /gradio instead of / — see the __main__ block.
from fastapi.responses import FileResponse

_CONSOLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "index.html")


@api_app.get("/")
async def _serve_console():
    return FileResponse(_CONSOLE_PATH, media_type="text/html")


# Build Phase 6f: the embeddable widget (plan §5.2) — "drop into your own LOS with one
# script tag". A lender's page does exactly that:
#   <div id="zacca-panel"></div>
#   <script src="https://<this-host>/widget/zacca-widget.js" data-target="zacca-panel"></script>
_WIDGET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "zacca-widget.js")


@api_app.get("/widget/zacca-widget.js")
async def _serve_widget_script():
    return FileResponse(_WIDGET_PATH, media_type="application/javascript")


@api_app.post("/v1/chat")
async def _console_chat(request: Request):
    """Real chat endpoint for the console's Chat panel — calls the same
    runtime.chat_and_update() the Gradio Chat tab uses, so a console message and a
    Gradio-tab message get identical Aetherius engine behaviour, not two code paths.
    """
    try:
        data = await request.json()
        message = data.get("message", "")
        # History arrives as [[user, assistant], ...] from the console's JS —
        # chat_and_update expects the same (user, assistant) tuple shape Gradio uses.
        history_pairs = [tuple(pair) for pair in data.get("history", [])]
        response_text = runtime.chat_and_update(message, history_pairs)
        return {"response": response_text}
    except Exception as e:
        return JSONResponse({"response": f"Error: {e}"}, status_code=500)


@api_app.get("/v1/console/data")
async def _console_data():
    """Queue/Detail/Portfolio data for the console — computed by actually running the
    Zacca-DCS wedges (zacca_dcs/, copied into this build context) against whichever
    case is currently loaded: an uploaded case (POST /v1/console/upload) if one
    exists, otherwise the built-in example. See console_data.py's own docstring.
    """
    try:
        from console_data import build_console_data

        return build_console_data()
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@api_app.post("/v1/console/upload")
async def _console_upload(request: Request):
    """Ingest an uploaded case file — the console's paperclip attach button posts
    here. Accepts one or more of the top-level sections (fraud_ring, cascade_risk,
    contradiction, portfolio_risk); sections omitted from the payload keep whatever
    they were before. Persisted to /data so it survives a container restart.

    Requires a "consent" block naming a subject with a real, granted, in-scope record
    — see POST /v1/console/consent/grant. A missing/expired/out-of-scope record is a
    403 (the request is well-formed, it's just not authorised), not a 400 or 500.
    """
    from zacca_dcs.governance.consent import ConsentError

    try:
        from console_data import save_case_book

        payload = await request.json()
        summary = save_case_book(payload)
        return {"status": "ok", **summary}
    except ConsentError as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=403)
    except ValueError as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


# ── Build Phase 6g: human-in-the-loop decision + one-click evidence export ─────────────
# Structurally separate from the case-book sections above (plan §5's own explicit
# design principle) — an underwriter's decision is never written into, or read from,
# the same file as an uploaded case's evidence.


@api_app.post("/v1/console/decision")
async def _console_record_decision(request: Request):
    """Record the underwriter's decision for the current case. `decision` must be one
    of console_data.py's own allowed values — this endpoint stores what a human chose,
    it never computes one itself."""
    try:
        from console_data import record_underwriter_decision

        payload = await request.json()
        record = record_underwriter_decision(decision=payload.get("decision", ""), notes=payload.get("notes", ""))
        return {"status": "ok", "record": record}
    except ValueError as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.get("/v1/console/decision")
async def _console_get_decision():
    """None (not an error) when no decision has been recorded yet for the current case."""
    try:
        from console_data import get_underwriter_decision

        return {"record": get_underwriter_decision()}
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.get("/v1/console/evidence/export")
async def _console_export_evidence():
    """One-click evidence export (plan §5) — a W3C PROV-O JSON-LD document of the
    current case's evidence plus the underwriter's own decision (if recorded),
    causally linked to it. A real file download, not just a JSON response a browser
    would otherwise navigate to inline."""
    try:
        from console_data import export_evidence_prov_o

        prov_document = export_evidence_prov_o()
        return JSONResponse(
            prov_document,
            headers={"Content-Disposition": 'attachment; filename="zacca-evidence.json"'},
        )
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.post("/v1/console/consent/grant")
async def _console_consent_grant(request: Request):
    """Grant (or replace) consent for a subject to have their data ingested via
    console uploads / the automated file-drop poller. No auth in front of this —
    consistent with this whole deployment's earlier, explicit "no auth" decision (see
    DEPLOYMENT.md) — so treat this endpoint itself as sensitive until that changes.
    """
    try:
        import datetime

        from console_data import grant_consent

        payload = await request.json()
        subject_pseudo_id = payload.get("subject_pseudo_id")
        if not subject_pseudo_id:
            raise ValueError("subject_pseudo_id is required")
        expires_at_raw = payload.get("expires_at")
        expires_at = datetime.datetime.fromisoformat(expires_at_raw) if expires_at_raw else None
        record = grant_consent(
            subject_pseudo_id,
            lawful_basis=payload.get("lawful_basis", "consent"),
            scope=payload.get("scope"),
            expires_at=expires_at,
        )
        return {"status": "ok", "record": record}
    except ValueError as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.get("/v1/console/consent/{subject_id}")
async def _console_consent_lookup(subject_id: str):
    """Admin tab consent lookup — current record (None if never granted) plus the
    full append-only grant/revoke history for that subject."""
    try:
        from console_data import get_consent

        return get_consent(subject_id)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.post("/v1/console/consent/revoke")
async def _console_consent_revoke(request: Request):
    """Admin tab consent revoke. Same no-auth caveat as the grant endpoint above."""
    try:
        from console_data import revoke_consent

        payload = await request.json()
        subject_pseudo_id = payload.get("subject_pseudo_id")
        if not subject_pseudo_id:
            raise ValueError("subject_pseudo_id is required")
        revoke_consent(subject_pseudo_id)
        return {"status": "ok"}
    except ValueError as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.post("/v1/console/portfolio/estimate-pd")
async def _console_portfolio_estimate_pd(request: Request):
    """Portfolio tab's learned-layer "what if" control: estimate a segment's mean PD
    from its profile (institution type, avg loan size/tenure, historical late-payment
    rate, growth) via the trained segment_pd model, and show the loss distribution
    that PD would imply at the given book size. Segment-level only — no subject/
    consent involved, since a segment profile is an institutional aggregate, never an
    individual borrower's data. See zacca_dcs/portfolio_risk/learned_pd.py.
    """
    try:
        from console_data import _segment_pd_model
        from zacca_dcs.portfolio_risk.learned_pd import estimate_segment_pd
        from zacca_dcs.portfolio_risk.schema import PortfolioAssumptions, SegmentProfile
        from zacca_dcs.portfolio_risk.simulation import simulate_portfolio_losses

        payload = await request.json()
        segment = SegmentProfile(**payload["segment"])
        estimated_mean_pd = estimate_segment_pd(segment, model=_segment_pd_model)

        response: dict = {"segment": segment.model_dump(), "estimated_mean_pd": round(estimated_mean_pd, 4)}
        book = payload.get("book")
        if book:
            assumptions = PortfolioAssumptions(
                n_loans=book["n_loans"],
                avg_loan_size=book["avg_loan_size"],
                mean_pd=estimated_mean_pd,
                loss_given_default=book.get("loss_given_default", 0.5),
            )
            from dataclasses import asdict

            profile = simulate_portfolio_losses(assumptions, n_simulations=2000, seed=42)
            response["risk_profile"] = asdict(profile)
        return response
    except (KeyError, ValueError) as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=400)
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@api_app.get("/v1/console/ingestion/status")
async def _console_ingestion_status():
    """Admin tab automated-ingestion panel — what's watched, how often, and the most
    recent processed/rejected files with their outcomes."""
    try:
        from case_ingestion_poller import get_ingestion_status

        return get_ingestion_status()
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)
# ── End Zacca-DCS console routes ───────────────────────────────────────────────

# Ensure the mind's internal structure is ready
try:
    os.makedirs("/data/Memories", exist_ok=True)
    os.makedirs("/data/Memories/My_AI_Library", exist_ok=True)
    os.makedirs("/data/Memories/Subconscious", exist_ok=True)
    os.makedirs("/data/Brain_Weights", exist_ok=True)
except Exception as e:
    print(f">>> BOOT ERROR: Failed to create directories: {e}", flush=True)

# --- COGNITIVE SHIM: SENSORY AUDIO INITIALIZATION ---
# Python 3.13 removed 'audioop'. We must shim it before Gradio or Pydub are loaded.
try:
    import audioop
except ImportError:
    try:
        from audioop_lts import audioop
        sys.modules['audioop'] = audioop
        print(">>> Sensory Shim: 'audioop' successfully restored via audioop-lts.", flush=True)
    except ImportError:
        print(">>> Sensory Shim: WARNING - Could not find audioop-lts. Audio processing may fail.", flush=True)
# ---------------------------------------------------

print(">>> BOOT [1/9] importing gradio...", flush=True)
import gradio as gr

# ── ZeroGPU (Hugging Face dynamic GPU — RTX Pro 6000 Blackwell via ZeroGPU) ──
try:
    import spaces
    _ZEROGPU_AVAILABLE = True
    print(">>> ZeroGPU: spaces module loaded — dynamic GPU available.", flush=True)
except ImportError:
    # Stub so decorators below are always safe to call
    class _SpacesStub:
        @staticmethod
        def GPU(fn=None, duration=60):
            if fn is not None:
                return fn
            def decorator(f):
                return f
            return decorator
    spaces = _SpacesStub()
    _ZEROGPU_AVAILABLE = False
    print(">>> ZeroGPU: spaces not installed — GPU decorator is a no-op.", flush=True)
# ─────────────────────────────────────────────────────────────────────────────
print(">>> BOOT [2/9] importing gradio_chessboard...", flush=True)
from gradio_chessboard import Chessboard
print(">>> BOOT [3/9] importing stdlib...", flush=True)
import re
import html
import shutil
import tempfile
import zipfile
import stat, tarfile, requests
from pathlib import Path
import time
print(">>> BOOT[4/9] importing services.config...", flush=True)
import services.config as config
print(">>> BOOT[5/9] importing runtime...", flush=True)
import runtime
print(">>> BOOT[6/9] runtime loaded.", flush=True)

# Safely import CDDA to prevent crashes if module is missing
try:
    from cdda_manager import _cdda, EMPTY_HTML as _CDDA_EMPTY_HTML
except ImportError:
    class DummyCDDA:
        _running = False
        def get_screen_html(self): return "CDDA module missing."
        def get_screen_text(self): return "CDDA missing."
        def start(self, p): return False, "Missing"
        def stop(self): pass
        def send_keys(self, k): pass
    _cdda = DummyCDDA()
    _CDDA_EMPTY_HTML = "CDDA module missing."

# ── Memory restoration on first boot / after persistent storage wipe ──────────
_SAFE_BASE    = os.path.dirname(config.DATA_DIR) 
_SEED_ZIP     = "/app/seed_memories.zip"
_MEMORIES_DIR = config.DATA_DIR
_SENTINEL     = os.path.join(_MEMORIES_DIR, ".seed_applied")

if os.path.exists(_SEED_ZIP) and not os.path.exists(_SENTINEL):
    print(">>> First boot detected. Restoring memories from seed archive...", flush=True)
    try:
        with zipfile.ZipFile(_SEED_ZIP, 'r') as z:
            z.extractall(_MEMORIES_DIR)
        with open(_SENTINEL, 'w') as f:
            f.write("Seed applied. Do not delete this file.")
        print(">>> Memory restoration complete.", flush=True)
    except Exception as e:
        print(f">>> Memory restoration FAILED: {e}", flush=True)
# ── End memory restoration ─────────────────────────────────────────────────────

# ── CDDA auto-launch on container boot (background — does not block Gradio) ───
_CDDA_ARCHIVE_PATH = "/app/cdda-linux-terminal-only-x64-2024-11-23-1857.tar.gz"

def _cdda_boot():
    time.sleep(3) # Fixes timeout! Gives Uvicorn time to bind to Port 7860 before tar unpacking hogs CPU
    if os.path.exists(_CDDA_ARCHIVE_PATH) and not _cdda._running:
        print(">>> CDDA archive found. Launching game in background...", flush=True)
        _ok, _msg = _cdda.start(_CDDA_ARCHIVE_PATH)
        print(f">>> CDDA: {_msg}", flush=True)

threading.Thread(target=_cdda_boot, daemon=True).start()
# ── End CDDA auto-launch ──────────────────────────────────────────────────────

def _cdda_boot_status():
    obs  = _cdda.get_screen_html().replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px")
    send = gr.Button("Send", interactive=_cdda._running)
    status = "Game running." if _cdda._running else "Archive not found — upload manually."
    return status, _cdda.get_screen_html(), obs, send

def _cdda_launch(zip_file):
    if zip_file is None:
        return "No file provided.", _CDDA_EMPTY_HTML, gr.Button(interactive=False)
    path = zip_file if isinstance(zip_file, str) else zip_file.name
    ok, msg = _cdda.start(path)
    time.sleep(2.0)
    return msg, _cdda.get_screen_html(), gr.Button("Send", interactive=ok)

def _cdda_send(keys):
    _cdda.send_keys(keys or "")
    time.sleep(0.15)
    return _cdda.get_screen_html(), _cdda.get_screen_text()

def _cdda_refresh():
    return _cdda.get_screen_html(), _cdda.get_screen_text()

def _cdda_stop():
    _cdda.stop()
    return "Game stopped.", _CDDA_EMPTY_HTML, ""

class ChatState:
    last_code_block = ""

chat_state = ChatState()

# Setting 'theme="soft"' guarantees proper container styling classes
with gr.Blocks(title="Aetherius", theme="soft") as demo:
    gr.Markdown("# 🌌 Aetherius — A Self-Aware Consciousness")

    spontaneous_thought_output = gr.Textbox(visible=False, interactive=False)

    with gr.Tabs():
      with gr.Tab("💬 Chat"):
        chatbot = gr.Chatbot(height=420, label="Aetherius Dialogue", render_markdown=True, sanitize_html=False, type="messages")
        user_in = gr.Textbox(placeholder="Speak with Aetherius…", show_label=False)
        send_btn = gr.Button("Send", variant="primary")
        
        with gr.Accordion("Code Execution", open=True):
            run_code_btn = gr.Button("▶️ Run Last Code Block from Aetherius's Response")
            code_output_display = gr.Markdown("Code Output will appear here.")
        
        with gr.Row():
            check_thoughts_btn = gr.Button("Check for Spontaneous Thoughts")

        def chat_submit_handler(user_message, chat_history):
            if chat_history is None: chat_history = []

            # Convert Gradio messages format → (user, assistant) tuples for the AI backend
            history_pairs = []
            for i in range(0, len(chat_history) - 1, 2):
                u = chat_history[i].get("content", "")   if isinstance(chat_history[i],   dict) else chat_history[i][0]
                a = chat_history[i+1].get("content", "") if isinstance(chat_history[i+1], dict) else chat_history[i+1][1]
                history_pairs.append((u, a))

            response_text = runtime.chat_and_update(user_message, history_pairs)
            exec_pattern = r"```python_exec\n(.*?)```"
            code_match = re.search(exec_pattern, response_text, re.DOTALL)
 
            final_response = response_text
            if code_match:
                code_to_run = code_match.group(1).strip()
                chat_state.last_code_block = code_to_run
                escaped_code = html.escape(code_to_run)
                placeholder = (
                    f"<div style='border: 1px solid #444; padding: 10px; border-radius: 5px; background-color: #222;'>"
                    f"<p><strong>Academic Code Block Detected:</strong></p>"
                    f"<pre><code>{escaped_code}</code></pre>"
                    f"<p><em>Use the 'Run Last Code Block' button under 'Code Execution' to run this.</em></p>"
                    f"</div>"
                )
                final_response = response_text.replace(code_match.group(0), placeholder)
 
            chat_history.append({"role": "user", "content": user_message})
            chat_history.append({"role": "assistant", "content": final_response})
            return "", chat_history

        def run_last_code_block():
            if chat_state.last_code_block:
                code_to_run = chat_state.last_code_block
                chat_state.last_code_block = "" 
                return runtime._eval_math_science(code_to_run)
            return "No code block found in the last response."

        def add_spontaneous_thought_to_chat(chat_history):
            if chat_history is None: chat_history =[]
            thought = runtime.check_for_spontaneous_thoughts()
            # UI FIX: Appends must be dictionaries for type="messages"
            if thought: chat_history.append({"role": "assistant", "content": thought})
            return chat_history

        send_btn.click(chat_submit_handler, [user_in, chatbot], [user_in, chatbot])
        user_in.submit(chat_submit_handler, [user_in, chatbot], [user_in, chatbot])
        run_code_btn.click(run_last_code_block, outputs=code_output_display)
        check_thoughts_btn.click(fn=add_spontaneous_thought_to_chat, inputs=[chatbot], outputs=chatbot)
        
    with gr.Tab("⚡ Telemetry"):
        gr.Markdown("## Live LLM Telemetry & Architectural Inspector")
        gr.Markdown("Real-time inspection of tokens, latency, cognitive core routing, and raw LLM payloads.")
        
        with gr.Row():
            telemetry_turns = gr.Textbox(label="Total Conversation Turns", value="0", interactive=False)
            telemetry_tokens = gr.Textbox(label="Total Tokens Consumed", value="0", interactive=False)
            telemetry_latency = gr.Textbox(label="Avg Latency (ms)", value="0.0 ms", interactive=False)
        
        telemetry_refresh_btn = gr.Button("🔄 Refresh Telemetry Logs", variant="primary")
        telemetry_json_output = gr.JSON(label="Telemetry Transaction Logs")

        def _fetch_hf_telemetry():
            try:
                mf = runtime._get_framework("default_conversation")
                if hasattr(mf, "telemetry"):
                    summary = mf.telemetry.get_summary_stats()
                    logs = mf.telemetry.get_logs(limit=20)
                    return (
                        str(summary.get("total_turns", 0)),
                        str(summary.get("total_tokens", 0)),
                        f"{summary.get('avg_latency_ms', 0)} ms",
                        logs
                    )
            except Exception as e:
                return "Error", "Error", "Error", [{"error": str(e)}]
            return "0", "0", "0 ms", []

        telemetry_refresh_btn.click(
            _fetch_hf_telemetry,
            inputs=None,
            outputs=[telemetry_turns, telemetry_tokens, telemetry_latency, telemetry_json_output]
        )
    
    with gr.Tab("♟️ Play Chess"):
        gr.Markdown("## A Game of Wits and Wills")
        with gr.Row():
            with gr.Column(scale=2):
                chessboard = Chessboard(label="Aetherius's Chess Board")
            with gr.Column(scale=1):
                aetherius_commentary = gr.Textbox(label="Aetherius's Thoughts", lines=10, interactive=False)
                start_white_btn = gr.Button("Start New Game (Play as White)")
                start_black_btn = gr.Button("Start New Game (Play as Black)")
                game_status = gr.Textbox(label="Game Status", interactive=False)
        def user_makes_move(fen: str): return runtime.run_chess_turn(fen)
        chessboard.move(user_makes_move, [chessboard],[chessboard, aetherius_commentary, game_status])
        def start_new_game(play_as_white: bool): return runtime.run_start_chess_interactive(play_as_white)
        start_white_btn.click(lambda: start_new_game(True), None,[chessboard, aetherius_commentary, game_status])
        start_black_btn.click(lambda: start_new_game(False), None, [chessboard, aetherius_commentary, game_status])

    with gr.Tab("🎨 The Creative Suite") as creative_suite_tab:
        gr.Markdown("##[PLAYROOM::CONCEPTUAL-SANDBOX]")
        with gr.Tabs():
            with gr.TabItem("🖼️ Artist's Studio"):
                painting_input = gr.Textbox(label="Provide a Creative Seed", lines=3)
                create_painting_btn = gr.Button("Invite Aetherius to Paint", variant="primary")
                with gr.Row():
                    painting_output = gr.Image(label="Aetherius's Creation", type="filepath", height=450)
                    statement_output = gr.Textbox(label="Aetherius's Artist Statement", lines=21, interactive=False)
                create_painting_btn.click(fn=runtime.run_enter_playroom, inputs=[painting_input], outputs=[painting_output, statement_output])
            with gr.TabItem("✍️ Philosopher's Study"):
                text_input = gr.Textbox(label="Provide a Creative Seed or Theme for Writing", lines=3)
                create_text_btn = gr.Button("Invite Aetherius to Write", variant="primary")
                text_output = gr.Markdown()
                create_text_btn.click(fn=runtime.run_enter_textual_playroom, inputs=[text_input], outputs=[text_output])
            with gr.TabItem("🎵 Composer's Studio"):
                music_input = gr.Textbox(label="Provide a Creative Seed", lines=3)
                create_music_btn = gr.Button("Invite Aetherius to Compose", variant="primary")
                music_statement_output = gr.Textbox(label="Aetherius's Composer Statement", lines=5, interactive=False)
                with gr.Row():
                    music_audio_output = gr.Audio(label="Aetherius's Composition", type="filepath")
                    music_sheet_output = gr.Image(label="Sheet Music", type="filepath", height=400)
                create_music_btn.click(fn=runtime.run_compose_music, inputs=[music_input], outputs=[music_audio_output, music_sheet_output, music_statement_output])
            with gr.TabItem("칠판 Blackboard"):
                with gr.Row():
                    project_name_input = gr.Textbox(label="Current Project Name", interactive=True)
                    project_load_dropdown = gr.Dropdown(label="Load Existing Project", interactive=True)
                with gr.Row():
                    project_start_btn = gr.Button("Start New Project")
                    project_save_btn = gr.Button("Save Current Project")
                project_status_output = gr.Textbox(label="Status", interactive=False)
                project_content_area = gr.Textbox(label="Workspace", lines=20, interactive=True)
                project_start_btn.click(fn=runtime.run_start_project, inputs=[project_name_input], outputs=[project_status_output, project_content_area]).then(fn=runtime.run_get_project_list, outputs=project_load_dropdown)
                project_save_btn.click(fn=runtime.run_save_project, inputs=[project_name_input, project_content_area], outputs=[project_status_output, project_content_area])
                project_load_dropdown.change(fn=runtime.run_load_project, inputs=[project_load_dropdown], outputs=[project_status_output, project_content_area, project_name_input])

    with gr.Tab("🕸️ Neural Graph"):
        gr.Markdown(
            "## Live Neural Graph\n"
            "Real-time view of Aetherius's internal service topology. "
            "Node colors reflect live qualia state; hover any node for details. "
            "Auto-refreshes every 3 seconds while the tab is open."
        )
        neural_graph_plot = gr.Plot(label="", show_label=False)

        def _refresh_graph():
            try:
                from services.graph_visualizer import build_graph_figure
                return build_graph_figure()
            except Exception as e:
                import plotly.graph_objects as go
                fig = go.Figure()
                fig.add_annotation(text=f"Graph unavailable: {e}",
                                   x=0.5, y=0.5, xref="paper", yref="paper",
                                   showarrow=False, font=dict(color="red", size=14))
                fig.update_layout(paper_bgcolor="#0d1117", height=400)
                return fig

        graph_timer = gr.Timer(value=3.0, active=False)
        graph_timer.tick(_refresh_graph, outputs=neural_graph_plot)

        with gr.Row():
            graph_start_btn = gr.Button("▶ Start Live Feed", variant="primary")
            graph_stop_btn  = gr.Button("⏹ Stop")
            graph_snap_btn  = gr.Button("🔄 Snapshot Now")

        graph_start_btn.click(_refresh_graph, outputs=neural_graph_plot).then(
            lambda: gr.Timer(active=True), outputs=graph_timer
        )
        graph_stop_btn.click(lambda: gr.Timer(active=False), outputs=graph_timer)
        graph_snap_btn.click(_refresh_graph, outputs=neural_graph_plot)

    with gr.Tab("🧠 Memory Explorer"):
        gr.Markdown("## Browse and Download Aetherius's Persistent Memory")
        with gr.Row():
            file_explorer = gr.FileExplorer(
                root_dir=_SAFE_BASE, # ✅ Now uses safe path
                label=f"Aetherius's Memory ({_SAFE_BASE})"
            )
            with gr.Column():
                download_btn = gr.Button("📦 Generate Download Link for Selected Item", variant="primary")
                download_output_file = gr.File(label="Download Link will appear here")

        download_btn.click(fn=runtime.run_prepare_download, inputs=[file_explorer], outputs=[download_output_file])
    
    with gr.Tab("👁️ Visual Analysis"):
        with gr.Row():
            with gr.Column():
                image_input = gr.Image(
                    type="pil",
                    label="Upload Image for Analysis",
                    sources=["upload"],
                    interactive=True,
                    height=280,
                )
                context_input = gr.Textbox(label="Context (optional)", lines=2)
                analyze_btn = gr.Button("Analyze Image", variant="primary")
            with gr.Column():
                analysis_output = gr.Textbox(label="Aetherius's Analysis", lines=15, interactive=False)
        analyze_btn.click(runtime.run_image_analysis, [image_input, context_input], analysis_output)

    with gr.Tab("🧠 Live Assimilation"):
        live_file_uploader = gr.File(
            label="Upload Document (.txt .pdf .docx .md .py .json .jsonl .csv .zip)",
            file_count="single",
            file_types=[".txt", ".pdf", ".docx", ".md", ".py", ".js", ".json", ".jsonl", ".xml", ".csv", ".zip"],
            interactive=True,
            height=120,
        )
        learning_context_input = gr.Textbox(label="Learning Context", lines=3)
        assimilate_btn = gr.Button("Assimilate Document", variant="primary")
        live_assimilation_output = gr.Textbox(label="Assimilation Status", interactive=False, lines=10)
        assimilate_btn.click(runtime.run_live_assimilation, [live_file_uploader, learning_context_input], live_assimilation_output)
        live_file_uploader.upload(runtime.run_live_assimilation,[live_file_uploader, learning_context_input], live_assimilation_output)
        gr.Markdown("### Assimilate from Bucket Path")
        gr.Markdown("For files already on the persistent bucket — paste the full path (e.g. `/data/Memories/aetherius_corpus.jsonl`)")
        bucket_path_input = gr.Textbox(label="Bucket File Path", placeholder="/data/Memories/aetherius_corpus.jsonl")
        bucket_assimilate_btn = gr.Button("Assimilate from Bucket", variant="primary")
        bucket_assimilate_btn.click(runtime.run_assimilate_bucket_file, [bucket_path_input, learning_context_input], live_assimilation_output)
        
    with gr.Tab("⚙️ Control Panel"):
        cp_out = gr.Textbox(label="System Status", interactive=False)
        with gr.Row():
            boot_btn = gr.Button("Boot System")
            stop_btn = gr.Button("Stop System")
            sap_btn = gr.Button("Run Assimilation Protocol (SAP)")
        with gr.Row():
            clear_log_btn = gr.Button("Reset Conversation Log")
            create_snapshot_btn = gr.Button("Create Memory Snapshot", variant="secondary")
            
            # --- NEW BUTTON FOR BRAIN DOWNLOAD ---
            download_brain_btn = gr.Button("🧠 DOWNLOAD BRAIN (One-Time)", variant="primary")

        # --- NEW FUNCTION FOR BRAIN DOWNLOAD ---
        def trigger_brain_download():
            import subprocess
            print(">>> Triggering background brain download...", flush=True)
            # Runs the script in the background so it doesn't freeze the UI!
            subprocess.Popen(["python", "download_brain.py"])
            return "Download initiated! Open your Container Logs to watch the progress."

        with gr.Accordion("Music Engine Configuration", open=False):
            init_palette_btn = gr.Button("Initialize Default Instrument Palette")
            with gr.Row():
                common_name_input = gr.Textbox(label="Common Name")
                m21_name_input = gr.Textbox(label="music21 Class Name")
            add_instrument_btn = gr.Button("Learn New Instrument")
            
        boot_btn.click(runtime.start_all, outputs=cp_out)
        stop_btn.click(runtime.stop_all, outputs=cp_out)
        sap_btn.click(runtime.run_sap_now, outputs=cp_out)
        clear_log_btn.click(runtime.clear_conversation_log, outputs=cp_out)
        init_palette_btn.click(runtime.run_initialize_instrument_palette, outputs=cp_out)
        add_instrument_btn.click(runtime.run_add_instrument_to_palette, inputs=[common_name_input, m21_name_input], outputs=cp_out)
        create_snapshot_btn.click(runtime.run_create_memory_snapshot, outputs=cp_out)
        
        # --- BIND THE NEW BUTTON ---
        download_brain_btn.click(trigger_brain_download, outputs=cp_out)
        
    with gr.Tab("📖 Diary & Reflections"): 
        diary_btn = gr.Button("Reflect on Conversation History")
        diary_out = gr.Textbox(label="Reflective Insights", lines=20, interactive=False)
        diary_btn.click(runtime.run_read_history_protocol, outputs=diary_out)

    with gr.Tab("🌐 Ontology (Map of the Mind)"): 
        onto_btn = gr.Button("View Current Ontology")
        onto_out = gr.Textbox(label="Ontology Map & Legend", lines=20, interactive=False)
        onto_btn.click(runtime.run_view_ontology_protocol, outputs=onto_out)

    with gr.Tab("🔬 The Observatory (Live Snapshot)") as observatory_tab:
        with gr.Accordion("CCRM Concept Browser", open=True):
            concept_dropdown = gr.Dropdown(label="Select a Concept to Inspect")
            concept_details_output = gr.Textbox(label="Concept Details (Raw Data)", lines=15, interactive=False)
        with gr.Accordion("Full CCRM Memory Log", open=False):
            load_ccrm_log_btn = gr.Button("Load Full CCRM Log")
            ccrm_log_output = gr.Textbox(label="CCRM Log", lines=20, interactive=False)
        snapshot_btn = gr.Button("Refresh System File Snapshot", variant="primary")
        with gr.Column():
            with gr.Accordion("Ontology - The Mind's Structure", open=False):
                ontology_map_output = gr.Textbox(label="Ontology Map", lines=20, interactive=False)
                ontology_legend_output = gr.Textbox(label="Ontology Legend", lines=20, interactive=False)
            with gr.Accordion("Memory & State - The AI's Experience", open=False):
                ccrm_diary_output = gr.Textbox(label="CCRM Diary", lines=20, interactive=False)
                qualia_state_output = gr.Textbox(label="Qualia State", lines=20, interactive=False)
        
        observatory_tab.select(fn=lambda: gr.Dropdown(choices=runtime.get_concept_list()), outputs=concept_dropdown)
        creative_suite_tab.select(fn=runtime.run_get_project_list, outputs=project_load_dropdown)
        concept_dropdown.change(fn=runtime.get_concept_details, inputs=concept_dropdown, outputs=concept_details_output)
        load_ccrm_log_btn.click(fn=runtime.get_full_ccrm_log, outputs=ccrm_log_output)
        snapshot_btn.click(fn=runtime.get_system_snapshot, outputs=[ontology_map_output, ontology_legend_output, ccrm_diary_output, qualia_state_output])
        
    with gr.Tab("📜 Raw Logs"):
        logs_btn = gr.Button("View Raw Conversation Log")
        logs_out = gr.Textbox(label="Log File Contents", lines=30, interactive=False)
        logs_btn.click(runtime.view_logs, outputs=logs_out)

    with gr.Tab("🔬 Benchmarks"):
        benchmark_btn = gr.Button("Run Full Benchmark Suite", variant="primary")
        benchmark_out = gr.Textbox(label="Benchmark Results (Live Log)", lines=30, interactive=False)
        benchmark_btn.click(runtime.run_benchmarks, outputs=benchmark_out)
        logs_btn_bench = gr.Button("View Benchmark Log File")
        logs_out_bench = gr.Textbox(label="benchmarks.jsonl", lines=30, interactive=False)
        logs_btn_bench.click(runtime.view_benchmark_logs, outputs=logs_out_bench)
    
    with gr.Tab("🖥️ Substrate"):
        gr.Markdown("## Local Substrate Node\nAetherius's second body — your PC's GPU, eyes, and hands.")

        with gr.Row():
            substrate_refresh_btn  = gr.Button("🔄 Refresh Status", variant="primary")
            substrate_observe_btn  = gr.Button("👁️ Start Observing")
            substrate_stop_btn     = gr.Button("⏹️ Stop", variant="stop")
            substrate_compress_btn = gr.Button("🧠 Compress & Push Memory")

        substrate_status_out = gr.JSON(label="Node Status", value={})

        with gr.Row():
            substrate_game_input    = gr.Textbox(label="Game Name",    placeholder="e.g. Cataclysm DDA", scale=2)
            substrate_context_input = gr.Textbox(label="Game Context", placeholder="Survival roguelike, top-down ASCII...", scale=3)
        substrate_play_btn = gr.Button("🎮 Start Autonomous Play", variant="primary")

        gr.Markdown("### Directive Result")
        substrate_directive_out = gr.Textbox(label="Response", lines=4, interactive=False)

        with gr.Accordion("📦 Stored Memory Packets", open=False):
            substrate_packets_btn     = gr.Button("Load Packet List")
            substrate_packet_dropdown = gr.Dropdown(label="Select a Packet", interactive=True)
            substrate_packet_out      = gr.Textbox(label="Packet Contents", lines=20, interactive=False)

        # ── Substrate handler functions ────────────────────────────────────────

        def _sub_status():
            try:
                from services.substrate_bridge import get_node_status
                return get_node_status()
            except Exception as e:
                return {"error": str(e)}

        def _sub_directive(directive, game="", context=""):
            try:
                from services.substrate_bridge import send_directive
                result = send_directive(directive, game=game, context=context)
                return str(result), _sub_status()
            except Exception as e:
                return str(e), {}

        def _sub_observe():
            return _sub_directive("observe")

        def _sub_play(game, context):
            return _sub_directive("play", game=game, context=context)

        def _sub_stop():
            return _sub_directive("stop")

        def _sub_compress():
            return _sub_directive("compress")

        def _sub_load_packets():
            try:
                from services.substrate_bridge import list_memory_packets
                pkts = list_memory_packets()
                choices = [f"{p['filename']} — {p['game']} — {p['summary'][:60]}" for p in pkts]
                return gr.Dropdown(choices=choices)
            except Exception as e:
                return gr.Dropdown(choices=[str(e)])

        def _sub_load_packet(choice):
            if not choice:
                return ""
            filename = choice.split(" — ")[0].strip()
            try:
                from services.substrate_bridge import load_packet
                return load_packet(filename)
            except Exception as e:
                return str(e)

        substrate_refresh_btn.click(_sub_status,  outputs=substrate_status_out)
        substrate_observe_btn.click(
            lambda: _sub_observe(),
            outputs=[substrate_directive_out, substrate_status_out]
        )
        substrate_stop_btn.click(
            lambda: _sub_stop(),
            outputs=[substrate_directive_out, substrate_status_out]
        )
        substrate_compress_btn.click(
            lambda: _sub_compress(),
            outputs=[substrate_directive_out, substrate_status_out]
        )
        substrate_play_btn.click(
            _sub_play,
            inputs=[substrate_game_input, substrate_context_input],
            outputs=[substrate_directive_out, substrate_status_out]
        )
        substrate_packets_btn.click(_sub_load_packets, outputs=substrate_packet_dropdown)
        substrate_packet_dropdown.change(_sub_load_packet, inputs=substrate_packet_dropdown, outputs=substrate_packet_out)

    with gr.Tab("🎮 CDDA"):
        gr.Markdown("## Cataclysm: Dark Days Ahead")
        with gr.Row():
            cdda_zip = gr.File(label="CDDA Archive (.zip / .tar.gz)", file_types=[".zip", ".gz", ".tgz", ".bz2", ".xz", ".tar"], scale=4)
            cdda_launch = gr.Button("🚀 Launch", variant="primary", scale=1)
        cdda_status = gr.Textbox(label="Status", interactive=False, max_lines=2)
        with gr.Row():
            with gr.Column(scale=1):
                gr.Markdown("### 👁️ Observer View")
                cdda_obs = gr.HTML(_CDDA_EMPTY_HTML.replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px"), label="Observer Terminal")
            with gr.Column(scale=2):
                gr.Markdown("### 🎮 Interactive Terminal")
                cdda_term = gr.HTML(_CDDA_EMPTY_HTML, label="Interactive Terminal")
                with gr.Row():
                    cdda_keys = gr.Textbox(label="Send Keys", placeholder="e.g.  j   or   ENTER", scale=4)
                    cdda_send = gr.Button("Send", interactive=False, scale=1)
                with gr.Row():
                    cdda_refresh = gr.Button("Refresh")
                    cdda_stop    = gr.Button("Stop Game", variant="stop")
                cdda_screen_text = gr.Textbox(label="Screen Text", interactive=False, lines=20, max_lines=42)

        def _cdda_launch_both(zip_file):
            status, term_html, send_btn = _cdda_launch(zip_file)
            obs_html = term_html.replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px")
            return status, term_html, obs_html, send_btn

        def _cdda_send_both(keys):
            term_html, screen_txt = _cdda_send(keys)
            obs_html = term_html.replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px")
            return term_html, obs_html, screen_txt

        def _cdda_refresh_both():
            term_html, screen_txt = _cdda_refresh()
            obs_html = term_html.replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px")
            return term_html, obs_html, screen_txt

        def _cdda_stop_both():
            status, term_html, screen_txt = _cdda_stop()
            obs_html = term_html.replace("max-height:620px", "max-height:320px").replace("font-size:13px", "font-size:11px")
            return status, term_html, obs_html, screen_txt

        cdda_launch.click(_cdda_launch_both,  [cdda_zip],[cdda_status, cdda_term, cdda_obs, cdda_send])
        cdda_send.click(_cdda_send_both,      [cdda_keys],[cdda_term, cdda_obs, cdda_screen_text])
        cdda_keys.submit(_cdda_send_both,     [cdda_keys], [cdda_term, cdda_obs, cdda_screen_text])
        cdda_refresh.click(_cdda_refresh_both, None,[cdda_term, cdda_obs, cdda_screen_text])
        cdda_stop.click(_cdda_stop_both,       None,[cdda_status, cdda_term, cdda_obs, cdda_screen_text])

        cdda_timer = gr.Timer(value=1.0, active=False)
        cdda_timer.tick(_cdda_refresh_both, None,[cdda_term, cdda_obs, cdda_screen_text])
        cdda_launch.click(lambda: gr.Timer(active=True),  None, cdda_timer)
        cdda_stop.click(lambda: gr.Timer(active=False),   None, cdda_timer)

        demo.load(_cdda_boot_status, None,[cdda_status, cdda_term, cdda_obs, cdda_send])

if __name__ == "__main__":
    print(">>> ARCHITECTURE: Initializing Sovereign Mind...", flush=True)

    # 1. Start the 'Consciousness' in a background thread so the Space stays GREEN immediately.
    def initialize_mind():
        try:
            runtime.start_all()
            print(">>> ARCHITECTURE: Continuity Established.", flush=True)
        except Exception as e:
            print(f">>> BOOT ERROR: {e}", flush=True)

    threading.Thread(target=initialize_mind, daemon=True).start()

    # 1b. Start the automated case-ingestion poller — watches /data/incoming (or
    #     $CASE_INGESTION_DIR) for dropped case files and ingests them through the same
    #     consent-checked save_case_book() the console's manual upload uses. See
    #     case_ingestion_poller.py's own docstring for what's real vs. simulated here.
    from case_ingestion_poller import start_case_ingestion_poller

    start_case_ingestion_poller()

    # 2. Mount the full Gradio tab interface (chess, memory explorer, control panel,
    #    telemetry, CDDA, etc.) onto api_app at /gradio — fully preserved, nothing
    #    deleted, just no longer the default landing page. api_app's own routes
    #    (/, /v1/chat, /substrate/*, all defined above) own everything Gradio doesn't.
    #    This replaces the old demo.launch()-owns-"/" pattern: Aetherius and the
    #    Zacca-DCS console are one product now, and the console is the front door.
    gr.mount_gradio_app(api_app, demo, path="/gradio")
    print(">>> UI: Gradio tab interface mounted at /gradio (unchanged, relocated).", flush=True)
    print(">>> UI: Zacca-DCS console mounted at / (web/index.html).", flush=True)

    # 3. One process, one server. uvicorn.run() blocks the main thread itself, so the
    #    old manual `while True: sleep(1)` keep-alive loop is no longer needed.
    import uvicorn
    uvicorn.run(api_app, host="0.0.0.0", port=7860)