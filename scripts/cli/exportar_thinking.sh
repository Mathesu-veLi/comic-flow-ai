#!/usr/bin/env bash
# exportar_thinking.sh — Export one opencode session's reasoning/tool-call transcript to Markdown.
#
# Use it to answer "why did this @issue-researcher run take so long": it dumps the
# model's reasoning blocks, every tool call and a per-step timing/token table.
#
# Usage:
#   ./scripts/cli/exportar_thinking.sh <session_id> [--out FILE] [--full] [--no-tools]
#   ./scripts/cli/exportar_thinking.sh --latest [--agent issue-researcher] [--out FILE]
#
#   <session_id>   ses_… — a parent session resolves to its newest child (the subagent)
#   --latest       most recently updated session, optionally filtered by --agent
#   --out FILE     write the .md here (default: stdout)
#   --full         no truncation of tool input/output (default 300/400 chars)
#   --no-tools     reasoning only
#
# Thin wrapper over: python3 scripts/exportar_thinking.py  (read-only DB access)

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/exportar_thinking.py "$@"
