#!/usr/bin/env bash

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
