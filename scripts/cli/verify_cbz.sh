#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <cbz_path>" >&2
    exit 1
fi

CBZ="$1"

if [ ! -f "$CBZ" ]; then
    echo "ERROR: File not found: $CBZ"
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$CBZ" << 'PYEOF'
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.getcwd())
from scripts.util.logger import get_logger
from scripts.taxonomy.constants import VALID_FORMATS
from scripts.locales import (
    canonical_publishers_any_market, known_publisher_any_market,
)

cbz_path = sys.argv[1]
vlog = get_logger("verify_cbz")
vlog.step(f"verify_cbz: {cbz_path}", console=False)
errors = []
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

try:
    with zipfile.ZipFile(cbz_path) as zf:
        bad = zf.testzip()
        if bad:
            errors.append(f"Corrupt file inside CBZ: {bad}")

        names = zf.namelist()

        if "ComicInfo.xml" not in names:
            errors.append("ComicInfo.xml missing from CBZ")
        elif names[0] != "ComicInfo.xml":
            errors.append(f"ComicInfo.xml must be first entry; found: {names[0]}")
        else:
            xml_bytes = zf.read("ComicInfo.xml")
            try:
                root = ET.fromstring(xml_bytes)

                def get(tag):
                    el = root.find(tag)
                    return el.text.strip() if el is not None and el.text else ""

                summary = get("Summary")
                title = get("Title")
                series = get("Series")
                writer = get("Writer")
                penciller = get("Penciller")
                volume = get("Volume")
                year = get("Year")
                publisher = get("Publisher")
                fmt = get("Format")
                tags = get("Tags")
                characters = get("Characters")

                if not summary:
                    errors.append("<Summary> is empty")
                elif len(summary) < 30:
                    errors.append(f"<Summary> too short ({len(summary)} chars, need >= 30)")

                import re
                if not title:
                    errors.append("<Title> is empty")
                elif re.match(r"^.+\s#\d+$", title):
                    errors.append(f"<Title> looks like 'Series #N' pattern: '{title}'. Must be the real story title.")

                if not series:
                    errors.append("<Series> is empty")

                ART_ROLE = re.compile(
                    r"\b(?:pencillers?|pencils?|pencill?ed|pencilling|"
                    r"inkers?|inks?|inked|"
                    r"colorists?|colors?|coloured?|"
                    r"letterers?|letters?|lettered|"
                    r"artists?|illustrated by|art by|drawn by)\b", re.I)
                if writer:
                    credits = [w.strip() for w in writer.split(",") if w.strip()]
                    for cred in credits:
                        if ART_ROLE.search(cred):
                            errors.append(
                                f"<Writer> contains an art-role credit: '{cred}' "
                                "(writers only, per docs/comicinfo.md)")
                    seen = set()
                    for cred in credits:
                        if cred in seen:
                            errors.append(f"<Writer> repeats the name: '{cred}'")
                        seen.add(cred)

                COLLECTED_FORMATS = {"TPB", "One-Shot", "Graphic Novel",
                                     "Hardcover", "Omnibus", "Absolute"}
                if not volume:
                    if fmt not in COLLECTED_FORMATS:
                        errors.append("<Volume> is empty (should be year of series first issue)")
                elif not volume.isdigit():
                    errors.append(f"<Volume> is not a 4-digit year: '{volume}'")

                if not year:
                    errors.append("<Year> is empty")
                elif not year.isdigit():
                    errors.append(f"<Year> is not a 4-digit year: '{year}'")

                if not publisher:
                    errors.append("<Publisher> is empty")
                elif not known_publisher_any_market(publisher):
                    accepted = sorted(canonical_publishers_any_market())
                    errors.append(f"<Publisher> '{publisher}' not in allowed list: {accepted}")

                if not fmt:
                    errors.append("<Format> is empty")
                elif fmt not in VALID_FORMATS:
                    errors.append(f"<Format> '{fmt}' not in allowed list: {sorted(VALID_FORMATS)}")

                if characters:
                    char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
                    tag_list = [t.strip().lower() for t in tags.split(",") if t.strip()]
                    missing = [c for c in char_list if c not in tag_list]
                    if missing:
                        errors.append(f"<Tags> missing characters from <Characters>: {missing}")

                page_count = get("PageCount")
                if page_count.isdigit():
                    n_imgs = sum(1 for n in names
                                 if os.path.splitext(n.lower())[1] in IMAGE_EXTS)
                    if n_imgs > int(page_count) + 10 and n_imgs > int(page_count) * 2:
                        errors.append(
                            f"<PageCount> is {page_count} but the archive packs {n_imgs} images "
                            "(far more than declared — foreign pages?)")

            except ET.ParseError as e:
                errors.append(f"ComicInfo.xml parse error: {e}")

except zipfile.BadZipFile as e:
    errors.append(f"Not a valid ZIP/CBZ: {e}")

if errors:
    vlog.warn(f"verification failed: {len(errors)} error(s) in {cbz_path}", console=False)
    print(f"VERIFICAÇÃO FALHOU: {cbz_path}")
    for e in errors:
        print(f"  - {e}")
    sys.exit(1)
else:
    vlog.ok(f"CBZ valid: {cbz_path}", console=False)
    print(f"OK: {cbz_path}")
    sys.exit(0)
PYEOF
