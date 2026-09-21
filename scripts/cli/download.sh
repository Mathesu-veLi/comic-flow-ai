#!/usr/bin/env bash
# download.sh — Download comics from a link straight into INPUT_DIR (then process them as usual).
#
# Usage:
#   ./scripts/cli/download.sh <fonte> [--serie "Nome"] [--volume AAAA] [--dry-run] [--refazer]
#                                   [--ids 1-12,15] [--dir /pasta/na/share] [--verbose]
#
# <fonte>: saved forum page .html (recommended), the topic URL, or a TeraBox share link.
# Prints one line per file, then DOWNLOAD_ID=<id> and RESUMO: ok N · pulados N · falhas N.
# Exit: 0 ok · 1 error · 2 some downloads failed · 3 a PERGUNTA: line needs an answer.

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/download.py "$@"
