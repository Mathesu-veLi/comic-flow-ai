#!/usr/bin/env bash
# order.sh — Reading orders for characters and BIG events (graph in order/, disk = what you own).
#
# Usage:
#   ./scripts/cli/order.sh validate | targets | gaps
#   ./scripts/cli/order.sh start "Lanterna Verde" [--solo] [--since U] [--until U] [--with-optional] [--reasons]
#   ./scripts/cli/order.sh download  "Crise nas Infinitas Terras"
#   ./scripts/cli/order.sh until <unidade>
#   ./scripts/cli/order.sh generate [ALVO ...]            # index.html + .md + .cbl
#   ./scripts/cli/order.sh sync-komga [ALVO ...] [--apply]
#   ./scripts/cli/order.sh new <cbz> [<cbz> ...] [--json]
#   ./scripts/cli/order.sh apply <proposal.json> [--dry-run]
#   ./scripts/cli/order.sh approve <id> ... | --all [--force]
#   ./scripts/cli/order.sh complete <alvo> [--unmark]
#   ./scripts/cli/order.sh coverage <personagem>
#   ./scripts/cli/order.sh era [ALVO ...] [--json]    # trilhas x era atual (All In)

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/routing/reading_order.py "$@"
