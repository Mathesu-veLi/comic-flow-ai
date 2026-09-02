#!/usr/bin/env bash
# cover_lookup.sh — Reverse image search for a comic cover.
#
# Usage:
#   ./scripts/cli/cover_lookup.sh preflight
#   ./scripts/cli/cover_lookup.sh <cover_jpeg_path> [--scan-group]
#
# Subcommand: preflight
#   Check if any lookup strategy (SerpApi, google-lens-scraper) is available.
#   Prints JSON: {"serpapi": bool, "scraper": bool, "any": bool}
#   Call this ONCE at the start of a batch. If "any" is false, skip
#   cover_lookup for all files in the batch — every call would return
#   source_used: "none" and waste tokens on failed fallback attempts.
#
# Subcommand: <image> [--scan-group]
#   Run reverse image search. Prints JSON with keys:
#   source_urls, raw_ocr, confidence, scan_group_logo
#
# Examples:
#   ./scripts/cli/cover_lookup.sh preflight
#   ./scripts/cli/cover_lookup.sh "/path/to/cache/capas/batman_001.jpg"
#   ./scripts/cli/cover_lookup.sh "/path/to/cache/capas/batman_001.jpg" --scan-group

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 preflight | <cover_jpeg_path> [--scan-group]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/cover_lookup.py "$@"
