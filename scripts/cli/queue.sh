#!/usr/bin/env bash
# queue.sh — Resumable queue of input/: phases are derived from disk; only failures and phase timings are stored.
#
# Usage:
#   ./scripts/cli/queue.sh status [--download-only <id>]
#   ./scripts/cli/queue.sh next [--n 10] [--retry] [--download-only <id>]
#   ./scripts/cli/queue.sh error "<arquivo>" "<motivo>"
#   ./scripts/cli/queue.sh time <lote> <fase> <segundos>
#   ./scripts/cli/queue.sh history | clear-errors

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/download_queue.py "$@"
