"""
wiki_prefix.py — find the Fandom page prefix for ONE series.

`prepare_batch.sh` fetches the issue wikitext from pages named `<prefix><number>`.
This script queries the dc.fandom.com search API deterministically and derives
the prefix from real issue page titles (e.g. `Batman Vol 1 1` → `Batman_Vol_1_`).
No LLM is needed.

Usage:
    python3 scripts/wiki_prefix.py "<series>" [--number N]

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
from scripts import web  # noqa: E402

PREFIX_RE = re.compile(r"^[A-Za-z0-9_()'.:/-]{2,}$")
ISSUE_TOKEN_RE = re.compile(r"^#?(\d+(?:\.\d+)?)([A-Za-z]?)$")
NON_ISSUE_HINTS = re.compile(
    r"\b(collected|omnibus|tpb|hardcover|trade paperback|tv series|film|"
    r"video game|disambiguation|category|template|file)\b", re.I)


def clean_prefix(value: object) -> str:
    """Normalise a prefix; returns "" when the value is not a usable prefix."""
    text = str(value or "").strip().replace(" ", "_")
    if not text or not PREFIX_RE.match(text):
        return ""
    if not text.endswith("_"):
        text += "_"
    return text


def prefix_from_title(title: str) -> tuple[str, str]:
    """Derive (prefix, issue_number) from a Fandom issue page title.

    `Batman/Superman Vol 2 20` → `("Batman/Superman_Vol_2_", "20")`.
    Returns ("", "") when the title does not look like an issue page.
    """
    raw = str(title or "").strip()
    if not raw or NON_ISSUE_HINTS.search(raw):
        return "", ""
    parts = raw.split()
    if len(parts) < 2:
        return "", ""
    token = parts[-1]
    match = ISSUE_TOKEN_RE.match(token)
    if not match:
        return "", ""
    # A series page (`Batman/Superman Vol 2`) ends in a volume number, not an issue.
    if len(parts) >= 3 and parts[-2].rstrip(".").lower() in ("vol", "volume"):
        return "", ""
    prefix = clean_prefix(" ".join(parts[:-1]))
    if not prefix:
        return "", ""
    return prefix, match.group(1)


def candidate_prefixes(series: str, number: str = "",
                       search_fn=None) -> dict[str, int]:
    """Search Fandom for issue pages and score candidate prefixes."""
    search = search_fn or web.fandom_search
    queries = [series, f"{series} 1"]
    if number:
        queries.insert(0, f"{series} {number}")
    queries.append(f"{series} Vol 1 1")
    scores: dict[str, int] = {}
    total = max(1, len(queries))
    for index, query in enumerate(queries):
        if not query.strip():
            continue
        for rank, hit in enumerate(search(query, 12), 1):
            title = hit.get("title") if isinstance(hit, dict) else str(hit)
            prefix, issue = prefix_from_title(title)
            if not prefix:
                continue
            score = (total - index) * 10 + max(0, 10 - min(rank, 10))
            if " Vol " in f" {title} ":
                score += 2
            if number and issue == number:
                score += 6
            scores[prefix] = scores.get(prefix, 0) + score
    return scores


def find_prefix(series: str, number: str = "", search_fn=None) -> str:
    scores = candidate_prefixes(series, number=number, search_fn=search_fn)
    if not scores:
        return ""
    return max(scores.items(), key=lambda item: (item[1], -list(scores).index(item[0])))[0]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Find the Fandom prefix for a series.")
    parser.add_argument("series")
    parser.add_argument("--number", default="", help="issue number hint")
    parser.add_argument("--model", default="", help="ignored (kept for compatibility)")
    args = parser.parse_args(argv)

    log(f"[-->] looking for the Fandom prefix of {args.series!r} "
        f"(number={args.number or '-'})")
    try:
        prefix = find_prefix(args.series, number=args.number)
    except Exception as exc:  # noqa: BLE001 — a failed search is a "not found"
        log(f"[WARN] prefix search failed for {args.series!r}: {exc}")
        prefix = ""
    print(f"PREFIX={prefix}")
    if not prefix:
        log(f"[WARN] no Fandom prefix found for {args.series!r}")
        return 2
    log(f"[ OK] prefix: {prefix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
