#!/usr/bin/env bash
# queue.sh — Resumable queue of input/: phases are derived from disk; only failures and phase timings are stored.
#
# Usage:
#   ./scripts/cli/queue.sh status [--somente-download <id>]
#   ./scripts/cli/queue.sh proximo [--n 10] [--retentar] [--somente-download <id>]
#   ./scripts/cli/queue.sh erro "<arquivo>" "<motivo>"
#   ./scripts/cli/queue.sh tempo <lote> <fase> <segundos>
#   ./scripts/cli/queue.sh historico | limpar-erros

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/download_queue.py "$@"
