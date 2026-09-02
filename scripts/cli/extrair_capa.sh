#!/usr/bin/env bash
# extrair_capa.sh — Extract the cover image from a raw comic file.
#
# Usage:
#   ./scripts/cli/extrair_capa.sh <raw_file>
#   ./scripts/cli/extrair_capa.sh --rename-ad <ad_filename> <raw_file>
#
# Output (stdout):
#   Absolute path to the extracted cover JPEG, or "ERRO: <message>"
#
# Examples:
#   ./scripts/cli/extrair_capa.sh "/path/to/Batman #001.cbr"
#   ./scripts/cli/extrair_capa.sh --rename-ad "001.jpg" "/path/to/Batman #001.cbr"

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--rename-ad" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --rename-ad <ad_filename> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/extrair_capa.py --rename-ad "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 <raw_file>" >&2
        exit 1
    fi
    python3 scripts/extrair_capa.py "$1"
fi
