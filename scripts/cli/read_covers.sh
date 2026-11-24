#!/usr/bin/env bash
# Vision cover reading for one prepared batch (replaces the @cover-reader agent).
# Usage: ./scripts/cli/read_covers.sh <manifest.json> [--model M] [--no-fallback]

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 <manifest.json> [--model M] [--no-fallback]" >&2
    exit 1
fi

python3 scripts/util/read_covers.py "$@"
