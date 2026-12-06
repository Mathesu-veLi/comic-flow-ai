"""zip_utils.py — Batch zip-lote classification and expansion.

Expands ZIP-lotes under INPUT_DIR: a zip containing only convertible raws
(.cbr/.cbz/.rar/.pdf/.zip) is extracted into its own stem/ folder; zips of
images are left alone (process_cbz opens them as one raw); mixed zips are
reported for human decision.
"""

import os
import shutil
import zipfile

from scripts.cli.progress import log

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAW_EXTS = {".cbr", ".cbz", ".rar", ".pdf", ".zip"}
JUNK_EXTS = {".txt", ".nfo", ".sfv", ".log", ".cue"}
JUNK_NAMES = {".ds_store", "thumbs.db"}
MAX_ZIP_PASSES = 10


def _classify_zip(path):
    """Classify a zip's members: (raws, non_raws, error). Junk never vetoes.

    raws      — convertible archives (.cbr/.cbz/.rar/.pdf/.zip)
    non_raws  — anything else (images, unknown files); ANY of these next to
                raws makes the zip "mixed" and expansion is refused
    """
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
    except Exception as exc:
        return [], [], f"zip unreadable: {exc}"
    raws, other = [], []
    for name in names:
        base = os.path.basename(name.rstrip("/"))
        if not base:
            continue
        low = base.lower()
        if "__macosx" in name.replace("\\", "/").lower() or low.startswith("._") or low in JUNK_NAMES:
            continue
        ext = os.path.splitext(low)[1]
        if ext in JUNK_EXTS:
            continue
        if ext in RAW_EXTS:
            raws.append(name)
        else:
            other.append(name)
    return raws, other, None


def _expand_zip(path, dry_run=False):
    """Extract one batch zip into <its own dir>/<stem>/ and delete it.

    A nested zip therefore lands beside its parent's extraction folder, not at
    the input/ root. Returns (status, detail). The zip is deleted ONLY after
    every raw extracted non-empty; anything short of that keeps the zip on
    disk and reports ERRO.
    """
    raws, other, err = _classify_zip(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    dest = os.path.join(os.path.dirname(path), stem)
    if err:
        return "ERROR", err
    if not raws:
        if other:
            return "KEPT", "zip of images (no raws) — extraction stays in converter"
        return "ERROR", "empty or junk only — no recognizable raw"
    if other:
        return "IGNORED", f"mixed: {len(raws)} raw(s) + {len(other)} non-raw(s) — human decision"
    if dry_run:
        return "WOULD_EXPAND", f"{len(raws)} raw(s) -> {stem}/"
    targets = {}
    for member in raws:
        parts = member.replace("\\", "/").split("/")
        base = parts[-1]
        if not base or os.path.isabs(member) or ".." in parts:
            return "ERROR", f"unsafe member (zip-slip): {member}"
        target = os.path.join(dest, base)
        if target in targets.values():
            return "ERROR", f"name collision between members: {base}"
        if os.path.exists(target):
            return "ERROR", f"already exists at destination: {stem}/{base}"
        targets[member] = target
    os.makedirs(dest, exist_ok=True)
    try:
        with zipfile.ZipFile(path) as zf:
            for member, target in targets.items():
                with zf.open(member) as src, open(target, "wb") as fh:
                    shutil.copyfileobj(src, fh)
    except Exception as exc:
        for target in targets.values():
            if os.path.exists(target):
                os.remove(target)
        return "ERRO", f"extraction failed ({exc}) — zip kept"
    empty = [os.path.basename(t) for t in targets.values() if os.path.getsize(t) == 0]
    if empty:
        for target in targets.values():
            if os.path.exists(target):
                os.remove(target)
        return "ERRO", f"extraction incomplete: {', '.join(empty)} empty(s) — zip kept"
    os.remove(path)
    return "EXPANDIU", f"{len(raws)} raw(s) -> {stem}/"


def expand_batch_zips(root=None, dry_run=False):
    """Expand every zip-lote under INPUT_DIR (fixpoint: nested zips loop too).

    A *zip-lote* holds ONLY convertible raws (junk such as __MACOSX/.DS_Store
    is ignored). Zips of images are left alone — process_cbz opens them as one
    raw at conversion. Mixed zips (raws + images) are reported and left for a
    human. Returns {"expanded", "kept", "ignored", "errors"}.
    """
    import config as cfg

    base = root if root is not None else cfg.INPUT_DIR
    res = {"expanded": 0, "kept": 0, "ignored": 0, "errors": 0}
    for _ in range(MAX_ZIP_PASSES):
        zips = sorted(
            os.path.join(dp, f)
            for dp, _dirs, names in os.walk(base)
            for f in names
            if f.lower().endswith(".zip")
        )
        changed = 0
        for z in zips:
            status, detail = _expand_zip(z, dry_run)
            tag = {
                "EXPANDIU": "expanded",
                "EXPANDIRIA": "expanded",
                "MANTIDO": "kept",
                "IGNORADO": "ignored",
                "ERRO": "errors",
            }[status]
            res[tag] += 1
            log(f"{status:<10} {os.path.relpath(z, base)} — {detail}")
            if status in ("EXPANDIU", "EXPANDIRIA"):
                changed += 1
        if dry_run or not changed:
            break
    return res


def cmd_extract(args) -> int:
    log(
        "[-->] extract: expanding batch zips"
        + (" (dry-run)" if getattr(args, "dry_run", False) else "")
    )
    res = expand_batch_zips(dry_run=getattr(args, "dry_run", False))
    log("--- batch zips ---")
    log(
        f"expanded: {res['expanded']} · kept (images only): {res['kept']} · "
        f"ignored (mixed): {res['ignored']} · errors: {res['errors']}"
    )
    return 1 if res["errors"] else 0
