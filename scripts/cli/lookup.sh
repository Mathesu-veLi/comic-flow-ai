#!/usr/bin/env bash
# Look up metadata from external sources (Guia dos Quadrinhos / ComicVine /
# League of Comic Geeks). Provider order is language-aware: en-US prefers
# ComicVine, pt-BR prefers Guia dos Quadrinhos. ComicVine needs
# COMICVINE_API_KEY in .env. GQ/League use a headed browser under Xvfb
# (invisible) to solve Cloudflare challenges.
# Requires: patchright installed and its Chromium available.
set -euo pipefail
export PYTHONUNBUFFERED=1

source .venv/bin/activate 2>/dev/null || true

# Run under Xvfb when possible so the browser stays in the background
# (no visible window). xvfb-run overrides DISPLAY for the child process.
if [ -z "${DC_NOSCRAPER_XVFB:-}" ]; then
    if command -v xvfb-run >/dev/null 2>&1; then
        exec xvfb-run -a python3 scripts/sources.py "$@"
    fi
fi

exec python3 scripts/sources.py "$@"
