#!/usr/bin/env bash
# Find the Fandom page prefix for a series (used to auto-correct wiki FAILs).
# Usage: ./scripts/cli/wiki_prefix.sh "<series>" [--model M]

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 \"<series>\" [--model M]" >&2
    exit 1
fi

python3 scripts/research/wiki_prefix.py "$@"
