#!/usr/bin/env bash
# extrair_pagina.sh — Extract a single page from a raw comic file.
#
# Usage:
#   ./scripts/cli/extrair_pagina.sh <raw_file> <page|last>
#   ./scripts/cli/extrair_pagina.sh <raw_file> --info
#
# Output (stdout):
#   Absolute path to the extracted page, or "ERRO: <message>"
#
# Notes:
#   - Page numbering is 1-based over sorted image names; `last` = final page.
#   - Default output dir: /tmp/opencode/paginas (recreated automatically).
#   - NEVER extract pages by piping `7z l`/`unrar lb` through awk — internal
#     paths contain spaces. This script handles that.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 2 ]; then
    echo "Usage: $0 <raw_file> <page|last> | $0 <raw_file> --info" >&2
    exit 1
fi

python3 scripts/extrair_pagina.py "$1" "$2"
