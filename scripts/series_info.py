"""
series_info.py — research ONE series' stable fields deterministically.

Resolves the Fandom page prefix for a series, fetches the volume wikitext
via `scripts.batch.fetch_wikitext`, parses `StartYear`/`EndYear`/`Type`/`Featured`
from the Fandom Volume template, maps them to `status`/`volume`/`year_end`, and
caches the result as `series_info`. No LLM is used — every step is deterministic
web lookups plus local parsing.

Usage:
    python3 scripts/series_info.py "<series>" [--language <bcp47>] [--volume N]

Exit codes: 0 cached · 1 usage · 2 research or validation failed.
Stdout: the validated series_info JSON object (English keys).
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
from scripts import web, wiki_prefix  # noqa: E402
from scripts.batch import fetch_wikitext  # noqa: E402

STABLE_KEYS = ("nucleus", "character", "series", "publisher", "status",
               "volume", "year_end")

VALID_STATUS = ("Continuing", "Ended")

# Volume template field names (Fandom "Comic book series" template).
VOLUME_FIELD_RE = re.compile(
    r"^\|\s*(StartYear|EndYear|StartMonth|EndMonth|Type|Featured|Publisher)\s*="
    r"(.*?)(?=^\|\s*(StartYear|EndYear|StartMonth|EndMonth|Type|Featured|Publisher)\s*=|^\}\}|\Z)",
    re.M | re.S,
)

VOLUME_SUFFIX_RE = re.compile(r"_Vol_(\d+)_?$")


def clean_series_name(prefix: str) -> tuple[str, str | None]:
    """Derive (series_name, volume_number) from a Fandom prefix.

    `Batman/Superman_Vol_2_` → ("Batman/Superman", "2").
    `Batman_Vol_1_` → ("Batman", "1").
    `Batman_` → ("Batman", None).
    """
    text = prefix.rstrip("_")
    match = VOLUME_SUFFIX_RE.search(text)
    if match:
        volume = match.group(1)
        series_name = text[: match.start()].replace("_", " ").replace("/", " ")
        # Strip a trailing " Vol N" left over when the suffix match didn't cover it.
        series_name = re.sub(r"\s+Vol\s+\d+$", "", series_name).strip()
        return series_name, volume
    series_name = text.replace("_", " ").replace("/", " ").strip()
    return series_name, None


def parse_volume_template(wikitext: str) -> dict[str, str]:
    """Extract StartYear/EndYear/Type/Featured/Publisher from a Volume template.

    Parses line by line: each `| Field = Value` line contributes its value.
    Values are stripped of surrounding whitespace.
    """
    fields: dict[str, str] = {}
    known = ("StartYear", "EndYear", "StartMonth", "EndMonth", "Type",
             "Featured", "Publisher")
    for line in (wikitext or "").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        m = re.match(r"^\|\s*(" + "|".join(known) + r")\s*=(.*)$", line)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        fields[key] = value
    return fields


def map_status(template_type: str) -> str:
    """Map Fandom `Type` to Continuing / Ended."""
    text = (template_type or "").strip().lower()
    if "ended" in text or "limited" in text or "miniseries" in text:
        return "Ended"
    if "ongoing" in text or "continuing" in text:
        return "Continuing"
    return "Continuing"


def validate(payload: dict) -> list[str]:
    problems: list[str] = []
    if not isinstance(payload, dict):
        return ["answer is not a JSON object"]
    series = str(payload.get("series") or "").strip()
    if not series:
        problems.append("series is empty")
    volume = str(payload.get("volume") or "").strip()
    if not re.fullmatch(r"\d{4}", volume):
        problems.append(f"volume must be a 4-digit year (got {volume!r})")
    status = str(payload.get("status") or "").strip()
    if status not in VALID_STATUS:
        problems.append(f"status must be Continuing or Ended (got {status!r})")
    year_end = str(payload.get("year_end") or "").strip()
    if status == "Ended" and not re.fullmatch(r"\d{4}", year_end):
        problems.append("year_end must be a 4-digit year when status is Ended")
    if status == "Continuing" and year_end:
        problems.append(
            f"year_end is filled ({year_end}) but status is 'Continuing'"
        )
    if year_end and volume and year_end.isdigit() and volume.isdigit() and int(year_end) < int(volume):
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


def resolve_series(series: str) -> tuple[str, str | None, str]:
    """Resolve (series_name, volume_number, prefix) for a raw series name.

    Tries the Fandom prefix search directly; when that fails, falls back to a
    web search to map a garbled/abbreviated filename name to the canonical
    series name, then retries the prefix search.

    The returned volume hint is intentionally None: the real volume (start
    year) always comes from the Volume template's StartYear, never from the
    prefix's trailing number (which is a volume sequence, not a year).
    """
    series_folded = series.strip().casefold()
    matches: list[tuple[int, str, str]] = []
    for prefix in _candidate_prefixes(series):
        name, _vol = clean_series_name(prefix)
        # Only accept a prefix whose series name is a prefix of the searched
        # name. E.g. searched "Batman Beyond Special", found "Batman Beyond"
        # → accept. But the more specific "Batman Beyond" must beat "Batman",
        # so collect every match and keep the longest series name.
        if name and series_folded.startswith(name.casefold()):
            matches.append((len(name), name, prefix))
        else:
            log(f"[WARN] prefix {prefix!r} yields series {name!r}, not {series!r} — skipping")
    if matches:
        matches.sort(key=lambda item: item[0], reverse=True)
        _length, name, prefix = matches[0]
        log(f"[ OK] resolved {series!r} → {name!r} (prefix={prefix})")
        return name, None, prefix

    # Direct Fandom search failed: try a web search for the canonical name.
    log(f"[-->] Fandom prefix not found for {series!r} — trying web search")
    best: tuple[int, str, str] | None = None
    for query in (f"{series} DC comics fandom", f"{series} site:dc.fandom.com"):
        results = web.search(query, limit=5)
        for hit in results:
            title = hit.get("title", "")
            for m in re.finditer(
                r"\b(Batman Beyond|Batman/Superman|Batman|Superman|Wonder Woman"
                r"|Justice League|Action Comics|Detective Comics|Green Lantern"
                r"|Flash)\b",
                title, flags=re.I,
            ):
                canonical = m.group(1)
                for prefix in _candidate_prefixes(canonical):
                    name, _vol = clean_series_name(prefix)
                    if name and canonical.casefold().startswith(name.casefold()):
                        if best is None or len(name) > best[0]:
                            best = (len(name), name, prefix)
    if best is not None:
        _length, name, prefix = best
        log(f"[ OK] resolved {series!r} → {name!r} (prefix={prefix})")
        return name, None, prefix

    return "", None, ""


def _candidate_prefixes(series: str) -> list[str]:
    """Return distinct candidate prefixes for a series, best first."""
    seen: set[str] = set()
    out: list[str] = []
    prefix = wiki_prefix.find_prefix(series)
    if prefix and prefix not in seen:
        seen.add(prefix)
        out.append(prefix)
    # Also try with an explicit volume hint.
    for hint in ("1", ""):
        p = wiki_prefix.find_prefix(series, number=hint)
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def fetch_volume_wikitext(series_name: str, volume: str | None) -> tuple[str | None, str]:
    """Fetch the Fandom volume page wikitext.

    Tries `<series> Vol <volume>` first, then `<series> Vol 1`, then `<series>`,
    then a search-based fallback. Returns (wikitext, error).
    """
    candidates: list[str] = []
    if volume:
        candidates.append(f"{series_name} Vol {volume}")
    # Most DC series have a Vol 1; try it before the bare series name (which
    # is often a disambiguation page).
    candidates.append(f"{series_name} Vol 1")
    candidates.append(series_name)

    last_error = ""
    for title in candidates:
        text, err = fetch_wikitext(title)
        if text:
            return text, ""
        last_error = err or "page missing"

    # Search-based fallback: look for a volume page.
    for query in (f"{series_name} Vol 1" if not volume else f"{series_name} Vol {volume}",
                  f"{series_name} fandom volume"):
        hits = web.fandom_search(query, limit=10)
        for hit in hits:
            title = hit.get("title", "")
            if re.search(r"\bVol\s+\d+\b", title, flags=re.I) or title == series_name:
                text, err = fetch_wikitext(title)
                if text:
                    return text, ""
                last_error = err or "page missing"

    return None, last_error or "volume page not found"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Research one series' stable fields.")
    parser.add_argument("series")
    parser.add_argument("--language", default="")
    parser.add_argument("--volume", default="", help="volume number hint")
    args = parser.parse_args(argv)

    try:
        import config
        language = args.language or getattr(config, "LIBRARY_LANGUAGE", "") or "en-US"
    except Exception:  # noqa: BLE001
        language = args.language or "en-US"

    log(f"[-->] researching series_info for {args.series!r} ({language})")

    # Check cache first.
    cached = _cache_get(args.series)
    if cached is not None:
        log(f"[-->] series_info cached for {args.series!r}")
        print(json.dumps(cached, ensure_ascii=False))
        return 0

    series_name, volume_hint, prefix = resolve_series(args.series)
    if not series_name:
        log(f"[ERROR] could not resolve Fandom series for {args.series!r}")
        return 2
    log(f"[ OK] series: {series_name!r} (volume hint={volume_hint or '-'})")

    volume = args.volume or volume_hint or ""
    wikitext, err = fetch_volume_wikitext(series_name, volume or None)
    if not wikitext:
        log(f"[ERROR] could not fetch volume wikitext: {err}")
        return 2

    fields = parse_volume_template(wikitext)
    start_year = fields.get("StartYear", "").strip()
    end_year = fields.get("EndYear", "").strip()
    template_type = fields.get("Type", "").strip()

    if not volume and start_year:
        volume = start_year
    if not volume:
        log(f"[ERROR] could not determine volume (start year) for {series_name!r}")
        return 2

    status = map_status(template_type)
    year_end = end_year if status == "Ended" else ""

    payload = {
        "nucleus": None,
        "character": None,
        "series": series_name,
        "publisher": fields.get("Publisher", "") or "",
        "status": status,
        "volume": volume,
        "year_end": year_end,
    }

    problems = validate(payload)
    if problems:
        for problem in problems:
            log(f"[ERROR] series_info: {problem}")
        return 2

    code, out = cache(args.series, payload)
    log(out or "[ OK] series_info cached")
    if code != 0:
        return 2
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _cache_get(series: str) -> dict | None:
    """Read cached series_info from the research cache CLI."""
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "research_cache.sh"),
         "get", series, "series_info"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").strip()
    if not out or out == "NAO_ENCONTRADO":
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
