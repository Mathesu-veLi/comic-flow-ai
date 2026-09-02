#!/usr/bin/env bash
# criar_json.sh — Create the research JSON template for a raw comic file.
#
# Usage:
#   ./scripts/cli/criar_json.sh <raw_file>
#
# Output (stdout):
#   Path to the created JSON file (in CACHE_PESQUISAS)
#
# After this script, the agent fills the JSON fields via direct file editing,
# then validates with validar_json.sh before proceeding to CBZ conversion.
#
# Example:
#   ./scripts/cli/criar_json.sh "/path/to/input/Batman #001.cbr"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <raw_file>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/pesquisar.py criar "$1"
