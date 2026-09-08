#!/usr/bin/env bash
# komga_scan.sh — Trigger a Komga library rescan.
#
# POSTs to Komga's /api/v1/libraries/<id>/scan so the server re-reads the
# library folder. Called by the orchestrator after all batches are complete;
# safe to run by hand — a rescan never deletes anything.
#
# Usage:
#   ./scripts/cli/komga_scan.sh
#   ./scripts/cli/komga_scan.sh --help
#
# Needs in config.py: KOMGA_BASE_URL, KOMGA_API_KEY, KOMGA_LIBRARY_ID.
#
# Exit: 0 scan accepted (HTTP 200/202/204), 1 error or unreachable.

set -euo pipefail

case "${1:-}" in
    "") ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Usage: $0 [--help]" >&2; exit 1 ;;
esac

source .venv/bin/activate 2>/dev/null || true
python3 scripts/trigger_komga_scan.py
