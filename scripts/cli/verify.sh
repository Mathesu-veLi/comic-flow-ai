#!/usr/bin/env bash

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/research.py verify "$1"
