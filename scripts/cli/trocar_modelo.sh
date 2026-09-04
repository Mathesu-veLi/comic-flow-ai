#!/usr/bin/env bash
# trocar_modelo.sh — Switch the LLM of the agents in ONE place (free models only by default).
#
# Usage:
#   ./scripts/cli/trocar_modelo.sh <provider/model> [agent ...]   # default: every agent
#   ./scripts/cli/trocar_modelo.sh opencode/mimo-v2.5-free cover-reader
#   ./scripts/cli/trocar_modelo.sh --permitir-pago <provider/model> [agent ...]
#
# Updates `model:` in .opencode/agents/<agent>.md and opencode.json, then re-checks
# vision for cover-reader's model. Refuses ids that are not free (`*-free`, `*:free`)
# unless --permitir-pago is given.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/trocar_modelo.py "$@"
