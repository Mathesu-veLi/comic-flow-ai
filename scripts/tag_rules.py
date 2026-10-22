"""
tag_rules.py — derive tag validation from the artifact, the indexes and sources.

A tag may only be a searchable entity of the issue. Instead of a hand-written
deny list, the rules compare the tag with data that already exists:

- the artifact's own `story_arc` and `title`;
- the closed era vocabulary;
- the derived story-arc index (names, aliases and stable IDs);
- the derived tags index (accepted tags and issue titles);
- the artifact's `metadata.characters` and its `sources.tags` provenance.

The module is standard-library only and receives the indexes as arguments, so
`vocabulary.py` can import `normalize_tag` without creating a cycle.
"""

from dataclasses import dataclass
import difflib
import re
import unicodedata


# R3 (seção 14.3 do plano): similaridade >= 0.90 contra o arco ou o indice.
# "Hora Zera" vs "Hora Zero" score 0.889, abaixo de 0.90, portanto nao pego
# por fuzzy (e entao caia em R6 TAG_UNSOURCED, a menos que seja personagem
# ou esteja no indice de tags). A guard >= 8 caracteres / >= 2 palavras se aplica.
FUZZY_RATIO = 0.90
FUZZY_MIN_CHARS = 8
FUZZY_MIN_WORDS = 2


@dataclass(frozen=True)
class Finding:
    """One tag problem: a stable code, its severity and a readable message."""

    code: str
    severity: str
    message: str


def normalize_tag(value: str) -> str:
    """Canonical comparison form for a tag: NFC, unaccented, folded, spaced."""
    text = unicodedata.normalize("NFC", str(value or ""))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[-—_]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _words(value) -> list:
    return [word.strip() for word in _text(value).split(",") if word.strip()]


def _http_url(value) -> bool:
    from urllib.parse import urlparse

    parsed = urlparse(_text(value).strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def arc_terms(index: dict) -> dict:
    """Normalized arc name/alias/ID -> stable ID, from a story-arc index."""
    terms: dict = {}
    for entry_id, spec in ((index or {}).get("entries") or {}).items():
        entry_id = str(entry_id)
        if not isinstance(spec, dict):
            continue
        terms.setdefault(normalize_tag(entry_id), entry_id)
        for values in (spec.get("names") or {}).values():
            for name in (values if isinstance(values, list) else [values]):
                term = normalize_tag(name)
                if term:
                    terms.setdefault(term, entry_id)
        for alias in spec.get("aliases") or []:
            term = normalize_tag(alias)
            if term:
                terms.setdefault(term, entry_id)
    return terms


def era_terms(registry: dict) -> dict:
    """Normalized era name/alias/ID -> stable ID, from the closed registry."""
    terms: dict = {}
    for entry_id, spec in (registry or {}).items():
        entry_id = str(entry_id)
        if not isinstance(spec, dict):
            continue
        terms.setdefault(normalize_tag(entry_id), entry_id)
        for name in (spec.get("names") or {}).values():
            term = normalize_tag(name)
            if term:
                terms.setdefault(term, entry_id)
        for alias in spec.get("aliases") or ():
            term = normalize_tag(alias)
            if term:
                terms.setdefault(term, entry_id)
    return terms


def title_terms(tags_index: dict) -> dict:
    """Normalized title -> display title, from the tags index's `titles`."""
    terms: dict = {}
    for key, spec in ((tags_index or {}).get("titles") or {}).items():
        title = spec.get("title") if isinstance(spec, dict) else spec
        display = str(title or key)
        term = normalize_tag(key) or normalize_tag(display)
        if term:
            terms.setdefault(term, display)
    return terms


def _event_message(tag: str, detail: str) -> str:
    return (
        f"metadata.tags contains an event/story name: '{tag}'. {detail} "
        "Events belong in metadata.story_arc (arc vocabulary) and stories in "
        "metadata.title — tags are searchable entities only (characters, teams, "
        "locations, organizations, concepts; never eras: an era is series_group)."
    )


def _fuzzy_target(term: str, own_arc: str, arcs: dict) -> tuple:
    """Closest arc term (ratio, ID) at or above the fuzzy threshold, or None."""
    if len(term) < FUZZY_MIN_CHARS and len(term.split()) < FUZZY_MIN_WORDS:
        return None
    best = (0.0, "")
    for candidate, entry_id in arcs.items():
        if candidate == term:
            continue
        ratio = difflib.SequenceMatcher(None, term, candidate).ratio()
        if ratio > best[0]:
            best = (ratio, entry_id)
    if own_arc and own_arc != term:
        ratio = difflib.SequenceMatcher(None, term, own_arc).ratio()
        if ratio > best[0]:
            best = (ratio, "story_arc")
    return best if best[0] >= FUZZY_RATIO else None


def classify_tag(tag: str, meta: dict, arcs: dict, titles: dict,
                 eras: dict) -> Finding | None:
    """R1–R5 for one tag; the caller applies the provenance rule (R6)."""
    term = normalize_tag(tag)
    if not term:
        return None
    own_arc = normalize_tag(_text((meta or {}).get("story_arc")))

    if own_arc and term == own_arc:
        return Finding(
            "TAG_ARC_ECHO", "error",
            _event_message(tag, "It repeats the artifact's own metadata.story_arc."),
        )
    if term in arcs:
        return Finding(
            "TAG_ARC_KNOWN", "error",
            _event_message(
                tag, f"It matches the known story arc '{arcs[term]}'."
            ),
        )
    fuzzy = _fuzzy_target(term, own_arc, arcs)
    if fuzzy:
        return Finding(
            "TAG_ARC_FUZZY", "error",
            _event_message(
                tag,
                f"It is close to the known story arc '{fuzzy[1]}' "
                f"(similarity {fuzzy[0]:.2f}).",
            ),
        )
    if term in eras:
        return Finding(
            "TAG_ERA", "error",
            f"metadata.tags contains an era name (SeriesGroup): ['{tag}']. "
            f"It matches the era '{eras[term]}'; the era already lives in "
            "metadata.series_group — remove the tag(s); eras are not search "
            "entities in Tags.",
        )
    own_title = normalize_tag(_text((meta or {}).get("title")))
    if term in titles and term != own_title:
        return Finding(
            "TAG_TITLE_ECHO", "warning",
            f"metadata.tags contains the issue/arc title: '{tag}'. "
            "Tags are searchable entities (characters, locations, "
            "organizations, concepts) — never titles or eras (an era is "
            "series_group). The title belongs in metadata.title "
            "(the original in notes).",
        )
    return None


def _sourced_tags(sources: dict) -> set:
    """Normalized tags declared in `sources.tags` with a valid http(s) URL."""
    out: set = set()
    items = (sources or {}).get("tags") if isinstance(sources, dict) else None
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        tag = _text(item.get("tag"))
        if tag.strip() and _http_url(item.get("url")):
            out.add(normalize_tag(tag))
    return out


def validate_tags(meta: dict, sources: dict, arc_index: dict, tags_index: dict,
                  era_registry: dict) -> list:
    """Findings for every tag in `metadata.tags`, one per tag at most.

    R1–R4 and the provenance rule R6 are errors; R5 (another issue's title) is
    a warning and only appears when the tag has no error.
    """
    meta = meta if isinstance(meta, dict) else {}
    tags_index = tags_index if isinstance(tags_index, dict) else {}
    arcs = arc_terms(arc_index or {})
    eras = era_terms(era_registry or {})
    titles = title_terms(tags_index)
    characters = {normalize_tag(name) for name in _words(meta.get("characters"))}
    indexed = {normalize_tag(key) for key in (tags_index.get("entries") or {})}
    for spec in (tags_index.get("entries") or {}).values():
        if isinstance(spec, dict):
            indexed.add(normalize_tag(spec.get("tag")))
    sourced = _sourced_tags(sources)

    findings: list = []
    for tag in _words(meta.get("tags")):
        finding = classify_tag(tag, meta, arcs, titles, eras)
        term = normalize_tag(tag)
        sourced_ok = term in characters or term in indexed or term in sourced
        if finding is not None and finding.severity == "error":
            findings.append(finding)
        elif not sourced_ok:
            findings.append(Finding(
                "TAG_UNSOURCED", "error",
                f"metadata.tags contains an unsourced tag: '{tag}'. A tag must "
                "be a character from metadata.characters, an entity already in "
                "the tags index, or an entry in sources.tags with its http(s) "
                "URL.",
            ))
        elif finding is not None:
            findings.append(finding)
    return findings
