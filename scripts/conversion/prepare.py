"""prepare.py — Batch prepare: covers, wikitext, language detection, briefs.

For each raw file: extracts the cover, fetches/parses wikitext, detects the
edition language, and writes a self-contained brief packet per file.
"""

import concurrent.futures as cf
import json
import os
import time

from scripts.cli.progress import log
from scripts.conversion.extract_cover import extract_cover
from scripts.conversion.wikitext import (
    collection_sheet,
    wikitext_job,
    _parse_overrides,
    _parse_collection,
)
from scripts.conversion.montage import _run_montage, _write_brief
from scripts.research.research import slug_for
from scripts.research.validation import _is_scan
from scripts.util import config_compat

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LOTES_DIR = "/tmp/comic-flow-ai/lotes"
MAX_FILES = 10


def _slug(path: str) -> str:
    return slug_for(path)


def _already_processed(raw: str) -> str:
    """Destination path when the CBZ is already in the library, else ''."""
    from scripts import research, router

    jp = research.json_path_for(raw)
    if not os.path.exists(jp):
        return ""
    try:
        with open(jp, encoding="utf-8") as fh:
            result = router.resolve(json.load(fh))
    except Exception:
        return ""
    return result.get("destination", "") if result.get("error") == "already_processed" else ""


def cmd_prepare(args) -> int:
    t_all = time.time()
    log(f"[-->] prepare: {len(args.files)} file(s)")
    from scripts import research

    files = [os.path.abspath(f) for f in args.files]
    if len(files) > MAX_FILES:
        log(f"ERROR: max {MAX_FILES} files per batch (got {len(files)})")
        return 1
    from scripts.conversion.zip_utils import expand_batch_zips

    zres = expand_batch_zips()
    if zres["expanded"]:
        log(
            f"[t] batch zips expanded: {zres['expanded']} — if a raw came from a zip, "
            f"use the extracted raw in input/<stem>/"
        )
    lote_id = args.id or time.strftime("%Y%m%d-%H%M%S")
    lote_dir = os.path.join(LOTES_DIR, lote_id)
    os.makedirs(lote_dir, exist_ok=True)
    overrides = _parse_overrides(args.wiki_title)
    coleta = _parse_collection(args.collection)
    series_info = None
    if args.series:
        series_info = research.cache_get(args.series, "series_info")
        if series_info is None:
            log(f"[WARN] series_info not found in cache for {args.series!r} — the researcher will stop")

    entries = []
    override = ""
    if getattr(args, "language", ""):
        from scripts.language.detect_language import LanguageDetectionError, require_language

        try:
            override = require_language(args.language)
        except LanguageDetectionError as exc:
            log(f"ERROR: {exc}")
            return 1
    for i, raw in enumerate(files, 1):
        slug = _slug(raw)
        sidecar = os.path.join(config_compat.cache_covers(), slug + ".meta.json")
        e = {
            "idx": i,
            "raw": raw,
            "name": os.path.basename(raw),
            "slug": slug,
            "number": issue_number(raw),
            "sidecar": os.path.exists(sidecar),
            "scan_guess": research._is_scan(os.path.basename(raw)),
            "status": "READY",
            "cover": None,
            "reason": "",
            "wiki": None,
        }
        if not os.path.exists(raw):
            reason = (
                "zip expanded as batch — use the extracted raw in input/<stem>/"
                if raw.lower().endswith(".zip")
                else "file not found"
            )
            e.update(status="ERROR", reason=reason)
        else:
            dest = _already_processed(raw)
            if dest:
                e.update(status="SKIP", reason=f"already processed: {dest}")
        entries.append(e)

    ready = [e for e in entries if e["status"] == "READY"]

    t0 = time.time()
    log(f"[t] {time.strftime('%T')} covers+wikitext start ({len(ready)} files)")
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        cover_f = {e["idx"]: pool.submit(extract_cover, e["raw"]) for e in ready}
        wiki_f = {}
        if args.wiki_prefix or overrides or coleta:
            for e in ready:
                if e["idx"] in coleta:
                    cprefix, cnums = coleta[e["idx"]]
                    wiki_f[e["idx"]] = pool.submit(
                        collection_sheet, cprefix, cnums, overrides, lote_dir, f"{e['idx']:02d}"
                    )
                elif e["number"]:
                    wiki_f[e["idx"]] = pool.submit(
                        wikitext_job, args.wiki_prefix or "", e["number"], overrides, lote_dir, f"#{e['number']}"
                    )
        for e in ready:
            try:
                e["cover"] = cover_f[e["idx"]].result()
            except Exception as exc:
                e.update(status="ERROR", reason=f"cover extraction: {exc}")
        for idx, fut in wiki_f.items():
            entries[idx - 1]["wiki"] = fut.result()
    t_extract = time.time() - t0

    montages = {"top": None, "bottom": None, "barcode": None}
    t0 = time.time()
    need = [e for e in entries if e["status"] == "READY" and not e["sidecar"] and e["cover"]]
    if need and not args.no_montage:
        imgs = [e["cover"] for e in need]
        labels = [f"{e['idx']:02d}" for e in need]
        try:
            montages["top"] = _run_montage(
                imgs, labels, "top:0.20", os.path.join(lote_dir, "montage_top.png")
            )
            montages["bottom"] = _run_montage(
                imgs, labels, "bottom:0.20", os.path.join(lote_dir, "montage_bottom.png")
            )
        except Exception as exc:
            log(f"WARN: cover montages failed: {exc}")
        from scripts.conversion.extract_page import extract_page

        pages, plabels = [], []
        for e in need:
            if e["scan_guess"]:
                continue
            try:
                pages.append(
                    extract_page(
                        e["raw"], "last", os.path.join(lote_dir, "pages", f"{e['idx']:02d}")
                    )
                )
                plabels.append(f"{e['idx']:02d}")
            except Exception as exc:
                log(f"WARN: last page of {e['name']}: {exc}")
        if pages:
            try:
                montages["barcode"] = _run_montage(
                    pages, plabels, "bottom:0.50",
                    os.path.join(lote_dir, "montage_barcode.png"),
                )
            except Exception as exc:
                log(f"WARN: barcode montage failed: {exc}")
    t_montage = time.time() - t0

    t0 = time.time()
    low_confidence = []
    language_error = ""
    if ready:
        from scripts import detect_language

        with cf.ThreadPoolExecutor(max_workers=4) as pool:
            lang_f = {
                e["idx"]: pool.submit(detect_language.detect_language, e["raw"], override=override or None)
                for e in ready
            }
            for e in ready:
                try:
                    result = lang_f[e["idx"]].result()
                except detect_language.LanguageDetectionError as exc:
                    language_error = language_error or str(exc)
                    continue
                except Exception as exc:
                    result = {"language": "", "confidence": 0.0, "pages": [], "source": "default", "needs_review": True}
                    log(f"WARN: language detection failed for {e['name']}: {exc}")
                e["language"] = result
                accepted = bool(result.get("language")) and not result.get("needs_review")
                if accepted:
                    try:
                        detect_language.write_probe(e["slug"], result)
                    except OSError as exc:
                        log(f"WARN: language probe not written for {e['name']}: {exc}")
                    try:
                        research.apply_probe_to_json(e["raw"], result)
                    except Exception as exc:
                        log(f"WARN: language not written to the research JSON for {e['name']}: {exc}")
                if result.get("needs_review"):
                    low_confidence.append(e)
    t_detect = time.time() - t0
    if language_error:
        log(f"ERROR: {language_error}")
        return 1

    for e in entries:
        if e["status"] == "READY":
            e["brief"] = _write_brief(lote_dir, e, series_info)
    manifest = {
        "id": lote_id,
        "dir": lote_dir,
        "files": entries,
        "montages": montages,
        "timing": {
            "extract_and_wikitext_s": round(t_extract, 1),
            "montages_s": round(t_montage, 1),
            "detection_s": round(t_detect, 1),
        },
    }
    mpath = os.path.join(lote_dir, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)

    n = {s: sum(1 for e in entries if e["status"] == s) for s in ("READY", "SKIP", "ERROR")}
    log(f"[t] {time.strftime('%T')} done")
    log(f"MANIFEST={mpath}")
    log(f"READY={n['READY']} SKIP={n['SKIP']} ERROR={n['ERROR']}")
    for e in entries:
        wiki = "-" if not e["wiki"] else ("ok" if e["wiki"]["ok"] else "FAIL")
        lang = e.get("language") or {}
        log(
            f"{e['idx']:02d} {e['status']:<5} #{e['number'] or '?':<5} sidecar={'yes' if e['sidecar'] else 'no '} "
            f"scan_by_name={'yes' if e['scan_guess'] else 'no '} wiki={wiki:<4} "
            f"lang={lang.get('language') or '-':<5} {e['name']} {e['reason']}"
        )
    if need and args.no_montage:
        log("READ_MONTAGES: none (--no-montage)")
    elif need:
        log(f"READ_MONTAGES: top={montages['top']} bottom={montages['bottom']} barcode={montages['barcode'] or '-'}")
        log("MONTAGE_LABELS: " + ", ".join(f"{e['idx']:02d}=#{e['number'] or '?'}" for e in need))
    else:
        log("READ_MONTAGES: none (every cover already has a sidecar)" if ready else "READ_MONTAGES: none")
    for e in low_confidence:
        lang = e["language"]
        confidence = lang.get("confidence")
        confidence = float(confidence) if isinstance(confidence, (int, float)) else 0.0
        log(
            f"LOW_CONFIDENCE {e['idx']:02d} {e['name']}: language={lang.get('language') or '-'} "
            f"confidence={confidence:.2f} source={lang.get('source') or '-'} — review with "
            "--language or `research.py set-language`"
        )
    if not low_confidence:
        log("LOW_CONFIDENCE: none")
    log(
        f"TIMING: extract+wikitext {t_extract:.1f}s · montages {t_montage:.1f}s · "
        f"detection {t_detect:.1f}s · total {time.time() - t_all:.1f}s"
    )
    from scripts.download.download_queue import record_timing

    record_timing(lote_id, "prepare", time.time() - t_all, files=len(ready))
    return 0 if n["ERROR"] == 0 else 2


def issue_number(filename: str) -> str:
    """Extract the issue number from a raw filename (e.g. '#7' or '#7.5')."""
    import re

    m = re.search(r"#\s*(\d+(?:\.\d+)?)", os.path.basename(filename))
    return m.group(1) if m else ""
