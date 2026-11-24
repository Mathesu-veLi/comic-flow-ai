#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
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
        python3 scripts/research/research.py cache get "$1" "$2"
        ;;
    set)
        if [ $# -lt 2 ]; then
            echo "Usage: $0 set <serie> \"series_info\"  (JSON on stdin)" >&2
            exit 1
        fi
        python3 scripts/research/research.py cache set "$1" "$2"
        ;;
    list)
        python3 scripts/research/research.py cache list
        ;;
    *)
        echo "Unknown subcommand: $SUBCMD" >&2
        echo "Usage: $0 get <serie> \"series_info\" | set <serie> \"series_info\" | list" >&2
        exit 1
        ;;
esac
