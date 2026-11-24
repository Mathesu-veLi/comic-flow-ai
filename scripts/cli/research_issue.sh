#!/usr/bin/env bash
# Research ONE comic issue from its brief (replaces the @issue-researcher agent).
# Usage: ./scripts/cli/research_issue.sh --brief <brief_NN.md> [--cover-mode sidecar|none]

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 --brief <brief_NN.md> [--cover-mode sidecar|none] [--language tag]" >&2
    exit 1
fi

python3 scripts/research/research_issue.py "$@"
