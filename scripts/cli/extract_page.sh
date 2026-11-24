#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 2 ]; then
    echo "Usage: $0 <raw_file> <page|last> | $0 <raw_file> --info" >&2
    exit 1
fi

python3 scripts/conversion/extract_page.py "$1" "$2"
