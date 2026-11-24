#!/usr/bin/env bash
# Look up metadata from external sources (Guia dos Quadrinhos / ComicVine /
# League of Comic Geeks / DC Fandom wiki). Provider order is language-aware:
# en-US or scan-group rips prefer DC Fandom first (scans are English-language
# originals), pt-BR prefers Guia dos Quadrinhos then Fandom as fallback.
# ComicVine needs COMICVINE_API_KEY in .env. GQ/League use a headed browser
# under Xvfb (invisible) to solve Cloudflare challenges. Pass --scan for
# scan-group rips (Darkseid Club, Zona Fantasma, …) to use Fandom first.
# Requires: patchright installed and its Chromium available.
source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail
export PYTHONUNBUFFERED=1

source .venv/bin/activate 2>/dev/null || true

# Run under Xvfb when possible so the browser stays in the background
# (no visible window). xvfb-run overrides DISPLAY for the child process.
if [ -z "${DC_NOSCRAPER_XVFB:-}" ] && command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a python3 scripts/util/sources.py "$@"
    exit $?
fi

python3 scripts/util/sources.py "$@"
