#!/usr/bin/env bash
# Plan reading-order changes (replaces the @order-planner agent).
# Usage: ./scripts/cli/plan_order.sh --cbz <a.cbz> [--targets t1,t2] --proposal <path>
#        ./scripts/cli/plan_order.sh --mode backfill --track <id> --until <unit> --proposal <path>
#        ./scripts/cli/plan_order.sh --mode extend --track <id> --from <unit> --proposal <path>

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 1 ]; then
    echo "Usage: $0 --cbz <file> --proposal <path> [--targets t1,t2] | --mode backfill|extend ..." >&2
    exit 1
fi

python3 scripts/order/plan_order.py "$@"
