#!/usr/bin/env bash
# audit_duplicates.sh — Duplicate audit (exact bytes, same issue number, cover look-alike). Read-only: only suggests which copy to keep.
#
# Usage:
#   ./scripts/cli/audit_duplicates.sh [--lib DIR] [--rapido] [--dist 10] [--limite 40] [--strict]

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/audit_duplicates.py "$@"
