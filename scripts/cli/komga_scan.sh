#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

case "${1:-}" in
    "") ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Usage: $0 [--help]" >&2; exit 1 ;;
esac

source .venv/bin/activate 2>/dev/null || true
python3 scripts/util/trigger_komga_scan.py
