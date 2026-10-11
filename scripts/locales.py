"""
locales.py — locale packs for the supported library languages.

A pack is tracked data at `locales/<lowercase-tag>.json`
(docs/architecture/language-and-schema.md, section 7). This module loads it,
validates the tag and exposes the labels, publishers and GTIN rules validation
needs. A configured language without a complete pack is an error, never a silent
downgrade.
"""

import json
import os

from scripts import config_compat, vocabulary

LOCALES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales"
)

GLOBAL_DC_PUBLISHERS = frozenset({
    "DC Comics",
    "DC Black Label",
    "DC Vertigo",
    "DC Universe",
})

DEFAULT_GTIN_ACCEPT = ("ean13", "upca")


class LocaleError(RuntimeError):
    """A language is unsupported or its locale pack is missing/incomplete."""


def supported_languages() -> tuple:
    """Languages configured as supported, in configuration order."""
    return tuple(config_compat.supported_languages())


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
    # Eras are closed publisher taxonomy: derive the display map from the one
    # tracked vocabulary file instead of duplicating it in every pack.
    pack.setdefault(
        "series_groups",
        {
            entry_id: entry.display(tag)
            for entry_id, entry in vocabulary.load_series_groups().items()
        },
    )
    return pack


def label(key: str, language: str) -> str:
    """Value of one fixed label for `language`."""
    pack = load_locale(language)
    labels = pack.get("labels") or {}
    if key not in labels:
        raise LocaleError(
            f"locale pack for {pack['language']} has no label {key!r}. "
            "Add it to locales/<tag>.json."
        )
    return str(labels[key])


def canonical_publishers(language: str) -> frozenset:
    """Canonical publisher names accepted for `language` (plus global DC names)."""
    pack = load_locale(language)
    values = (pack.get("publishers") or {}).get("canonical") or []
    return frozenset(str(v) for v in values) | GLOBAL_DC_PUBLISHERS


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


def gtin_accept(language: str) -> tuple:
    """Accepted GTIN code types for `language` (`ean13`, `upca`)."""
    pack = load_locale(language)
    values = (pack.get("gtin") or {}).get("accept") or DEFAULT_GTIN_ACCEPT
    return tuple(str(v).lower() for v in values)
