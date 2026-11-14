"""
locales.py — locale packs for the supported library languages.

A pack is tracked data at `locales/<lowercase-tag>.json`
(docs/architecture/language-and-schema.md, section 7). This module loads it,
validates the tag and exposes the labels, publishers and GTIN rules validation
needs. A configured language without a complete pack is an error, never a silent
downgrade.
"""

import glob
import json
import os

from scripts import config_compat, vocabulary

LOCALES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales"
)

DEFAULT_GTIN_ACCEPT = ("ean13", "upca")

# Markers that identify an advertisement or a scan in any language. They are
# unioned with the packs' `skip_page_markers`; the packs add language-specific
# words (expediente, impressum, …).
NEUTRAL_SKIP_MARKERS = ("advertisement", "scan")

# Every pack must carry these fixed strings. `collected_prefix` is the legacy
# spelling of `collects` and is still accepted by readers.
REQUIRED_LABELS = (
    "annual", "one_shot", "chapter_part", "chapter", "collects",
    "collected_unconfirmed", "title_original", "title_english_kept",
    "official_solicitation_title", "cover_not_inspected", "unknown_language",
)
LEGACY_LABELS = {"collected_prefix": "collects"}


class LocaleError(RuntimeError):
    """A language is unsupported or its locale pack is missing/incomplete."""


def supported_languages() -> tuple:
    """Languages configured as supported, in configuration order."""
    return tuple(config_compat.supported_languages())


def tesseract_code(language: str) -> str:
    """Tesseract language code for `language` (`pt-BR` → `por`)."""
    pack = load_locale(language)
    return str(pack["tesseract"]).strip()


def langid_code(language: str) -> str:
    """`langid` language code for `language` (`pt-BR` → `pt`)."""
    pack = load_locale(language)
    return str(pack["langid"]).strip()


def tesseract_map(languages: tuple | None = None) -> dict:
    """BCP 47 tag → Tesseract code for every supported language."""
    tags = languages or supported_languages()
    return {tag: tesseract_code(tag) for tag in tags}


def langid_map(languages: tuple | None = None) -> dict:
    """`langid` code → BCP 47 tag for every supported language.

    `langid` may return "br" for Brazilian Portuguese; map it to pt-BR too.
    """
    tags = languages or supported_languages()
    out = {langid_code(tag): tag for tag in tags}
    # langid may return "br" for pt-BR text; ensure it maps correctly.
    if "pt-BR" in out.values():
        out.setdefault("br", "pt-BR")
    return out


def skip_markers(language: str) -> tuple:
    """Language-specific credits/ads/scan markers from one pack."""
    pack = load_locale(language)
    return tuple(str(marker) for marker in pack.get("skip_page_markers") or ())


def all_skip_markers(languages: tuple | None = None) -> tuple:
    """Union of every supported pack's markers plus the neutral fallback."""
    tags = languages or supported_languages()
    markers: list[str] = list(NEUTRAL_SKIP_MARKERS)
    for tag in tags:
        for marker in skip_markers(tag):
            if marker not in markers:
                markers.append(marker)
    return tuple(markers)


def _canonical_tag(language: str) -> str:
    """Canonical tag for `language`, or raise LocaleError.

    Matching is case-insensitive (`pt-br` → `pt-BR`) but never guesses a missing
    region: `pt` and `de` stay unsupported.
    """
    text = str(language or "").strip()
    supported = supported_languages()
    if not text:
        raise LocaleError(
            "a language is required to load a locale pack. "
            f"Supported: {', '.join(supported)}."
        )
    for tag in supported:
        if text.casefold() == tag.casefold():
            return tag
    raise LocaleError(
        f"unsupported language {language!r}. Supported: {', '.join(supported)}. "
        "See docs/adding-a-language.md and locales/README.md."
    )


def locale_path(language: str) -> str:
    """Path of the pack for `language` (the tag is normalized first)."""
    return os.path.join(LOCALES_DIR, _canonical_tag(language).lower() + ".json")


def load_locale(language: str) -> dict:
    """Load and minimally validate the pack for `language`."""
    tag = _canonical_tag(language)
    path = os.path.join(LOCALES_DIR, tag.lower() + ".json")
    try:
        with open(path, encoding="utf-8") as fh:
            pack = json.load(fh)
    except FileNotFoundError as exc:
        raise LocaleError(
            f"missing locale pack for {tag}: {path}. A language is supported only "
            "when its pack is complete (docs/architecture/language-and-schema.md, "
            "section 7)."
        ) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise LocaleError(f"unreadable locale pack for {tag}: {path} ({exc}).") from exc
    if not isinstance(pack, dict):
        raise LocaleError(f"locale pack for {tag} must be a JSON object: {path}.")
    if pack.get("language") != tag:
        raise LocaleError(
            f"locale pack {path} declares language {pack.get('language')!r}, "
            f"expected {tag!r}."
        )
    for key in ("labels", "publishers", "gtin"):
        if not isinstance(pack.get(key), dict):
            raise LocaleError(f"locale pack for {tag} is missing the {key!r} object.")
    for key in ("tesseract", "langid"):
        value = pack.get(key)
        if not isinstance(value, str) or not value.strip():
            raise LocaleError(
                f"locale pack for {tag} is missing the {key!r} code. A language "
                "is supported only when its pack is complete "
                "(docs/architecture/language-and-schema.md, section 7)."
            )
    labels = pack["labels"]
    missing = [
        key for key in REQUIRED_LABELS
        if key not in labels
        and not (key == "collects" and "collected_prefix" in labels)
    ]
    if missing:
        raise LocaleError(
            f"locale pack for {tag} is missing label(s): {', '.join(missing)}. "
            "Add them to locales/<tag>.json."
        )
    markers = pack.get("skip_page_markers")
    if markers is not None and (
        not isinstance(markers, list) or not all(isinstance(m, str) for m in markers)
    ):
        raise LocaleError(
            f"locale pack for {tag} has an invalid 'skip_page_markers' list."
        )
    # Eras are a closed work taxonomy: derive the display map from the one
    # taxonomy pack instead of duplicating it in every pack.
    pack.setdefault(
        "series_groups",
        {
            entry_id: entry.display(tag)
            for entry_id, entry in vocabulary.load_series_groups().items()
        },
    )
    return pack


def label(key: str, language: str) -> str:
    """Value of one fixed label for `language`.

    `collected_prefix` is the legacy spelling of `collects`; a pack that still
    ships only the old key keeps working.
    """
    pack = load_locale(language)
    labels = pack.get("labels") or {}
    if key in labels:
        return str(labels[key])
    if key in LEGACY_LABELS and LEGACY_LABELS[key] in labels:
        return str(labels[LEGACY_LABELS[key]])
    for old, new in LEGACY_LABELS.items():
        if new == key and old in labels:
            return str(labels[old])
    raise LocaleError(
        f"locale pack for {pack['language']} has no label {key!r}. "
        "Add it to locales/<tag>.json."
    )


def canonical_publishers(language: str, pack_id: str | None = None) -> frozenset:
    """Market publishers plus the active taxonomy's imprints."""
    pack = load_locale(language)
    values = (pack.get("publishers") or {}).get("canonical") or []
    imprints = vocabulary.load_pack(pack_id).imprints
    return frozenset(str(v) for v in values) | frozenset(imprints)


def publisher_aliases(language: str) -> dict:
    """Casefolded alias → canonical publisher name for `language`."""
    pack = load_locale(language)
    aliases = (pack.get("publishers") or {}).get("aliases") or {}
    return {
        str(alias).strip().casefold(): str(canonical)
        for alias, canonical in aliases.items()
        if str(alias).strip()
    }


def canonical_publisher(name: str, language: str) -> str | None:
    """Canonical publisher for `name`, or None when the market does not accept it."""
    text = str(name or "").strip()
    if not text:
        return None
    folded = text.casefold()
    for canonical in canonical_publishers(language):
        if canonical.casefold() == folded:
            return canonical
    return publisher_aliases(language).get(folded)


def known_publisher(name: str, language: str) -> bool:
    """True when `name` is a canonical publisher or an accepted alias."""
    return canonical_publisher(name, language) is not None


def _shipped_packs() -> tuple[tuple[str, dict], ...]:
    """(canonical tag, pack) for every readable shipped pack, sorted by file name.

    Read directly from disk: validation of a CBZ must accept a publisher from
    any market the repository ships, even when the owner enabled one language.
    """
    packs = []
    for path in sorted(glob.glob(os.path.join(LOCALES_DIR, "*.json"))):
        try:
            with open(path, encoding="utf-8") as fh:
                pack = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(pack, dict):
            continue
        tag = str(pack.get("language") or "").strip()
        if tag:
            packs.append((tag, pack))
    return tuple(packs)


def _shipped_tags() -> tuple[str, ...]:
    """Canonical tags of the shipped packs, sorted by file name."""
    return tuple(tag for tag, _pack in _shipped_packs())


def canonical_publishers_any_market(pack_id: str | None = None) -> frozenset:
    """Every publisher accepted by any shipped pack, plus the pack imprints."""
    names = set(vocabulary.load_pack(pack_id).imprints)
    for _tag, pack in _shipped_packs():
        values = (pack.get("publishers") or {}).get("canonical") or []
        names.update(str(v) for v in values)
    return frozenset(names)


def known_publisher_any_market(name: str, pack_id: str | None = None) -> bool:
    """True when `name` is a publisher or alias of any shipped pack/imprint."""
    text = str(name or "").strip()
    if not text:
        return False
    if text in canonical_publishers_any_market(pack_id):
        return True
    folded = text.casefold()
    for _tag, pack in _shipped_packs():
        publishers = pack.get("publishers") or {}
        for canonical in publishers.get("canonical") or []:
            if str(canonical).strip().casefold() == folded:
                return True
        for alias in publishers.get("aliases") or {}:
            if str(alias).strip().casefold() == folded:
                return True
    return False


def gtin_accept(language: str) -> tuple:
    """Accepted GTIN code types for `language` (`ean13`, `upca`)."""
    pack = load_locale(language)
    values = (pack.get("gtin") or {}).get("accept") or DEFAULT_GTIN_ACCEPT
    return tuple(str(v).lower() for v in values)
