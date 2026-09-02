#!/usr/bin/env bash
# validar_json.sh — Validate research JSON(s) before CBZ conversion.
#
# Usage:
#   ./scripts/cli/validar_json.sh <pesquisa.json>
#   ./scripts/cli/validar_json.sh --batch <directory>
#
# Single file:
#   Exit 0 — JSON is valid, safe to proceed to CBZ conversion.
#   Exit 1 — validation failed; errors are printed to stdout.
#
# Batch mode (--batch <dir>):
#   Validates all *.json files in <dir> at once and prints a per-file
#   OK / ERRO summary. Exit 0 if all pass, exit 1 if any fail.
#   Use this after Phase B to validate all 10 JSONs in one call instead
#   of running 10 separate validar_json.sh invocations.
#
# The agent MUST fix all errors and re-run until exit 0
# before calling converter_cbz.sh.
#
# Examples:
#   ./scripts/cli/validar_json.sh "/path/to/cache/pesquisas/batman_001.json"
#   ./scripts/cli/validar_json.sh --batch "/path/to/cache/pesquisas/"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <pesquisa.json> | --batch <directory>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

if [ "${1}" = "--batch" ]; then
    if [ $# -lt 2 ]; then
        echo "Usage: $0 --batch <directory>" >&2
        exit 1
    fi
    python3 scripts/pesquisar.py validar-batch "$2"
else
    python3 scripts/pesquisar.py validar "$1"
fi
