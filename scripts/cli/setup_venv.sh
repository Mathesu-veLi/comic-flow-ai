#!/usr/bin/env bash
# setup_venv.sh — Ensure the Python virtual environment is ready.
#
# Usage:
#   source scripts/cli/setup_venv.sh
#   # or, if you just want the exit code:
#   ./scripts/cli/setup_venv.sh
#
# Creates .venv and installs requirements if missing.
# Activates the venv in the current shell when sourced.
# Safe to run multiple times.

set -euo pipefail

if [ ! -f ".venv/bin/activate" ]; then
    echo "[-->] Creating virtual environment..."
    python3 -m venv .venv
    source .venv/bin/activate
    echo "[-->] Installing dependencies..."
    pip install -r requirements.txt --quiet
    echo "[ OK] Virtual environment ready"
else
    source .venv/bin/activate
    echo "[ OK] Virtual environment already exists"
fi
