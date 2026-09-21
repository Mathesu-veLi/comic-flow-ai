#!/usr/bin/env bash
# test.sh — Regression tests (validator rules, batch helpers). Never touches the real config/library.
#
# Usage:
#   ./scripts/cli/test.sh            # all tests
#   ./scripts/cli/test.sh -k coleta  # only tests matching "coleta"
#
# Needs: pip install -r requirements-dev.txt

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 -m pytest tests -q "$@"
