#!/usr/bin/env bash
# Full queue pipeline without an agent (replaces the orchestrator agent).
# Usage: ./scripts/cli/pipeline.sh process [--source URL] [--max-batches N] [--jobs 3]
#        ./scripts/cli/pipeline.sh status

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi

python3 scripts/pipeline.py "$@"
