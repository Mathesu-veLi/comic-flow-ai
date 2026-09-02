#!/usr/bin/env bash
# resolver_destino.sh — Resolve the library destination path for a research JSON.
#
# Usage:
#   ./scripts/cli/resolver_destino.sh <pesquisa.json>
#
# Output (stdout):
#   JSON with keys: destino, pasta_serie, nova_serie, nova_pasta
#   or: {"erro": "...", "mensagem": "..."}
#
# This is called by the orchestrator to determine where a CBZ will land
# before invoking converter_cbz.sh.
#
# Example:
#   ./scripts/cli/resolver_destino.sh "/path/to/cache/pesquisas/batman_001.json"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <pesquisa.json>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/router.py resolve "$1"
