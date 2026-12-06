"""wikitext.py — Fandom wikitext fetch/parse for batch preparation.

Fetches infobox wikitext from a Fandom wiki, parses the issue fields
(story title, synopsis, credits, date, event, appearing), and renders a
self-contained cheat sheet for the issue researcher.
"""

import concurrent.futures as cf
import json
import os
import re
import time
import urllib.parse
import urllib.request

from scripts.cli.progress import log

FANDOM_API = "https://dc.fandom.com/api.php"
UA = "comic-flow-ai/1.0"

_FIELD_RE = re.compile(
    r"^\|\s*([A-Za-z0-9_]+)\s*=(.*?)(?=^\|\s*[A-Za-z0-9_]+\s*=|^\}\}|\Z)",
    re.M | re.S,
)
_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
_SECTION_NON_CHAR = re.compile(
    r"location|item|vehicle|race|species|object|weapon|organi[sz]ation", re.I
)


def _strip_markup(text: str) -> str:
    """Strip wiki markup from a field value."""
    text = re.sub(r"<ref[^>]*?/>|<ref[^>]*?>.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for _ in range(4):
        new = re.sub(r"\{\{[^{}]*\}\}", "", text)
        if new == text:
            break
        text = new
    text = _LINK_RE.sub(lambda m: (m.group(2) or m.group(1)).strip(), text)
    text = re.sub(r"<br\s*/?>", ", ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"'{2,5}", "", text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def _base_name(target: str) -> str:
    """'Richard Grayson (New Earth)' -> 'Richard Grayson'."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", target).strip()


def _parse_appearing(raw: str) -> dict:
    """Appearing1 -> {section: [(link target base, shown text), ...]}."""
    sections: dict = {}
    current = "Characters"
    for line in raw.splitlines():
        flat = re.sub(r"</?(?:center|div|small)[^>]*>", "", line).strip()
        head = re.fullmatch(r"(?:'{2,3}(.+?)'{2,3}|<b>(.+?)</b>)\s*:?", flat)
        if head:
            current = (head.group(1) or head.group(2)).strip(" :")
            continue
        for m in _LINK_RE.finditer(line):
            target = m.group(1).strip()
            if target.lower().startswith(("file:", "category:", "image:")):
                continue
            shown = (m.group(2) or "").strip()
            entry = (_base_name(target), shown)
            if entry not in sections.setdefault(current, []):
                sections[current].append(entry)
    return {k: v for k, v in sections.items() if v}


def parse_issue(wikitext: str) -> dict:
    """Parse a Fandom infobox wikitext into structured issue fields."""
    fields = {}
    for key, value in _FIELD_RE.findall(wikitext or ""):
        fields.setdefault(key, value)
    return {
        "story_title": _strip_markup(fields.get("StoryTitle1", "")),
        "synopsis": _strip_markup(fields.get("Synopsis1", "")),
        "credits": {
            role: _strip_markup(fields.get(f"{role}1_1", ""))
            for role in ("Writer", "Penciler", "Inker", "Colorist", "Letterer", "Editor")
        },
        "date": {k.lower(): _strip_markup(fields.get(k, "")) for k in ("Year", "Month", "Day")},
        "event": _strip_markup(fields.get("Event", "")),
        "appearing": _parse_appearing(fields.get("Appearing1", "")),
        "has_template": bool(fields),
    }


def render_cheatsheet(label: str, page: str, parsed: dict | None, error: str = "") -> str:
    """Render a human-readable cheat sheet from parsed wikitext."""
    out = [f"# {label} — wikitext `{page}`"]
    if parsed is None or not parsed.get("has_template"):
        out.append(f"WIKITEXT: NOT USABLE ({error or 'no infobox fields found'}) — use websearch for this issue.")
        return "\n".join(out) + "\n"
    syn = parsed["synopsis"]
    out.append(f"StoryTitle1: {parsed['story_title'] or 'EMPTY'}")
    out.append(f"Synopsis1: {'present ({len(syn)} chars) — full text at the end' if syn else 'EMPTY'}")
    d = parsed["date"]
    out.append(f"Cover date: Year={d['year'] or '?'} Month={d['month'] or '?'} Day={d['day'] or '?'}")
    out.append(f"Event: {parsed['event'] or '(none)'}")
    for role, value in parsed["credits"].items():
        out.append(f"{role}: {value or '(empty)'}")
    out.append("Appearing1 — `link target` (shown as):")
    chars, other = [], []
    for section, entries in parsed["appearing"].items():
        line = "; ".join(f"{n} (as {s})" if s and s != n else n for n, s in entries)
        (other if _SECTION_NON_CHAR.search(section) else chars).append(f"  [{section}] {line}")
    out.extend(chars or ["  (none parsed)"])
    if other:
        out.append("  -- not characters (locations/items/…; usable as tags only) --")
        out.extend(other)
    if syn:
        out += ["", "## Synopsis1 (full text, English — translate, do not invent)", syn]
    return "\n".join(out) + "\n"


def fetch_wikitext(title: str) -> tuple:
    """(wikitext, error). API only — direct HTML is 403."""
    params = {
        "action": "query", "prop": "revisions", "rvprop": "content",
        "rvslots": "main", "format": "json", "formatversion": "2",
        "redirects": "1", "titles": title,
    }
    url = f"{FANDOM_API}?{urllib.parse.urlencode(params)}"
    last = ""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.load(resp)
            page = data["query"]["pages"][0]
            if page.get("missing"):
                return None, "page missing"
            return page["revisions"][0]["slots"]["main"]["content"], ""
        except Exception as exc:
            last = f"{type(exc).__name__}: {exc}"
            time.sleep(1.5 * (attempt + 1))
    return None, last


def issue_number(filename: str) -> str:
    """Extract the issue number from a raw filename (e.g. '#7' or '#7.5')."""
    m = re.search(r"#\s*(\d+(?:\.\d+)?)", os.path.basename(filename))
    return m.group(1) if m else ""


def _page_number(num: str) -> str:
    return str(int(num)) if num.isdigit() else num


def wikitext_job(prefix: str, number: str, overrides: dict, out_dir: str, label: str) -> dict:
    """Fetch + parse one issue's wikitext; write the cheat sheet to out_dir."""
    page = overrides.get(number) or overrides.get(_page_number(number)) or f"{prefix}{_page_number(number)}"
    text, err = fetch_wikitext(page)
    parsed = parse_issue(text) if text else None
    sheet = render_cheatsheet(label, page, parsed, err)
    os.makedirs(out_dir, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", number or "x")
    path = os.path.join(out_dir, f"wiki_{safe}.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(sheet)
    ok = bool(parsed and parsed.get("has_template"))
    return {"page": page, "path": path, "ok": ok, "error": err}


def _parse_overrides(items: list) -> dict:
    """--wiki-title N=Title overrides -> {N: Title}."""
    out = {}
    for item in items or []:
        k, _, v = item.partition("=")
        if k and v:
            out[k.strip()] = v.strip()
    return out


def _parse_collection(items: list) -> dict:
    """--collection 'IDX=Prefix_ N1 N2 …' -> {idx: (prefix, [numbers])}."""
    out = {}
    for item in items or []:
        idx, _, rest = item.partition("=")
        parts = rest.split()
        if not idx.isdigit() or len(parts) < 2:
            raise ValueError(
                f"--collection quer 'IDX=Prefix_ N1 N2 …' (recebido: {item!r})"
            )
        out[int(idx)] = (parts[0], parts[1:])
    return out


def collection_sheet(prefix: str, numbers: list, overrides: dict, out_dir: str, label: str) -> dict:
    """One combined cheat sheet for a collected edition (TPB/Omnibus).

    Fetches every collected issue and concatenates its per-issue sheet into a
    single file, so @issue-researcher reads one document instead of N.
    """
    os.makedirs(out_dir, exist_ok=True)
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(wikitext_job, prefix, n, overrides, out_dir, f"#{n}") for n in numbers]
        results = [f.result() for f in futs]
    sections, matched, errors = [], 0, []
    for n, r in zip(numbers, results):
        with open(r["path"], encoding="utf-8") as fh:
            sections.append(fh.read())
        matched += bool(r["ok"])
        if r["error"]:
            errors.append(f"#{n}: {r['error']}")
    path = os.path.join(out_dir, f"coleta_{label}.txt")
    head = f"# Coleta — {prefix} ({matched}/{len(numbers)} issues com template)\n"
    if errors:
        head += "\n".join(f"WARN {e}" for e in errors) + "\n"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head + "\n\n" + "\n\n".join(sections))
    return {
        "page": f"{prefix}[{len(numbers)}]",
        "path": path,
        "ok": matched > 0,
        "error": "" if matched else f"{len(numbers)} páginas buscadas, nenhuma com template",
    }


def cmd_wikitext(args) -> int:
    log(f"[-->] wikitext: {len(args.numbers)} issue(s) · prefix={args.prefix}")
    out_dir = args.out or os.path.join("/tmp/comic-flow-ai/lotes", "wikitext-" + time.strftime("%H%M%S"))
    overrides = _parse_overrides(args.title)
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        futs = {n: pool.submit(wikitext_job, args.prefix, n, overrides, out_dir, f"#{n}") for n in args.numbers}
        for n, fut in futs.items():
            r = fut.result()
            log(f"{'OK  ' if r['ok'] else 'FAIL'} #{n} {r['page']} -> {r['path']} {r['error']}")
    return 0
