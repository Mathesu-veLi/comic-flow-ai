#!/usr/bin/env bash

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 preflight | <cover_jpeg_path> [--scan-group]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/cover_lookup.py "$@"
