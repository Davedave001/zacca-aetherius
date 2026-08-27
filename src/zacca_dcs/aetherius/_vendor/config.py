"""Cloud-stripped config stub for the vendored Aetherius reference slice.

The original `services/config.py` wired Google Gemini + GCP BigQuery + HF tokens and ran
those side effects **at import time**. The DCS must never send borrower data to an external
cloud, so this stub exposes ONLY what the vendored pure-file modules actually read —
`DATA_DIR` — with no genai, no GCP, no network, and no import side effects.

If a future vendored module needs another constant, add it here explicitly; never restore
the cloud wiring.
"""

from __future__ import annotations

import os

# Where the vendored engine reads/writes its files. Overridable via env; defaults local.
DATA_DIR = os.environ.get(
    "ZACCA_AETHERIUS_DATA_DIR",
    os.path.join(os.getcwd(), ".aetherius_data"),
)
