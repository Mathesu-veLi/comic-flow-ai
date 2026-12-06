"""montage.py — Cover montages, brief packets, and sidecar sections.

Builds cover/last-page montages for visual review, writes per-file brief
markdown packets (with wikitext sheet, series_info, language detection),
and appends the cover sidecar section to each brief.
"""

import json
import os
import subprocess
import sys

from scripts.util import config_compat
from scripts.cli.progress import log

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

COLORS = ["red", "blue", "green", "orange", "purple", "cyan", "magenta", "yellow"]
MONTAGE_MAX_W = 1200


def _run_montage(images: list, labels: list, faixa: str, out_png: str) -> str:
    """Run mark_image.py montage -> returns the produced .jpg path."""
    cmd = [
        sys.executable,
        os.path.join(ROOT, "scripts", "mark_image.py"),
        "montage",
        *images,
        "--labels",
        ",".join(labels),
        "--colors",
        ",".join(COLORS[i % len(COLORS)] for i in range(len(images))),
        "--range",
        faixa,
        "--out",
        out_png,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if res.returncode != 0 or not os.path.exists(out_png):
        raise RuntimeError((res.stderr or res.stdout).strip()[-300:])
    from PIL import Image

    img = Image.open(out_png).convert("RGB")
    if img.width > MONTAGE_MAX_W:
        img = img.resize(
            (MONTAGE_MAX_W, max(1, int(img.height * MONTAGE_MAX_W / img.width)))
        )
    out_jpg = os.path.splitext(out_png)[0] + ".jpg"
    img.save(out_jpg, "JPEG", quality=85)
    os.remove(out_png)
    return out_jpg


def _write_brief(lote_dir: str, e: dict, series_info: dict | None = None) -> str:
    """One self-contained packet per file: brief + series_info + wikitext sheet
    inline (+ cover sidecar, inline here if it already exists, else appended by
    cmd_sidecars after @cover-reader runs). @issue-researcher reads THIS file only.
    """
    from scripts import research

    path = os.path.join(lote_dir, f"brief_{e['idx']:02d}.md")
    sc_path = os.path.join(config_compat.cache_covers(), e["slug"] + ".meta.json")
    lines = [
        f"# Brief {e['idx']:02d} — {e['name']}",
        f"RAW_FILE: {e['raw']}",
        f"JSON_PATH: {research.json_path_for(e['raw'])}",
        f"ISSUE_NUMBER_IN_FILENAME: {e['number'] or '(none)'}",
        f"SCAN_BY_FILENAME: {'yes' if e['scan_guess'] else 'no'}",
        f"COVER_SIDECAR: {sc_path}",
    ]
    if not e["sidecar"]:
        lines.append(
            "COVER_SIDECAR_STATE: not yet written — the cover reader "
            "(`read_covers.py`) appends the `## Cover sidecar` section to this packet "
            "before you start"
        )
    lang = e.get("language") or {}
    if lang:
        payload = {
            "language": lang.get("language", ""),
            "language_confidence": lang.get("confidence", 0.0),
            "language_pages": list(lang.get("pages") or []),
            "language_source": lang.get("source", ""),
        }
        accepted = bool(payload["language"]) and not lang.get("needs_review")
        if accepted:
            lines += [
                "",
                "## Detected language (copy verbatim into metadata)",
                "```json",
                json.dumps(payload, indent=2, ensure_ascii=False),
                "```",
                "Do not re-detect and do not change these values.",
            ]
        elif payload["language"]:
            lines += [
                "",
                "## Detected language — LOW CONFIDENCE (diagnostic only)",
                "```json",
                json.dumps(payload, indent=2, ensure_ascii=False),
                "```",
                "Do NOT copy this guess into metadata.language. Leave the field "
                "empty and report it; the user decides with --language or "
                "`research.py set-language`.",
            ]
        else:
            lines += [
                "",
                "## Detected language — INCONCLUSIVE",
                "```json",
                json.dumps(payload, indent=2, ensure_ascii=False),
                "```",
                "Detection found no usable page. Leave metadata.language empty "
                "and report it; the user decides with --language or "
                "`research.py set-language`.",
            ]
    lines += ["", "## series_info (stable fields — copy verbatim, do not change)"]
    if series_info:
        lines += [
            "```json",
            json.dumps(series_info, indent=2, ensure_ascii=False),
            "```",
        ]
    else:
        lines.append(
            "MISSING — run `./scripts/cli/research_cache.sh list` and report; "
            "series-level research is done by the pipeline (`series_info.sh`)."
        )
    wiki = e.get("wiki")
    lines += ["", "## WIKITEXT_SHEET (inline)"]
    if wiki:
        with open(wiki["path"], encoding="utf-8") as fh:
            lines.append(fh.read())
        if not wiki["ok"]:
            lines.append(
                f"WIKITEXT_STATUS: not usable ({wiki['error'] or 'no fields'}) — use websearch"
            )
    else:
        lines.append("(none — research with websearch)")
    if e["sidecar"] and os.path.exists(sc_path):
        with open(sc_path, encoding="utf-8") as fh:
            lines += [
                "",
                "## Cover sidecar",
                "",
                "```json",
                fh.read().rstrip(),
                "```",
            ]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _set_sidecar_section(brief_path: str, blob: str) -> None:
    """Append or replace the `## Cover sidecar` section of a packet (idempotent),
    and drop the now-stale COVER_SIDECAR_STATE placeholder."""
    try:
        with open(brief_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return
    text = "\n".join(
        line for line in text.split("\n") if not line.startswith("COVER_SIDECAR_STATE:")
    )
    head = text.split("\n## Cover sidecar\n")[0].rstrip("\n")
    with open(brief_path, "w", encoding="utf-8") as fh:
        fh.write(head + "\n\n## Cover sidecar\n\n```json\n" + blob + "\n```\n")


def cmd_sidecars(args) -> int:
    """Read a manifest and covers JSON, write cover sidecar metadata for each file."""
    log(f"[-->] sidecars: manifest={os.path.abspath(args.manifest)}")
    from scripts import research

    with open(args.manifest, encoding="utf-8") as fh:
        manifest = json.load(fh)
    with open(args.covers, encoding="utf-8") as fh:
        covers = json.load(fh)
    if isinstance(covers, dict):
        covers = covers.get("covers", [])
    by_idx = {e["idx"]: e for e in manifest["files"]}
    os.makedirs(config_compat.cache_covers(), exist_ok=True)
    bad = 0
    for c in covers:
        e = by_idx.get(int(c.get("idx", 0)))
        if not e:
            log(f"ERROR idx={c.get('idx')} not in manifest")
            bad += 1
            continue
        tag = f"{e['idx']:02d} {e['name']}"
        if c.get("ad_page") or c.get("is_cover") is False:
            log(
                f"REEXTRACT {tag }: first image is not the cover (ad/splash) — see "
                "cover-reading skill, fallback"
            )
            bad += 1
            continue
        badge = str(c.get("badge") or "").strip().lstrip("#")
        num = e["number"]
        if badge and num:
            try:
                same = float(badge) == float(num)
            except ValueError:
                same = badge == num
            if not same:
                log(
                    f"MISMATCH {tag }: badge {badge } != filename #{num } — "
                    "wrong-issue cover, no sidecar written"
                )
                bad += 1
                continue
        barcode = re.sub(r"\D", "", str(c.get("barcode") or ""))
        note = ""
        scan_group = str(c.get("scan_group") or "").strip()
        if scan_group and barcode:
            barcode, note = "", " (barcode dropped: scan)"
        if barcode:
            err = research._gtin_error(barcode)
            if err:
                note = (
                    " (barcode dropped: invalid GTIN check digit)"
                    if "check digit" in err
                    else f" (barcode dropped: {err[:60]})"
                )
                barcode = ""
        meta = {
            "badge": badge,
            "title": str(c.get("title") or "").strip(),
            "series": str(c.get("series") or "").strip(),
            "publisher": str(c.get("publisher") or "").strip(),
            "scan_group": scan_group,
            "barcode": barcode,
            "is_cover": True,
        }
        path = os.path.join(config_compat.cache_covers(), e["slug"] + ".meta.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2, ensure_ascii=False)
        if e.get("brief"):
            _set_sidecar_section(
                e["brief"], json.dumps(meta, indent=2, ensure_ascii=False)
            )
        log(
            f"OK        {tag }: badge={badge or '-'} scan={scan_group or '-'} "
            f"title={meta['title'] or '-'}{note}"
        )
    missing = [
        e
        for e in manifest["files"]
        if e["status"] == "READY"
        and not e["sidecar"]
        and e["idx"] not in {int(c.get("idx", 0)) for c in covers}
    ]
    for e in missing:
        log(f"MISSING   {e['idx']:02d} {e['name']}: not in covers.json")
        bad += 1
    return 0 if bad == 0 else 2
