---
name: issue-research
description: Field-by-field rules for researching ONE comic issue and filling its research artifact (`<slug>.json`: title, credits, summary, characters, tags, story_arc, publisher, gtin), validating it, and reporting. Load it first when acting as @issue-researcher.
---

# Issue research — fill ONE research artifact

Everything below applies to **your single file only**. Never copy issue fields (title, credits, summary, characters, tags, mainchar, gtin, story_arc, series_group, month, year, number) from another issue, from the series cache, or from a file you saw earlier.

**Everything you need is in ONE file: your BRIEF packet.** It carries `RAW_FILE`, `JSON_PATH`, `ISSUE_NUMBER_IN_FILENAME`, `SCAN_BY_FILENAME`, the cached `series_info` block, the wikitext cheat sheet and the cover sidecar — all inline. One `read` gets you every input. The wikitext cheat sheet already holds `StoryTitle1`, whether `Synopsis1` is written (+ its full text), credits, cover date, `Event` and the parsed `Appearing1` — **do not fetch or parse wikitext yourself**. A sheet marked `NOT USABLE` means: use `websearch` for that issue.

## Workflow

1. `read` the BRIEF once. It inlines the cover sidecar, the `series_info` cache and the wikitext sheet — open no other input file (`COVER_MODE=sidecar`; with `none` there is no sidecar — see Missing vision).
2. Take the **stable** series fields from the packet's `## series_info` block: `nucleus`, `character`, `series`, `publisher`, `status`, `volume`, `year_end`, `format`, `one_shot`, `crossover` — copy them verbatim. A cache written before the English rename may use the Portuguese spellings (`nucleo`, `personagem`, `serie`, `oneshot`): map them to the English artifact keys. If that block says `MISSING`, stop and report it — the orchestrator owns series-level research. `series_group` is never in the cache: derive it per issue (see Field rules).
3. `./scripts/cli/create_json.sh --format <fmt> "<RAW_FILE>"` (skip if `JSON_PATH` already exists). Presets: `single-issue`, `annual`, `one-shot`, `tpb`, `hardcover`, `absolute`, `omnibus`, `graphic-novel`. Publisher is never pre-filled.
4. **Write the whole JSON in ONE `write` call.** Compose every field first, then issue a single `write` that creates `JSON_PATH` with the complete object — never assemble it from a sequence of `edit`s (each extra call is latency and a chance to drift). Then `./scripts/cli/validate_json.sh "<JSON_PATH>"`; fix each error with one targeted `edit` and re-run until exit 0. Never skip validation. Validation uses `metadata.language` to pick the locale pack; `--language` on `validate` overrides it for that run only.
5. Reply with the result block (bottom). Do **not** convert — the orchestrator converts the whole batch.

## JSON shape (complete — never grep the project source to reconstruct it)

```json
{
  "file": "<basename do RAW_FILE>",
  "sources": { "credits": ["<url>", "…"], "synopsis": ["<url>", "…"], "characters": ["<url>", "…"], "tags": [{ "tag": "<entity>", "url": "<url>" }] },
  "metadata": {
    "nucleus": null, "character": null, "series": null,
    "one_shot": false, "crossover": false,
    "filename": "", "title": "", "number": "", "volume": "", "year_end": "",
    "year": "", "month": "", "publisher": "DC Comics", "format": "Single Issue",
    "status": "Continuing", "series_group": "", "series_group_id": "",
    "alternate_series": "", "alternate_number": "",
    "story_arc": "", "story_arc_id": "", "story_arc_number": "", "story_arc_source": "", "summary": "",
    "writer": "", "penciller": "", "inker": "", "colorist": "", "letterer": "",
    "characters": "", "tags": "", "mainchar": "", "gtin": "",
    "language": "", "language_confidence": null, "language_pages": [], "language_source": ""
  },
  "notes": ""
}
```

- **`sources` is mandatory**: `credits`, `synopsis` and `characters` are lists of source URLs (strings), and `tags` is an optional list of `{"tag": "<entity>", "url": "<url>"}` objects that gives provenance to a tag which is not a character or an indexed entity. **At least one URL in `credits`/`synopsis`/`characters`** or the validator errors with `sources: at least one URL is required.` `sources.tags` does not count for that rule. Put the fandom page under `credits` and `synopsis`, plus whichever page you actually used for characters.
- **`language` / `language_confidence` / `language_pages` / `language_source`** — the edition language block. Copy it verbatim from `LANGUAGE` or from the packet's `## Detected language` block. It selects the locale pack during validation and becomes `LanguageISO` at conversion.
- **`year_end`** — required, 4 digits and ≥ `volume`, when `status` is `Ended` **and** `one_shot` is false; `""` when `status` is `Continuing`. It comes from `series_info`; if the block omits it, research the series' last issue year once and record the source in `notes`.
- **`status`** — only `Continuing` or `Ended`; from `series_info`, never guessed.
- **`nucleus` / `character`** — `nucleus` is a team/lane key (`Lanternas`, `Batman`, …) or `null`; a solo character gets `nucleus: null` + `character` set. Both come verbatim from `series_info`.
- **`mainchar`** — the **codename** (not the real name): `"Batman"`, `"Lanterna Verde"`, `"Liga da Justiça"`.
- **`series_group` / `story_arc`** — write the display name and the matching stable ID (`series_group_id`, `story_arc_id`); never fill one without the other. Eras are a closed list (`./scripts/cli/vocabulary.sh eras`). Story arcs are open: run `./scripts/cli/vocabulary.sh lookup "<name>"` for a known arc, or introduce a new one with `story_arc_source` (see Field rules).
- **`notes`** — free text; every escape hatch (the locale pack's `title_original` prefix + `'…'`, `collected_unconfirmed` + `: …`, scan watermark, synthesized summary) is recorded here. Read the pack (`locales/<tag>.json`) for the exact strings; never hardcode another language's prefix.

## Missing vision (`COVER_MODE=none`)
No sidecar exists because the model cannot see images. Take the title from `StoryTitle1` (in the metadata language), scan group from filename markers only, `gtin: ""`, and write the locale pack's `cover_not_inspected` label in `notes`. Never try OCR or any other workaround.

## Field rules

- `title` — in the metadata language (`LIBRARY_LANGUAGE`, or `metadata.language` when `METADATA_MODE=edition`); never `"Série #N"` / `"Series #N"`. Priority: (1) title from the cover sidecar (`COVER_MODE=sidecar`; with `none` skip to 2), (2) the published localized title for the edition's language, (3) a faithful translation of fandom `StoryTitle1` made by you, with the locale pack's `title_original` prefix + `'…'` in `notes`. **Never machine-translate a title** and never use OCR to "see" an image.
- `writer`, `penciller`, `inker`, `colorist`, `letterer` — from the wikitext cheat sheet (`Writer1_1`, `Penciler1_1`, `Inker1_1`, `Colorist1_1`, `Letterer1_1`); verify only if missing.
- `summary` — ≥ 30 chars, in the metadata language, from a real source. Source priority:
  1. fandom `Synopsis1` (translate; do not invent) — but only when it is actually written;
  2. a `websearch` recap/review of that exact issue (comicbookrevolution / thebatmanuniverse / batman-on-film …) — label it in `notes` as synthesized from reviews;
  3. dcuguide "Solicitation" as a last resort, explicitly marked as solicitation in `notes`. dcuguide usually carries `Synopsis Needed` and is **not** a synopsis source.
  - **Collected formats (TPB, Hardcover, Omnibus, Absolute, Graphic Novel):** end `summary` with a blank line + the locale pack's `collects` label: `Collects: <Series> (year) #N1-#N2` for `en-US` (`Coleta:` for pt-BR, `Enthält:` for de-DE). Multiple series comma-separated. Research the content first (guiadosquadrinhos / editorial page / Amazon synopsis of that volume; never invent); unconfirmable → the pack's `collected_unconfirmed` label + `: <reason>` in `notes`.
    - When the packet's `## WIKITEXT_SHEET` starts with `# Coleta —` it already holds every collected issue's number, title, credits and date: derive the collected line from it first and only search the web to confirm the range's edges. No collection sheet → websearch the volume's contents.
  - **Scans are exempt** (sidecar `scan_group` / marker in the raw filename; invariant: every scan carries `publisher: "DC Comics"`).
  - `validate_json.sh` blocks a collected non-scan summary without the line for the active locale.
- `characters` — real names only from `Appearing1` (strip codenames like Green Lantern / Lanterna Verde / Arsenal — those go to `tags`/`mainchar`).
- `tags` — must include every character (case-insensitive) plus codenames, locations, items.
  - **Never put in `tags`:** the issue's own title, a story-arc name, an event name (any spelling, alias or stable ID), or an era name. Tags are bulk-searchable entities (people, teams, places, concepts); titles belong in `title` (original in `notes`), events in `story_arc`, eras in `series_group`.
  - The validator derives the rules from data, not from a hand-written list: a tag equal to (or a close variant of) any name/alias/ID in the arc index and the open overlay is `TAG_ARC_*`; an era is `TAG_ERA`; another issue's title is a `[WARN] TAG_TITLE_ECHO`.
  - **Every tag needs provenance.** It passes when it is a character in `metadata.characters`, an entity already in `DATA_DIR/vocabulary/tags.index.json`, or declared in `sources.tags` with an http(s) URL; otherwise it is `TAG_UNSOURCED` (error). `series`, `alternate_series` and `mainchar` may repeat in tags — they are legitimate entity names, never a reason to reject one.
  - Run `./scripts/cli/vocabulary.sh index` only **after** the batch is converted, never right after writing an artifact to silence `TAG_UNSOURCED`. When in doubt, leave a questionable tag out: a missing tag is free, a denied one is a validation error.
- `story_arc` — **only multi-series events** (must span ≥2 series — the Komga reading-list use case):
  1. single-series arcs and solo character arcs → always `""` (note them in `notes` instead);
  2. fill even if only our series is downloaded, but only when you have the real event name + source;
  3. write the `LIBRARY_LANGUAGE` display into `story_arc` and the stable ID into `story_arc_id`; the display must be **byte-identical** across every issue of the event;
  4. **known arc:** run `./scripts/cli/vocabulary.sh lookup "<name>"`. A match returns the stable `id` and the canonical `name` for the library language — use exactly those two values. Never invent an ID;
  5. **new arc:** the vocabulary is open. If the event is real, multi-series and you have a source URL, write the published name (never machine-translated) in `story_arc`, its `slug` from `lookup` in `story_arc_id`, and the source URL in `story_arc_source`. Without a source, leave all three empty and put the name in `notes`;
  6. no prefixes (`Evento DC:`, `Batman:`); the original published name + source also go in `notes`;
  7. **never invent** — if unsure, `""`. Collected editions (TPB/Omnibus/GN) that are the event's content on disk **also qualify** — reading-list completeness (e.g. the *Zero Hora* TPB, *Flash de Dois Mundos* #123, *Lanterna Verde* #040);
  8. **a tie-in that is its own series** — its `Series` name already contains the event name (e.g. `Terrores dos Cavaleiros: Asa Noturna`) → always `""`: the series folder already groups it and a reading list mirroring a single series is noise (overrides rule 2; that rule is for tie-ins inside *regular* series).
  - A name close to a known arc produces a `[WARN]` with the existing name and ID; use the existing pair when it is the same event.
- `month` — no zero-pad; `filename` = `Lanterna Verde #NNN`.
- `publisher` — the canonical name from the edition market's locale pack (`locales/<tag>.json`): pt-BR `DC Comics`, `Panini Comics`, `Eaglemoss Collections`, `Editora Abril`; en-US `DC Comics`, `DC Black Label`, `DC Vertigo`, `DC Universe`; de-DE `DC Comics`, `DC Black Label`, `Panini Deutschland`, `Panini Verlags GmbH`. Accepted aliases (`Panini`, `Abril`, `DC`, …) resolve to the canonical value. If scan-group scan → original US publisher via fandom research; cross-check `series_info` cache for homogeneous series batches.
- `series_group` — the era of **this issue's original content**, from its publication date. Write the `LIBRARY_LANGUAGE` display into `series_group` and the stable ID into `series_group_id`. The list is closed: run `./scripts/cli/vocabulary.sh eras` for the IDs, localized names and period of each era (9 entries).
  - `""` only when the work genuinely fits no era (very rare); then `series_group_id` is `""` too.
  - Brazilian collected editions (Sagas, DC Deluxe, Lendas) use the era of the **original American content** they reprint, never their Brazilian publication date.
  - Never from the series/title: `Lanterna Verde: Renascimento` is a book title, not proof of era — a collected edition takes the era of the content it reprints, not the marketing banner on the cover.
  - Never from the series cache: one run can cross eras (e.g. Asa Noturna (2016-): Renascimento → Fronteira Infinita), so the era belongs to each issue.
- `gtin` — **scans: `""` immediately** (no barcode read, no ISBN/ASIN/GTIN lookup — the cover was still read by @cover-reader).
  - Format (validated): **13 digits** (EAN-13 / ISBN-13) or **12 digits** (UPC-A), check digit verified. ISBN-10, 14-digit codes with leading zeros and any other length fail. Never from OCR.
  - Legitimate editions: barcode digits from the cover sidecar — @cover-reader read this edition's own back cover, authoritative, **no web confirmation required**. Sidecar empty → at most one web source, for the exact edition.
  - Fill only on exact edition match (series + number + year); else `""`. A wrong GTIN is worse than no GTIN.
- **`scan_group`** — the watermark seen on the cover (Darkseid Club, HQsOnline, GibiHQ, Os Impossíveis, Zona Fantasma, Bau-SQ, …), from the sidecar (or the raw filename marker when the sidecar is empty):
  - A scan has no trackable product → `gtin: ""` and `publisher: "DC Comics"` (the original US publisher), always.
  - The scan group goes **only in `notes`** — never in the CBZ filename, never in `tags`.

## cover_lookup (last resort only)
Not used by default (prior batches returned `confidence=none` on GibiHQ/Os Impossíveis scans). Only when title/publisher cannot be found anywhere else: run `./scripts/cli/cover_lookup.sh preflight` once; if `"any": false`, never call it; stop after 2 consecutive `confidence: "none"` in the same series/scan group.

## Research rules
- **Never invent data** — a field not found in one of the allowed sources stays empty.
- **Allowed sources** (only these; anything else → empty field or a gap note in `notes`). The edition's language selects the set:
  - **en-US:** dc.fandom.com (API/wikitext, already parsed in your packet), dc.com, comicvine.gamespot.com (HTTP 403 → `websearch` snippets), comics.org (Grand Comics Database), leagueofcomicgeeks.com (UPC, 403 → snippets), comicbookherald.com (reading orders).
  - **pt-BR:** guiadosquadrinhos.com (Brazilian editions, GTIN; 403 → `websearch` snippets), dc.fandom.com including `/pt-br` (Portuguese credits/titles/synopses), panini.com.br (Panini editions, GTIN), amazon.com.br (GTIN; 403 → snippets), comicbookherald.com (reading orders).
  - **de-DE:** de.wikipedia.org (publication history), panini.de (Panini Deutschland editions, synopses, GTIN), comicguide.de (German series/issue database), deutschercomicguide.de (editions, cover dates, contents), dc.fandom.com (English credits/story title, only when no German source exists).
- **Name rules:** use the published localized name first; the original published name when no localized name exists; never machine-translate a series, title or event name. Record the original in `notes` with the locale pack's `title_original` prefix + `'…'`.
- The locale pack (`locales/<tag>.json`) lists the research sources for the edition's market. Eras and known story arcs come from `./scripts/cli/vocabulary.sh` (`eras`, `lookup`). When that market has weak sources, research from English sources and say so in `notes`: `Source language: en-US — no <language> source found.`
- GTIN: 12-digit UPC-A or 13-digit EAN-13/ISBN-13 with a valid check digit (enforced by `validate_json.sh`). ISBN-10 is not accepted.
- Never create ad-hoc scripts — `scripts/cli/*.sh` only. Parallelize independent `websearch`/`webfetch` calls in one message.
- Never call `describe_image`; never use OCR to see an image. You do not look at images at all — @cover-reader already did.

## More constraints
- `series` and folder names use the canonical series name: the published localized name when one exists, otherwise the original published name. **Never machine-translate a series name.** For an existing series, `./scripts/cli/series.sh lookup "<name>" --volume YYYY` returns the registry's display name — use it verbatim so a variant spelling cannot create a second series.
- `title` follows the metadata language — priority: (1) title from the cover sidecar, (2) the published localized title, (3) a faithful translation of `StoryTitle1` by you + `Título original: '…'` / `Original title: '…'` / `Originaltitel: '…'` in `notes` — never `"Série #N"`, never a machine translation.
  - Fallback when `StoryTitle1` is empty (routine for annuals/specials): use the official DC solicitation headline (dc.com / previewsworld.com / CBR solicit — one search per series, not per issue — the orchestrator may already have noted it), render it faithfully in the metadata language and record the locale pack's `official_solicitation_title` prefix + `'…'` in `notes`; never invent one and never OCR it off the cover.
- CBZ filenames must not contain scan group markers (ZonaFantasma, HQsOnline, etc.)
- Cross-file consistency (same series with divergent `volume`/`year_end`/`status`, duplicate `filename`, …) is checked **by the orchestrator** over the whole batch via `convert_batch.sh`. Keep the stable series fields exactly as `series_info` gives them, so your JSON agrees with your siblings'.

## Result block (your final message — keep it this short)
```
RESULT <BRIEF file name>
JSON: <JSON_PATH> | VALID (validate_json exit 0)   [or: ERROR | <reason>]
Sources: <wikitext / websearch / review site …>
Notes: <gaps, synopsis synthesized from reviews, title translated, anything the owner must check>
Validator warnings: <every [WARN] text, or none>
```
