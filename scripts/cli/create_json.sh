#!/usr/bin/env bash
# create_json.sh — Create the research JSON template for a raw comic file.
#
# Usage:
#   ./scripts/cli/create_json.sh <raw_file>
#   ./scripts/cli/create_json.sh --formato <fmt> <raw_file>
#
# Output (stdout):
#   Path to the created JSON file (in CACHE_PESQUISAS)
#
# Format presets (--formato):
#   O preset define apenas o campo `format` e `oneshot` — publisher NÃO é
#   pré-preenchido porque depende da edição específica (americana, licenciada
#   pela Panini, Eaglemoss, etc.) e deve sempre ser pesquisado individualmente.
#
#   single-issue   format: Single Issue
#   annual         format: Annual
#   one-shot       format: One-Shot, oneshot: true
#   tpb            format: Trade Paperback
#   hardcover      format: Hardcover
#   absolute       format: Absolute Edition
#   omnibus        format: Omnibus
#   graphic-novel  format: Graphic Novel, oneshot: true
#
#   Publishers válidos: "DC Comics" | "Panini Comics" | "Eaglemoss Collections"
#
# After this script, the agent fills the remaining JSON fields via direct
# file editing, then validates with validate_json.sh before proceeding.
#
# Examples:
#   ./scripts/cli/create_json.sh "/path/to/input/Batman #001.cbr"
#   ./scripts/cli/create_json.sh --formato annual "/path/to/input/Batman Annual #01.cbr"
#   ./scripts/cli/create_json.sh --formato tpb "/path/to/input/Saga Batman #01.cbr"

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--formato" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --formato <fmt> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/research.py criar --formato "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 [--formato <fmt>] <raw_file>" >&2
        exit 1
    fi
    python3 scripts/research.py criar "$1"
fi
