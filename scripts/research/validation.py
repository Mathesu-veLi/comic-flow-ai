"""validation.py — Validation rules for research artifacts.

Pure validation functions that take a loaded research JSON and return a list of
error strings. No CLI output, no filesystem writes — just rules. Used by
`cli.py` (`cmd_validate`, `cmd_validate_batch`) and by the research pipeline
(`research_issue.py`).
"""

import json
import os
import re
import sys
import unicodedata

from scripts.research.gtin import gtin_error
from scripts.research.template import is_pristine_template
from scripts.util import config_compat
from scripts.locales import locales
from scripts.language.schema import normalize_research
from scripts.util import tag_rules
from scripts.taxonomy import vocabulary
from scripts.util.logger import get_logger

# Re-exported for backward compatibility (research.py used to own these).
LANGUAGE_FIELDS = (
    "language",
    "language_confidence",
    "language_pages",
    "language_source",
)


def _schema_warning(message: str) -> None:
    """Report a schema conflict (both spellings differ) on stderr."""
    print(f"[WARN] {message}", file=sys.stderr)


def _s(meta: dict, field: str) -> str:
    """Read a string field defensively: null/absent/non-str → ''.

    Legacy JSONs in the cache contain `"campo": null` — without this,
    .strip() crashes the whole `validate-batch` run with AttributeError.
    """
    v = meta.get(field, "")
    if v is None:
        return ""
    if isinstance(v, bool):
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v.strip()
    return ""


_MOJIBAKE_RE = re.compile(
    r"\uFFFD"
    r"|[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]"
    r"|[ÃÂ][\u0080-\u00BF]"
    r"|â€[\u0080-\u00BF\u2018-\u2122]"
    r"|ï»¿"
)

_TEXT_FIELDS = (
    "title", "summary", "series", "filename", "tags", "characters",
    "mainchar", "story_arc", "series_group", "writer", "penciller", "inker",
    "colorist", "letterer", "editor", "format",
)

_SCAN_GROUP_PATTERNS = re.compile(
    r"\(.*?(?:ZonaFantasma|HQsOnline|DarkseidClub|Darkseid|Circulo|SQ|"
    r"GibiHQ|Imposs[ií]veis|MultiversoHQ|Tropa\s*BR|SoQuadrinhos|EpistarSeis|"
    r"zona.?fantasma|hqsonline|darkseid|circulo)\b.*?\)",
    re.IGNORECASE,
)

_SERIES_NUMBER_PATTERN = re.compile(r"^.+\s#\d+$")
_UNPADDED_NUMBER = re.compile(r"#(\d{1,2})$")


def canonicalize_publisher(data: dict) -> dict:
    """Map a publisher alias to its canonical value in `data["metadata"]`.

    The market comes from the artifact's edition language, or from
    `LIBRARY_LANGUAGE` when the edition language is unknown. An unknown
    publisher is left untouched so validation can report it.
    """
    meta = data.get("metadata") if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        return data
    value = _s(meta, "publisher")
    if not value:
        return data
    try:
        language = _s(meta, "language") or config_compat.library_language()
        canonical = locales.canonical_publisher(value, language)
    except (locales.LocaleError, config_compat.ConfigError):
        return data
    if canonical and canonical != value:
        meta["publisher"] = canonical
    return data


def apply_language_result(meta: dict, result: dict) -> None:
    """Copy a detect_language result into `metadata` in place."""
    meta["language"] = result.get("language", "") or ""
    meta["language_confidence"] = result.get("confidence", 0.0)
    meta["language_pages"] = list(result.get("pages") or [])
    meta["language_source"] = result.get("source", "") or ""


def _norm_key(text: str) -> str:
    """Casefold + strip accents + collapse whitespace — pairs variants of a name."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()
    """Casefold + strip accents + collapse whitespace — pairs variants of a name."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()


def _mojibake_errors(meta: dict, data: dict) -> list:
    """Flag replacement characters, control characters and obvious mojibake.

    Script-neutral: valid CJK, Cyrillic, Greek or Arabic text is not corruption.
    Script-specific tokenization and transliteration rules are future work
    (docs/architecture/language-and-schema.md, section 7).
    """
    errors = []
    for field in _TEXT_FIELDS:
        text = _s(meta, field)
        if not text:
            continue
        bad = sorted(set(_MOJIBAKE_RE.findall(text)))
        if bad:
            errors.append(
                f"metadata.{field} contains U+FFFD, control characters or mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinct). "
                "Re-encode the text as UTF-8."
            )
    notes = data.get("notes")
    if isinstance(notes, str) and notes.strip():
        bad = sorted(set(_MOJIBAKE_RE.findall(notes)))
        if bad:
            errors.append(
                f"notes contains U+FFFD, control characters or mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinct)."
            )
    return errors


def expected_metadata_language(meta: dict, edition_language: str | None = None) -> str:
    """Language the free-text fields must be written in.

    `library` (default) uses `LIBRARY_LANGUAGE`; `edition` uses the confirmed
    edition language. The edition language must never be guessed here: when the
    mode is `edition` and the field is empty, the caller's existing
    `metadata.language` validation reports it.
    """
    if config_compat.metadata_mode() == "edition":
        return str(edition_language or _s(meta, "language") or "").strip()
    return config_compat.library_language()


def free_text_language(meta: dict) -> str | None:
    """Best supported language of the free-text fields, or None when unclear.

    Short or mixed text is not judged: the check needs enough letters and a
    clear margin, so a proper noun or a bilingual tag list never produces a
    false error. An unsupported top language also returns None.
    """
    text = " ".join(
        _s(meta, field)
        for field in ("title", "summary", "characters", "tags", "mainchar")
    )
    letters = len(re.findall(r"[^\W\d_]", text, re.UNICODE))
    if letters < 60:
        return None
    try:
        import langid
    except ImportError:
        return None
    try:
        ranking = langid.rank(text)
    except Exception:
        return None
    if not ranking:
        return None
    mapping = locales.langid_map()
    supported = [(code, float(score)) for code, score in ranking if code in mapping]
    if not supported or ranking[0][0] not in mapping:
        return None
    best_code, best_score = supported[0]
    if len(supported) > 1:
        margin = (best_score - supported[1][1]) / max(1, letters)
        if margin < 0.10:
            return None
    return mapping[best_code]


def _locale_for(meta: dict, language: str | None) -> dict:
    """Locale pack for validation: explicit tag, stored edition language, library.

    An unknown stored edition language is an error: readers never guess a
    region or silently fall back to the library language. An unknown explicit
    tag is also an error (the CLI validates the flag before reaching here).
    """
    explicit = str(language or "").strip()
    if explicit:
        return locales.load_locale(explicit)
    stored = _s(meta, "language")
    if stored:
        return locales.load_locale(stored)
    return locales.load_locale(config_compat.library_language())


def _vocabulary_errors(
    meta: dict,
    field: str,
    id_field: str,
    ids: tuple,
    names: dict,
    aliases: dict,
    languages: tuple,
    registry: str,
    hint: str = "",
) -> list:
    """Validate a localized vocabulary value and its stable ID.

    `languages` lists the accepted display languages, most canonical first (the
    library language, then the artifact locale). A stable ID is always accepted.
    The pt-BR names remain valid legacy input; an alias, a name from any other
    language and a wrong-cased spelling are reported with the exact value to use.
    """
    errors = []
    value = _s(meta, field)
    stored = _s(meta, id_field)
    if stored and stored not in ids:
        errors.append(
            f"metadata.{id_field} is not a known stable ID: '{stored}'. "
            f"Accepted IDs: {', '.join(ids)}."
        )
    if not value:
        return errors

    def display(entry_id: str, language: str) -> str:
        entry = names.get(entry_id) or {}
        for candidate in (language, config_compat.library_language(), "en-US"):
            name = entry.get(candidate)
            if name:
                return name
        return entry_id

    def canonical(entry_id: str) -> str:
        return display(entry_id, languages[0])

    if value in ids:
        if stored and stored != value:
            errors.append(
                f"metadata.{field} holds the stable ID '{value}' but "
                f"metadata.{id_field} holds '{stored}'. Use the same ID in both fields."
            )
        return errors

    for entry_id in ids:
        accepted = {display(entry_id, language) for language in languages}
        if value in accepted:
            if stored and stored != entry_id:
                errors.append(
                    f"metadata.{field} = '{value}' is the {entry_id!r} value but "
                    f"metadata.{id_field} is '{stored}'. Use the matching ID."
                )
            return errors

    for entry_id in ids:
        if value.casefold() == canonical(entry_id).casefold():
            errors.append(
                f"metadata.{field} has a non-canonical spelling: '{value}'. "
                f"Use exactly '{canonical(entry_id)}' (stable ID '{entry_id}')."
            )
            return errors

    for entry_id in ids:
        accepted = {display(entry_id, language) for language in languages}
        variants = [
            name for name in (names.get(entry_id) or {}).values()
            if name not in accepted
        ]
        variants.extend(aliases.get(entry_id) or ())
        if any(
            value == variant or value.casefold() == variant.casefold()
            for variant in variants
        ):
            errors.append(
                f"metadata.{field} is an alias or a name from another language: "
                f"'{value}'. Use the {languages[0]} value "
                f"'{canonical(entry_id)}' (stable ID '{entry_id}')."
            )
            return errors

    shown = ", ".join(canonical(entry_id) for entry_id in ids)
    message = (
        f"metadata.{field} is not in the {registry} registry "
        f"(scripts/constants.py): '{value}'. Accepted for {languages[0]}: {shown}. "
        f"Stable IDs: {', '.join(ids)}."
    )
    if hint:
        message = f"{message} {hint}"
    errors.append(message)
    return errors


def _is_http_url(value: str) -> bool:
    """True for an absolute http(s) URL."""
    from urllib.parse import urlparse

    parsed = urlparse(str(value or "").strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _story_arc_errors(meta: dict, languages: tuple) -> list:
    """Validate the open story-arc vocabulary.

    A known arc keeps the canonical display for the library language and its
    stable ID. A new arc is accepted when the artifact records the published
    name and a source URL; its ID is the slug of that name. A name close to a
    known arc produces a warning, never an error.
    """
    errors = []
    value = _s(meta, "story_arc").strip()
    stored = _s(meta, "story_arc_id").strip()
    source = _s(meta, "story_arc_source").strip()
    library = languages[0] if languages else "en-US"
    edition = languages[1] if len(languages) > 1 else library

    if not value:
        if stored:
            errors.append(
                "metadata.story_arc_id is filled but metadata.story_arc is empty. "
                "Fill both or clear both."
            )
        return errors

    index = vocabulary.load_index()
    known = vocabulary.story_arc_lookup(value, index)
    expected = known.id if known else vocabulary.slugify(value)

    if known:
        canonical = known.display(library, edition)
        accepted = {known.display(tag, edition) for tag in languages} | {known.id}
        if value not in accepted:
            if value.casefold() == canonical.casefold():
                errors.append(
                    f"metadata.story_arc has a non-canonical spelling: '{value}'. "
                    f"Use exactly '{canonical}' (stable ID '{known.id}')."
                )
            else:
                errors.append(
                    f"metadata.story_arc is an alias or a name from another language: "
                    f"'{value}'. Use the {library} value '{canonical}' "
                    f"(stable ID '{known.id}')."
                )
            return errors
    else:
        if not source:
            errors.append(
                f"metadata.story_arc '{value}' is not a known arc. A new story arc "
                "needs metadata.story_arc_source with the URL that confirms it. "
                "If it is not a multi-series event, leave story_arc empty and "
                "record the name in notes."
            )
        matches = vocabulary.near_matches(value, index)
        if matches:
            shown = ", ".join(f"'{name}' ({entry_id})" for entry_id, name, _ in matches)
            from scripts.research import _schema_warning

            _schema_warning(
                f"metadata.story_arc '{value}' is close to a known arc: {shown}. "
                "Use the existing name and ID if this is the same event."
            )

    if stored and stored != expected:
        errors.append(
            f"metadata.story_arc_id is '{stored}' but metadata.story_arc "
            f"'{value}' resolves to '{expected}'. Use the matching ID."
        )
    elif not stored:
        errors.append(
            f"metadata.story_arc_id is empty. Use '{expected}' for "
            f"metadata.story_arc '{value}'."
        )

    if source and not _is_http_url(source):
        errors.append(
            f"metadata.story_arc_source is not an http(s) URL: '{source}'."
        )
    return errors


def _arc_index_with_overlay() -> dict:
    """Generated story-arc index plus the pack's alias overlay.

    The overlay is the tracked vocabulary of known arcs (open, stable IDs); the
    generated index adds the names seen in artifacts and the library. Tag
    validation needs both: a tag matching any known name, alias or ID is an
    event name, not a searchable entity.
    """
    index = vocabulary.load_index()
    entries = index.setdefault("entries", {})
    for entry_id, entry in vocabulary.load_story_arc_aliases().items():
        spec = entries.setdefault(
            entry_id, {"names": {}, "sources": [], "origins": [], "count": 0}
        )
        names = spec.setdefault("names", {})
        for language, name in entry.names.items():
            values = names.setdefault(language, [])
            if name not in values:
                values.append(name)
        aliases = spec.setdefault("aliases", [])
        for alias in entry.aliases:
            if alias not in aliases:
                aliases.append(alias)
    return index


def _sources_tags_errors(sources: dict) -> list:
    """Shape and URL errors for the optional `sources.tags` provenance list."""
    errors = []
    items = sources.get("tags")
    if items is None:
        return errors
    if not isinstance(items, list):
        return ["sources.tags must be a list of {'tag', 'url'} objects."]
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(
                f"sources.tags[{index}] must be an object with 'tag' and 'url'."
            )
            continue
        tag = item.get("tag")
        url = item.get("url")
        if not isinstance(tag, str) or not tag.strip():
            errors.append(f"sources.tags[{index}] needs a non-empty 'tag'.")
        if not isinstance(url, str) or not _is_http_url(url):
            errors.append(
                f"sources.tags[{index}].url is not an http(s) URL: {url!r}."
            )
    return errors


def validate(data: dict, language: str | None = None) -> list:
    """Run all validation rules on a research artifact; return error strings."""
    data = normalize_research(data)
    errors = []
    meta = data.get("metadata") or {}
    sources = data.get("sources") or {}
    raw_file = data.get("file") or ""
    if not isinstance(meta, dict):
        meta = {}
    if not isinstance(sources, dict):
        sources = {}
    if not isinstance(raw_file, str):
        raw_file = ""

    try:
        pack = _locale_for(meta, language)
    except locales.LocaleError as exc:
        return [str(exc)]
    lang = pack["language"]
    labels = pack.get("labels") or {}
    vocabulary_languages = tuple(dict.fromkeys(
        (config_compat.library_language(), lang)
    ))

    for field in ("title", "year", "publisher", "format", "summary", "filename"):
        val = _s(meta, field)
        if not val:
            errors.append(f"Required field is empty: metadata.{field}")

    if not _s(meta, "language") and not str(language or "").strip():
        errors.append(
            "metadata.language is empty. The edition language is required; "
            "run `research.py set-language --lang <tag>` or pass --language "
            "once the edition language is confirmed."
        )

    expected_text_language = expected_metadata_language(meta, lang)
    actual_text_language = free_text_language(meta)
    if (
        expected_text_language
        and actual_text_language
        and actual_text_language != expected_text_language
    ):
        mode = config_compat.metadata_mode()
        errors.append(
            f"metadata free text is written in {actual_text_language}, but "
            f"METADATA_MODE={mode} expects {expected_text_language}. Write "
            "Title, Summary, Characters, Tags and MainCharacterOrTeam in the "
            "expected language (series, proper names and identifiers stay as "
            "published)."
        )

    errors.extend(_mojibake_errors(meta, data))

    filename = _s(meta, "filename")
    raw_stem = os.path.splitext(raw_file)[0] if raw_file else ""
    if filename and raw_stem and filename == raw_stem:
        errors.append(
            f"metadata.filename is identical to the original filename: '{filename}'. "
            "Use the standardized edition name (for example "
            "'Green Lantern - Emerald Dawn #004'), never a copy of the raw name."
        )

    if filename and _SCAN_GROUP_PATTERNS.search(filename):
        errors.append(
            f"metadata.filename contains a scan-group name: '{filename}'. "
            "Remove any scan-group reference from the filename."
        )

    m = _UNPADDED_NUMBER.search(filename)
    if m:
        n = int(m.group(1))
        errors.append(
            f"metadata.filename has a number without zero-padding: '#{n}'. "
            f"Use '#{n:03d}' (3 digits)."
        )

    title = _s(meta, "title")
    if _SERIES_NUMBER_PATTERN.match(title):
        errors.append(
            f"metadata.title looks unresearched: '{title}'. "
            "It must be the issue's own title, not 'Series #N'."
        )

    publisher = _s(meta, "publisher")
    if publisher and not locales.known_publisher(publisher, lang):
        accepted = sorted(locales.canonical_publishers(lang))
        errors.append(
            f"metadata.publisher invalid for {lang}: '{publisher}'. "
            f"Accepted: {accepted}"
        )

    fmt = _s(meta, "format")
    if fmt and fmt not in __import__("scripts.taxonomy.constants", fromlist=["VALID_FORMATS"]).VALID_FORMATS:
        errors.append(
            f"metadata.format is invalid: '{fmt}'. "
            f"Accepted values: {sorted(__import__('scripts.taxonomy.constants', fromlist=['VALID_FORMATS']).VALID_FORMATS)}"
        )

    errors.extend(_story_arc_errors(meta, vocabulary_languages))

    gtin = _s(meta, "gtin")
    if gtin:
        gtin_err = gtin_error(gtin, lang)
        if gtin_err:
            errors.append(gtin_err)

    status = _s(meta, "status")
    if status and status not in __import__("scripts.taxonomy.constants", fromlist=["VALID_STATUS"]).VALID_STATUS:
        errors.append(
            f"metadata.status is invalid: '{status}'. "
            f"Accepted values: {sorted(__import__('scripts.taxonomy.constants', fromlist=['VALID_STATUS']).VALID_STATUS)}"
        )

    year_end = _s(meta, "year_end")
    volume = _s(meta, "volume")
    one_shot = bool(meta.get("one_shot", False))
    if year_end:
        if not re.fullmatch(r"\d{4}", year_end):
            errors.append(
                f"metadata.year_end is invalid: '{year_end}'. "
                "Use 4 digits (for example '2019')."
            )
        elif volume.isdigit() and int(year_end) < int(volume):
            errors.append(
                f"metadata.year_end ({year_end}) is earlier than metadata.volume "
                f"({volume}) — volume is the year of the series' first issue."
            )
    from scripts.taxonomy.constants import Status
    if status == Status.ENDED.value and not one_shot and not year_end:
        errors.append(
            "metadata.year_end is empty: required when status is 'Ended' (fill the "
            "year the series ended, for example '2019'). It produces the folder "
            "'<Series> (YYYY-YYYY)'. One-year series use the same year on both sides."
        )
    if status == Status.CONTINUING.value and year_end:
        errors.append(
            f"metadata.year_end is filled ({year_end}) but status is 'Continuing' — "
            "an ongoing series has no end year. Fix the status or clear year_end."
        )

    from scripts.taxonomy.constants import (
        SERIESGROUP_IDS, SERIESGROUP_NAMES, SERIESGROUP_ALIASES_BY_ID,
        SERIESGROUP_REGISTRY,
    )
    errors.extend(_vocabulary_errors(
        meta, "series_group", "series_group_id",
        SERIESGROUP_IDS, SERIESGROUP_NAMES, SERIESGROUP_ALIASES_BY_ID,
        vocabulary_languages, "SERIESGROUP_REGISTRY",
        hint="Leave series_group empty only when the work fits no era.",
    ))

    summary = _s(meta, "summary")
    if summary and len(summary) < 30:
        errors.append(
            f"metadata.summary is too short ({len(summary)} chars). Minimum: 30."
        )

    prefix = str(labels.get("collects") or labels.get("collected_prefix") or "").strip()
    prefixes = [prefix] if prefix else []
    if lang == "pt-BR" and "Coleta:" not in prefixes:
        prefixes.append("Coleta:")
    from scripts.taxonomy.constants import COLLECTED_FORMATS
    if summary and fmt in COLLECTED_FORMATS and prefixes and not _is_scan(raw_file):
        lines = [ln for ln in summary.splitlines() if ln.strip()]
        last_line = lines[-1].strip() if lines else ""
        content_ok = any(
            last_line.startswith(item) and len(last_line[len(item):].strip()) >= 10
            for item in prefixes
        )
        sep_ok = any(
            re.search(
                r"\n[ \t]*\n[ \t]*" + re.escape(item) + r"[ \t]*\S",
                summary
            )
            for item in prefixes
        )
        notes_val = data.get("notes")
        notes_str = notes_val if isinstance(notes_val, str) else ""
        escape_label = str(labels.get("collected_unconfirmed") or "").strip()
        escape_ok = bool(escape_label) and re.search(
            re.escape(escape_label) + r"\s*:\s*\S", notes_str, re.IGNORECASE
        ) is not None
        if not (content_ok and sep_ok) and not escape_ok:
            shown = " or ".join(repr(item) for item in prefixes)
            example = prefixes[0] if prefixes else "Collects:"
            errors.append(
                f"metadata.summary is missing the final collection line {shown}: "
                f"format '{fmt}' collects more than one issue and this file is not a "
                "scan. Research the exact content and append it after a blank line as "
                f"the LAST line: '{example} <Series> (year) #N1-#N2' (multiple series "
                f"comma-separated). If the content cannot be confirmed, record "
                f"'{escape_label or 'Collects not confirmed'}: <reason>' in notes. "
                "Scans (sidecar scan_group or a scan-group marker in the raw name) "
                "are exempt."
            )

    characters = _s(meta, "characters")
    tags = _s(meta, "tags")
    if characters and tags:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        tags_lower = tags.lower()
        missing = [c for c in char_list if c not in tags_lower]
        if missing:
            errors.append(
                f"metadata.tags does not include every character from characters. "
                f"Missing (approximate): {missing}. "
                "Tags must contain every Character plus locations and concepts."
            )

    if tags:
        findings = tag_rules.validate_tags(
            meta, sources, _arc_index_with_overlay(),
            vocabulary.load_tags_index(), SERIESGROUP_REGISTRY,
        )
        for finding in findings:
            if finding.severity == "error":
                errors.append(f"[{finding.code}] {finding.message}")
            else:
                _schema_warning(f"[{finding.code}] {finding.message}")

    codenames_index = vocabulary.load_codenames_index()
    codenames = set((codenames_index.get("entries") or {}).keys())
    if characters:
        char_list = [vocabulary.fold(c.strip()) for c in characters.split(",") if c.strip()]
        found_codenames = [c for c in char_list if c in codenames]
        if found_codenames:
            errors.append(
                f"metadata.characters contains codenames: {found_codenames}. "
                "Use real names (for example 'Bruce Wayne', not 'Batman'). "
                "Codenames belong in MainCharacterOrTeam."
            )

    if title and tags:
        title_cf = title.strip().casefold()
        title_root = re.split(r"\s+-\s+", title.strip(), maxsplit=1)[0]
        title_root = re.sub(r"[!.:…]+$", "", title_root).strip().casefold()
        series_cf = _s(meta, "series").strip().casefold()
        mainchar_cf = _s(meta, "mainchar").strip().casefold()
        part_re = re.compile(
            r"(?i)\b(parte|cap[ií]tulo|chapter|part)\s+"
            r"(\d+|[ivx]+|um|dois|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|"
            r"final|conclus[aã]o|ep[ií]logo)\b"
        )
        for ent in (e.strip() for e in tags.split(",") if e.strip()):
            ent_cf = ent.casefold()
            if len(ent_cf) < 5 or ent_cf in (series_cf, mainchar_cf):
                continue
            words = len(ent.split())
            is_title = (
                ent_cf == title_cf
                or title_cf in ent_cf
                or bool(part_re.search(ent))
                or (ent_cf == title_root and words >= 2)
                or (ent_cf in title_cf and words >= 3)
            )
            if is_title:
                errors.append(
                    f"[TAG_TITLE_ECHO] metadata.tags contains the issue/arc title: '{ent}'. "
                    "Tags are searchable entities (characters, locations, "
                    "organizations, concepts) — never titles or eras (an era is "
                    "series_group). The title belongs in metadata.title "
                    "(the original in notes)."
                )
                break

    all_urls = [
        u for key in ("credits", "synopsis", "characters")
        for u in (sources.get(key) or [])
        if isinstance(u, str)
    ]
    if not any(u.strip() for u in all_urls):
        errors.append("sources: at least one URL is required.")

    errors.extend(_sources_tags_errors(sources))

    nucleus = meta.get("nucleus")
    if nucleus is not None:
        from scripts.routing.router import _discover_nuclei
        known = _discover_nuclei()
        if known and nucleus not in known:
            pass

    return errors


def run_validate(data: dict, path: str = "", language: str | None = None) -> list:
    """Run _validate without letting a malformed JSON crash the CLI.

    Legacy cache files can hold `null` fields or non-dict roots; a validator
    that raises AttributeError aborts the whole batch run instead of
    reporting the offending file.
    """
    if not isinstance(data, dict):
        return [f"Invalid JSON root in {path or '<json>'}: expected an object."]
    try:
        return validate(data, language)
    except Exception as e:
        return [f"Validation failed unexpectedly ({type(e).__name__}: {e})."]


# Backward-compatible alias: older code imported this name from validation.
_validate = run_validate


def _input_basenames() -> set | None:
    """Basenames of the raws sitting in INPUT_DIR now; None when it's empty."""
    import config as cfg

    root = getattr(cfg, "INPUT_DIR", "")
    if not root or not os.path.isdir(root):
        return None
    names = set()
    for _dp, _dn, files in os.walk(root):
        names.update(files)
    return names or None


def _cross_file_checks(items: list) -> tuple:
    """Assertions that need the whole batch — per-file validation cannot see them.

    `items` is [(path, data), …] for every JSON of the batch. Returns
    (errors, warnings); only errors make the command exit non-zero.
    """
    errors = []
    warnings = []
    if len(items) < 2:
        return errors, warnings

    def meta_of(data: dict) -> dict:
        m = data.get("metadata")
        return m if isinstance(m, dict) else {}

    indexed = _input_basenames()
    if indexed is None:
        warnings.append(
            "INPUT_DIR has no files — skipping the 'file' check "
            "(raws already removed?)."
        )
    else:
        for path, data in items:
            arq = data.get("file")
            name = os.path.basename(path)
            if not isinstance(arq, str) or not arq.strip():
                warnings.append(
                    f"{name}: 'file' is empty — the batch cannot identify the raw to consume."
                )
                continue
            base = os.path.basename(arq.strip())
            if base not in indexed:
                errors.append(
                    f"{name}: file '{base}' does not exist in INPUT_DIR "
                    "(wrong, renamed or already converted raw)."
                )

    events = {}
    for _path, _data in items:
        arc = _s(meta_of(_data), "story_arc")
        if not arc:
            continue
        known = vocabulary.story_arc_lookup(arc)
        key = known.id if known else (vocabulary.story_arc_id(arc) or _norm_key(arc))
        variants = events.setdefault(key, set())
        variants.add(_norm_key(arc))
        if known:
            variants.update(_norm_key(name) for name in known.names.values())
    if events:
        empties = []
        for path, data in items:
            meta = meta_of(data)
            if _s(meta, "story_arc") or meta.get("one_shot"):
                continue
            series_n = _norm_key(_s(meta, "series"))
            if any(
                ev and (ev in series_n or series_n in ev)
                for variants in events.values()
                for ev in variants
            ):
                continue
            empties.append(f"{os.path.basename(path)} ({_s(meta, 'series')})")
        if empties:
            shown = ", ".join(empties[:15])
            if len(empties) > 15:
                shown += f" … and {len(empties) - 15} more"
            known_arcs = vocabulary.load_story_arc_aliases()
            library = config_compat.library_language()
            labels = sorted(
                known_arcs[key].display(library) if key in known_arcs else key
                for key in events
            )
            warnings.append(
                f"{len(empties)} file(s) have an empty story_arc in a batch that "
                f"already has an event ({', '.join(labels)}): {shown}. If a file is "
                "not the event's central miniseries, fill it with the byte-identical "
                "value (Step 7)."
            )

    series = {}
    for path, data in items:
        meta = meta_of(data)
        key = tuple(_norm_key(_s(meta, f)) for f in ("nucleus", "character", "series"))
        if not key[2]:
            continue
        slot = series.setdefault(
            key, {"fields": {f: {} for f in ("volume", "year_end", "status")}, "names": {}}
        )
        fname = os.path.basename(path)
        for field, values in slot["fields"].items():
            values.setdefault(_s(meta, field), []).append(fname)
        cbz = _s(meta, "filename")
        if cbz:
            slot["names"].setdefault(cbz.casefold(), []).append((fname, cbz))

    for key, slot in series.items():
        label = " / ".join(k or "-" for k in key)
        for field, values in slot["fields"].items():
            if len(values) > 1:
                detail = "; ".join(
                    f"{v or '(empty)'} → {', '.join(fs)}"
                    for v, fs in sorted(values.items())
                )
                errors.append(
                    f"Series [{label}] has a divergent {field} across the batch "
                    f"files: {detail}. This would split the series into two folders."
                )
        for _cbz, entries in slot["names"].items():
            if len(entries) > 1:
                shown = ", ".join(f"{n} (filename '{f}')" for n, f in entries)
                errors.append(
                    f"Series [{label}] has a duplicated filename: {shown} — "
                    "the second CBZ would overwrite the first."
                )

    return errors, warnings


def report_cross_checks(items: list) -> bool:
    """Print the batch-consistency section. Returns True when there is no error."""
    errors, warnings = _cross_file_checks(items)
    print(f"--- batch consistency ({len(items)} file(s)) ---")
    for line in errors[:20]:
        print(f"[ERROR]  {line}")
    if len(errors) > 20:
        print(f"[ERROR]  … and {len(errors) - 20} more error(s).")
    for line in warnings[:15]:
        print(f"[WARN] {line}")
    if len(warnings) > 15:
        print(f"[WARN] … and {len(warnings) - 15} more warning(s).")
    if not errors and not warnings:
        print("[OK]    files are consistent with each other")
    return not errors


def _schema_warning(message: str) -> None:
    """Report a schema conflict (both spellings differ) on stderr."""
    import sys
    print(f"[WARN] {message}", file=sys.stderr)


def _is_scan(raw_file: str) -> bool:
    """True when the raw file is a scan-group rip.

    Precedence: cover sidecar `scan_group` (authoritative — written after the
    mandatory cover read) → scan-group marker in the raw filename → not a scan.
    When the sidecar exists but reports no scan group, fall back to the raw
    filename so a sidecar written with an empty `scan_group` does not hide a
    filename scan marker.
    """
    if not raw_file:
        return False
    sidecar_path = os.path.join(
        config_compat.cache_covers(), slugify(raw_file) + ".meta.json"
    )
    if os.path.exists(sidecar_path):
        try:
            with open(sidecar_path) as fh:
                sidecar = json.load(fh)
            if sidecar.get("scan_group"):
                return True
        except (OSError, ValueError):
            pass
    return bool(_SCAN_GROUP_PATTERNS.search(raw_file))
