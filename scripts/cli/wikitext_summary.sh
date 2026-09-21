#!/usr/bin/env bash
# wikitext_summary.sh — Fetch + parse fandom wikitext for issue numbers into readable cheat sheets (parallel).
#
# Usage:
#   ./scripts/cli/wikitext_summary.sh --prefix Nightwing_Vol_4_ 79 80 81 [--title 7=Exact_Title] [--out DIR]
#
# Thin wrapper over: python3 scripts/batch.py wikitext
# State of the batch lives in /tmp/opencode/lotes/<id>/ (manifest.json, briefs, montages).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/batch.py wikitext "$@"
