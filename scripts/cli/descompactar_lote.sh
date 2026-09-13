#!/usr/bin/env bash
# descompactar_lote.sh — expand zips that hold ONLY convertible raws.
#
# A *zip-lote* is a .zip under INPUT_DIR whose non-junk members are all
# convertible raws (.cbr/.cbz/.rar/.pdf/.zip; junk = __MACOSX, .DS_Store,
# Thumbs.db, .txt/.nfo/…). It is extracted into input/<stem>/ and the zip is
# deleted after a verified extraction (zip-slip, name collisions and empty
# extractions abort that zip and keep it on disk).
#
# Zips of images are NOT expanded — they stay a single raw that process_cbz
# opens at conversion. Mixed zips (raws + images) are reported and left
# untouched for a human decision. Nested zips inside a batch are expanded too
# (fixpoint, capped at 10 passes).
#
# preparar_lote.sh runs this automatically before every batch; this script is
# the manual/standalone entry point (same thing `python3 scripts/lote.py descompactar`).
#
# Usage:
#   ./scripts/cli/descompactar_lote.sh            # expand everything
#   ./scripts/cli/descompactar_lote.sh --dry-run  # classify only, extract nothing
#
# Output: one line per zip (EXPANDIU / MANTIDO / IGNORADO / ERRO), then a summary.
# Exit codes:
#   0 — completed, no zip errored
#   1 — usage / at least one zip errored

set -euo pipefail

ARGS=()
if [ "${1:-}" = "--dry-run" ]; then
    ARGS+=(--dry-run)
elif [ $# -gt 0 ]; then
    echo "Usage: $0 [--dry-run]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 scripts/lote.py descompactar ${ARGS[@]+"${ARGS[@]}"}
