#!/usr/bin/env bash
# Research one series' stable fields and cache them as series_info.
# Usage: ./scripts/cli/series_info.sh "<series>" [--language <bcp47>]

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 \"<series>\" [--language <bcp47>]" >&2
    exit 1
fi

python3 scripts/research/series_info.py "$@"
