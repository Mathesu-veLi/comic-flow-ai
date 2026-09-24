#!/usr/bin/env bash
# validate_json.sh — Validate research JSON(s) before CBZ conversion.
#
# Usage:
#   ./scripts/cli/validate_json.sh <pesquisa.json>
#   ./scripts/cli/validate_json.sh <json1> <json2> ...   # this batch's JSONs
#   ./scripts/cli/validate_json.sh --batch <directory>
#
# Single file:
#   Exit 0 — JSON is valid, safe to proceed to CBZ conversion.
#   Exit 1 — validation failed; errors are printed to stdout.
#   Per-file rules include the PT-BR/title checks AND a mojibake guard:
#   non-Latin script (CJK, Hangul, fullwidth forms, U+FFFD) inside any
#   reader-visible field (title/summary/tags/characters/…) is an error —
#   that is how a stray '蝙蝠侠' is stopped before it reaches a CBZ <Summary>.
#
# Multiple files:
#   Per-file OK / ERRO summary, then a trailing "--- consistência do lote ---"
#   section with the batch-level assertions a single file cannot see:
#     [ERRO]  same series carrying divergent volume / year_end / status
#             (would split the series into two folders); duplicate filename
#             (one CBZ would overwrite the other); `arquivo` not present in
#             INPUT_DIR (wrong raw / already converted).
#     [AVISO] storyarc empty inside a batch that already carries an event
#             (the event's own core miniseries and one-shots are exempt);
#             empty `arquivo`; empty INPUT_DIR (which skips that check).
#   Exit 0 only if every file passes AND there is no [ERRO].
#   Use this for the Phase D gate with exactly the JSONs of the CURRENT batch
#   — `--batch <cache dir>` validates legacy files too, and old batches that
#   still have filename/serie/tags problems would block conversion.
#
# Batch mode (--batch <dir>):
#   Same as the multi-file form, but globs every *.json in <dir>.
#   Use this after Phase B to validate all 10 JSONs in one call instead
#   of running 10 separate validate_json.sh invocations.
#
# The agent MUST fix all errors and re-run until exit 0
# before calling convert_cbz.sh.
#
# Examples:
#   ./scripts/cli/validate_json.sh "/path/to/cache/pesquisas/batman_001.json"
#   ./scripts/cli/validate_json.sh "/path/…/batman_001.json" "/path/…/batman_002.json"
#   ./scripts/cli/validate_json.sh --batch "/path/to/cache/pesquisas/"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <pesquisa.json> | --batch <directory>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

if [ "${1}" = "--batch" ]; then
    if [ $# -lt 2 ]; then
        echo "Usage: $0 --batch <directory>" >&2
        exit 1
    fi
    python3 scripts/research.py validate-batch "$2"
else
    python3 scripts/research.py validate "$@"
fi
