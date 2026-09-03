#!/usr/bin/env bash
# preparar_lote.sh — Batch prep in ONE call: skip-check, cover extraction, fandom wikitext cheat sheets, montages, briefs.
#
# Usage:
#   ./scripts/cli/preparar_lote.sh <raw>... [--wiki-prefix Nightwing_Vol_4_] [--wiki-title 7=Exact_Title] [--sem-montagem]
#
# Thin wrapper over: python3 scripts/lote.py preparar
# State of the batch lives in /tmp/opencode/lotes/<id>/ (manifest.json, briefs, montages).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/lote.py preparar "$@"
