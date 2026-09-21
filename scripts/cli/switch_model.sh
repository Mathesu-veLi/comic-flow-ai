#!/usr/bin/env bash
# switch_model.sh — Switch the LLM of the agents in ONE place (free models only by default).
#
# Usage:
#   ./scripts/cli/switch_model.sh <provider/model> [agent ...]   # default: every agent
#   ./scripts/cli/switch_model.sh opencode/mimo-v2.5-free cover-reader
#   ./scripts/cli/switch_model.sh --permitir-pago <provider/model> [agent ...]
#
# Updates `model:` in .opencode/agents/<agent>.md and opencode.json, then re-checks
# vision for cover-reader's model. Refuses ids that are not free (`*-free`, `*:free`)
# unless --permitir-pago is given.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/switch_model.py "$@"
