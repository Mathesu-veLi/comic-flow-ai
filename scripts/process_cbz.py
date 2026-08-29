"""
process_cbz.py — CBZ conversion pipeline for dc-comics-ai.

Usage:
    python3 scripts/process_cbz.py <raw_file> <pesquisa.json>

Steps (always in this order):
    1. Validate research JSON
    2. Check for reprocessing (router)
    3. Extract images
    4. Fix EXIF orientation
    5. Sequential rename (0001.jpg …)
    6. Generate ComicInfo.xml
    7. Package CBZ (ComicInfo.xml first)
    8. Validate CBZ
    9. Move to destination
   10. Create series.json if new series
   11. Clean workspace
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
import scripts.router as router
import scripts.pesquisar as pesquisar

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}


# ---------------------------------------------------------------------------
# Step 3: Image extraction
# ---------------------------------------------------------------------------

def _image_files(names: list[str]) -> list[str]:
    return [n for n in names if os.path.splitext(n.lower())[1] in SUPPORTED_IMAGE_EXTS]


def _extract_zip(archive: str, dest_dir: str) -> list[str]:
    with zipfile.ZipFile(archive) as zf:
        members = sorted(_image_files(zf.namelist()))
        zf.extractall(dest_dir, members=members)
    # Return flat paths in dest_dir
    paths = []
    for m in members:
        flat = os.path.join(dest_dir, os.path.basename(m))
        orig = os.path.join(dest_dir, m)
        if orig != flat and os.path.exists(orig):
            os.makedirs(os.path.dirname(flat), exist_ok=True)
            shutil.move(orig, flat)
        paths.append(flat)
    return sorted(paths)


def _extract_rar(archive: str, dest_dir: str) -> list[str]:
    result = subprocess.run(
        ["unrar", "lb", archive],
        capture_output=True, text=True, check=True,
    )
    members = sorted(_image_files(result.stdout.splitlines()))
    subprocess.run(
        ["unrar", "e", "-o+", "-p-", archive, dest_dir],
        capture_output=True, check=True,
    )
    paths = [os.path.join(dest_dir, os.path.basename(m)) for m in members]
    return sorted(p for p in paths if os.path.exists(p))


def _extract_pdf(archive: str, dest_dir: str) -> list[str]:
    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise RuntimeError("pdf2image not installed.")
    pages = convert_from_path(archive, dpi=150)
    paths = []
    for i, page in enumerate(pages, 1):
        out = os.path.join(dest_dir, f"page_{i:04d}.jpg")
        page.save(out, "JPEG")
        paths.append(out)
    return paths


def extract_images(raw_file: str, dest_dir: str) -> list[str]:
    ext = os.path.splitext(raw_file)[1].lower()
    if ext in (".cbz", ".zip"):
        return _extract_zip(raw_file, dest_dir)
    elif ext in (".cbr", ".rar"):
        return _extract_rar(raw_file, dest_dir)
    elif ext == ".pdf":
        return _extract_pdf(raw_file, dest_dir)
    else:
        try:
            return _extract_zip(raw_file, dest_dir)
        except Exception:
            return _extract_rar(raw_file, dest_dir)


# ---------------------------------------------------------------------------
# Step 4: Fix EXIF orientation
# ---------------------------------------------------------------------------

def fix_exif_orientation(image_path: str) -> None:
    """Physically rotate image to match EXIF orientation tag, then strip EXIF."""
    try:
        from PIL import Image, ExifTags
        img = Image.open(image_path)
        exif = img.getexif()
        orientation_tag = next(
            (tag for tag, name in ExifTags.TAGS.items() if name == "Orientation"), None
        )
        if orientation_tag and orientation_tag in exif:
            orientation = exif[orientation_tag]
            # Correct rotation: 3=180°, 6=270° CW (not 90°), 8=90° CW (not 270°)
            rotations = {3: 180, 6: 270, 8: 90}
            if orientation in rotations:
                img = img.rotate(rotations[orientation], expand=True)
            elif orientation == 2:
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            elif orientation == 4:
                img = img.transpose(Image.FLIP_TOP_BOTTOM)
            elif orientation == 5:
                img = img.rotate(270, expand=True).transpose(Image.FLIP_LEFT_RIGHT)
            elif orientation == 7:
                img = img.rotate(90, expand=True).transpose(Image.FLIP_LEFT_RIGHT)
        # Strip EXIF by saving fresh
        clean = Image.new(img.mode, img.size)
        clean.paste(img)
        clean.save(image_path, quality=95)
    except Exception:
        pass  # Non-critical; continue


# ---------------------------------------------------------------------------
# Step 5: Sequential rename
# ---------------------------------------------------------------------------

def sequential_rename(image_paths: list[str], work_dir: str) -> list[str]:
    """
    Rename images to 0001.jpg, 0002.jpg … using temporary names to avoid
    collision (e.g. when 0002.jpg → 0001.jpg but 0001.jpg already exists).
    """
    # Phase 1: rename to temp names
    tmp_paths = []
    for i, src in enumerate(image_paths):
        tmp = os.path.join(work_dir, f"__tmp_{i:04d}.jpg")
        shutil.move(src, tmp)
        tmp_paths.append(tmp)

    # Phase 2: convert to JPEG if needed, rename to final names
    final_paths = []
    for i, tmp in enumerate(tmp_paths, 1):
        final = os.path.join(work_dir, f"{i:04d}.jpg")
        try:
            from PIL import Image
            img = Image.open(tmp)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(final, "JPEG", quality=95)
            os.remove(tmp)
        except Exception:
            shutil.move(tmp, final)
        final_paths.append(final)

    return final_paths


# ---------------------------------------------------------------------------
# Step 6: Generate ComicInfo.xml
# ---------------------------------------------------------------------------

# Mapping from research JSON fields to ComicInfo XML element names
FIELD_MAP = [
    ("title",           "Title"),
    ("serie",           "Series"),
    ("number",          "Number"),
    ("volume",          "Volume"),
    ("year",            "Year"),
    ("month",           "Month"),
    ("publisher",       "Publisher"),
    ("format",          "Format"),
    ("seriesgroup",     "SeriesGroup"),
    ("alternateseries", "AlternateSeries"),
    ("alternatenumber", "AlternateNumber"),
    ("storyarc",        "StoryArc"),
    ("storyarcnumber",  "StoryArcNumber"),
    ("summary",         "Summary"),
    ("writer",          "Writer"),
    ("penciller",       "Penciller"),
    ("inker",           "Inker"),
    ("colorist",        "Colorist"),
    ("letterer",        "Letterer"),
    ("characters",      "Characters"),
    ("tags",            "Tags"),
    ("mainchar",        "MainCharacterOrTeam"),
    ("gtin",            "GTIN"),
]


def generate_comicinfo(meta: dict, page_count: int) -> bytes:
    """Return a UTF-8 encoded ComicInfo.xml byte string."""
    root = ET.Element("ComicInfo")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    root.set("xmlns:xsd", "http://www.w3.org/2001/XMLSchema")

    for json_key, xml_tag in FIELD_MAP:
        value = str(meta.get(json_key, "")).strip()
        if value:
            el = ET.SubElement(root, xml_tag)
            el.text = value

    # Fixed fields
    lang = ET.SubElement(root, "LanguageISO")
    lang.text = "pt-br"

    pc = ET.SubElement(root, "PageCount")
    pc.text = str(page_count)

    ET.indent(root, space="  ")
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")


# ---------------------------------------------------------------------------
# Step 7: Package CBZ
# ---------------------------------------------------------------------------

def package_cbz(comicinfo_bytes: bytes, image_paths: list[str], output_path: str) -> None:
    """
    Create the final CBZ with ComicInfo.xml as the first entry.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ComicInfo.xml", comicinfo_bytes)
        for img_path in image_paths:
            zf.write(img_path, os.path.basename(img_path))


# ---------------------------------------------------------------------------
# Step 8: Validate CBZ
# ---------------------------------------------------------------------------

def validate_cbz(cbz_path: str) -> None:
    """Raises RuntimeError if the ZIP is corrupt."""
    with zipfile.ZipFile(cbz_path) as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"Corrupt file inside CBZ: {bad}")
        names = zf.namelist()
        if "ComicInfo.xml" not in names:
            raise RuntimeError("ComicInfo.xml missing from CBZ.")
        if names[0] != "ComicInfo.xml":
            raise RuntimeError("ComicInfo.xml must be the first entry in the CBZ.")


# ---------------------------------------------------------------------------
# Step 10: series.json
# ---------------------------------------------------------------------------

def ensure_series_json(series_folder: str, meta: dict) -> None:
    """Create series.json if it doesn't exist. Never overwrites."""
    path = os.path.join(series_folder, "series.json")
    if os.path.exists(path):
        return
    data = {
        "series":     meta.get("serie", ""),
        "year_start": int(meta["volume"]) if meta.get("volume", "").isdigit() else None,
        "year_end":   None,
        "character":  meta.get("personagem"),
        "nucleus":    meta.get("nucleo"),
    }
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def process(raw_file: str, json_path: str) -> str:
    """
    Full pipeline. Returns the final CBZ path on success.
    Raises RuntimeError on failure.
    """
    # Step 1: Validate
    with open(json_path) as f:
        pesquisa = json.load(f)
    errors = pesquisar._validate(pesquisa)
    if errors:
        raise RuntimeError("JSON inválido:\n" + "\n".join(errors))

    meta = pesquisa["metadados"]

    # Step 2: Check for reprocessing
    result = router.resolve(pesquisa)
    if result.get("erro") == "reprocessamento":
        raise RuntimeError(f"Já processado: {result['destino']}")
    if "erro" in result:
        raise RuntimeError(result.get("mensagem", str(result)))

    destino: str    = result["destino"]
    series_folder   = result["pasta_serie"]
    nova_serie: bool = result.get("nova_serie", False)

    with tempfile.TemporaryDirectory() as tmp:
        extract_dir = os.path.join(tmp, "extracted")
        os.makedirs(extract_dir)

        # Step 3: Extract images
        image_paths = extract_images(raw_file, extract_dir)
        if not image_paths:
            raise RuntimeError("No images extracted from archive.")

        # Step 4: Fix EXIF orientation
        for img in image_paths:
            fix_exif_orientation(img)

        # Step 5: Sequential rename
        image_paths = sequential_rename(image_paths, extract_dir)

        # Step 6: Generate ComicInfo.xml
        comicinfo_bytes = generate_comicinfo(meta, len(image_paths))

        # Step 7: Package CBZ
        cbz_tmp = os.path.join(tmp, "output.cbz")
        package_cbz(comicinfo_bytes, image_paths, cbz_tmp)

        # Step 8: Validate CBZ
        validate_cbz(cbz_tmp)

        # Step 9: Move to destination
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.move(cbz_tmp, destino)

    # Step 10: Create series.json if new series
    if nova_serie and not meta.get("oneshot") and not meta.get("crossover"):
        ensure_series_json(series_folder, meta)

    # Step 11: Workspace is cleaned by tempfile context manager above

    return destino


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 scripts/process_cbz.py <raw_file> <pesquisa.json>", file=sys.stderr)
        sys.exit(1)

    raw_file  = sys.argv[1]
    json_path = sys.argv[2]

    try:
        dest = process(raw_file, json_path)
        print(f"OK: {dest}")
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
