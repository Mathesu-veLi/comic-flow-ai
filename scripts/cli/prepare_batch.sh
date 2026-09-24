#!/usr/bin/env bash
# prepare_batch.sh — Batch prep in ONE call: skip-check, cover extraction, fandom wikitext cheat sheets, montages, briefs.
#
# Usage:
#   ./scripts/cli/prepare_batch.sh <raw>... [--wiki-prefix Nightwing_Vol_4_] [--wiki-title 7=Exact_Title] [--no-montage]
#
#   --series "Lanterna Verde"           inline the cached series_info into every brief (researcher: 1 read)
#   --collection "1=Swamp_Thing_Vol_2_ 20 21 22 …"   collected edition: ONE combined wikitext sheet
#                                                for file #1 (repeatable, one per file index)
#
# Thin wrapper over: python3 scripts/batch.py prepare
# State of the batch lives in /tmp/opencode/lotes/<id>/ (manifest.json, briefs, montages).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/batch.py prepare "$@"
