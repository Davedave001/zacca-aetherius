"""Automated case ingestion — watches a directory for new case files and processes them
through the exact same `save_case_book()` function the console's manual upload uses, so
consent enforcement and validation are identical either way; there is no separate,
possibly-weaker "automated" code path.

Started as a background thread from app.py's __main__ (see `start_case_ingestion_poller`)
— the same pattern already used for `initialize_mind`.

Honest about what's simulated: there is no real lender API to poll here — "the lender's
system" is a directory on this container's own /data volume. Point CASE_INGESTION_DIR at
a real mounted export location (SFTP mount, S3 sync target, a lender's SSHFS drop) once
one exists; nothing else about this module needs to change — it only ever reads files
already sitting in a directory, never reaches out to a network endpoint itself.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import traceback

INCOMING_DIR = os.environ.get("CASE_INGESTION_DIR", "/data/incoming")
PROCESSED_DIR = os.path.join(INCOMING_DIR, "processed")
REJECTED_DIR = os.path.join(INCOMING_DIR, "rejected")
POLL_INTERVAL_SECONDS = int(os.environ.get("CASE_INGESTION_POLL_SECONDS", "15"))


def process_one_file(path: str, *, processed_dir: str = PROCESSED_DIR, rejected_dir: str = REJECTED_DIR) -> dict:
    """Ingest a single case file, then move it out of the incoming directory so it's
    never reprocessed — to `processed/` on success, `rejected/` on failure, each with a
    `.result.json` sidecar recording what happened. Returns that result dict.

    `processed_dir`/`rejected_dir` are parameters (not just the module constants) so
    tests can point them at a temp directory without touching the real /data paths.
    """
    from console_data import save_case_book

    filename = os.path.basename(path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        summary = save_case_book(payload)
        result = {"status": "ok", **summary}
        dest_dir = processed_dir
    except Exception as e:
        result = {"status": "error", "detail": str(e)}
        dest_dir = rejected_dir

    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, filename)
    shutil.move(path, dest)
    with open(dest + ".result.json", "w", encoding="utf-8") as f:
        json.dump(result, f)

    return result


def _poll_loop() -> None:
    os.makedirs(INCOMING_DIR, exist_ok=True)
    print(f">>> CASE INGESTION: watching {INCOMING_DIR} every {POLL_INTERVAL_SECONDS}s", flush=True)
    while True:
        try:
            for filename in sorted(os.listdir(INCOMING_DIR)):
                path = os.path.join(INCOMING_DIR, filename)
                if filename.endswith(".json") and os.path.isfile(path):
                    result = process_one_file(path)
                    print(f">>> CASE INGESTION: {filename} -> {result}", flush=True)
        except Exception:
            print(">>> CASE INGESTION: poll loop error:\n" + traceback.format_exc(), flush=True)
        time.sleep(POLL_INTERVAL_SECONDS)


def start_case_ingestion_poller() -> None:
    threading.Thread(target=_poll_loop, daemon=True).start()
