#!/usr/bin/env bash
# Full queue pipeline without an agent (replaces the orchestrator agent).
# Usage: ./scripts/cli/pipeline.sh process [--source URL] [--max-batches N] [--jobs 3]
#        ./scripts/cli/pipeline.sh status

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi

log_note "pipeline.sh command: $*"
python3 scripts/pipeline.py "$@"
_dc_pipeline_rc=$?
log_note "pipeline.py finished with exit $_dc_pipeline_rc"
exit $_dc_pipeline_rc
