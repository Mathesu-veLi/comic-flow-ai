#!/usr/bin/env bash
# series.sh — query and maintain the local canonical series registry.

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

python3 scripts/taxonomy/series_registry.py "$@"
