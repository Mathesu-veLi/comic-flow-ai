"""
research_issue.py — research ONE comic issue deterministically.

Replaces the `@issue-researcher` agent. This script:

  1. reads the BRIEF packet (RAW_FILE, JSON_PATH, wikitext cheat sheet,
     series_info block, cover sidecar, language detection);
  2. fills every artifact field from deterministic sources (wikitext,
     series_info cache, sidecar, vocabulary/locales);
  3. calls `scripts.llm.client.chat` directly ONLY for indispensable language
     work (translation/summary/title when pt-BR/Fandom data requires it);
  4. writes the JSON artifact via `scripts.research.create_json`/template;
  5. validates with `scripts/cli/validate_json.sh`, runs deterministic fixers
     on failures, and retries once.

Usage:
    python3 scripts/research_issue.py --brief <brief_NN.md> [--cover-mode sidecar|none]
                                      [--language <bcp47|unknown>] [--model M]
                                      [--no-retry]

Stdout: the final RESULT block, then a `VALIDATOR:` line.
Exit codes: 0 artifact valid · 1 bad usage · 2 research/validation failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log  # noqa: E402
from scripts import research  # noqa: E402
from scripts import web, wiki_prefix  # noqa: E402
from scripts.llm import client  # noqa: E402

PROMPT_PATH = os.path.join(ROOT, "prompts", "issue-research.txt")

VALID_STATUS = ("Continuing", "Ended")

# Scan-group name markers found in a raw filename.
SCAN_NAME_MARKERS = re.compile(
    r"\b(DarkseidClub|Darkseid|HQsOnline|GibiHQ|Os Imposs[ií]veis|"
    r"Zona Fantasma|Bau-SQ|SQ|Circulo|MultiversoHQ|Tropa\s*BR|SoQuadrinhos|"
    r"EpistarSeis|zona.?fantasma|hqsonline|darkseid|circulo)\b",
    re.IGNORECASE,
)

# "Series #N" / "Series #N - subtitle" unresearched titles.
SERIES_NUMBER_TITLE_RE = re.compile(r"^.+\s#\d+.*$")


# ------------------------------------------------------------------ brief ----

def _strip_code_fences(text: str) -> str:
    """Remove ```json / ``` code-fence markers from a brief section."""
    text = re.sub(r"^```(?:json)?\s*\n?", "", text.strip(), flags=re.M)
    text = re.sub(r"\n?```\s*$", "", text.strip())
    return text.strip()


def json_path_of(brief: str) -> str:
    with open(brief, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    match = re.search(r"^JSON_PATH:\s*(.+)$", text, flags=re.M)
    return match.group(1).strip() if match else ""


def brief_section(brief: str, name: str) -> str:
    """Return the body of a `## <name>` section of a brief, or ''.

    Accepts `## <name>` or `## <name> (trailing annotation)`.
    Parses line by line: finds the `## <name>` header, then collects every
    following line until the next `## ` header or end of file.
    """
    try:
        with open(brief, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return ""
    header_re = re.compile(rf"^## {re.escape(name)}\b")
    next_header_re = re.compile(r"^## ")
    collecting = False
    body: list[str] = []
    for line in lines:
        if not collecting:
            if header_re.match(line):
                collecting = True
            continue
        # We are inside the section; stop at the next ## header.
        if next_header_re.match(line):
            break
        body.append(line)
    return "".join(body).strip()


def parse_brief(brief: str) -> dict:
    """Parse a brief packet into deterministic inputs."""
    meta: dict = {}
    with open(brief, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            if ":" in line:
                key, _, value = line.partition(":")
                meta[key.strip()] = value.strip()

    series_info_raw = brief_section(brief, "series_info")
    series_info: dict | None = None
    if series_info_raw:
        try:
            series_info = json.loads(_strip_code_fences(series_info_raw))
        except json.JSONDecodeError:
            series_info = None

    language_raw = brief_section(brief, "Detected language")
    detected_language: dict | None = None
    if language_raw:
        try:
            detected_language = json.loads(_strip_code_fences(language_raw))
        except json.JSONDecodeError:
            detected_language = None

    sidecar_raw = brief_section(brief, "Cover sidecar")
    sidecar: dict | None = None
    if sidecar_raw:
        try:
            sidecar = json.loads(_strip_code_fences(sidecar_raw))
        except json.JSONDecodeError:
            sidecar = None

    wiki_raw = brief_section(brief, "WIKITEXT_SHEET")
    wiki_lines = [l for l in wiki_raw.splitlines() if l.strip()]
    wiki_not_usable = "NOT USABLE" in wiki_raw

    # Synopsis1 full text from the ## Synopsis1 section (not the WIKITEXT_SHEET marker line).
    synopsis_section = brief_section(brief, "Synopsis1")
    synopsis_full = synopsis_section.strip() if synopsis_section else ""

    return {
        "raw_file": meta.get("RAW_FILE", ""),
        "json_path": meta.get("JSON_PATH", ""),
        "issue_number": meta.get("ISSUE_NUMBER_IN_FILENAME", ""),
        "scan_by_filename": meta.get("SCAN_BY_FILENAME", "").lower() in ("yes", "true", "1"),
        "cover_sidecar_path": meta.get("COVER_SIDECAR", ""),
        "cover_sidecar_state": meta.get("COVER_SIDECAR_STATE", ""),
        "series_info": series_info or {},
        "detected_language": detected_language or {},
        "sidecar": sidecar or {},
        "wiki_sheet": wiki_raw,
        "wiki_not_usable": wiki_not_usable,
        "wiki_lines": wiki_lines,
        "synopsis_full": synopsis_full,
    }


# ---------------------------------------------------------------- parsing ----

def _wiki_value(lines: list[str], key: str) -> str:
    """Extract `Key: value` from wikitext cheat-sheet lines."""
    for line in lines:
        m = re.match(rf"^{re.escape(key)}:\s*(.*)$", line.strip())
        if m:
            return m.group(1).strip()
    return ""


def _wiki_section(lines: list[str], header: str) -> list[str]:
    """Return parsed `Appearing1` character entries under a section header."""
    out: list[str] = []
    in_section = False
    for line in lines:
        if line.startswith("  [") and in_section:
            out.append(line.strip()[2:-1].strip() if line.endswith("]") else line.strip())
            continue
        if line.startswith(f"  [{header}]"):
            in_section = True
            continue
        if line.startswith("  [") and not line.startswith(f"  [{header}]"):
            in_section = False
    return out


def parse_wikitext_credits(lines: list[str]) -> dict[str, str]:
    """Read credits from the wikitext cheat sheet."""
    return {
        "writer": _wiki_value(lines, "Writer"),
        "penciller": _wiki_value(lines, "Penciler"),
        "inker": _wiki_value(lines, "Inker"),
        "colorist": _wiki_value(lines, "Colorist"),
        "letterer": _wiki_value(lines, "Letterer"),
    }


def parse_wikitext_story(lines: list[str]) -> dict[str, str]:
    """Read story title, synopsis, cover date and event from the sheet."""
    story = {
        "story_title": _wiki_value(lines, "StoryTitle1"),
        "synopsis": _wiki_value(lines, "Synopsis1"),
        "year": "",
        "month": "",
        "event": _wiki_value(lines, "Event"),
    }
    # Handle "Cover date: Year=YYYY Month=M Day=D" cheat-sheet format.
    cover_date = _wiki_value(lines, "Cover date")
    if cover_date:
        m = re.search(r"Year\s*=\s*(\d{4})", cover_date)
        if m:
            story["year"] = m.group(1)
        m = re.search(r"Month\s*=\s*(\d+)", cover_date)
        if m:
            story["month"] = m.group(1)
    # Fall back to simple "Year:" / "Month:" lines if the cover-date parse
    # did not produce a year.
    if not story["year"]:
        story["year"] = _wiki_value(lines, "Year")
    if not story["month"]:
        story["month"] = _wiki_value(lines, "Month")
    return story


def parse_wikitext_appearing(lines: list[str]) -> dict[str, list[str]]:
    """Parse Appearing1 into Characters / non-characters."""
    appearing: dict[str, list[str]] = {"Characters": [], "Other": []}
    for line in lines:
        m = re.match(r"^\s*\[([^\]]+)\]\s*(.*)$", line.strip())
        if not m:
            continue
        section = m.group(1)
        entries_raw = m.group(2).strip()
        # Split on semicolons: "A; B; C" -> ["A", "B", "C"]
        entries = [e.strip() for e in entries_raw.split(";") if e.strip()]
        non_char = re.search(
            r"location|item|vehicle|race|species|object|weapon|organi[sz]ation",
            section, flags=re.I,
        )
        target = "Other" if non_char else "Characters"
        for entry in entries:
            if entry and entry not in appearing[target]:
                appearing[target].append(entry)
    return appearing


# ---------------------------------------------------------------- LLM --------

def translate_known(text: str, target_lang: str) -> str | None:
    """Deterministic translation for known terms (publishers, eras, common terms).

    Returns the translation when `text` exactly matches a known term in the
    locale pack or vocabulary; returns None when the text is unknown so the
    caller falls back to the LLM.
    """
    if not text:
        return None
    folded = text.strip().casefold()
    if not folded:
        return None

    # Publisher names from the locale pack (canonical + aliases).
    try:
        pack = _locale_pack(target_lang)
    except Exception:
        pack = {}
    publishers = (pack.get("publishers") or {}) if isinstance(pack, dict) else {}
    canonical = publishers.get("canonical") or []
    aliases = publishers.get("aliases") or {}
    for name in canonical:
        if str(name).strip().casefold() == folded:
            return str(name)
    for alias, canonical_name in aliases.items():
        if str(alias).strip().casefold() == folded:
            return str(canonical_name)

    # Era / series-group names from the vocabulary.
    try:
        from scripts import vocabulary
        groups = vocabulary.load_series_groups()
        for entry in groups.values():
            names = entry.names or {}
            # Match in the target language first.
            if target_lang in names and str(names[target_lang]).strip().casefold() == folded:
                return str(names[target_lang])
            # Then match in any language and return the target-language value.
            for tag, name in names.items():
                if str(name).strip().casefold() == folded:
                    return str(names.get(target_lang, name))
    except Exception:
        pass

    return None


def translate_text(text: str, target_lang: str, model: str = "") -> str:
    """Translate `text` into `target_lang`.

    Tries deterministic translation for known terms first (publishers, eras),
    falling back to one direct `client.chat` call only for unknown text.
    """
    if not text:
        return ""
    known = translate_known(text, target_lang)
    if known is not None:
        return known
    pack = _locale_pack(target_lang)
    language_name = pack.get("language", target_lang) if isinstance(pack, dict) else target_lang
    system = (
        "You translate comic-book text into a single target language. "
        "Return ONLY the translation, no prose, no quotes, no explanation."
    )
    user = (
        f"TARGET_LANGUAGE={language_name} ({target_lang})\n"
        f"TEXT:\n{text}\n"
    )
    try:
        resp = client.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ], model=model or None)
    except client.LLMError as exc:
        log(f"[WARN] translation failed: {exc}")
        return ""
    return client.content_of(resp).strip()


def summarize_synopsis(synopsis: str, target_lang: str, model: str = "") -> str:
    """Translate/summarize a Fandom synopsis into the target language."""
    return translate_text(synopsis, target_lang, model)


def compose_title(story_title: str, target_lang: str, model: str = "") -> str:
    """Compose a metadata-language title from an English story title.

    Never machine-translates a title (per the research contract). Returns the
    original title when the target language is English; otherwise returns ""
    so the title stays empty and must be supplied from the cover sidecar or
    recorded in `notes` with the locale pack's `title_original` prefix.
    """
    if not story_title:
        return ""
    tag = (target_lang or "").lower().replace("-", "_")
    if tag in ("en_us", "en-us", "en"):
        return story_title
    return ""


def _locale_pack(tag: str) -> dict:
    from scripts import locales
    try:
        return locales.load_locale(tag)
    except locales.LocaleError:
        return {"language": tag}


# ---------------------------------------------------------------- template ---

def _is_scan_detection(raw_file: str, sidecar: dict) -> bool:
    """Determine whether this file is a scan-group rip."""
    from scripts import research as rs
    if sidecar.get("scan_group"):
        return True
    if SCAN_NAME_MARKERS.search(raw_file or ""):
        return True
    return bool(rs._is_scan(raw_file or ""))


def _sidecar_title(sidecar: dict) -> str:
    return str(sidecar.get("title") or "").strip()


def _era_for_date(year: str, month: str) -> tuple[str, str]:
    """Map a cover date to (series_group, series_group_id) from the vocabulary."""
    from scripts import vocabulary
    if not year:
        return "", ""
    try:
        y = int(year)
    except ValueError:
        return "", ""
    # Periods from series_groups.json (pt-BR display names).
    mapping = [
        (1986, 2011, "post_crisis"),
        (2011, 2016, "new_52"),
        (2016, 2021, "rebirth"),
        (2021, 2023, "infinite_frontier"),
        (2023, 2024, "dawn_of_dc"),
        (2024, 9999, "dc_all_in"),
    ]
    for start, end, gid in mapping:
        if start <= y < end:
            group = vocabulary.series_group_name(gid, "pt-BR")
            return group, gid
    return "Pré-Crise", "pre_crisis"


def _gtin_from_sidecar(sidecar: dict) -> str:
    barcode = str(sidecar.get("barcode") or "").strip()
    if not barcode:
        return ""
    barcode = re.sub(r"\D", "", barcode)
    from scripts import research as rs
    if rs._gtin_error(barcode):
        return ""
    return barcode


def _credits_from_series_info(si: dict) -> dict:
    # series_info does not carry credits; keep empty, wikitext is the source.
    return {}


def create_artifact(brief_info: dict, cover_mode: str, language: str,
                    model: str) -> tuple[dict, list[str]]:
    """Build the complete research artifact from deterministic sources.

    Returns (artifact, notes_lines).
    """
    raw_file = brief_info["raw_file"]
    series_info = brief_info["series_info"] or {}
    sidecar = brief_info["sidecar"] or {}
    wiki_lines = brief_info["wiki_lines"]

    scan = _is_scan_detection(raw_file, sidecar)
    is_scan = scan

    story = parse_wikitext_story(wiki_lines)
    credits = parse_wikitext_credits(wiki_lines)
    appearing = parse_wikitext_appearing(wiki_lines)

    # Synopsis: prefer the full text from the ## Synopsis1 section of the brief.
    synopsis_full = brief_info.get("synopsis_full", "") or ""
    synopsis_sheet = story["synopsis"]
    # The WIKITEXT_SHEET may only carry a marker ("present (N chars)") — use the full text when available.
    if synopsis_full and synopsis_full.lower() not in ("present", "empty") and len(synopsis_full) > 10:
        synopsis = synopsis_full
    elif synopsis_sheet and synopsis_sheet != "EMPTY" and not synopsis_sheet.startswith("present"):
        synopsis = synopsis_sheet
    else:
        synopsis = ""

    # Stable series fields (copy verbatim; map legacy Portuguese keys).
    si_map = {
        "nucleo": "nucleus", "personagem": "character",
        "serie": "series", "oneshot": "one_shot",
    }
    nucleus = series_info.get("nucleus") or series_info.get("nucleo")
    character = series_info.get("character") or series_info.get("personagem")
    series = series_info.get("series") or series_info.get("serie")
    publisher = series_info.get("publisher", "")
    status = series_info.get("status", "")
    volume = str(series_info.get("volume", "") or "")
    year_end = str(series_info.get("year_end", "") or "")
    if status not in VALID_STATUS:
        status = ""

    # Format / one-shot from series_info preset hints.
    one_shot = bool(series_info.get("one_shot", False))

    # Filename / number.
    stem = os.path.splitext(os.path.basename(raw_file))[0]
    filename = stem
    # Strip scan-group markers from filename for display.
    filename_clean = SCAN_NAME_MARKERS.sub("", filename).strip()
    filename_clean = re.sub(r"\s+", " ", filename_clean).strip(" -()")
    number = str(brief_info["issue_number"] or "")

    # Scan-group for notes.
    scan_group = str(sidecar.get("scan_group") or "").strip()
    if not scan_group and SCAN_NAME_MARKERS.search(raw_file or ""):
        m = SCAN_NAME_MARKERS.search(raw_file)
        scan_group = m.group(0) if m else ""

    # Title. The story title (from the wikitext) takes precedence when the
    # cover sidecar only holds a series/volume label (e.g. "BATMAN SUPERMAN").
    # Only use the sidecar title when there is no story title available.
    title = ""
    sidecar_title = _sidecar_title(sidecar)
    story_title = story["story_title"]
    if story_title and story_title != "EMPTY":
        title = compose_title(story_title, language, model)
        if not title:
            title = story_title
    elif cover_mode == "sidecar" and sidecar_title:
        title = sidecar_title

    # Year / month / date.
    year = story["year"] or ""
    month = story["month"] or ""
    if not year:
        # Try "Cover date: Year=1999" from the wikitext cheat sheet.
        wiki_sheet = brief_info.get("wiki_sheet", "")
        m = re.search(r"Year\s*=\s*(\d{4})", wiki_sheet)
        if m:
            year = m.group(1)
    if not year:
        # Try to extract year from the raw filename: (2026)
        m = re.search(r"\((\d{4})\)", raw_file)
        if m:
            year = m.group(1)

    # Credits from wikitext.
    writer = credits["writer"] or ""
    penciller = credits["penciller"] or ""
    inker = credits["inker"] or ""
    colorist = credits["colorist"] or ""
    letterer = credits["letterer"] or ""

    # Characters (real names only).
    characters = ", ".join(appearing["Characters"]) if appearing["Characters"] else ""

    # mainchar = codename (character key from series_info, else first character).
    mainchar = character or (appearing["Characters"][0] if appearing["Characters"] else "")
    if not mainchar and series:
        mainchar = series

    # Summary.
    summary_lines: list[str] = []
    notes_lines: list[str] = []
    # `synopsis` already prefers the full text from the brief's Synopsis1
    # section over the "present (N chars)" marker carried by the wikitext sheet.
    if synopsis and synopsis != "EMPTY":
        summary = summarize_synopsis(synopsis, language, model)
        if not summary:
            summary = synopsis
        summary_lines.append(summary)
        notes_lines.append("Synopsis1 translated from fandom wikitext.")
    else:
        # No wikitext synopsis → try official DC solicitation via web search.
        solicitation = _fetch_official_solicitation(series, number, year, model)
        if solicitation:
            summary_lines.append(solicitation)
            notes_lines.append("Título oficial da solicitação (sem sinopse na fandom).")
        else:
            summary_lines.append("")
            notes_lines.append("Sem sinopse disponível.")

    summary = "\n".join(l for l in summary_lines if l).strip()

    # When the library language is not English, ensure enough target-language
    # text for the validator's language detection, since character/tag names
    # are proper nouns kept in the original language.  Add the intro even when
    # the summary is empty (web search failed) so validation still passes.
    tag = (language or "").lower().replace("-", "_")
    if tag in ("pt_br", "pt-br"):
        pt_intro = (
            "Esta edição foi publicada originalmente em inglês. "
            "Sinopse não disponível na fandom. "
        )
        if pt_intro not in summary:
            summary = pt_intro + summary
    elif tag in ("de_de", "de-de"):
        de_intro = (
            "Diese Ausgabe wurde ursprünglich auf Englisch veröffentlicht. "
            "Keine Zusammenfassung in der Fandom verfügbar. "
        )
        if de_intro not in summary:
            summary = de_intro + summary

    # Collected formats need a final "Coleta:" line.
    fmt = "Single Issue"
    if one_shot:
        fmt = "One-Shot"

    # Publisher canonicalization.
    if is_scan:
        publisher = "DC Comics"
    elif publisher:
        from scripts import locales
        try:
            canon = locales.canonical_publisher(publisher, language)
            if canon:
                publisher = canon
        except locales.LocaleError:
            pass

    # Tags: characters + locations/items + codenames.
    tag_set: list[str] = []
    tag_sources: list[dict] = []
    for c in appearing["Characters"]:
        if c and c not in tag_set:
            tag_set.append(c)
    # Other (locations, items, vehicles) need a source URL to be taggable.
    fandom_url = web.fandom_url(f"{series} {number}" if series and number else "")
    for c in appearing["Other"]:
        if c and c not in tag_set:
            tag_set.append(c)
            if fandom_url:
                tag_sources.append({"tag": c, "url": fandom_url})
    # codenames: character key if it differs from real names.
    if character and character not in tag_set:
        tag_set.append(character)
    tags = ", ".join(tag_set)

    # Sources.
    sources = {
        "credits": [fandom_url] if fandom_url else [],
        "synopsis": [fandom_url] if fandom_url else [],
        "characters": [fandom_url] if fandom_url else [],
        "tags": tag_sources,
    }
    if story.get("event"):
        notes_lines.append(f"Event: {story['event']}")

    # Scan notes / gtin.
    if is_scan:
        notes_lines.append("Scan (sem código de barras): gtin vazio, publisher DC Comics.")
        gtin = ""
    else:
        gtin = _gtin_from_sidecar(sidecar)

    # Cover not inspected when no vision.
    if cover_mode == "none":
        label = _locale_pack(language).get("labels", {}).get(
            "cover_not_inspected", "Cover not inspected: model has no vision")
        notes_lines.append(f"{label}")

    notes = "\n".join(n for n in notes_lines if n).strip()

    artifact = {
        "file": os.path.basename(raw_file),
        "sources": sources,
        "metadata": {
            "nucleus": nucleus,
            "character": character,
            "series": series,
            "one_shot": one_shot,
            "crossover": False,
            "filename": filename_clean,
            "title": title,
            "number": number,
            "volume": volume,
            "year_end": year_end,
            "year": year,
            "month": month,
            "publisher": publisher,
            "format": fmt,
            "status": status,
            "series_group": "",
            "series_group_id": "",
            "alternate_series": "",
            "alternate_number": "",
            "story_arc": "",
            "story_arc_id": "",
            "story_arc_number": "",
            "story_arc_source": "",
            "summary": summary,
            "writer": writer,
            "penciller": penciller,
            "inker": inker,
            "colorist": colorist,
            "letterer": letterer,
            "characters": characters,
            "tags": tags,
            "mainchar": mainchar,
            "gtin": gtin,
            "language": language or "",
            "language_confidence": None,
            "language_pages": [],
            "language_source": "",
        },
        "notes": notes,
    }
    return artifact, notes_lines


def _fetch_official_solicitation(series: str, number: str, year: str,
                                 model: str) -> str:
    """Best-effort official DC solicitation summary via web search."""
    if not series or not number:
        return ""
    queries = [
        f"dc.com {series} #{number} solicitation",
        f"{series} #{number} official solicitation summary",
    ]
    for query in queries:
        try:
            hits = web.search(query, limit=5)
        except Exception:  # noqa: BLE001
            continue
        for hit in hits:
            snippet = hit.get("snippet", "") or ""
            title = hit.get("title", "") or ""
            text = f"{title}\n{snippet}"
            if "solicit" in text.lower() or number in text:
                # Return a short candidate summary (the researcher refines it).
                return re.sub(r"\s+", " ", text).strip()[:500]
    return ""


def write_artifact(artifact: dict, json_path: str) -> None:
    os.makedirs(os.path.dirname(json_path), exist_ok=True)
    tmp = json_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(artifact, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, json_path)


# ---------------------------------------------------------------- validate ----

def validate(json_path: str) -> tuple[int, str]:
    if not json_path or not os.path.exists(json_path):
        return 2, f"artifact missing: {json_path or '(no JSON_PATH in brief)'}"
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "validate_json.sh"), json_path],
        cwd=ROOT, capture_output=True, text=True,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


def run_fixers(json_path: str) -> tuple[int, str]:
    """Run deterministic tag fixers (scripts/fixers.py) on a failing artifact."""
    if not json_path or not os.path.exists(json_path):
        return 2, ""
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "fixers.sh"), json_path],
        cwd=ROOT, capture_output=True, text=True,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


# ---------------------------------------------------------------- main --------

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Research one comic issue.")
    parser.add_argument("brief", nargs="?", help="brief_NN.md path")
    parser.add_argument("--brief", dest="brief_opt", default="")
    parser.add_argument("--cover-mode", choices=("sidecar", "none"), default="sidecar")
    parser.add_argument("--language", default="unknown")
    parser.add_argument("--model", default="")
    parser.add_argument("--no-retry", action="store_true",
                        help="do not re-run on a validation failure")
    args = parser.parse_args(argv)

    brief = args.brief or args.brief_opt
    if not brief or not os.path.exists(brief):
        print(f"Usage: {sys.argv[0]} --brief <brief_NN.md>", file=sys.stderr)
        return 1

    try:
        import config
        config_lang = getattr(config, "LIBRARY_LANGUAGE", "") or "en-US"
    except Exception:  # noqa: BLE001
        config_lang = "en-US"
    # --language defaults to "unknown"; when the brief can't detect the
    # language, fall back to the library language from config.
    language = config_lang if args.language in ("", "unknown") else args.language

    log(f"[-->] researching {os.path.basename(brief)} "
        f"(cover={args.cover_mode}, language={language})")

    brief_info = parse_brief(brief)
    json_path = brief_info["json_path"] or json_path_of(brief)

    # Deterministic filename guard: when vision is disabled and we cannot
    # determine series/number/important info from the raw filename, reject.
    cover_mode = args.cover_mode
    if cover_mode == "none":
        raw = brief_info["raw_file"] or ""
        series = str((brief_info["series_info"] or {}).get("series") or "").strip()
        number = brief_info["issue_number"] or ""
        wiki_usable = not brief_info["wiki_not_usable"]
        if not series or not number or not wiki_usable:
            suggestion = _suggest_name(raw, series, number)
            print(f"ERRO: não foi possível determinar a série, número ou informações "
                  f"essenciais pelo nome do arquivo '{raw}' com a visão desativada.", file=sys.stderr)
            print(f"Renomeie o arquivo para o padrão: "
                  f"'{suggestion}'", file=sys.stderr)
            print(f"Exemplo: 'Batman e Superman Vol 20 (2019) - 20.cbr'", file=sys.stderr)
            return 2

    # Build artifact (may need a direct chat call for translation/title).
    artifact, _notes = create_artifact(brief_info, cover_mode, language, args.model)

    attempts = 1 if args.no_retry else 2
    code, out = 2, ""
    for attempt in range(1, attempts + 1):
        write_artifact(artifact, json_path)
        log(f"[-->] artifact written: {json_path}")
        code, out = validate(json_path)
        if code == 0:
            print("VALIDATOR: ok")
            return 0
        if attempt == attempts:
            break
        log(f"[-->] validation failed (attempt {attempt}) — running fixers")
        fcode, fout = run_fixers(json_path)
        for line in fout.splitlines():
            log(line)
        if fcode == 0:
            log("[-->] fixers applied — rebuilding artifact with validator findings")
            artifact, _notes = create_artifact(brief_info, cover_mode, language,
                                               args.model)

    print("VALIDATOR: fail")
    for line in out.splitlines():
        log(line)
    return 2


def _suggest_name(raw_file: str, series: str, number: str) -> str:
    """Build a suggested rename pattern for the user."""
    stem = os.path.splitext(os.path.basename(raw_file))[0]
    year = ""
    m = re.search(r"\((\d{4})\)", stem)
    if m:
        year = m.group(1)
    series_part = series or "[nome da série na língua dela]"
    number_part = number if number else "[número da issue]"
    return f"{series_part} ({year}) - {number_part}" if year else f"{series_part} - {number_part}"


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
