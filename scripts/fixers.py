"""
fixers.py — automatic correction of the errors the pipeline finds on the way.

Two layers:
  * deterministic fixers — a registry `error code -> handler` that repairs the
    research JSON in place (tag rules: remove the offending tag, record it in
    `notes`). These never call a model.
  * `diagnose_download` — maps the `[ERROR] <file>: <reason>` lines of
    `download.sh` to the action from the old comic-download skill (retry once,
    install a tool, configure a key, or report a dead link).

Usage:
    python3 scripts/fixers.py <research.json> [--dry-run] [--json]
    python3 scripts/fixers.py --diagnose-download <logfile|->

Exit codes: 0 clean after fixes · 2 issues remain · 1 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log  # noqa: E402
from scripts.logger import get_logger  # noqa: E402

TAG_CODES = ("TAG_UNSOURCED", "TAG_ARC_ECHO", "TAG_ARC_KNOWN", "TAG_ARC_FUZZY",
             "TAG_ERA", "TAG_TITLE_ECHO")

FINDING_RE = re.compile(
    r"^(?:\[(?:ERROR|WARN)\]\s*|ERROR:\s*|- )?"
    r"(?:\[(?P<code>[A-Z][A-Z0-9_]+)\]\s*)?(?P<msg>.*)$"
)


# ------------------------------------------------------------ validation ----

def parse_findings(output: str) -> list[dict]:
    """Extract findings from `validate_json.sh` output (single or batch form)."""
    findings = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or line in ("OK",) or line.startswith(("---", "TIMING")):
            continue
        if not (line.startswith(("ERROR", "[ERROR]", "[WARN]", "- "))):
            continue
        match = FINDING_RE.match(line)
        code = (match.group("code") if match else "") or ""
        message = match.group("msg") if match else line
        severity = "warning" if "[WARN]" in line else "error"
        findings.append({"code": code, "message": message.strip(),
                         "severity": severity})
    return findings


def validate(json_path: str) -> tuple[bool, list[dict]]:
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "validate_json.sh"), json_path],
        cwd=ROOT, capture_output=True, text=True,
    )
    findings = parse_findings((proc.stdout or "") + "\n" + (proc.stderr or ""))
    return proc.returncode == 0, findings


# --------------------------------------------------------- tag handlers ----

TAG_NAME_RE = re.compile(r"metadata\.tags contains [^:]+: '([^']+)'")


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _save(path: str, data: dict, dry_run: bool) -> None:
    if dry_run:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def _note(data: dict, text: str) -> None:
    meta = data.setdefault("metadata", {})
    notes = str(data.get("notes") or data.get("notas") or "").strip()
    if text in notes:
        return
    joined = f"{notes}\n{text}".strip() if notes else text
    data["notes"] = joined


def remove_tag(tag: str, finding: dict, data: dict, dry_run: bool) -> str | None:
    """Remove one tag from metadata.tags; returns a human line or None."""
    meta = data.setdefault("metadata", {})
    tags = [t.strip() for t in str(meta.get("tags") or "").split(",") if t.strip()]
    remaining = [t for t in tags if t.casefold() != tag.strip().casefold()]
    if len(remaining) == len(tags):
        return None
    meta["tags"] = ", ".join(remaining)
    _note(data, f"removed tag '{tag}' ({finding['code'] or 'tag rule'})")
    return f"removed tag '{tag}' ({finding['code'] or 'tag rule'})"


def _tag_handler(finding: dict, data: dict, dry_run: bool) -> str | None:
    match = TAG_NAME_RE.search(finding.get("message", ""))
    if not match:
        return None
    return remove_tag(match.group(1), finding, data, dry_run)


FIXERS = {code: _tag_handler for code in TAG_CODES}


def apply_fixers(json_path: str, dry_run: bool = False,
                 max_rounds: int = 3) -> tuple[bool, list[str], list[dict]]:
    """Validate → apply deterministic fixers → validate again."""
    flog = get_logger()
    flog.step(f"fixers start: {os.path.basename(json_path)} dry_run={dry_run}",
              console=False)
    applied: list[str] = []
    ok, findings = validate(json_path)
    if ok and not any(f["severity"] == "error" for f in findings):
        return True, applied, findings
    for round_no in range(1, max_rounds + 1):
        actionable = [f for f in findings if f["code"] in FIXERS]
        flog.note(f"round {round_no}: {len(actionable)} actionable finding(s)")
        if not actionable:
            break
        data = _load(json_path)
        changed = False
        for finding in actionable:
            line = FIXERS[finding["code"]](finding, data, dry_run)
            if line:
                applied.append(line)
                changed = True
        if not changed:
            break
        _save(json_path, data, dry_run)
        ok, findings = validate(json_path) if not dry_run else (False, findings)
        if ok and not any(f["severity"] == "error" for f in findings):
            flog.ok(f"fixers clean after {len(applied)} change(s)", console=False)
            return True, applied, findings
    remaining = [f for f in findings if f["severity"] == "error"]
    if remaining:
        flog.warn(f"fixers finished with {len(remaining)} remaining error(s)",
                  console=False)
    else:
        flog.ok(f"fixers clean ({len(applied)} change(s))", console=False)
    return not remaining, applied, findings


# --------------------------------------------------- download diagnosis ----

DOWNLOAD_ERROR_RE = re.compile(r"^\[ERROR\]\s*(?P<file>.*?):\s*(?P<reason>.*)$")

# (pattern in reason, action, retry_once)
DOWNLOAD_RULES = [
    (r"formato não suportado", "report — convert the archive by hand", False),
    (r"página HTML|arquivo pequeno demais|arquivo vazio|"
     r"HTTP 403|HTTP 429|HTTP 5xx|sharedownload errno|aria2c falhou|"
     r"megadl falhou", "retry", True),
    (r"link do CDN não encontrado|link de download não encontrado|"
     r"link do Mega inválido|pasta do Mega não suportada|jsToken ausente",
     "dead link — report to the user", False),
    (r"TERABOX_NDUS vazio|bdstoken vazio", "config — set TERABOX_NDUS in config.py", False),
    (r"megadl não encontrado", "install — sudo pacman -S megatools", False),
    (r"aria2c não encontrado", "install — sudo pacman -S aria2", False),
    (r"curl_cffi|ModuleNotFoundError", "install — pip install -r requirements.txt", False),
    (r"pouco espaço livre", "stop — free disk space", False),
]


def diagnose_download(output: str) -> list[dict]:
    """Classify every `[ERROR] <file>: <reason>` line of download.sh."""
    result = []
    for line in output.splitlines():
        match = DOWNLOAD_ERROR_RE.match(line.strip())
        if not match:
            continue
        reason = match.group("reason").strip()
        action, retry = "report to the user", False
        for pattern, act, do_retry in DOWNLOAD_RULES:
            if re.search(pattern, reason, flags=re.I):
                action, retry = act, do_retry
                break
        result.append({"file": match.group("file").strip(), "reason": reason,
                       "action": action, "retry": retry})
    return result


# ------------------------------------------------------------------ main ----

def main(argv: list[str]) -> int:
    flog = get_logger()
    parser = argparse.ArgumentParser(description="Automatic fixers for research JSONs.")
    parser.add_argument("json", nargs="?", help="research artifact to fix")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="print the result as JSON")
    parser.add_argument("--diagnose-download", default="",
                        help="classify download.sh output from a file (or -)")
    args = parser.parse_args(argv)

    if args.diagnose_download:
        flog.step(f"fixers diagnose-download: {args.diagnose_download}", console=False)
        text = (sys.stdin.read() if args.diagnose_download == "-"
                else open(args.diagnose_download, encoding="utf-8").read())
        rows = diagnose_download(text)
        flog.ok(f"diagnosed {len(rows)} download error(s)", console=False)
        if args.as_json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for row in rows:
                log(f"{row['file']}: {row['reason']} → {row['action']}")
        return 0 if not rows else 2

    if not args.json:
        print(f"Usage: {sys.argv[0]} <research.json>", file=sys.stderr)
        return 1
    flog.step(f"fixers command: {args.json} dry_run={args.dry_run} json={args.as_json}",
              console=False)
    ok, applied, findings = apply_fixers(args.json, dry_run=args.dry_run)
    if args.as_json:
        print(json.dumps({"ok": ok, "applied": applied, "findings": findings},
                         ensure_ascii=False, indent=2))
    else:
        for line in applied:
            log(f"FIX  {os.path.basename(args.json)}: {line}")
        for finding in findings:
            if finding["severity"] == "error":
                log(f"[ERROR] {args.json}: {finding['message']}")
        log("[ OK] no errors after fixes" if ok else "[WARN] issues remain")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
