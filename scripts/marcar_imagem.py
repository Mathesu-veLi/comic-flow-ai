"""
marcar_imagem.py — Mark images so the `read` tool cannot return the wrong file.

Why: the vision `read` tool has returned a DIFFERENT image than the requested
one in past sessions. A marked copy carries a colored border + large label, so
after reading you can verify which file you actually saw (border color and
label must match what you asked for).

Usage:
    # 1) single image
    python3 scripts/marcar_imagem.py marcar <image> --label A1 [--cor red]
        [--out DIR] [--recorte bottom:0.12]

    # 2) montage: N images stacked vertically, read once (saves reads)
    python3 scripts/marcar_imagem.py montagem <img1> <img2> ...
        --rotulos A1,B2 [--cores red,blue]
        [--recorte bottom:0.12] [--recorte 1:top:0.2]
        [--out FILE]

Stdout (one line on success):
    /absolute/path/to/marked.png

Recorte/faixa — the two crop specs do OPPOSITE things:

  --recorte <lado>:<fração>   REMOVES that band   (--recorte top:0.20 throws
                              the top 20% away, keeping the bottom 80%).
                              fração must be in (0, 0.5).
  --faixa   <lado>:<fração>   KEEPS that band      (--faixa top:0.20 keeps
                              the top 20% and drops the rest).
                              fração must be in (0, 1).

  lado = top|bottom|left|right. Prefix with `<índice>:` to apply only to that
  image inside a montage (0-based): `--faixa 3:top:0.2`.

  To read the top band of every cover in one montage:
    python3 scripts/marcar_imagem.py montagem c1.jpg c2.jpg ... \
        --rotulos C1,C2,... --faixa top:0.20 --out /tmp/out.jpg

Colors: red, blue, yellow, magenta, cyan, orange, green, purple, white, black.
"""

import argparse
import os
import sys

DEFAULT_OUT_DIR = "/tmp/opencode/marcas"

COLORS = {
    "red": (220, 30, 30),
    "blue": (30, 80, 220),
    "yellow": (240, 200, 20),
    "magenta": (220, 40, 180),
    "cyan": (30, 190, 210),
    "orange": (245, 130, 20),
    "green": (40, 170, 60),
    "purple": (140, 50, 190),
    "white": (250, 250, 250),
    "black": (10, 10, 10),
}


def _load_image(path):
    try:
        from PIL import Image
    except ImportError:
        raise RuntimeError("Pillow ausente — ative o .venv e pip install -r requirements.txt")
    if not os.path.exists(path):
        raise RuntimeError(f"Imagem não encontrada: {path}")
    img = Image.open(path)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


def _font(size):
    from PIL import ImageFont
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _crop(img, spec):
    """spec: '<lado>:<fração>' or '<indice>:<lado>:<fração>'"""
    parts = spec.split(":")
    if len(parts) == 2:
        side, pct = parts
    elif len(parts) == 3:
        _idx, side, pct = parts  # caller decides whether to apply
        side, pct = side, pct
    else:
        raise RuntimeError(f"--recorte inválido: {spec} (esperado lado:fração)")
    side = side.lower()
    frac = float(pct)
    if side not in ("top", "bottom", "left", "right"):
        raise RuntimeError(f"--recorte lado inválido: {side}")
    if not (0.0 < frac < 0.5):
        raise RuntimeError(f"--recorte fração fora de (0,0.5): {frac}")
    w, h = img.size
    box = {
        "top": (0, int(h * frac), w, h),
        "bottom": (0, 0, w, int(h * (1 - frac))),
        "left": (int(w * frac), 0, w, h),
        "right": (0, 0, int(w * (1 - frac)), h),
    }[side]
    return img.crop(box)


def _apply_crops(img, specs, index):
    """specs: list of raw --recorte values (mixed global / indexed)."""
    for spec in specs:
        parts = spec.split(":")
        if len(parts) == 3:
            if int(parts[0]) != index:
                continue
            spec = f"{parts[1]}:{parts[2]}"
        img = _crop(img, spec)
    return img


def _faixa(img, spec, index):
    """--faixa <lado>:<fração> = KEEP that band of the image (the inverse of
    --recorte, which REMOVES the band). `--faixa top:0.20` keeps the top 20%.

    Indexed form `<índice>:<lado>:<fração>` applies to one montage entry.
    """
    parts = spec.split(":")
    if len(parts) == 3:
        if int(parts[0]) != index:
            return img
        spec = f"{parts[1]}:{parts[2]}"
    side, pct = spec.split(":", 1)
    side = side.lower()
    frac = float(pct)
    if side not in ("top", "bottom", "left", "right"):
        raise RuntimeError(f"--faixa lado inválido: {side}")
    if not (0.0 < frac < 1.0):
        raise RuntimeError(f"--faixa fração fora de (0,1): {frac}")
    w, h = img.size
    box = {
        "top": (0, 0, w, int(h * frac)),
        "bottom": (0, int(h * (1 - frac)), w, h),
        "left": (0, 0, int(w * frac), h),
        "right": (int(w * (1 - frac)), 0, w, h),
    }[side]
    return img.crop(box)


def _apply_faixas(img, specs, index):
    for spec in specs or []:
        img = _faixa(img, spec, index)
    return img


def _unique_pad(img, seed):
    """Append 1-3 px on the right so two marked files never share dimensions.

    The `read` tool's stale-image bug survives filename rotation; changing the
    pixel dimensions is what actually defeats its cache.
    """
    from PIL import Image
    pad = (sum(ord(c) for c in seed) % 3) + 1
    w, h = img.size
    out = Image.new("RGB", (w + pad, h), (255, 255, 255))
    out.paste(img, (0, 0))
    return out


def _warn_heights(loaded, labels):
    hs = [im.height for im in loaded]
    med = sorted(hs)[len(hs) // 2]
    off = [(i, labels[i], hs[i]) for i in range(len(hs)) if abs(hs[i] - med) > max(20, med * 0.25)]
    if off:
        print(
            f"AVISO: alturas fora do padrão (mediana={med}px): "
            + ", ".join(f"{lab}={h}px" for _, lab, h in off),
            file=sys.stderr,
        )


def _mark(img, label, color_name):
    from PIL import ImageDraw
    if color_name not in COLORS:
        raise RuntimeError(f"Cor inválida: {color_name}. Opções: {sorted(COLORS)}")
    color = COLORS[color_name]
    w, h = img.size
    border = max(10, h // 45)
    out = img.copy()
    draw = ImageDraw.Draw(out)
    for i in range(border):
        draw.rectangle([i, i, w - 1 - i, h - 1 - i], outline=color)

    font_size = max(28, h // 10)
    font = _font(font_size)
    text = f" {label} "
    tb = draw.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad = max(8, border // 2)
    x0, y0 = border + pad, border + pad
    draw.rectangle([x0 - pad, y0 - pad, x0 + tw + pad, y0 + th + pad], fill=color)
    fg = (0, 0, 0) if color_name in ("yellow", "white") else (255, 255, 255)
    draw.text((x0, y0), text, font=font, fill=fg)
    return out


def _resize_to_width(img, target_w):
    if img.width == target_w:
        return img
    ratio = target_w / img.width
    new_size = (target_w, max(1, int(img.height * ratio)))
    return img.resize(new_size)


def cmd_marcar(args):
    img = _load_image(args.image)
    img = _apply_faixas(img, args.faixa, 0)
    if args.recorte:
        img = _apply_crops(img, args.recorte, 0)
    marked = _mark(img, args.label, args.cor)
    marked = _unique_pad(marked, args.label)
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{args.label}.png")
    marked.save(out_path, "PNG")
    print(out_path)


def cmd_montagem(args):
    images = args.image
    labels = [l.strip() for l in args.rotulos.split(",") if l.strip()]
    cores = [c.strip() for c in args.cores.split(",") if c.strip()]
    if len(labels) != len(images):
        raise RuntimeError(f"--rotulos ({len(labels)}) não bate com as imagens ({len(images)}).")
    if not cores:
        cores = list(COLORS)[:len(images)]
    if len(cores) < len(images):
        cores = (cores * len(images))[:len(images)]

    loaded = []
    for i, path in enumerate(images):
        img = _load_image(path)
        img = _apply_faixas(img, args.faixa, i)
        img = _apply_crops(img, args.recorte or [], i)
        loaded.append(img)

    target_w = min(max(im.width for im in loaded), 1600)
    marked = [_resize_to_width(im, target_w) for im in loaded]
    _warn_heights(marked, labels)
    marked = [_mark(im, lab, cor) for im, lab, cor in zip(marked, labels, cores)]

    gap = 8
    total_h = sum(im.height for im in marked) + gap * (len(marked) - 1)
    from PIL import Image
    canvas = Image.new("RGB", (target_w, total_h), (255, 255, 255))
    y = 0
    for im in marked:
        canvas.paste(im, (0, y))
        y += im.height + gap
    canvas = _unique_pad(canvas, "|".join(labels))

    out_path = args.out
    if not out_path:
        out_dir = DEFAULT_OUT_DIR
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, "montagem.png")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    canvas.save(out_path, "PNG")
    print(out_path)


def main():
    parser = argparse.ArgumentParser(description="Mark images for reliable `read` inspection.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("marcar", help="Single image: colored border + label")
    p1.add_argument("image", help="Path to the source image")
    p1.add_argument("--label", required=True, help="Label drawn on the image (e.g. A1, L-BM1)")
    p1.add_argument("--cor", default="red", help=f"Border color {sorted(COLORS)}")
    p1.add_argument("--out", default=DEFAULT_OUT_DIR, help=f"Output dir (default {DEFAULT_OUT_DIR})")
    p1.add_argument("--recorte", action="append", help="Crop spec lado:fraÇÃO REMOVE that band (repeatable)")
    p1.add_argument("--faixa", action="append", help="Crop spec lado:fração KEEP that band (repeatable)")
    p1.set_defaults(func=cmd_marcar)

    p2 = sub.add_parser("montagem", help="Stack several images into ONE image (fewer reads)")
    p2.add_argument("image", nargs="+", help="Source images")
    p2.add_argument("--rotulos", required=True, help="Comma-separated labels, one per image")
    p2.add_argument("--cores", default="", help="Comma-separated colors, one per image")
    p2.add_argument("--out", default="", help="Output file (default /tmp/opencode/marcas/montagem.png)")
    p2.add_argument("--recorte", action="append", help="Crop spec [índice:]lado:fração REMOVE that band (repeatable)")
    p2.add_argument("--faixa", action="append", help="Crop spec [índice:]lado:fração KEEP that band (repeatable)")
    p2.set_defaults(func=cmd_montagem)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as e:
        print(f"ERRO: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
