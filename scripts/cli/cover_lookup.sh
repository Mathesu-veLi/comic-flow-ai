#!/usr/bin/env bash
# cover_lookup.sh — Reverse image search for a comic cover.
#
# Usage:
#   ./scripts/cli/cover_lookup.sh <cover_jpeg_path> [--scan-group]
#
# Output (stdout):
#   JSON with keys: source_urls, raw_ocr, confidence, scan_group_logo
#
# Options:
#   --scan-group   Flag that the cover has a scan group watermark; instructs
#                  the lookup to search for the original American edition.
#
# Examples:
#   ./scripts/cli/cover_lookup.sh "/path/to/cache/capas/batman_001.jpg"
#   ./scripts/cli/cover_lookup.sh "/path/to/cache/capas/batman_001.jpg" --scan-group

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <cover_jpeg_path> [--scan-group]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true
python3 scripts/cover_lookup.py "$@"
