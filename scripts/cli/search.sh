#!/usr/bin/env bash
# Web search for the research phase (Brave → Bing → Bing RSS, first engine with hits wins).
# Usage: ./scripts/cli/search.sh [-n N] "<query>"

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail
export PYTHONUNBUFFERED=1

if [ $# -lt 1 ]; then
    echo "Usage: $0 [-n N] \"consulta\"" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 scripts/util/web.py search "$@"
