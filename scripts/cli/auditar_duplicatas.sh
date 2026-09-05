#!/usr/bin/env bash
# auditar_duplicatas.sh — Duplicate audit (exact bytes, same issue number, cover look-alike). Read-only: only suggests which copy to keep.
#
# Usage:
#   ./scripts/cli/auditar_duplicatas.sh [--lib DIR] [--rapido] [--dist 10] [--limite 40] [--strict]

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/auditar_duplicatas.py "$@"
