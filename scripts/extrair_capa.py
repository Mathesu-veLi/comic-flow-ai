"""
extrair_capa.py — Cover extraction + vision classification for dc-comics-ai.

Usage:
    python3 scripts/extrair_capa.py <raw_file>

Stdout (two lines on success):
    /path/to/cache/capas/<slug>.jpg
    {"scan_group_logo": false}

On error:
    ERRO: <message>

Classification uses a free vision model via OpenRouter (HTTP, no SDK required).
Configure OPENROUTER_API_KEY and OPENROUTER_VISION_MODEL in config.py.
Fallback on any error: assume cover, scan_group_logo=false.

If the agent determines the first image is an ad page after classification,
it calls:
    python3 scripts/extrair_capa.py --rename-ad <ad_name> <raw_file>
to rename the ad in the archive and re-extract the real cover.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from scripts.pesquisar import slug_for

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}

VISION_PROMPT = (
    "You are analyzing the first page of a comic book archive. "
    "Respond ONLY with a JSON object on a single line. No markdown, no explanation.\n\n"
    'Fields:\n'
    '- "page_type": "cover" if this is a cover page, '
    '"ad" if this is an advertisement, scan group splash, or propaganda page '
    '(not actual comic content)\n'
    '- "scan_group_logo": true if any scan group logo or watermark is visible '
    'anywhere in the image (e.g. Darkseid Club, HQsOnline, or any similar group), '
    'false otherwise\n\n'
    'Example: {"page_type": "cover", "scan_group_logo": false}'
)


# ---------------------------------------------------------------------------
# Image extraction helpers
# ---------------------------------------------------------------------------

def _image_files_sorted(names: list) -> list:
    return sorted(n for n in names if os.path.splitext(n.lower())[1] in SUPPORTED_IMAGE_EXTS)


def _extract_first_from_zip(archive_path: str, dest_dir: str):
    with zipfile.ZipFile(archive_path) as zf:
        names = _image_files_sorted(zf.namelist())
        if not names:
            raise RuntimeError("No images found in archive.")
        first = names[0]
        extracted = os.path.join(dest_dir, os.path.basename(first))
        with zf.open(first) as src, open(extracted, "wb") as dst:
            dst.write(src.read())
    return extracted, names


def _extract_first_from_rar(archive_path: str, dest_dir: str):
    result = subprocess.run(
        ["unrar", "lb", archive_path],
        capture_output=True, text=True, check=True,
    )
    names = _image_files_sorted(result.stdout.splitlines())
    if not names:
        raise RuntimeError("No images found in RAR archive.")
    first = names[0]
    subprocess.run(
        ["unrar", "e", "-o+", "-p-", archive_path, first, dest_dir],
        capture_output=True, check=True,
    )
    return os.path.join(dest_dir, os.path.basename(first)), names


def _extract_first_from_pdf(archive_path: str, dest_dir: str):
    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise RuntimeError("pdf2image not installed. Run: pip install pdf2image")
    pages = convert_from_path(archive_path, first_page=1, last_page=1, dpi=150)
    if not pages:
        raise RuntimeError("Could not render PDF page 1.")
    out = os.path.join(dest_dir, "page_0001.jpg")
    pages[0].save(out, "JPEG")
    return out, ["page_0001.jpg"]


def _extract_first_image(raw_file: str, dest_dir: str):
    """Returns (image_path, all_names, archive_type)."""
    ext = os.path.splitext(raw_file)[1].lower()
    if ext in (".cbz", ".zip"):
        img, names = _extract_first_from_zip(raw_file, dest_dir)
        return img, names, "zip"
    elif ext in (".cbr", ".rar"):
        img, names = _extract_first_from_rar(raw_file, dest_dir)
        return img, names, "rar"
    elif ext == ".pdf":
        img, names = _extract_first_from_pdf(raw_file, dest_dir)
        return img, names, "pdf"
    else:
        try:
            img, names = _extract_first_from_zip(raw_file, dest_dir)
            return img, names, "zip"
        except Exception:
            img, names = _extract_first_from_rar(raw_file, dest_dir)
            return img, names, "rar"


# ---------------------------------------------------------------------------
# Vision classification via OpenRouter (plain HTTP, no SDK)
# ---------------------------------------------------------------------------

def _image_to_base64(image_path: str):
    ext = os.path.splitext(image_path)[1].lower()
    media_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}
    media_type = media_map.get(ext, "image/jpeg")
    with open(image_path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return data, media_type


def _classify_with_openrouter(image_path: str) -> dict:
    """
    Call a free vision model via OpenRouter to classify the cover image.
    Returns {"page_type": "cover"|"ad", "scan_group_logo": bool}.
    Falls back to {"page_type": "cover", "scan_group_logo": False} on any error.
    """
    api_key = getattr(config, "OPENROUTER_API_KEY", "")
    model   = getattr(config, "OPENROUTER_VISION_MODEL", "google/gemini-flash-1.5-8b")

    if not api_key:
        # No key configured — skip classification, pipeline continues safely
        return {"page_type": "cover", "scan_group_logo": False}

    try:
        b64, media_type = _image_to_base64(image_path)
        payload = json.dumps({
            "model": model,
            "max_tokens": 100,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url",
                         "image_url": {"url": f"data:{media_type};base64,{b64}"}},
                        {"type": "text", "text": VISION_PROMPT},
                    ],
                }
            ],
        }).encode()

        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/Mathesu-veLi/dc-comics-ai",
                "X-Title": "dc-comics-ai",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())

        text = data["choices"][0]["message"]["content"].strip()
        # Strip markdown fences if model ignores instructions
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip()
        result = json.loads(text)
        return {
            "page_type": result.get("page_type", "cover"),
            "scan_group_logo": bool(result.get("scan_group_logo", False)),
        }
    except Exception:
        return {"page_type": "cover", "scan_group_logo": False}


# ---------------------------------------------------------------------------
# Archive manipulation (rename ad page)
# ---------------------------------------------------------------------------

def _rename_ad_in_zip(archive_path: str, ad_name: str, new_name: str) -> None:
    tmp = archive_path + ".tmp_rename"
    with zipfile.ZipFile(archive_path) as src_zf, \
         zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst_zf:
        for item in src_zf.infolist():
            data = src_zf.read(item.filename)
            dst_zf.writestr(new_name if item.filename == ad_name else item, data)
    os.replace(tmp, archive_path)


def _rename_ad_in_rar(archive_path: str, ad_name: str, new_name: str, all_names: list) -> None:
    """Repack RAR as ZIP with the ad page renamed."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["unrar", "e", "-o+", "-p-", archive_path, tmp],
            capture_output=True, check=True,
        )
        new_archive = archive_path + ".tmp_cbz"
        with zipfile.ZipFile(new_archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in sorted(os.listdir(tmp)):
                src = os.path.join(tmp, name)
                zf.write(src, new_name if name == os.path.basename(ad_name) else name)
        os.replace(new_archive, archive_path)


def _save_jpeg(src_path: str, dest_path: str) -> None:
    try:
        from PIL import Image
        img = Image.open(src_path)
        if img.mode != "RGB":
            img = img.convert("RGB")
        img.save(dest_path, "JPEG", quality=90)
    except ImportError:
        shutil.copy2(src_path, dest_path)


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def extract_cover(raw_file: str):
    """
    Extract the first image, classify it via OpenRouter vision, cache it.
    Returns (cover_cache_path, {"scan_group_logo": bool}).
    If the first image is an ad, renames it in the archive and uses the second.
    """
    slug = slug_for(raw_file)
    cache_path = os.path.join(config.CACHE_CAPAS, f"{slug}.jpg")

    if os.path.exists(cache_path):
        return cache_path, {"scan_group_logo": False}

    os.makedirs(config.CACHE_CAPAS, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        image_path, all_names, archive_type = _extract_first_image(raw_file, tmp)
        classification = _classify_with_openrouter(image_path)
        cover_image = image_path

        if classification["page_type"] == "ad" and len(all_names) > 1:
            ad_name  = all_names[0]
            new_name = "zzz_scan_ad_" + os.path.basename(ad_name)

            if archive_type == "zip":
                _rename_ad_in_zip(raw_file, ad_name, new_name)
                with zipfile.ZipFile(raw_file) as zf:
                    real_names = [n for n in _image_files_sorted(zf.namelist())
                                  if not os.path.basename(n).startswith("zzz_")]
                    cover_image = os.path.join(tmp, "real_cover" + os.path.splitext(real_names[0])[1])
                    with zf.open(real_names[0]) as src, open(cover_image, "wb") as dst:
                        dst.write(src.read())
            elif archive_type == "rar":
                _rename_ad_in_rar(raw_file, ad_name, new_name, all_names)
                with zipfile.ZipFile(raw_file) as zf:
                    real_names = [n for n in _image_files_sorted(zf.namelist())
                                  if not os.path.basename(n).startswith("zzz_")]
                    cover_image = os.path.join(tmp, "real_cover" + os.path.splitext(real_names[0])[1])
                    with zf.open(real_names[0]) as src, open(cover_image, "wb") as dst:
                        dst.write(src.read())
            # PDF: no rename, just use page 1 (ads are rare in PDFs)

        _save_jpeg(cover_image, cache_path)

    return cache_path, {"scan_group_logo": classification["scan_group_logo"]}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Extract and classify cover from a raw comic archive.")
    parser.add_argument("file", help="Path to the raw file")
    args = parser.parse_args()

    if not os.path.exists(args.file):
        print(f"ERRO: File not found: {args.file}")
        sys.exit(1)

    try:
        cover_path, meta = extract_cover(args.file)
        print(cover_path)
        print(json.dumps(meta))
    except Exception as e:
        print(f"ERRO: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
