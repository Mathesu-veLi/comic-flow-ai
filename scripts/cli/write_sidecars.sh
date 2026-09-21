#!/usr/bin/env bash
# write_sidecars.sh — Validate the cover-reader's covers.json and write the cover sidecars (badge, barcode check digit, scan rules).
#
# Usage:
#   ./scripts/cli/write_sidecars.sh <manifest.json> <covers.json>
#
# Thin wrapper over: python3 scripts/batch.py sidecars
# State of the batch lives in /tmp/opencode/lotes/<id>/ (manifest.json, briefs, montages).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/batch.py sidecars "$@"
