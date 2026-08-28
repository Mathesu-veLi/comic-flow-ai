"""
extrair_capa.py — Cover extraction + Mimo V2.5 Free classification.

Usage:
    python3 scripts/extrair_capa.py <raw_file>

Stdout (two lines on success):
    /path/to/cache/capas/<slug>.jpg
    {"scan_group_logo": false}

On error:
    ERRO: <message>

Mimo classifies the first image simultaneously for:
  - page_type: "cover" | "ad"
  - scan_group_logo: true | false

If "ad", the page is renamed with prefix zzz_scan_ad_ inside the archive
and the second image becomes the cover.

Fallback on Mimo failure: assume cover, scan_group_logo=false.
"""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from scripts.pesquisar import slug_for

# Mimo V2.5 Free model string for OpenCode Zen
MIMO_MODEL = "opencode/mimo-v2.5-free"

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}

MIMO_PROMPT = """You are analyzing the first page of a comic book archive.

Respond ONLY with a JSON object on a single line. No markdown, no explanation.

Fields:
- "page_type": "cover" if this is a cover page, "ad" if this is an advertisement, scan group splash, or propaganda page (not actual comic content)
- "scan_group_logo": true if any scan group logo or watermark is visible anywhere in the image (e.g. Darkseid Club, HQsOnline, or any similar group), false otherwise

Example: {"page_type": "cover", "scan_group_logo": false}"""


# ---------------------------------------------------------------------------
# Image extraction helpers
# ---------------------------------------------------------------------------

def _image_files_sorted(names: list[str]) -> list[str]:
    """Filter and sort image filenames naturally."""
    imgs = [n for n in names if os.path.splitext(n.lower())[1] in SUPPORTED_IMAGE_EXTS]
    return sorted(imgs)


def _extract_first_from_zip(archive_path: str, dest_dir: str) -> tuple[str, list[str]]:
    """
    Extract the first image from a ZIP/CBZ.
    Returns (first_image_path, all_image_names_sorted).
    """
    with zipfile.ZipFile(archive_path) as zf:
        names = _image_files_sorted(zf.namelist())
        if not names:
            raise RuntimeError("No images found in archive.")
        first = names[0]
        extracted = os.path.join(dest_dir, os.path.basename(first))
        with zf.open(first) as src, open(extracted, "wb") as dst:
            dst.write(src.read())
    return extracted, names


def _extract_first_from_rar(archive_path: str, dest_dir: str) -> tuple[str, list[str]]:
    """Extract the first image from a RAR/CBR using unrar."""
    # List contents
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
    extracted = os.path.join(dest_dir, os.path.basename(first))
    return extracted, names


def _extract_first_from_pdf(archive_path: str, dest_dir: str) -> tuple[str, list[str]]:
    """Extract the first page from a PDF using pdf2image."""
    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise RuntimeError("pdf2image not installed. Run: pip install pdf2image")

    pages = convert_from_path(archive_path, first_page=1, last_page=1, dpi=150)
    if not pages:
        raise RuntimeError("Could not render PDF page 1.")
    out_path = os.path.join(dest_dir, "page_0001.jpg")
    pages[0].save(out_path, "JPEG")
    return out_path, ["page_0001.jpg"]


def _extract_first_image(raw_file: str, dest_dir: str) -> tuple[str, list[str], str]:
    """
    Detect archive type and extract the first image.
    Returns (image_path, all_names, archive_type).
    archive_type: "zip" | "rar" | "pdf"
    """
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
        # Try ZIP first, then RAR
        try:
            img, names = _extract_first_from_zip(raw_file, dest_dir)
            return img, names, "zip"
        except Exception:
            img, names = _extract_first_from_rar(raw_file, dest_dir)
            return img, names, "rar"


# ---------------------------------------------------------------------------
# Mimo V2.5 classification
# ---------------------------------------------------------------------------

def _image_to_base64(image_path: str) -> tuple[str, str]:
    """Return (base64_data, media_type)."""
    ext = os.path.splitext(image_path)[1].lower()
    media_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
    }
    media_type = media_map.get(ext, "image/jpeg")
    with open(image_path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return data, media_type


def _classify_with_mimo(image_path: str) -> dict:
    """
    Call Mimo V2.5 Free via the Anthropic API to classify the cover image.
    Returns {"page_type": "cover"|"ad", "scan_group_logo": bool}.
    Falls back to {"page_type": "cover", "scan_group_logo": false} on any error.
    """
    try:
        import anthropic
    except ImportError:
        return {"page_type": "cover", "scan_group_logo": False}

    try:
        b64, media_type = _image_to_base64(image_path)
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=MIMO_MODEL,
            max_tokens=100,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": b64,
                            },
                        },
                        {"type": "text", "text": MIMO_PROMPT},
                    ],
                }
            ],
        )
        text = response.content[0].text.strip()
        # Strip markdown fences if present
        text = re.sub(r"```[a-z]*", "", text).strip("`").strip()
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
    """Rename a file inside a ZIP by rewriting it."""
    tmp = archive_path + ".tmp_rename"
    with zipfile.ZipFile(archive_path) as src_zf, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst_zf:
        for item in src_zf.infolist():
            data = src_zf.read(item.filename)
            if item.filename == ad_name:
                dst_zf.writestr(new_name, data)
            else:
                dst_zf.writestr(item, data)
    os.replace(tmp, archive_path)


def _rename_ad_in_rar(archive_path: str, ad_name: str, new_name: str, all_names: list[str]) -> None:
    """
    RAR doesn't support in-place rename. Repack as ZIP with the renamed entry.
    This converts the CBR to a CBZ-compatible ZIP in place.
    """
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["unrar", "e", "-o+", "-p-", archive_path, tmp],
            capture_output=True, check=True,
        )
        new_archive = archive_path + ".tmp_cbz"
        with zipfile.ZipFile(new_archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in sorted(os.listdir(tmp)):
                src = os.path.join(tmp, name)
                if name == os.path.basename(ad_name):
                    zf.write(src, new_name)
                else:
                    zf.write(src, name)
        os.replace(new_archive, archive_path)


# ---------------------------------------------------------------------------
# Main logic
# ---------------------------------------------------------------------------

def extract_cover(raw_file: str) -> tuple[str, dict]:
    """
    Extract the cover from a raw file, classify it with Mimo, and cache it.

    Returns:
        (cover_cache_path, {"scan_group_logo": bool})
    """
    slug = slug_for(raw_file)
    cache_path = os.path.join(config.CACHE_CAPAS, f"{slug}.jpg")

    # Idempotent: if already cached, return immediately
    if os.path.exists(cache_path):
        return cache_path, {"scan_group_logo": False}

    os.makedirs(config.CACHE_CAPAS, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        image_path, all_names, archive_type = _extract_first_image(raw_file, tmp)

        # Classify with Mimo
        classification = _classify_with_mimo(image_path)

        cover_image = image_path

        # If ad page detected, rename it and use the second image as cover
        if classification["page_type"] == "ad" and len(all_names) > 1:
            ad_name = all_names[0]
            new_ad_name = "zzz_scan_ad_" + os.path.basename(ad_name)

            if archive_type == "zip":
                _rename_ad_in_zip(raw_file, ad_name, new_ad_name)
            elif archive_type == "rar":
                _rename_ad_in_rar(raw_file, ad_name, new_ad_name, all_names)
            # PDF: no renaming, just use page 2 if possible
            elif archive_type == "pdf":
                pass

            # Re-extract second image as the real cover
            updated_names = [new_ad_name] + all_names[1:]
            second_name = all_names[1]
            if archive_type in ("zip",):
                # Re-read from updated archive
                with zipfile.ZipFile(raw_file) as zf:
                    cover_image = os.path.join(tmp, os.path.basename(second_name))
                    with zf.open(second_name) as src, open(cover_image, "wb") as dst:
                        dst.write(src.read())
            elif archive_type == "rar":
                # Archive was converted to ZIP above
                with zipfile.ZipFile(raw_file) as zf:
                    cover_image = os.path.join(tmp, os.path.basename(second_name))
                    with zf.open(second_name) as src, open(cover_image, "wb") as dst:
                        dst.write(src.read())

        # Convert to JPEG and save to cache
        try:
            from PIL import Image
            img = Image.open(cover_image)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(cache_path, "JPEG", quality=90)
        except ImportError:
            # Pillow not available: just copy the file
            shutil.copy2(cover_image, cache_path)

    return cache_path, {"scan_group_logo": classification["scan_group_logo"]}


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/extrair_capa.py <raw_file>", file=sys.stderr)
        sys.exit(1)

    raw_file = sys.argv[1]

    if not os.path.exists(raw_file):
        print(f"ERRO: File not found: {raw_file}")
        sys.exit(1)

    try:
        cover_path, meta = extract_cover(raw_file)
        print(cover_path)
        print(json.dumps(meta))
    except Exception as e:
        print(f"ERRO: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
