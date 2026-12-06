"""convert.py — Batch validation + conversion orchestration.

Validates research JSONs, resolves raw files (walking INPUT_DIR subfolders),
and converts each raw via process_cbz.py in parallel. Records timing per phase.
"""

import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time

from scripts.cli.progress import log
from scripts.download.download_queue import record_timing

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _cfg():
    import config

    return config


def _validate(jsons: list) -> int:
    """Run validate_json.sh on every JSON; log output; return its exit code."""
    res = subprocess.run(
        [os.path.join(ROOT, "scripts", "cli", "validate_json.sh"), *jsons],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    out = (res.stdout + res.stderr).strip()
    log(out[-6000:] if out else "(validate_json: no output)")
    return res.returncode


def _resolve_raw(raw_file: str, root: str | None = None) -> str:
    """Path of the raw a JSON's `file` names.

    Research JSONs store only the basename, and raws may sit in a subfolder of
    INPUT_DIR — so join(INPUT_DIR, raw_file) is not enough (the subfolder was
    dropped and the convert failed). Falls back to a walk; when nothing matches,
    the direct join is returned so process_cbz reports the missing file.
    """
    base_dir = root if root is not None else _cfg().INPUT_DIR
    direto = os.path.join(base_dir, raw_file)
    if os.path.exists(direto):
        return direto
    base = os.path.basename(raw_file)
    for dirpath, _dirs, names in os.walk(base_dir):
        if base in names:
            return os.path.join(dirpath, base)
    return direto


def _convert_one(raw: str, jp: str) -> tuple[str, str, float]:
    t = time.time()
    res = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts", "process_cbz.py"), raw, jp],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    out = (res.stdout.strip().splitlines() or [""])[-1]
    err = (res.stderr.strip().splitlines() or [""])[-1]
    if res.returncode == 0 and out.startswith("OK"):
        return "OK", out, time.time() - t
    if "already processed" in out or "already processed" in err:
        return "SKIP", out or err, time.time() - t
    return "FAIL", (out or err or f"exit {res.returncode}")[:200], time.time() - t


def convert_all(pairs: list, jobs: int, convert=_convert_one) -> list:
    results = []
    with cf.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = [(raw, jp, pool.submit(convert, raw, jp)) for raw, jp in pairs]
        for raw, jp, fut in futs:
            status, msg, secs = fut.result()
            results.append((os.path.basename(raw), status, msg, secs))
            log(f"{status:<4} {secs:5.1f}s {os.path.basename(raw)} {msg}")
    return results


def cmd_convert(args) -> int:
    log(f"[-->] convert: {len(args.jsons)} JSON(s) · jobs={args.jobs}")
    from scripts import research

    jsons = [os.path.abspath(j) for j in args.jsons]
    t0 = time.time()
    log(f"[t] {time.strftime('%T')} validate start")
    rc = _validate(jsons)
    log(f"[t] {time.strftime('%T')} validate end ({time.time() - t0:.1f}s) exit={rc}")
    if rc != 0:
        log("BLOCKED: validation failed — nothing converted. Fix the JSONs (or answer every [WARN]) and re-run.")
        return 1
    pairs = []
    for jp in jsons:
        raw_file = research.load_research(jp).get("file", "")
        pairs.append((_resolve_raw(raw_file), jp))
    t1 = time.time()
    log(f"[t] {time.strftime('%T')} convert start (jobs={args.jobs})")
    results = convert_all(pairs, args.jobs)
    n = {s: sum(1 for r in results if r[1] == s) for s in ("OK", "SKIP", "FAIL")}
    log(
        f"CONVERTED={n['OK']} SKIPPED={n['SKIP']} FAILED={n['FAIL']} "
        f"TIMING: validate {t1 - t0:.1f}s · convert {time.time() - t1:.1f}s"
    )
    lote_id = time.strftime("%Y%m%d-%H%M%S")
    record_timing(lote_id, "validate", t1 - t0, files=len(jsons))
    record_timing(lote_id, "convert", time.time() - t1, files=len(pairs), jobs=args.jobs)
    return 0 if n["FAIL"] == 0 else 2
