#!/usr/bin/env bash

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--rename-ad" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --rename-ad <ad_filename> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/extract_cover.py --rename-ad "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 <raw_file>" >&2
        exit 1
    fi
    python3 scripts/extract_cover.py "$1"
fi
