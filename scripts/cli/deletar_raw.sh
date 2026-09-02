#!/usr/bin/env bash
# deletar_raw.sh — Delete the raw comic file after successful CBZ verification.
#
# Usage:
#   ./scripts/cli/deletar_raw.sh <raw_file>
#
# IMPORTANT: Only call this AFTER verificar_cbz.sh exits 0.
# This script refuses to delete files outside INPUT_DIR for safety.
#
# Example:
#   ./scripts/cli/deletar_raw.sh "/path/to/input/Batman #001.cbr"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

RAW="$1"

# Safety: confirm file exists
if [ ! -f "$RAW" ]; then
    echo "ERRO: File not found: $RAW" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

# Safety: confirm file is inside INPUT_DIR
INPUT_DIR=$(python3 -c "import config; print(config.INPUT_DIR)")
REAL_RAW=$(realpath "$RAW")
REAL_INPUT=$(realpath "$INPUT_DIR")

if [[ "$REAL_RAW" != "$REAL_INPUT"/* ]]; then
    echo "ERRO: '$RAW' is not inside INPUT_DIR ($INPUT_DIR). Deletion refused." >&2
    exit 1
fi

rm "$RAW"
echo "DELETED: $RAW"
