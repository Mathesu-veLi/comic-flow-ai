#!/usr/bin/env bash
# vision_check.sh — Does the agents' LLM accept image input? (orchestrator, once per session)
#
# Usage:
#   ./scripts/cli/vision_check.sh                    # check (cached 12h)
#   ./scripts/cli/vision_check.sh --refresh          # ignore the cache
#   ./scripts/cli/vision_check.sh probe-make         # unknown model: prints a test image path
#   ./scripts/cli/vision_check.sh probe-verify CODE  # CODE = the 5 characters you read in it
#
# Stdout:
#   VISION_MODE=native|none|unknown
#   VISION_MODEL=<provider/model>
#   VISION_SOURCE=cache|opencode-json|opencode-models|probe
#
# Exit: 0 native, 2 none, 3 unknown (run the probe), 1 error.
# The orchestrator passes VISION_MODE to every subagent that needs it; subagents never
# re-detect it (no describe_image attempts, no OCR workarounds).

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/vision_check.py "$@"
