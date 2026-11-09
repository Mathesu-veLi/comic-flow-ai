"""
wiki_prefix.py — find the Fandom page prefix for ONE series.

`prepare_batch.sh` fetches the issue wikitext from pages named `<prefix><number>`.
When the prefix is wrong every wiki column says FAIL, and the old orchestrator
did one `websearch` for the exact page name and re-ran prepare. This script is
that step without an agent in the loop: one short agent run over
`websearch`/`webfetch`, one strict JSON answer, validated.

Usage:
    python3 scripts/wiki_prefix.py "<series>" [--model M]

Stdout: `PREFIX=<prefix>` (or `PREFIX=` when none found).
Exit codes: 0 found · 1 usage · 2 not found / failed.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log  # noqa: E402
from scripts.llm import agent, client, tools  # noqa: E402

PROMPT_PATH = os.path.join(ROOT, "prompts", "wiki-prefix.txt")

with open(PROMPT_PATH, encoding="utf-8") as _fh:
    SYSTEM_PROMPT = _fh.read().strip()

PREFIX_RE = re.compile(r"^[A-Za-z0-9_()'.:/-]{2,}$")
WEB_SCHEMAS = [s for s in tools.SCHEMAS
               if s["function"]["name"] in ("websearch", "webfetch")]


def clean_prefix(value: object) -> str:
    """Normalise a prefix; returns "" when the value is not a usable prefix."""
    text = str(value or "").strip().replace(" ", "_")
    if not text or not PREFIX_RE.match(text):
        return ""
    if not text.endswith("_"):
        text += "_"
    return text


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Find the Fandom prefix for a series.")
    parser.add_argument("series")
    parser.add_argument("--model", default="")
    args = parser.parse_args(argv)

    try:
        import config
        language = getattr(config, "LIBRARY_LANGUAGE", "") or "en-US"
    except Exception:  # noqa: BLE001
        language = "en-US"

    log(f"[-->] looking for the Fandom prefix of {args.series!r} (language={language})")
    try:
        final = agent.run(
            system=SYSTEM_PROMPT,
            prompt=f"SERIES={args.series}\nLIBRARY_LANGUAGE={language}\n",
            schemas=WEB_SCHEMAS,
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
    if not isinstance(payload, dict):
        log("[ERROR] the model did not return a JSON object")
        return 2

    prefix = clean_prefix(payload.get("prefix"))
    print(f"PREFIX={prefix}")
    if not prefix:
        log(f"[WARN] no Fandom prefix found for {args.series!r}")
        return 2
    log(f"[ OK] prefix: {prefix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
