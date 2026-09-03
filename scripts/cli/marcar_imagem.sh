#!/usr/bin/env bash
# marcar_imagem.sh — Mark an image (colored border + label) before `read`.
#
# The vision read tool has returned the WRONG image in past sessions.
# Always read a marked copy and verify the border color after reading.
#
# Usage (single image):
#   ./scripts/cli/marcar_imagem.sh <image> <label> [color] [--out DIR] [faixa/recorte ...]
#
# Usage (montage: several images in ONE read):
#   ./scripts/cli/marcar_imagem.sh --montagem <img1> <img2> ... \
#       --rotulos A1,A2 --cores red,blue [--out FILE] [--faixa top:0.20] [--recorte ...]
#
# Output (stdout): absolute path of the marked image.
#
# Colors: red blue yellow magenta cyan orange green purple white black
# --faixa  lado:fração  KEEPS that band   (--faixa top:0.20  = top 20%)
# --recorte lado:fração REMOVES that band (--recorte top:0.20 = drops top 20%)
# Recorte fraction: strictly < 0.5; faixa fraction: < 1.0.
# Both accept a leading `<índice>:` inside montages.

set -euo pipefail

source .venv/bin/activate 2>/dev/null || true

if [ $# -lt 2 ]; then
    echo "Usage: $0 <image> <label> [color] [--out DIR] [--faixa lado:frac | --recorte lado:frac] ..." >&2
    echo "       $0 --montagem <img1> [img2...] --rotulos L1,L2 [--cores C1,C2] [--out FILE] [--faixa S] [--recorte S]" >&2
    exit 1
fi

if [ "$1" = "--montagem" ]; then
    python3 scripts/marcar_imagem.py montagem "${@:2}"
else
    IMAGE="$1"
    LABEL="$2"
    shift 2
    COR="red"
    EXTRA_ARGS=()
    if [ $# -gt 0 ] && [[ "$1" =~ ^(red|blue|yellow|magenta|cyan|orange|green|purple|white|black)$ ]]; then
        COR="$1"
        shift
    fi
    # --out DIR and --faixa/--recorte are accepted in single-image mode too
    # (--out is used when re-marking under a fresh name to defeat the
    # stale-image read bug)
    while [ $# -gt 0 ]; do
        case "$1" in
            --out|--faixa|--recorte)
                EXTRA_ARGS+=("$1" "$2"); shift 2 ;;
            *)
                EXTRA_ARGS+=(--recorte "$1"); shift ;;
        esac
    done
    python3 scripts/marcar_imagem.py marcar "$IMAGE" --label "$LABEL" --cor "$COR" "${EXTRA_ARGS[@]}"
fi
