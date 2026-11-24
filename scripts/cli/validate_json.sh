#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <slug>.json | --batch <directory>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

if [ "${1}" = "--batch" ]; then
    if [ $# -lt 2 ]; then
        echo "Usage: $0 --batch <directory>" >&2
        exit 1
    fi
    python3 scripts/research/research.py validate-batch "$2"
else
    python3 scripts/research/research.py validate "$@"
fi
