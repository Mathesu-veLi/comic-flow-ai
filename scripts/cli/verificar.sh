#!/usr/bin/env bash
# verificar.sh — Check if a comic file has already been processed.
#
# Usage:
#   ./scripts/cli/verificar.sh <raw_file>
#
# Exit codes:
#   0 — not yet processed, safe to continue
#   2 — already processed (JA PROCESSADO), skip this file
#   1 — unexpected error
#
# Example:
#   ./scripts/cli/verificar.sh "/path/to/input/Batman #001.cbr"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/pesquisar.py verificar "$1"
