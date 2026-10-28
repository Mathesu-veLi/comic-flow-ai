"""
series_info.py — research ONE series' stable fields and cache them.

The orchestrator used to research the series itself before preparing a batch.
This is that step as a script: one short agent run over `websearch`/`webfetch`,
a strict JSON answer, validation and `research_cache.sh set`.

Usage:
    python3 scripts/series_info.py "<series>" [--language <bcp47>] [--model M]

Exit codes: 0 cached · 1 usage · 2 research or validation failed.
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
from scripts.llm import agent, client  # noqa: E402

PROMPT_PATH = os.path.join(ROOT, "prompts", "series-info.txt")
STABLE_KEYS = ("nucleus", "character", "series", "publisher", "status",
               "volume", "year_end")

with open(PROMPT_PATH, encoding="utf-8") as _fh:
    SYSTEM_PROMPT = _fh.read().strip()


def validate(payload: dict) -> list[str]:
    problems = []
    if not isinstance(payload, dict):
        return ["answer is not a JSON object"]
    series = str(payload.get("series") or "").strip()
    if not series:
        problems.append("series is empty")
    volume = str(payload.get("volume") or "").strip()
    if not re.fullmatch(r"\d{4}", volume):
        problems.append(f"volume must be a 4-digit year (got {volume!r})")
    status = str(payload.get("status") or "").strip()
    if status not in ("Continuing", "Ended"):
        problems.append(f"status must be Continuing or Ended (got {status!r})")
    year_end = str(payload.get("year_end") or "").strip()
    if status == "Ended" and not re.fullmatch(r"\d{4}", year_end):
        problems.append("year_end must be a 4-digit year when status is Ended")
    if year_end and volume and year_end.isdigit() and volume.isdigit() and year_end < volume:
        problems.append("year_end is before volume")
    return problems


def cache(series: str, payload: dict) -> tuple[int, str]:
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "research_cache.sh"),
         "set", series, "series_info"],
        cwd=ROOT, input=json.dumps(payload, ensure_ascii=False),
        capture_output=True, text=True,
    )
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Research one series' stable fields.")
    parser.add_argument("series")
    parser.add_argument("--language", default="")
    parser.add_argument("--model", default="")
    args = parser.parse_args(argv)

    try:
        import config
        language = args.language or getattr(config, "LIBRARY_LANGUAGE", "") or "en-US"
    except Exception:  # noqa: BLE001
        language = args.language or "en-US"

    user = (f"SERIES={args.series}\nLIBRARY_LANGUAGE={language}\n"
            "Return the JSON object only.")
    log(f"[-->] researching series_info for {args.series!r} ({language})")
    try:
        final = agent.run(
            system=SYSTEM_PROMPT,
            prompt=user,
            model=args.model or None,
            max_steps=12,
            on_event=lambda ev, d: log(f"    {ev}: {d.get('name') or ''}".rstrip()),
        )
    except agent.AgentError as exc:
        log(f"[ERROR] {exc}")
        return 2

    try:
        payload = client.extract_json(final)
    except ValueError:
        log(f"[ERROR] the model did not return JSON: {final[:200]!r}")
        return 2
    problems = validate(payload)
    if problems:
        for problem in problems:
            log(f"[ERROR] series_info: {problem}")
        return 2

    clean = {key: payload.get(key) for key in STABLE_KEYS}
    code, out = cache(args.series, clean)
    log(out or "[ OK] series_info cached")
    if code != 0:
        return 2
    print(json.dumps(clean, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
