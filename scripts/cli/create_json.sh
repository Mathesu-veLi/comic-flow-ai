#!/usr/bin/env bash

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--format" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --format <fmt> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/research.py create --format "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 [--format <fmt>] <raw_file>" >&2
        exit 1
    fi
    python3 scripts/research.py create "$1"
fi
