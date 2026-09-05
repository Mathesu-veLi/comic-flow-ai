#!/usr/bin/env bash
# fila.sh — Resumable queue of input/: phases are derived from disk; only failures and phase timings are stored.
#
# Usage:
#   ./scripts/cli/fila.sh status
#   ./scripts/cli/fila.sh proximo [--n 10] [--retentar]
#   ./scripts/cli/fila.sh erro "<arquivo>" "<motivo>"
#   ./scripts/cli/fila.sh tempo <lote> <fase> <segundos>
#   ./scripts/cli/fila.sh historico | limpar-erros

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/fila.py "$@"
