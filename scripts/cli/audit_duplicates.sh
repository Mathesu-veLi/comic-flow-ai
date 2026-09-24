#!/usr/bin/env bash

set -uo pipefail

source .venv/bin/activate 2>/dev/null || true
python3 scripts/audit_duplicates.py "$@"
