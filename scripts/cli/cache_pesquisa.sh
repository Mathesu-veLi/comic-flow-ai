#!/usr/bin/env bash
# cache_pesquisa.sh — Manage the series-level research cache.
#
# The cache holds STABLE series fields (nucleo, personagem, serie, publisher,
# status, volume, year_end, format, oneshot, crossover) under the single key
# "series_info". The orchestrator fills it once per series; researchers read
# it so sibling JSONs agree (converter_lote.sh blocks divergent values).
#
# NEVER store per-issue fields here (title, credits, summary, characters,
# tags, storyarc, gtin, month, year, number) and NEVER "seriesgroup" (the era
# of each issue's content — one run can cross eras). Anything that can change
# inside a run must come from fresh research; per-issue state lives in
# CACHE_PESQUISAS/<slug>.json and the cover sidecars only.
#
# Usage:
#   ./scripts/cli/cache_pesquisa.sh get <serie> "series_info"
#   ./scripts/cli/cache_pesquisa.sh set <serie> "series_info" < data.json
#   ./scripts/cli/cache_pesquisa.sh list
#
# Subcommands:
#   get <serie> "series_info"
#     Print cached JSON, or "NAO_ENCONTRADO" if not in cache.
#     If NAO_ENCONTRADO, the orchestrator does the series-level research.
#
#   set <serie> "series_info"  (reads JSON from stdin)
#     Store the stable series fields after series-level research.
#     Pass the data as JSON on stdin:
#       echo '{"nucleo":"…","personagem":"…","serie":"…","publisher":"…","status":"…","volume":"…","year_end":"…"}' | \
#         ./scripts/cli/cache_pesquisa.sh set "Lanterna Verde" "series_info"
#
#   list
#     List all cached keys.

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 get <serie> \"series_info\" | set <serie> \"series_info\" | list" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

SUBCMD="$1"
shift

case "$SUBCMD" in
    get)
        if [ $# -lt 2 ]; then
            echo "Usage: $0 get <serie> \"series_info\"" >&2
            exit 1
        fi
        python3 scripts/pesquisar.py cache get "$1" "$2"
        ;;
    set)
        if [ $# -lt 2 ]; then
            echo "Usage: $0 set <serie> \"series_info\"  (JSON on stdin)" >&2
            exit 1
        fi
        python3 scripts/pesquisar.py cache set "$1" "$2"
        ;;
    list)
        python3 scripts/pesquisar.py cache list
        ;;
    *)
        echo "Unknown subcommand: $SUBCMD" >&2
        echo "Usage: $0 get <serie> \"series_info\" | set <serie> \"series_info\" | list" >&2
        exit 1
        ;;
esac
