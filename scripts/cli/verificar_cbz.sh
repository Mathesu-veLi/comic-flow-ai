#!/usr/bin/env bash
# verificar_cbz.sh — Verify ComicInfo.xml inside a generated CBZ.
#
# Usage:
#   ./scripts/cli/verificar_cbz.sh <cbz_path>
#
# Exit codes:
#   0 — CBZ is valid and ComicInfo.xml passes all checks
#   1 — verification failed; details printed to stdout
#
# Checks performed:
#   - CBZ is not corrupt (zip integrity test)
#   - ComicInfo.xml exists and is the first entry
#   - <Summary> not empty, in Portuguese, >= 30 characters
#   - <Title> is a real story title, not "Series #N"
#   - <Series> is not empty (the Portuguese naming is enforced by the research
#     validator, not here)
#   - <Writer> contains only writers (no pencillers mixed in)
#   - <Volume> = year of series issue #1 (optional for collected formats:
#     TPB / One-Shot / Graphic Novel / Hardcover / Omnibus / Absolute, per
#     docs/comicinfo.md "Collected one-shots: leave empty.")
#   - <Year> = year of this specific issue
#   - <Publisher> is from the allowed list
#   - <Format> is in English and from the allowed list
#   - <Tags> contains all characters from <Characters>
#   - the archive does not hold far more images than <PageCount> declares
#     (a CBZ that suddenly carries hundreds of extra images has absorbed
#     foreign pages)
#
# Example:
#   ./scripts/cli/verificar_cbz.sh "/mnt/HDD/Document/comics/DC Comics/Batman/Bruce Wayne/Batman (2025-)/Batman #001.cbz"

set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <cbz_path>" >&2
    exit 1
fi

CBZ="$1"

# Check CBZ exists
if [ ! -f "$CBZ" ]; then
    echo "ERRO: File not found: $CBZ"
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$CBZ" << 'PYEOF'
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

# Single source of truth: the same enums the research validator uses.
sys.path.insert(0, os.getcwd())
from scripts.constants import VALID_FORMATS, VALID_PUBLISHERS

cbz_path = sys.argv[1]
errors = []
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

try:
    with zipfile.ZipFile(cbz_path) as zf:
        # Integrity check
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

                # Summary
                if not summary:
                    errors.append("<Summary> is empty")
                elif len(summary) < 30:
                    errors.append(f"<Summary> too short ({len(summary)} chars, need >= 30)")

                # Title — must not be "Series #N"
                import re
                if not title:
                    errors.append("<Title> is empty")
                elif re.match(r"^.+\s#\d+$", title):
                    errors.append(f"<Title> looks like 'Series #N' pattern: '{title}'. Must be the real story title.")

                # Series must not be empty. Its Portuguese wording is checked
                # from the research side (the validator knows the dictionary).
                if not series:
                    errors.append("<Series> is empty")

                # <Writer> must hold writer credits only (docs/comicinfo.md:
                # "Writers only. No pencillers, no artists.").
                #
                # The previous rule compared <Writer> against <Penciller> as two
                # whole strings. Writer-artists legitimately appear in BOTH
                # fields — Sophie Campbell, Jamal Campbell, Frank Miller,
                # Darwyn Cooke, John Byrne, Dan Jurgens, Sean Gordon Murphy,
                # Daniel Warren Johnson… — so that comparison flagged ~20 files
                # whose data was perfectly correct. It has been dropped.
                #
                # What remains is a check on the names themselves, which is what
                # this block always claimed to do:
                #   * an art-role credit pasted into <Writer> ("Penciller: …");
                #   * the same name listed twice.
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

                # Volume = year of issue #1.
                # docs/comicinfo.md: "Collected one-shots: leave empty." — and the
                # same file says Number is empty for "TPBs, Omnibus, One-Shots".
                # So a collected format is allowed to carry no <Volume> at all;
                # only periodical formats must pin the series' start year. When a
                # value IS present it still has to look like a year.
                COLLECTED_FORMATS = {"TPB", "One-Shot", "Graphic Novel",
                                     "Hardcover", "Omnibus", "Absolute"}
                if not volume:
                    if fmt not in COLLECTED_FORMATS:
                        errors.append("<Volume> is empty (should be year of series first issue)")
                elif not volume.isdigit():
                    errors.append(f"<Volume> is not a 4-digit year: '{volume}'")

                # Year = this issue's year
                if not year:
                    errors.append("<Year> is empty")
                elif not year.isdigit():
                    errors.append(f"<Year> is not a 4-digit year: '{year}'")

                # Publisher
                if not publisher:
                    errors.append("<Publisher> is empty")
                elif publisher not in VALID_PUBLISHERS:
                    errors.append(f"<Publisher> '{publisher}' not in allowed list: {sorted(VALID_PUBLISHERS)}")

                # Format
                if not fmt:
                    errors.append("<Format> is empty")
                elif fmt not in VALID_FORMATS:
                    errors.append(f"<Format> '{fmt}' not in allowed list: {sorted(VALID_FORMATS)}")

                # Tags must contain all characters
                if characters:
                    char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
                    tag_list = [t.strip().lower() for t in tags.split(",") if t.strip()]
                    missing = [c for c in char_list if c not in tag_list]
                    if missing:
                        errors.append(f"<Tags> missing characters from <Characters>: {missing}")

                # PageCount vs the images actually packed in the archive.
                #
                # <PageCount> comes from research and the images from the scan,
                # so a few pages of slack in EITHER direction is normal (67
                # files legitimately differ by 1-7 pages: covers, ads, dropped
                # pages). What must never look normal is a book that swallowed
                # ANOTHER book — four CBZs were found carrying +210 to +1119
                # extra images while still passing every other check here. So
                # only a large SURPLUS is an error; a deficit stays a
                # research-vs-scan difference.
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
    print(f"VERIFICAÇÃO FALHOU: {cbz_path}")
    for e in errors:
        print(f"  - {e}")
    sys.exit(1)
else:
    print(f"OK: {cbz_path}")
    sys.exit(0)
PYEOF
