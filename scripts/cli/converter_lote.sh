#!/usr/bin/env bash
# converter_lote.sh — Batch Phase D: validate ALL JSONs, then convert in parallel (default 2 jobs). Blocks on any validation error.
#
# Usage:
#   ./scripts/cli/converter_lote.sh <pesquisa.json>... [--jobs 1|2]
#
# Thin wrapper over: python3 scripts/lote.py converter
# State of the batch lives in /tmp/opencode/lotes/<id>/ (manifest.json, briefs, montages).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/lote.py converter "$@"
