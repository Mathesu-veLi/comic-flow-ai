#!/usr/bin/env bash

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

RAW="$1"

if [ ! -f "$RAW" ]; then
    echo "ERRO: File not found: $RAW" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

INPUT_DIR=$(python3 -c "import config; print(config.INPUT_DIR)")
REAL_RAW=$(realpath "$RAW")
REAL_INPUT=$(realpath "$INPUT_DIR")

if [[ "$REAL_RAW" != "$REAL_INPUT"/* ]]; then
    echo "ERRO: '$RAW' is not inside INPUT_DIR ($INPUT_DIR). Deletion refused." >&2
    exit 1
fi

rm "$RAW"
echo "DELETED: $RAW"
