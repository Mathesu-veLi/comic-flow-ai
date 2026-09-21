#!/usr/bin/env bash
# audit_gaps.sh — Library gaps + padding/odd-name audit (read-only; disk is the truth). Accepted holes are recorded once and stop being reported.
#
# Usage:
#   ./scripts/cli/audit_gaps.sh [--lib DIR] [--min 5] [--strict]
#   ./scripts/cli/audit_gaps.sh --ignorar "Batman/Tim Drake/Robin (1993-2009)" 29-31,34

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/audit_gaps.py "$@"
