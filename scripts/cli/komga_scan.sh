#!/usr/bin/env bash
# komga_scan.sh — Trigger a Komga library rescan.
#
# Usage:
#   ./scripts/cli/komga_scan.sh
#
# Called by the orchestrator after all batches are complete.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/trigger_komga_scan.py
