#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

RAW="$1"

log_step "checking raw file: $RAW"
if [ ! -f "$RAW" ]; then
    log_error "file not found: $RAW"
    echo "ERRO: File not found: $RAW" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

INPUT_DIR=$(python3 -c "import config; print(config.INPUT_DIR)")
REAL_RAW=$(realpath "$RAW")
REAL_INPUT=$(realpath "$INPUT_DIR")

if [[ "$REAL_RAW" != "$REAL_INPUT"/* ]]; then
    log_error "'$RAW' is not inside INPUT_DIR ($INPUT_DIR); deletion refused"
    echo "ERRO: '$RAW' is not inside INPUT_DIR ($INPUT_DIR). Deletion refused." >&2
    exit 1
fi

log_note "deleting verified raw inside INPUT_DIR: $REAL_RAW"
rm "$RAW"
log_ok "deleted: $RAW"
echo "DELETED: $RAW"
