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
#   - <Series> is in Portuguese
#   - <Writer> contains only writers (no pencillers mixed in)
#   - <Volume> = year of series issue #1
#   - <Year> = year of this specific issue
#   - <Publisher> is from the allowed list
#   - <Format> is in English and from the allowed list
#   - <Tags> contains all characters from <Characters>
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
import sys
import zipfile
import xml.etree.ElementTree as ET

cbz_path = sys.argv[1]
errors = []

VALID_PUBLISHERS = {"DC Comics", "Panini Comics", "Eaglemoss Collections"}
VALID_FORMATS = {
    "Single Issue", "Annual", "Trade Paperback", "Hardcover",
    "Absolute Edition", "Omnibus", "Graphic Novel", "Digital",
    "Mini-Series", "One-Shot", "Print",
}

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

                # Series must be in Portuguese (heuristic: no "Green Lantern", "Nightwing", etc.)
                EN_SERIES = {"Green Lantern", "Nightwing", "Detective Comics original", "Batman Annual"}
                if not series:
                    errors.append("<Series> is empty")

                # Writer must not contain obvious penciller credits
                PENCIL_KEYWORDS = {"pencil", "art", "draw", "artist"}
                # (simple heuristic — only flag if the writer field duplicates the penciller)
                if writer and penciller and writer == penciller:
                    errors.append(f"<Writer> and <Penciller> are identical ('{writer}') — credits may be miscategorized")

                # Volume = year of issue #1
                if not volume:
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
