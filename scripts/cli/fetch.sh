#!/usr/bin/env bash
# webfetch for the LLM scripts: fetch a URL and print readable text.
# Exit 0 = ok, 2 = fetch failed (reason on stderr).

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 <url> [--max-bytes N] [--raw]" >&2
    exit 1
fi

python3 scripts/util/web.py "$@"
