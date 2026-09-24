#!/usr/bin/env bash
# mark_image.sh — Mark an image (colored border + label) before `read`.
#
# The vision read tool has returned the WRONG image in past sessions.
# Always read a marked copy and verify the border color after reading.
#
# Usage (single image):
#   ./scripts/cli/mark_image.sh <image> <label> [color] [--out DIR] [range/crop ...]
#
# Usage (montage: several images in ONE read):
#   ./scripts/cli/mark_image.sh --montage <img1> <img2> ... \
#       --labels A1,A2 --colors red,blue [--out FILE] [--range top:0.20] [--crop ...]
#
# Output (stdout): absolute path of the marked image.
#
# Colors: red blue yellow magenta cyan orange green purple white black
# --range  side:fraction  KEEPS that band   (--range top:0.20  = top 20%)
# --crop side:fraction REMOVES that band (--crop top:0.20 = drops top 20%)
# Crop fraction: strictly < 0.5; range fraction: < 1.0.
# Both accept a leading `<índice>:` inside montages.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 2 ]; then
    echo "Usage: $0 <image> <label> [color] [--out DIR] [--range side:frac | --crop lado:frac] ..." >&2
    echo "       $0 --montage <img1> [img2...] --labels L1,L2 [--colors C1,C2] [--out FILE] [--range S] [--crop S]" >&2
    exit 1
fi

if [ "$1" = "--montage" ]; then
    python3 scripts/mark_image.py montage "${@:2}"
else
    IMAGE="$1"
    LABEL="$2"
    shift 2
    COLOR="red"
    EXTRA_ARGS=()
    if [ $# -gt 0 ] && [[ "$1" =~ ^(red|blue|yellow|magenta|cyan|orange|green|purple|white|black)$ ]]; then
        COLOR="$1"
        shift
    fi
    # --out DIR and --range/--crop are accepted in single-image mode too
    # (--out is used when re-marking under a fresh name to defeat the
    # stale-image read bug)
    while [ $# -gt 0 ]; do
        case "$1" in
            --out|--range|--crop)
                EXTRA_ARGS+=("$1" "$2"); shift 2 ;;
            *)
                EXTRA_ARGS+=(--crop "$1"); shift ;;
        esac
    done
    python3 scripts/mark_image.py mark "$IMAGE" --label "$LABEL" --color "$COLOR" "${EXTRA_ARGS[@]}"
fi
