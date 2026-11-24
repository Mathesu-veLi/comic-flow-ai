#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--rename-ad" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --rename-ad <ad_filename> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/conversion/extract_cover.py --rename-ad "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 <raw_file>" >&2
        exit 1
    fi
    python3 scripts/conversion/extract_cover.py "$1"
fi
