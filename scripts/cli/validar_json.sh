#!/usr/bin/env bash
# validar_json.sh — Validate a research JSON before CBZ conversion.
#
# Usage:
#   ./scripts/cli/validar_json.sh <pesquisa.json>
#
# Exit codes:
#   0 — JSON is valid, safe to proceed to CBZ conversion
#   1 — validation failed; errors are printed to stdout
#
# The agent MUST fix all errors and re-run this script until it exits 0
# before calling converter_cbz.sh.
#
# Example:
#   ./scripts/cli/validar_json.sh "/path/to/cache/pesquisas/batman_001.json"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <pesquisa.json>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/pesquisar.py validar "$1"
