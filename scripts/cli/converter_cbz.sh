#!/usr/bin/env bash
# converter_cbz.sh — Convert a raw comic file to CBZ with ComicInfo.xml.
#
# Usage:
#   ./scripts/cli/converter_cbz.sh <raw_file> <pesquisa.json>
#
# Output (stdout):
#   "OK: <destination_path>"  on success
#   "ERRO: <reason>"          on failure (exit code 1)
#
# This script runs the full conversion pipeline:
#   1. Validates the research JSON
#   2. Resolves the destination path via router.py
#   3. Extracts and normalizes images
#   4. Generates ComicInfo.xml
#   5. Packages the CBZ
#   6. Validates the CBZ integrity
#   7. Moves it to the library
#   8. Creates series.json if this is a new series
#
# The raw file is NOT deleted by this script. The caller (orchestrator)
# is responsible for deletion after verifying the CBZ XML.
#
# Example:
#   ./scripts/cli/converter_cbz.sh \
#     "/path/to/input/Batman #001.cbr" \
#     "/path/to/cache/pesquisas/batman_001.json"

set -euo pipefail

if [ $# -lt 2 ]; then
    echo "Usage: $0 <raw_file> <pesquisa.json>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/process_cbz.py "$1" "$2"
