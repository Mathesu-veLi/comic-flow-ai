#!/usr/bin/env bash
# criar_json.sh — Create the research JSON template for a raw comic file.
#
# Usage:
#   ./scripts/cli/criar_json.sh <raw_file>
#   ./scripts/cli/criar_json.sh --formato <fmt> <raw_file>
#
# Output (stdout):
#   Path to the created JSON file (in CACHE_PESQUISAS)
#
# Format presets (--formato):
#   single-issue   publisher: DC Comics, format: Single Issue (default)
#   annual         publisher: DC Comics, format: Annual
#   one-shot       publisher: DC Comics, format: One-Shot, oneshot: true
#   tpb            publisher: Panini Comics, format: Trade Paperback
#   hardcover      publisher: Panini Comics, format: Hardcover
#   absolute       publisher: Panini Comics, format: Absolute Edition
#   omnibus        publisher: DC Comics, format: Omnibus
#   graphic-novel  publisher: DC Comics, format: Graphic Novel, oneshot: true
#
# After this script, the agent fills the remaining JSON fields via direct
# file editing, then validates with validar_json.sh before proceeding.
#
# Examples:
#   ./scripts/cli/criar_json.sh "/path/to/input/Batman #001.cbr"
#   ./scripts/cli/criar_json.sh --formato annual "/path/to/input/Batman Annual #01.cbr"
#   ./scripts/cli/criar_json.sh --formato tpb "/path/to/input/Saga Batman #01.cbr"

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ "${1:-}" = "--formato" ]; then
    if [ $# -lt 3 ]; then
        echo "Usage: $0 --formato <fmt> <raw_file>" >&2
        exit 1
    fi
    python3 scripts/pesquisar.py criar --formato "$2" "$3"
else
    if [ $# -lt 1 ]; then
        echo "Usage: $0 [--formato <fmt>] <raw_file>" >&2
        exit 1
    fi
    python3 scripts/pesquisar.py criar "$1"
fi
