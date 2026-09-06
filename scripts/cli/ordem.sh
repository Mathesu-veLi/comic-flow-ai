#!/usr/bin/env bash
# ordem.sh — Reading orders for characters and BIG events (graph in ordem/, disk = what you own).
#
# Usage:
#   ./scripts/cli/ordem.sh validar
#   ./scripts/cli/ordem.sh alvos
#   ./scripts/cli/ordem.sh comecar "Lanterna Verde" [--profundidade N] [--com-recomenda]
#   ./scripts/cli/ordem.sh baixar "Crise nas Infinitas Terras"
#   ./scripts/cli/ordem.sh gerar [ALVO ...]
#   ./scripts/cli/ordem.sh sync-komga [ALVO ...] [--aplicar]
#   ./scripts/cli/ordem.sh novos <cbz> [<cbz> ...] [--json]
#   ./scripts/cli/ordem.sh aplicar <proposta.json> [--dry-run]
#   ./scripts/cli/ordem.sh aprovar <id> ... | --todos

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/ordem.py "$@"
