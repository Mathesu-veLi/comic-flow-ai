#!/usr/bin/env bash
# cache_pesquisa.sh — Manage the per-issue research cache.
#
# The cache stores web research results (credits, synopsis, characters, URLs)
# keyed by (serie, number). Before doing any web research for an issue, check
# the cache. If data is found, use it directly — saves all web fetches and
# the associated tokens.
#
# Usage:
#   ./scripts/cli/cache_pesquisa.sh get <serie> <number>
#   ./scripts/cli/cache_pesquisa.sh set <serie> <number> < data.json
#   ./scripts/cli/cache_pesquisa.sh list
#
# Subcommands:
#   get <serie> <number>
#     Print cached JSON, or "NAO_ENCONTRADO" if not in cache.
#     If NAO_ENCONTRADO, proceed with web research as normal.
#
#   set <serie> <number>  (reads JSON from stdin)
#     Store research data for this issue. Call this after successful
#     web research so subsequent batches can reuse the data.
#     Pass the data as JSON on stdin:
#       echo '{"writer":"...", "synopsis":"...", ...}' | \
#         ./scripts/cli/cache_pesquisa.sh set "Lanterna Verde" "173"
#
#   list
#     List all cached (serie, number) keys.
#
# Examples:
#   ./scripts/cli/cache_pesquisa.sh get "Lanterna Verde" "173"
#   echo '{"writer":"Ron Marz","penciller":"Darryl Banks"}' | \
#     ./scripts/cli/cache_pesquisa.sh set "Lanterna Verde" "173"
#   ./scripts/cli/cache_pesquisa.sh list

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 get <serie> <number> | set <serie> <number> | list" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

SUBCMD="$1"
shift

case "$SUBCMD" in
    get)
        if [ $# -lt 2 ]; then
            echo "Usage: $0 get <serie> <number>" >&2
            exit 1
        fi
        python3 scripts/pesquisar.py cache get "$1" "$2"
        ;;
    set)
        if [ $# -lt 2 ]; then
            echo "Usage: $0 set <serie> <number>  (JSON on stdin)" >&2
            exit 1
        fi
        python3 scripts/pesquisar.py cache set "$1" "$2"
        ;;
    list)
        python3 scripts/pesquisar.py cache list
        ;;
    *)
        echo "Unknown subcommand: $SUBCMD" >&2
        echo "Usage: $0 get <serie> <number> | set <serie> <number> | list" >&2
        exit 1
        ;;
esac
