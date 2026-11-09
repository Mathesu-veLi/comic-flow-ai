#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

if [ ! -f ".venv/bin/activate" ]; then
    log_step "Creating virtual environment..."
    log_note "running: python3 -m venv .venv"
    python3 -m venv .venv
    source .venv/bin/activate
    log_step "Installing dependencies..."
    log_note "running: pip install -r requirements.txt --quiet"
    pip install -r requirements.txt --quiet
    log_ok "Virtual environment ready"
else
    source .venv/bin/activate
    log_ok "Virtual environment already exists"
fi
