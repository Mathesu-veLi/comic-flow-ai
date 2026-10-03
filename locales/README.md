# Locale packs

A locale pack is the data one language needs in order to be supported by the
pipeline. The binding rules are in
[`docs/architecture/language-and-schema.md`](../docs/architecture/language-and-schema.md),
section 7; this file records where the packs live and how validation reads them.

## Location and naming

Packs live at the repository root, one file per supported language, named with the
lowercase BCP 47 tag:

```
locales/pt-br.json
locales/en-us.json
locales/de-de.json
```

The canonical case (`pt-BR`) is stored in the pack's `language` field; the file
name is lowercase because the contract fixes lowercase names for locale files,
`LanguageISO` and cache keys. `scripts/locales.py` maps a canonical tag to its
file and rejects anything outside `SUPPORTED_LANGUAGES` (`pt`, `de`, `pt_br` and
`PT-br` are not guessed).

## Pack contents

| Key | Type | Meaning |
|---|---|---|
| `language` | string | Canonical BCP 47 tag (`pt-BR`). Must match the requested tag. |
| `tesseract` | string | Tesseract code used for OCR/detection (`por`, `eng`, `deu`). |
| `labels` | object | Fixed strings the pipeline emits. `annual`, `one_shot`, `collected_prefix`, `collected_unconfirmed`, `unknown_language`. |
| `publishers.canonical` | array | Publishers accepted for that market. |
| `publishers.aliases` | object | Spelling accepted in input and resolved to its canonical value. |
| `gtin.preferred` | string | Preferred code type (`ean13`). |
| `gtin.accept` | array | Accepted code types (`ean13`, `upca`). |
| `gtin.reject` | array | Code types documented as rejected (`isbn10`). |
| `story_arcs` | object | Stable StoryArc ID → localized display name (`{"zero_hour": "Hora Zero"}`). |
| `series_groups` | object | Stable SeriesGroup ID → localized display name (`{"pre_crisis": "Pré-Crise"}`). |
| `skip_page_markers` | array | Strings that identify credits/ads/scan headers during sampling. |
| `research_sources` | array | Domains useful for that market. |

`Publisher`, `Format` and `Status` remain canonical identifiers from
`scripts/constants.py`; a pack adds market publishers and aliases, it never
translates an enum value. `StoryArc` and `SeriesGroup` values use the
`LIBRARY_LANGUAGE` display, so the Komga join keys do not split; each pack maps
the stable IDs from `scripts/constants.py` (`STORYARC_EVENTS`, `SERIESGROUP_REGISTRY`)
to the published display in that language. The research artifact pairs the display
with the ID (`metadata.story_arc_id`, `metadata.series_group_id`).

## What validation consumes today

`scripts/research.py::_validate` selects a pack from `metadata.language`, falling
back to `LIBRARY_LANGUAGE`, and reads:

- `labels.collected_prefix` and `labels.collected_unconfirmed` for the
  collected-edition summary line. A language whose pack has no prefix is not
  required to use one.
- `publishers.canonical` and `publishers.aliases`, together with the global DC
  names (`DC Comics`, `DC Black Label`, `DC Vertigo`, `DC Universe`).
- `gtin.accept` to decide which code types are valid.
- `story_arcs` and `series_groups` for the localized display names; validation also
  accepts the stable ID and the `LIBRARY_LANGUAGE` display. The authoritative ID
  registry stays in `scripts/constants.py`.

## Non-Latin scripts

Mojibake detection is script-neutral: it flags only U+FFFD, control characters
and obvious UTF-8-as-Latin-1 sequences. Valid CJK, Cyrillic, Greek or Arabic text
is not corruption. Script-specific tokenization, transliteration and search
normalization are future work; adding a non-Latin language is gated on them
(contract section 7).
