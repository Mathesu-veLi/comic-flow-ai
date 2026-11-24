#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

ARGS=()
if [ "${1:-}" = "--dry-run" ]; then
    ARGS+=(--dry-run)
elif [ $# -gt 0 ]; then
    echo "Usage: $0 [--dry-run]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 scripts/conversion/batch.py extract ${ARGS[@]+"${ARGS[@]}"}
