#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 preflight | <cover_jpeg_path> [--scan-group]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/research/cover_lookup.py "$@"
