#!/usr/bin/env bash
# Automatic fixers for one research JSON (deterministic tag repairs) or
# download error diagnosis.
# Usage: ./scripts/cli/fixers.sh <research.json> [--dry-run] [--json]
#        ./scripts/cli/fixers.sh --diagnose-download <logfile|->

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 <research.json> [--dry-run] [--json] | --diagnose-download <logfile|->" >&2
    exit 1
fi

python3 scripts/util/fixers.py "$@"
