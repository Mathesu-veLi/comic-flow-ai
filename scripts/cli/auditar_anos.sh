#!/usr/bin/env bash
# auditar_anos.sh — Check that every series folder's year matches its metadata.
#
# A folder name encodes the series' publication window:
#
#     Series (YYYY-)        status Continuing — still being published
#     Series (YYYY-YYYY)    status Ended, spanned more than one year
#     Series (YYYY)          status Ended, started AND ended in the same year
#
# Those three years come from research, not from the files on disk, so they are
# exactly the fields that drift. Research can also pick up the ORIGINAL US
# publisher's run for what is actually a foreign reprint — the folder year has
# to be the year THIS publisher's edition was released (docs/estrutura-pastas.md),
# which is why `publisher` is part of every report line here.
#
# Read-only: it opens series.json and each CBZ's ComicInfo.xml and never writes.
#
# Usage:
#   ./scripts/cli/auditar_anos.sh
#       Report every folder that holds .cbz files. Exit 0 if nothing is off.
#
#   ./scripts/cli/auditar_anos.sh --json <out.json>
#       Also dump the full per-folder table as JSON for later review.
#
# Findings (one tag per problem, listed on the report line):
#   STATUS-SUFIXO  folder suffix says ongoing/ended but status says the opposite
#   VOLUME         series.json volume != the folder's start year
#   RUN            series.json publication_run != the folder's suffix
#   CBZ-FORA       a CBZ's <Year> falls outside the folder's year range
#   EDICAO-ANO     non-DC publisher whose CBZ <Year> range *overflows* the folder
#                  range — i.e. some CBZ year sits outside it (lo < start, or
#                  hi > end on a finished series). A folder that only holds a
#                  subset of the run (CBZ range inside the folder range) is fine:
#                  the folder names the whole run, the CBZs name what we own.
#   CONTINUING-VELHO  status Continuing but the newest <Year> is stale
#
# Exit codes:
#   0 — every folder consistent
#   1 — usage or fatal error
#   2 — findings reported

set -euo pipefail
export PYTHONUNBUFFERED=1

JSON_OUT=""
case "${1:-}" in
    "") ;;
    --json) JSON_OUT="${2:-}"; [ -n "$JSON_OUT" ] || { echo "Usage: $0 [--json <out.json>]" >&2; exit 1; } ;;
    -h|--help) sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Usage: $0 [--json <out.json>]" >&2; exit 1 ;;
esac

source .venv/bin/activate 2>/dev/null || true

python3 - "$JSON_OUT" << 'PYEOF'
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.getcwd())
import config
from scripts.cli.progress import log, beat

LIBRARY = os.path.realpath(config.LIBRARY_DIR)
JSON_OUT = sys.argv[1]

# Publishers that set the canonical run themselves; anyone else is a reprint,
# so their folder years must come from their own release dates.
ORIGINAL_PUBLISHERS = {"DC Comics"}
YEAR_NOW = 2026

SUFFIX = re.compile(r"^(?P<name>.*)\s+\((?P<start>\d{4})(?:-(?P<end>\d{4})?)?\)$")


def read_cbz_fields(path):
    """-> (<Year> as int or None, <Publisher> or None); one zip open."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            idx = [i for i, n in enumerate(names) if n.lower().endswith("comicinfo.xml")]
            if not idx:
                return None, None
            root = ET.fromstring(z.read(names[idx[0]]))
    except (zipfile.BadZipFile, ET.ParseError, OSError, IndexError):
        return None, None
    el = root.find("Year")
    text = (el.text or "").strip() if el is not None else ""
    year = int(text) if text.isdigit() else None
    el = root.find("Publisher")
    pub = (el.text or "").strip() if el is not None and el.text else None
    return year, pub


rows = []

# Pre-pass: count folders with CBZ so the heartbeat can show i/total.
targets = []
for base, dirs, files in os.walk(LIBRARY):
    if any(f.lower().endswith(".cbz") for f in files):
        targets.append(base)
log(f"[-->] auditar_anos: library={LIBRARY}")
log(f"[-->] alvo: {len(targets)} pastas com CBZ (varrendo até {len(targets)})")
if not targets:
    log("[AVISO] nenhuma pasta com CBZ encontrada")

scanned = 0
for base, dirs, files in os.walk(LIBRARY):
    dirs.sort()
    cbzs = sorted(f for f in files if f.lower().endswith(".cbz"))
    if not cbzs:
        continue

    scanned += 1
    beat(scanned, len(targets), "pasta")

    rel = os.path.relpath(base, LIBRARY)
    entry = {"pasta": rel, "cbz": len(cbzs), "achados": []}

    sj_path = os.path.join(base, "series.json")
    meta = {}
    if os.path.isfile(sj_path):
        try:
            with open(sj_path, encoding="utf-8") as fh:
                meta = json.load(fh).get("metadata", {}) or {}
        except (json.JSONDecodeError, OSError):
            entry["achados"].append("SERIES-JSON ilegível")
    else:
        # _oneshots and loose files have no series folder contract to check.
        continue

    entry.update({
        "publisher": meta.get("publisher"),
        "name": meta.get("name"),
        "volume": meta.get("volume"),
        "publication_run": meta.get("publication_run"),
        "status": meta.get("status"),
    })

    m = SUFFIX.match(os.path.basename(base))
    if not m:
        entry["achados"].append("SUFIXO ausente/inválido no nome da pasta")
        rows.append(entry)
        continue

    start = int(m.group("start"))
    end_txt = m.group("end")
    trailing = m.group(0).endswith("-)")
    end = int(end_txt) if end_txt else None

    entry.update({"inicio": start, "fim": end, "em_andamento": trailing})

    # 1. suffix vs status
    if trailing and meta.get("status") != "Continuing":
        entry["achados"].append(f"STATUS-SUFIXO pasta diz 'em andamento', status={meta.get('status')!r}")
    elif not trailing and meta.get("status") != "Ended":
        entry["achados"].append(f"STATUS-SUFIXO pasta diz 'finalizada', status={meta.get('status')!r}")

    # 2. volume vs folder start
    vol = meta.get("volume")
    if vol is not None and str(vol).isdigit() and int(vol) != start:
        entry["achados"].append(f"VOLUME volume={vol} != inicio da pasta={start}")

    # 3. publication_run vs folder suffix
    run = str(meta.get("publication_run") or "").strip()
    if run:
        want = f"{start}-{end}" if end else str(start)
        if run.rstrip("-") != want.rstrip("-"):
            entry["achados"].append(f"RUN publication_run={run!r} != sufixo={want!r}")

    # 4/5. CBZ years
    years = []
    publishers = set()
    for f in cbzs:
        y, p = read_cbz_fields(os.path.join(base, f))
        if y:
            years.append(y)
        if p:
            publishers.add(p)
    entry["cbz_ano_min"] = min(years) if years else None
    entry["cbz_ano_max"] = max(years) if years else None
    entry["cbz_publishers"] = sorted(publishers)

    if years:
        lo, hi = min(years), max(years)
        if hi < start or (end and lo > end):
            entry["achados"].append(f"CBZ-FORA anos dos CBZ ({lo}-{hi}) fora da pasta ({start}-{'' if trailing else end})")
        publisher = str(meta.get("publisher") or "")
        overflows = lo < start or (end is not None and hi > end)
        if publisher and publisher not in ORIGINAL_PUBLISHERS and overflows:
            entry["achados"].append(
                f"EDICAO-ANO {publisher}: CBZ {lo}-{hi} estoura a pasta {start}-{'' if trailing else end} "
                f"(precisa usar o ano da edição deste publisher)")
        if trailing and hi < YEAR_NOW - 1:
            entry["achados"].append(f"CONTINUING-VELHO status Continuing mas ultimo <Year>={hi}")

    rows.append(entry)


log(f"[-->] varredura concluída: {len(rows)} pastas com series.json")


def show(r):
    print(r["pasta"])
    print(f"    publisher={r.get('publisher')}  name={r.get('name')!r}")
    print(f"    volume={r.get('volume')}  run={r.get('publication_run')}  status={r.get('status')}")
    print(f"    cbz={r['cbz']}  anos CBZ={r.get('cbz_ano_min')}-{r.get('cbz_ano_max')}")
    for a in r["achados"]:
        print(f"    !! {a}")


bad = [r for r in rows if r["achados"]]
clean = [r for r in rows if not r["achados"]]

for r in bad:
    show(r)

print()
print("=== auditar_anos ===")
print(f"pasta:       {LIBRARY}")
print(f"verificadas: {len(rows)}")
print(f"conferem:    {len(clean)}")
print(f"achados:     {len(bad)}")
if bad:
    print()
    print("pastas com problema:")
    for r in bad:
        for a in r["achados"]:
            print(f"  {r['pasta']} :: {a}")

if JSON_OUT:
    with open(JSON_OUT, "w", encoding="utf-8") as fh:
        json.dump({"rows": rows, "achados": sum(len(r["achados"]) for r in rows)},
                  fh, ensure_ascii=False, indent=2)
    print(f"json:        {JSON_OUT}")

sys.exit(0 if not bad else 2)
PYEOF
