#!/usr/bin/env bash
# ordem.sh — Reading orders for characters and BIG events (graph in ordem/, disk = what you own).
#
# Usage:
#   ./scripts/cli/ordem.sh validar | alvos | lacunas
#   ./scripts/cli/ordem.sh comecar "Lanterna Verde" [--solo] [--desde U] [--ate U] [--com-opcionais] [--motivos]
#   ./scripts/cli/ordem.sh baixar  "Crise nas Infinitas Terras"
#   ./scripts/cli/ordem.sh ate <unidade>
#   ./scripts/cli/ordem.sh gerar [ALVO ...]            # index.html + .md + .cbl
#   ./scripts/cli/ordem.sh sync-komga [ALVO ...] [--aplicar]
#   ./scripts/cli/ordem.sh novos <cbz> [<cbz> ...] [--json]
#   ./scripts/cli/ordem.sh aplicar <proposta.json> [--dry-run]
#   ./scripts/cli/ordem.sh aprovar <id> ... | --todos [--forcar]
#   ./scripts/cli/ordem.sh completa <alvo> [--desmarcar]
#   ./scripts/cli/ordem.sh cobertura <personagem>
#   ./scripts/cli/ordem.sh era [ALVO ...] [--json]    # trilhas x era atual (All In)

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/ordem.py "$@"
