#!/usr/bin/env bash
# order.sh — Reading orders for characters and BIG events (graph in ordem/, disk = what you own).
#
# Usage:
#   ./scripts/cli/order.sh validar | alvos | lacunas
#   ./scripts/cli/order.sh comecar "Lanterna Verde" [--solo] [--desde U] [--ate U] [--com-opcionais] [--motivos]
#   ./scripts/cli/order.sh baixar  "Crise nas Infinitas Terras"
#   ./scripts/cli/order.sh ate <unidade>
#   ./scripts/cli/order.sh gerar [ALVO ...]            # index.html + .md + .cbl
#   ./scripts/cli/order.sh sync-komga [ALVO ...] [--aplicar]
#   ./scripts/cli/order.sh novos <cbz> [<cbz> ...] [--json]
#   ./scripts/cli/order.sh aplicar <proposta.json> [--dry-run]
#   ./scripts/cli/order.sh aprovar <id> ... | --todos [--forcar]
#   ./scripts/cli/order.sh completa <alvo> [--desmarcar]
#   ./scripts/cli/order.sh cobertura <personagem>
#   ./scripts/cli/order.sh era [ALVO ...] [--json]    # trilhas x era atual (All In)

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/reading_order.py "$@"
