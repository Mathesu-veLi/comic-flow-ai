#!/usr/bin/env bash
# series.sh — query and maintain the local canonical series registry.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

exec python3 scripts/series_registry.py "$@"
