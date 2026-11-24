#!/usr/bin/env bash
# vocabulary.sh — query the closed era list and the open story-arc vocabulary.

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

python3 scripts/taxonomy/vocabulary.py "$@"
