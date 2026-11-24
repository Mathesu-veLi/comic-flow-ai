#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 2 ]; then
    echo "Usage: $0 <image> <label> [color] [--out DIR] [--range side:frac | --crop lado:frac] ..." >&2
    echo "       $0 --montage <img1> [img2...] --labels L1,L2 [--colors C1,C2] [--out FILE] [--range S] [--crop S]" >&2
    exit 1
fi

if [ "$1" = "--montage" ]; then
    python3 scripts/conversion/mark_image.py montage "${@:2}"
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
    while [ $# -gt 0 ]; do
        case "$1" in
            --out|--range|--crop)
                EXTRA_ARGS+=("$1" "$2"); shift 2 ;;
            *)
                EXTRA_ARGS+=(--crop "$1"); shift ;;
        esac
    done
    python3 scripts/conversion/mark_image.py mark "$IMAGE" --label "$LABEL" --color "$COLOR" "${EXTRA_ARGS[@]}"
fi
