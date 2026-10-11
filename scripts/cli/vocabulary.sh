#!/usr/bin/env bash
# vocabulary.sh — query the closed era list and the open story-arc vocabulary.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

exec python3 scripts/vocabulary.py "$@"
