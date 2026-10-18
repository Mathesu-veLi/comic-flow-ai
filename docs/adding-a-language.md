# Adding a language

This guide is for a contributor who wants the pipeline to support one more edition
language. It is the step-by-step companion to
[`docs/architecture/language-and-schema.md`](architecture/language-and-schema.md)
sections 4 and 7–9; when the two disagree, the contract wins.

Adding a language is **a data task, not a Python task**. The only code-side edit is the
configuration that lists the supported tags. Everything the pipeline needs — OCR and
identification codes, fixed labels, publishers, GTIN rules, page markers and research
sources — lives in one JSON file under `locales/`.

The three current packs are the reference:

```
locales/en-us.json
locales/pt-br.json
locales/de-de.json
```

---

## 1. Choose the tag

Use a full BCP 47 tag with a region: `fr-FR`, `es-ES`, `it-IT`, `ja-JP`. The pipeline does
not guess a region (`pt` is not accepted; `pt-BR` is).

The file name is the **lowercase** tag (`locales/fr-fr.json`); the `language` field inside
the pack keeps the canonical case (`fr-FR`). This case split is fixed by the contract:
locale files, `LanguageISO` and cache keys are lowercase, while configuration and metadata
use the canonical tag.

---

## 2. Create the pack

```bash
cp locales/en-us.json locales/fr-fr.json
```

Then fill every key. The loader rejects a pack that is missing a required key, and
`SUPPORTED_LANGUAGES` rejects a tag whose file is missing or whose `language` field does
not match the configured tag.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `language` | string | yes | Canonical tag (`fr-FR`). Must match the configured tag exactly. |
| `tesseract` | string | yes | Tesseract code used for OCR (`fra`). |
| `langid` | string | yes | `langid` code used for identification (`fr`). |
| `labels` | object | yes | Fixed strings (see below). Every key in `scripts/locales.py::REQUIRED_LABELS` is mandatory. |
| `publishers.canonical` | array | yes | Publishers accepted for that market. |
| `publishers.aliases` | object | yes | Spelling accepted in input, mapped to a canonical value. |
| `gtin.preferred` | string | yes | Preferred code type (`ean13`). |
| `gtin.accept` | array | yes | Accepted code types (`ean13`, `upca`). |
| `gtin.reject` | array | yes | Code types documented as rejected (`isbn10`). |
| `gtin.note` | string | no | Human-readable note used by the validator message. |
| `skip_page_markers` | array | yes | Strings that identify credits/ads/scan headers during page sampling. |
| `research_sources` | array | yes | Domains useful for that market. |

### 2.1 Labels

Copy the English keys and translate only the **values**. These strings are emitted by the
pipeline and quoted by the researcher:

| Key | Used for |
|---|---|
| `annual` | The annual marker in a filename or note. |
| `one_shot` | The one-shot marker. |
| `chapter_part` | Part marker inside an issue (`Part 1`). |
| `chapter` | Chapter marker. |
| `collects` | Prefix of the collected-edition line in a TPB/Omnibus summary (`Collects:`). |
| `collected_unconfirmed` | Prefix used when the collected contents could not be confirmed. |
| `title_original` | Note prefix for the original title. |
| `title_english_kept` | Note prefix for an English title kept in the metadata. |
| `official_solicitation_title` | Note prefix for an official solicitation headline. |
| `cover_not_inspected` | Note written when the model has no vision and the cover was not read. |
| `unknown_language` | Value used when the edition language could not be determined. |

`collected_prefix` is the legacy spelling of `collects`. Keep it in the pack while the
readers still accept it; new writers use `collects`.

Do **not** put era names or story-arc names in the pack. Eras are closed data in
`data/taxonomy/dc/series_groups.json`; story arcs are open and introduced by a validated
research artifact with a source URL.

### 2.2 Publishers

`publishers.canonical` is the closed list for that market. `publishers.aliases` maps
accepted spellings to the canonical value. The DC imprints in the active taxonomy pack
(`DC Comics`, `DC Black Label`, `DC Vertigo`, `DC Universe`) are accepted in every
language and do not need to be repeated. `locales.known_publisher_any_market()` accepts
the union of every shipped pack's publishers plus the imprints, which is what
`verify_cbz.sh` validates against.

`Format` and `Status` are canonical identifiers from `scripts/constants.py`. A pack adds
market publishers; it never translates an enum value. Publisher is edition data; the
era/arc taxonomy belongs to the work and is never selected by publisher.

### 2.3 GTIN

Most markets accept EAN-13 and UPC-A and reject ISBN-10. Keep the two arrays consistent
with `gtin.preferred`: the validator checks the code type it sees against `accept`, and
uses `note` in the error message when the check digit is wrong.

### 2.4 Skip-page markers

The sampler OCRs a few interior pages to find the edition language. A page that is a
credits block, an ad or a scan header is not useful. Add the words that appear in that
market's comics (`impressum`, `werbung`, `expediente`, `publicidade`, …). The neutral
markers `advertisement` and `scan` are always applied, so do not duplicate them unless the
market spelling differs.

### 2.5 Research sources

List the domains a researcher can actually use for that market. This is documentation for
the agents, not a whitelist: `docs/research-workflow.md` and the locale skill decide the
order. Prefer a national edition database plus the local publisher site, and keep
`dc.fandom.com` as the fallback for credits and story titles.

---

## 3. Register the language

Add the canonical tag to `SUPPORTED_LANGUAGES` in your local `config.py` (never commit
`config.py`):

```python
SUPPORTED_LANGUAGES = ("en-US", "pt-BR", "de-DE", "fr-FR")
```

`config.example.py` ships the three initial languages; update it only if the new language
should be on by default for every user.

A language does not have to be `LIBRARY_LANGUAGE`. `LIBRARY_LANGUAGE` is the language of
your catalogue (series names, folders, `Series`); `metadata.language` is the edition
language. A French edition can live in a pt-BR library.

---

## 4. Install the OCR pack

Detection is mandatory and uses Tesseract. Install the language data for every tag in
`SUPPORTED_LANGUAGES`:

```bash
# CachyOS / Arch
sudo pacman -S tesseract-data-fra

# Debian / Ubuntu
sudo apt install tesseract-ocr-fra

tesseract --list-langs
```

`prepare` fails with an explicit message when a configured language has no Tesseract pack.
The `langid` package needs no extra data: it ships its own models, and the pack's `langid`
code selects the candidate set.

---

## 5. Add tests and fixtures

A language is supported only when it is tested. Add, in the existing files:

- **`tests/test_locales.py`** — the pack loads with the canonical and lowercase tag, every
  `REQUIRED_LABELS` key is non-empty, one localized label matches, and an unsupported tag
  is rejected.
- **`tests/test_detect_language.py`** — an OCR text fixture in the new language is detected
  with a confidence above the threshold, and a short/ambiguous sample is **not** accepted
  (the detector must stay conservative).
- **`tests/conftest.py`** — a research-artifact fixture in the new language (or a
  parametrized `valid` fixture), including the `LanguageISO` casing rule.
- **`tests/test_validate.py`** — one accepted artifact and one rejected case per
  language-specific rule (publisher alias, GTIN, label).

Fixtures live under `tests/fixtures/`; keep them small and deterministic. Never commit a
real comic page.

---

## 6. Validation checklist

Run from the project root with the venv active:

```bash
source .venv/bin/activate

python -c "from scripts import locales; print(locales.load_locale('fr-FR'))"
python -c "from scripts import config_compat; print(config_compat.supported_languages())"
tesseract --list-langs
python -m pytest tests/test_locales.py tests/test_detect_language.py -q
python -m pytest tests/ -q
```

Then run one real edition through the pipeline and confirm:

1. `prepare_batch.sh --language fr-FR <raw>` writes a probe with `language_source`
   `tesseract` (or `override` when you pass `--language`) and a confidence ≥ the threshold.
2. The research artifact validates: `./scripts/cli/validate_json.sh <slug>.json`.
3. The converted CBZ has `LanguageISO` `fr-fr` (lowercase) and the summary in the
   configured metadata language.
4. `./scripts/cli/series.sh lookup "<series>" --volume YYYY` returns the canonical series
   name in `LIBRARY_LANGUAGE`.

If the market has weak sources, follow the fallback in contract section 8: research from
English sources, say so in `notes` (`Source language: en-US — no <language> source
found.`), and never machine-translate a title or a series name.

---

## 7. Non-Latin scripts

Mojibake detection is script-neutral: it flags only U+FFFD, control characters and obvious
UTF-8-as-Latin-1 sequences. Valid CJK, Cyrillic, Greek or Arabic text is not corruption.

Script-specific tokenization, transliteration and search normalization are future work.
Adding such a language is gated on them (contract section 7); do not weaken the mojibake
guard to make a pack pass.

---

## 8. What not to do

- **Do not add a `if language == ...` branch to Python.** If the pack cannot express the
  rule, the pack schema is missing a component — change the schema and the contract
  together.
- **Do not translate enum values** (`Format`, `Status`), publisher names or stable IDs.
- **Do not duplicate vocabulary** (eras, story arcs) in the pack.
- **Do not machine-translate** series names, issue titles or event names. Use the published
  localized name; if none exists, keep the original.
- **Do not edit `config.py` in a commit.** It holds paths and API keys; only
  `config.example.py` is tracked.
