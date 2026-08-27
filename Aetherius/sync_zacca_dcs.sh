#!/usr/bin/env bash
# Re-syncs the zacca_dcs/ package copy in this directory from ../src/zacca_dcs.
#
# Why a copy exists at all: Coolify's Docker build context for this app is
# Aetherius/ only (see DEPLOYMENT.md) — Docker cannot COPY from outside its build
# context, so the actual Zacca-DCS wedge code has to live inside this directory to
# be importable at runtime by console_data.py. This is NOT a fork or an
# independent implementation — it is the exact same src/zacca_dcs/ tree, kept in
# sync by this script. Run it (from the repo root or from Aetherius/) after any
# change to src/zacca_dcs/, then commit the result.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

rm -rf "$SCRIPT_DIR/zacca_dcs"
cp -r "$REPO_ROOT/src/zacca_dcs" "$SCRIPT_DIR/zacca_dcs"
find "$SCRIPT_DIR/zacca_dcs" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

echo "Synced $REPO_ROOT/src/zacca_dcs -> $SCRIPT_DIR/zacca_dcs"
echo "Review with 'git status' and commit."
