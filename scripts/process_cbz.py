"""
process_cbz.py — CBZ conversion pipeline for dc-comics-ai.

Usage:
    python3 scripts/process_cbz.py <raw_file> <pesquisa.json>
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
import scripts.router as router
import scripts.pesquisar as pesquisar
from scripts.logger import get_logger
from scripts.constants import Status

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}


# ---------------------------------------------------------------------------
# Format detection
# ---------------------------------------------------------------------------

def _is_zip_file(path: str) -> bool:
    """Check if a file is a ZIP archive by reading magic bytes."""
    try:
        with open(path, "rb") as f:
            header = f.read(4)
        return header == b'PK\x03\x04'
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Step 3: Image extraction
# ---------------------------------------------------------------------------

def _image_files(names):
    return [n for n in names if os.path.splitext(n.lower())[1] in SUPPORTED_IMAGE_EXTS]


def _natural_key(name: str) -> list:
    """'ch2/Page_9.jpg' < 'ch2/Page_10.jpg' (page order, not string order)."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _flatten_members(dest_dir, members):
    """Give every extracted page a unique flat name.

    Nested archives may repeat a basename (ch1/001.jpg, ch2/001.jpg): assign
    every member a unique flat name up front, so one page never overwrites
    another and the reading order stays the one the archive declares.
    """
    plano, usados = [], set()
    for m in members:
        stem, ext = os.path.splitext(os.path.basename(m))
        flat = f"{stem}{ext}"
        n = 2
        while flat in usados:
            flat = f"{stem}__{n}{ext}"
            n += 1
        usados.add(flat)
        plano.append((os.path.join(dest_dir, m), os.path.join(dest_dir, flat)))

    paths = []
    for orig, flat in plano:
        if os.path.normpath(orig) != os.path.normpath(flat):
            shutil.move(orig, flat)
        paths.append(flat)
    return paths


def _extract_zip(archive, dest_dir, log):
    log.step(f"Extracting ZIP/CBZ: {os.path.basename(archive)}")
    with zipfile.ZipFile(archive) as zf:
        members = sorted(_image_files(zf.namelist()), key=_natural_key)
        log.info(f"Found {len(members)} image(s)")
        zf.extractall(dest_dir, members=members)
    return _flatten_members(dest_dir, members)


def _extract_rar(archive, dest_dir, log):
    log.step(f"Extracting RAR/CBR: {os.path.basename(archive)}")
    # Truncated RARs ("Unexpected end of archive") make unrar exit 1 even
    # when listing/extraction succeeded — tolerate nonzero exit if output is valid.
    result = subprocess.run(["unrar", "lb", archive], capture_output=True, text=True)
    # RAR stores Windows separators; normalize so basename()/joins behave.
    members = [m.replace("\\", "/") for m in result.stdout.splitlines()]
    members = sorted(_image_files(members), key=_natural_key)
    if not members:
        raise RuntimeError(
            f"No images found in RAR archive: {result.stderr.strip() or result.stdout.strip()}"
        )
    log.info(f"Found {len(members)} image(s)")
    # `x` keeps the archive's folders, so same-named pages from different
    # chapters stay in different paths; `e` would flatten them and let the
    # last one overwrite the others. _flatten_members then renames each page
    # to a unique flat name in archive order.
    subprocess.run(["unrar", "x", "-o+", "-p-", archive, dest_dir], capture_output=True)
    extraidos = [m for m in members if os.path.exists(os.path.join(dest_dir, m))]
    if not extraidos:
        raise RuntimeError("RAR extraction produced no image files (archive may be corrupt).")
    return _flatten_members(dest_dir, extraidos)


def _extract_pdf(archive, dest_dir, log):
    log.step(f"Rendering PDF pages: {os.path.basename(archive)}")
    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise RuntimeError("pdf2image not installed.")
    pages = convert_from_path(archive, dpi=300)
    log.info(f"Found {len(pages)} page(s)")
    paths = []
    for i, page in enumerate(pages, 1):
        out = os.path.join(dest_dir, f"page_{i:04d}.jpg")
        page.save(out, "JPEG", quality=95)
        paths.append(out)
    return paths


def extract_images(raw_file, dest_dir, log):
    ext = os.path.splitext(raw_file)[1].lower()
    if ext == ".pdf":
        return _extract_pdf(raw_file, dest_dir, log)
    # Detect actual format by magic bytes, not extension
    if _is_zip_file(raw_file):
        return _extract_zip(raw_file, dest_dir, log)
    else:
        return _extract_rar(raw_file, dest_dir, log)


# ---------------------------------------------------------------------------
# Step 4: Fix EXIF orientation
# ---------------------------------------------------------------------------

def fix_exif_orientation(image_path):
    try:
        from PIL import Image, ExifTags
        img = Image.open(image_path)
        exif = img.getexif()
        orientation_tag = next(
            (tag for tag, name in ExifTags.TAGS.items() if name == "Orientation"), None
        )
        if orientation_tag and orientation_tag in exif:
            orientation = exif[orientation_tag]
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
            clean = Image.new(img.mode, img.size)
            clean.paste(img)
            clean.save(image_path, quality=95)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Step 5: Sequential rename
# ---------------------------------------------------------------------------

def sequential_rename(image_paths, work_dir, log):
    log.step(f"Renaming {len(image_paths)} image(s) sequentially")
    tmp_paths = []
    for i, src in enumerate(image_paths):
        tmp = os.path.join(work_dir, f"__tmp_{i:04d}.jpg")
        shutil.move(src, tmp)
        tmp_paths.append(tmp)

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
        if i % 20 == 0:
            log.info(f"  Renamed {i}/{len(tmp_paths)}...")

    return final_paths


# ---------------------------------------------------------------------------
# Step 6: ComicInfo.xml
# ---------------------------------------------------------------------------

FIELD_MAP = [
    ("title", "Title"), ("serie", "Series"), ("number", "Number"),
    ("volume", "Volume"), ("year", "Year"), ("month", "Month"),
    ("publisher", "Publisher"), ("format", "Format"),
    ("seriesgroup", "SeriesGroup"), ("alternateseries", "AlternateSeries"),
    ("alternatenumber", "AlternateNumber"), ("storyarc", "StoryArc"),
    ("storyarcnumber", "StoryArcNumber"), ("summary", "Summary"),
    ("writer", "Writer"), ("penciller", "Penciller"), ("inker", "Inker"),
    ("colorist", "Colorist"), ("letterer", "Letterer"),
    ("characters", "Characters"), ("tags", "Tags"),
    ("mainchar", "MainCharacterOrTeam"), ("gtin", "GTIN"),
]


def generate_comicinfo(meta, page_count):
    root = ET.Element("ComicInfo")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    root.set("xmlns:xsd", "http://www.w3.org/2001/XMLSchema")
    for json_key, xml_tag in FIELD_MAP:
        value = str(meta.get(json_key, "")).strip()
        if value:
            ET.SubElement(root, xml_tag).text = value
    ET.SubElement(root, "LanguageISO").text = "pt-br"
    ET.SubElement(root, "PageCount").text = str(page_count)
    ET.indent(root, space="  ")
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode").encode("utf-8")


# ---------------------------------------------------------------------------
# Step 7: Package CBZ
# ---------------------------------------------------------------------------

def package_cbz(comicinfo_bytes, image_paths, output_path, log):
    log.step(f"Packaging CBZ with {len(image_paths)} pages")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ComicInfo.xml", comicinfo_bytes)
        for img_path in image_paths:
            zf.write(img_path, os.path.basename(img_path))
    log.ok(f"CBZ written: {os.path.basename(output_path)}")


# ---------------------------------------------------------------------------
# Step 8: Validate CBZ
# ---------------------------------------------------------------------------

def validate_cbz(cbz_path, log):
    log.step("Validating CBZ integrity")
    with zipfile.ZipFile(cbz_path) as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"Corrupt file inside CBZ: {bad}")
        names = zf.namelist()
        if "ComicInfo.xml" not in names:
            raise RuntimeError("ComicInfo.xml missing from CBZ.")
        if names[0] != "ComicInfo.xml":
            raise RuntimeError("ComicInfo.xml must be the first entry in the CBZ.")
    log.ok("CBZ is valid")


# ---------------------------------------------------------------------------
# Step 10: series.json
# ---------------------------------------------------------------------------

def ensure_series_json(series_folder, meta, log):
    """Create series.json in `series_folder` if missing. Returns True if created."""
    path = os.path.join(series_folder, "series.json")
    if os.path.exists(path):
        return False
    year = int(meta["volume"]) if meta.get("volume", "").isdigit() else None
    status = meta.get("status", Status.CONTINUING.value)
    # Validar status
    if status not in (Status.CONTINUING.value, Status.ENDED.value):
        status = Status.CONTINUING.value
    # publication_run mirrors the folder suffix: "1990" / "1990-2004"
    # (Ended + year_end != volume => span, otherwise the start year alone)
    publication_run = str(year) if year else None
    if publication_run and status == Status.ENDED.value:
        year_end = str(meta.get("year_end", "") or "").strip()
        if year_end.isdigit() and int(year_end) != year:
            publication_run = f"{year}-{int(year_end)}"
    data = {
        "metadata": {
            "type": "comicSeries",
            "publisher": meta.get("publisher", "DC Comics"),
            "imprint": None,
            "name": meta.get("serie", ""),
            "comicid": None,
            "year": year,
            "volume": year,
            "booktype": meta.get("format", "Print"),
            "status": status,
            "description_text": meta.get("summary", ""),
            "description_formatted": meta.get("summary", ""),
            "total_issues": None,
            "publication_run": publication_run,
            "ComicImage": "",
            "collects": None,
        },
        # campos internos do projeto (não usados pelo Komga)
        "character": meta.get("personagem"),
        "nucleus": meta.get("nucleo"),
    }
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log.ok(f"series.json created: {path}")
    return True


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def process(raw_file, json_path):
    log = get_logger("process_cbz")
    log.step(f"=== Processing: {os.path.basename(raw_file)} ===")

    # Step 1: Validate JSON
    log.step("Step 1 — Validating research JSON")
    with open(json_path) as f:
        pesquisa = json.load(f)
    errors = pesquisar._validate(pesquisa)
    if errors:
        raise RuntimeError("JSON inválido:\n" + "\n".join(errors))
    log.ok("JSON valid")

    meta = pesquisa["metadados"]

    # Step 2: Check for reprocessing
    log.step("Step 2 — Checking for prior processing")
    result = router.resolve(pesquisa)
    if result.get("erro") == "reprocessamento":
        raise RuntimeError(f"Já processado: {result['destino']}")
    if "erro" in result:
        raise RuntimeError(result.get("mensagem", str(result)))

    destino      = result["destino"]
    series_folder = result["pasta_serie"]
    log.ok(f"Destination: {destino}")

    with tempfile.TemporaryDirectory() as tmp:
        extract_dir = os.path.join(tmp, "extracted")
        os.makedirs(extract_dir)

        # Step 3: Extract images
        image_paths = extract_images(raw_file, extract_dir, log)
        if not image_paths:
            raise RuntimeError("No images extracted from archive.")

        # Step 4: Fix EXIF orientation
        log.step(f"Step 4 — Fixing EXIF orientation on {len(image_paths)} image(s)")
        for img in image_paths:
            fix_exif_orientation(img)
        log.ok("EXIF done")

        # Step 5: Sequential rename
        image_paths = sequential_rename(image_paths, extract_dir, log)

        # Step 6: Generate ComicInfo.xml
        log.step("Step 6 — Generating ComicInfo.xml")
        comicinfo_bytes = generate_comicinfo(meta, len(image_paths))
        log.ok(f"ComicInfo.xml generated ({len(image_paths)} pages)")

        # Step 7: Package CBZ
        cbz_tmp = os.path.join(tmp, "output.cbz")
        package_cbz(comicinfo_bytes, image_paths, cbz_tmp, log)

        # Step 8: Validate CBZ
        validate_cbz(cbz_tmp, log)

        # Step 9: Move to destination
        log.step("Step 9 — Moving to library")
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.move(cbz_tmp, destino)
        log.ok(f"Moved to: {destino}")

    # Step 10: series.json
    # Idempotent, and deliberately NOT gated on `nova_serie`: resolve() may
    # already have been called for this JSON (resolver_destino.sh preflight),
    # which used to leave the folder existing and silently skip this step.
    # `_oneshots` / `_crossovers` are not series folders — no series.json there.
    is_special = os.path.basename(os.path.normpath(series_folder)) in {"_oneshots", "_crossovers"}
    if not meta.get("oneshot") and not meta.get("crossover") and not is_special:
        log.step("Step 10 — Ensuring series.json")
        if not ensure_series_json(series_folder, meta, log):
            log.ok("series.json already present")

    log.ok(f"=== Done: {os.path.basename(destino)} ===")
    log.close()
    return destino


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 scripts/process_cbz.py <raw_file> <pesquisa.json>", file=sys.stderr)
        sys.exit(1)
    try:
        dest = process(sys.argv[1], sys.argv[2])
        print(f"OK: {dest}")
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
