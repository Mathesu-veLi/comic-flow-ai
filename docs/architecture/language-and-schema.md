# Language and Schema Contract

This document is the binding contract for sessions 1–8. It defines how the pipeline
handles languages, how series names are canonicalized, and how Portuguese schema keys
move to English. When another document disagrees with this one on those subjects, this
document wins until that document is updated.

The document is descriptive: it changes no code and no configuration.

## Relationship to the existing documentation

The current docs hardcode Brazilian Portuguese because the current library is pt-BR:
`docs/comicinfo.md` requires PT-BR titles and summaries, `docs/research-workflow.md`
requires a Portuguese `serie`, and `process_cbz.py` writes `LanguageISO` as `pt-br`.
Those rules stay valid while `LIBRARY_LANGUAGE` is `pt-BR` and `METADATA_MODE` is
`library` (the default). This contract generalizes them; it does not repeal them.

---

## 1. Goal and non-goals

**Goal.** One library, editions in several languages, and metadata whose language is
explicit and reproducible. Every artifact has exactly one language role: the library
language, the edition language, or a language-neutral identifier.

| In scope | Out of scope (for now) |
|---|---|
| DC Comics editions in any supported language | Publishers other than DC and its licensed local publishers. The schema is publisher-neutral, but only DC-era labels and DC publisher lists ship in the initial locale packs. |
| Canonical series identity across languages | Renaming, moving, rewriting or deleting anything that already exists in the user's library. |
| Language detection of downloaded editions | Reading order. `order/` is personal, untracked data and its schema is untouched; the directory was renamed from `ordem/` but its JSON contents stay Portuguese and local. |
| English schema keys with legacy Portuguese readers | Machine translation of series names or issue titles. |
| Migration of cache JSONs on explicit request | Migrating CBZs, `ComicInfo.xml`, folders, `series.json` or `docs/migrations/*`. |

Two rules cut across everything below:

1. **No machine translation.** A series name is either a published localized name or the
   original published name. An issue title is either a published localized title or a
   faithful, evidence-backed translation made by the researcher from the issue's own
   sources; it is never produced by an automatic translation service.
2. **The library is read-only.** Existing CBZs, `ComicInfo.xml` files, series folders,
   `series.json` files and existing metadata are never renamed, moved, rewritten or
   deleted. The pipeline may only add new files at a resolved destination and create a
   `series.json` in a folder it is creating.

---

## 2. Language model

| Term | Meaning | Values |
|---|---|---|
| `LIBRARY_LANGUAGE` | Canonical language of the library: the language of cataloguing, display names and structural values. | BCP 47. **Required**, with no default. The owner sets it in `config.py`; this repository uses `pt-BR`. |
| `EDITION_LANGUAGE` | Language of one specific edition (the physical/digital book being processed). It is a per-file property, not a global setting. | BCP 47. **No default**: an unknown edition stays empty until a human confirms it. |
| `METADATA_MODE` | Which language the free-text metadata is written in. | `library` (default) or `edition`. |
| `SUPPORTED_LANGUAGES` | Languages that have a complete locale pack (section 7). Only these may appear as `EDITION_LANGUAGE` or as a `--language` override. | `en-US`, `pt-BR`, `de-DE` initially. |
| `metadata.language` | Stored edition language of the research artifact. | BCP 47, canonical case (`pt-BR`). Empty when the edition language is unknown. |
| `LanguageISO` | ComicInfo field that describes the language of the edition's content. | Lowercase BCP 47 (`pt-br`, `de-de`, `en-us`). Derived from `metadata.language`; **omitted** when it is empty. |

### Casing and normalization

- JSON, config and the registry use canonical BCP 47 case: `pt-BR`, `de-DE`, `en-US`.
- `LanguageISO`, locale file names and cache keys use lowercase: `pt-br`, `de-de`, `en-us`.
- `pt_br`, `PT-br`, `pt`, `de` are invalid. Readers normalize and reject, they never
  guess a region.
- `LanguageISO` is the lowercase form of `metadata.language`. When the edition language
  is unknown, `metadata.language` stays empty and `LanguageISO` is omitted; neither falls
  back to `LIBRARY_LANGUAGE`. Conversion is blocked until `--language` or
  `research.py set-language` records a confirmed tag.

`LIBRARY_LANGUAGE` is required. The public `config.example.py` ships it empty, and the
pipeline refuses to run with a clear error until the owner sets it. There is no silent
default: a Brazilian default is exactly the assumption a public tool must not make.

### `METADATA_MODE`

| Mode | Free-text metadata | Edition language |
|---|---|---|
| `library` (default) | Written in `LIBRARY_LANGUAGE`. | Recorded in `metadata.language` and `LanguageISO`, and never used to pick the metadata language. |
| `edition` | Written in `metadata.language`. The edition language must be confirmed before conversion, so there is no fallback. | Recorded in `metadata.language` and `LanguageISO`; drives the free-text fields. |

The mode applies to new conversions only. Changing it never rewrites an existing CBZ or
`ComicInfo.xml`.

### Which fields follow which language

| Field group | Language |
|---|---|
| `Series`, `AlternateSeries` | Canonical series display name (section 4). Never translated. |
| `StoryArc`, `StoryArcNumber`, `SeriesGroup` | `LIBRARY_LANGUAGE` canonical display value, in every mode. These are Komga join keys: a translated value would split reading lists and era groups. The research artifact also carries the language-neutral stable ID (`metadata.story_arc_id`, `metadata.series_group_id`). Eras are a closed vocabulary; story arcs are open and may be introduced by a sourced research artifact. |
| `Publisher` | Canonical publisher name from the edition market's locale pack (`publishers.canonical`) or the active taxonomy pack's `imprints`. Validated, never translated, and never used to select the taxonomy. |
| `Format`, `Status` | Canonical enum value from `scripts/constants.py`. English identifiers are never translated. |
| `Title`, `Summary`, `Characters`, `Tags`, `MainCharacterOrTeam` | The `METADATA_MODE` language. |
| `Writer`, `Penciller`, `Inker`, `Colorist`, `Letterer` | As published. Personal names are never translated. |
| `Number`, `Volume`, `Year`, `Month`, `GTIN` | Language-neutral. ASCII digits only. |
| `LanguageISO` | Lowercase edition language, independent of the mode. |

`metadata.language` is stored even when `METADATA_MODE=library`: the edition language is
information about the book, not about the catalogue.

---

## 3. Language detection

Detection runs **after download and inside `prepare`**, before the cover read and before
any research. The raw file is already in `INPUT_DIR` and its pages are reachable.

### Sampling

1. Enumerate the interior pages: exclude the first page (cover or cover reprint) and the
   last page (back cover/ads).
2. Discard pages that are credits, ads, scan-group headers or splash pages. A page is
   discarded when its OCR text has fewer than 20 letters, or when it contains a marker
   listed in the active locale pack's `skip_page_markers`.
3. From the remaining pages, take up to **5** pages, evenly spaced and deterministically
   chosen. The same file always yields the same sample.
4. If fewer than 3 usable pages remain, the detection is inconclusive (see below).

### OCR and identification

- **Tesseract is mandatory.** Detection uses the system `tesseract` binary in text mode
  with every installed pack of `SUPPORTED_LANGUAGES` (`eng+por+deu`), so the OCR is not
  biased toward one language. If the binary or a required pack is missing, `prepare`
  fails with an explicit error; it never silently skips detection.
- **Identification uses `langid`** (language-identification library) restricted to
  `SUPPORTED_LANGUAGES`. The library is not yet a project dependency; the session that
  implements detection adds it to `requirements.txt` together with Tesseract's system
  packages.
- Each sampled page votes for one language; the vote is decided by majority across the
  pages.
- A page whose global `langid` top language is not in `SUPPORTED_LANGUAGES` does not vote.
  This prevents a French or Dutch edition from being labelled as the best supported
  language.
- The winner needs **at least 3 agreeing pages** (or a strict majority when fewer than 5
  pages were usable) **and** a confidence of **at least 0.80** for the winning language.
- `langid` returns negative log-likelihoods (higher is better) that grow with the text
  length. The confidence is the margin between the top two supported languages divided by
  the page's letter count, clamped to `[0, 1]`:
  `min(1, max(0, (score_best - score_second) / letters))`. It is the mean of the winning
  pages' page-level confidence, rounded to two decimals.

### Outcomes

| Situation | `metadata.language` | `language_source` | Confidence | Handling |
|---|---|---|---|---|
| Winner passes both thresholds | Winner | `tesseract` | Measured confidence | Accepted. |
| Tie or no usable text | Empty | `tesseract` (tie) or `default` (no text) | `0.0` | Listed as `needs_review`; nothing is persisted. The batch continues. |
| Low confidence or too few pages | **Not persisted**; the best guess stays diagnostic in the brief | `tesseract` | Measured confidence | Listed as `needs_review`. The batch continues. |
| User passes `--language` | The override | `override` | `1.0` | Accepted; detection is skipped. |
| User consents to a vision check | Vision result | `vision` | `1.0` | Accepted. |

### Failure handling and consent

- An inconclusive detection **never blocks the batch**. The file is listed under
  `needs_review` in the `prepare` summary and in the queue view, and can be corrected
  later with `--language` or `research.py set-language`.
- The best guess is diagnostic only. A `default` outcome, a tie or a low-confidence
  Tesseract result is never written to `metadata.language` or to the probe cache as
  fact; the research artifact stays without a language and conversion is blocked until a
  human confirms the tag.
- **Vision fallback is never automatic.** It runs only after an explicit user "yes" in the
  current conversation, is limited to the pages already sampled (or the cover when the
  pages are unreadable), and is recorded as `language_source: "vision"`. A "no" is
  remembered for the batch and the file stays in `needs_review`.
- The vision fallback is a language check, not a general OCR path; it never replaces
  Tesseract for text extraction.

### Override

`--language <bcp47>` is an optional flag on `prepare` and on `research`.

- It must be a member of `SUPPORTED_LANGUAGES`; an unsupported tag is rejected with the
  supported list and a pointer to `docs/adding-a-language.md`.
- It writes `language_source: "override"` and confidence `1.0` and skips detection.
- On `research` it is the recovery path for a file whose probe is missing or wrong.

### Stored fields

All four fields live under `metadata` in the research artifact `<slug>.json`.

| Field | Type | Meaning |
|---|---|---|
| `language` | string | Edition language, canonical BCP 47 case (`pt-BR`). |
| `language_confidence` | number | Mean page-level confidence (the normalized margin above), `0.0`–`1.0`; `1.0` for an override or a consented vision result. |
| `language_pages` | array of integers | 1-based page numbers whose OCR text contributed to the vote. Empty when no page was usable. |
| `language_source` | string | `tesseract`, `vision`, `override` or `default`. |

The probe cache is local, untracked state at
`.data/cache/languages/<slug>.json`; `prepare` writes it only for an accepted result, and
`research` copies an accepted probe into `metadata`. A `default` or low-confidence probe
is ignored on read, so a stale guess can never become the edition language. The fields
above are the durable copy. The queue's five phases (section 5.3) are unchanged by
detection.

---

## 4. Canonical series names

A series is an entity with a stable identity, independently of the language of any one
edition. The registry is local, untracked state under `DATA_DIR`
(`.data/series/index.json`); it is never written into the library.

### Identity record

```json
{
  "id": "nightwing-1996",
  "canonical_language": "pt-BR",
  "original_language": "en-US",
  "original_name": "Nightwing",
  "names": {
    "pt-BR": "Asa Noturna",
    "en-US": "Nightwing"
  },
  "volume": "1996",
  "folders": ["Batman/Dick Grayson/Asa Noturna (1996-)"]
}
```

| Field | Rule |
|---|---|
| `id` | Stable ASCII slug, assigned once at creation as `<slug(original_name)>-<volume year>`. It never changes, even when names are added or the library language changes. It is the cross-language join key. |
| `canonical_language` | BCP 47 tag of the name that is displayed and written to `Series`. |
| `original_language` | Language in which the work was first published. |
| `original_name` | The name as first published. Never translated. |
| `names` | Map of BCP 47 tag to the **published** name in that language. Only verified published names; no translations, no transliterations, no fan names. |
| `volume` | Local routing field: year of the series' first issue, used to tell two same-name series apart. |
| `folders` | Local routing field: library-relative POSIX paths registered for the series. The first one that still exists on disk is reused; it is never renamed or moved. |

### Display rule

```
display_name = names[canonical_language] if present else original_name
```

`display_name` is what goes into `Series`, `AlternateSeries` and the new-series folder
name. `series.json`'s `name` follows the same rule. When the record has a folder that
still exists on disk, the router reuses that folder instead of recomputing it, so a later
research pass can never split one series into two folders.

### New series

`canonical_language` is `LIBRARY_LANGUAGE`. `names[LIBRARY_LANGUAGE]` must be a published
localized name; when the work was never published in that language, the record keeps the
original published name and `canonical_language` becomes `original_language`. A missing
localized edition is not a reason to translate.

### Existing series

**Existing folders are never renamed by the pipeline.** When the registry is first built
for an existing series, the folder name on disk is authoritative:

1. If the folder name matches `names[L]` for a supported `L`, then
   `canonical_language = L` (prefer `LIBRARY_LANGUAGE` on a tie).
2. Otherwise `canonical_language = LIBRARY_LANGUAGE` and
   `names[LIBRARY_LANGUAGE] = <folder name>`. The name that already exists becomes the
   canonical name.
3. Later research that finds a different published name is recorded under its own
   language in `names`; it never rewrites the folder, `series.json` or an existing
   `ComicInfo.xml`.

The folder's year suffix — ` (YYYY-)`, ` (YYYY-YYYY)` or ` (YYYY)` — is not part of the
series name. Compare the base name and re-apply the suffix when creating a folder.

Changing `LIBRARY_LANGUAGE` never renames or relabels an existing series. New series use
the new language; old ones keep their canonical name.

### Maintenance

`scripts/series_registry.py` (`scripts/cli/series.sh`) owns the registry:

```
series.sh list
series.sh show <id-or-name>
series.sh lookup "<name>" [--volume YYYY]
series.sh sync [--apply]
series.sh add-name <id> <language> "<published name>"
```

`sync` registers the series folders already on disk. It is read-only by default, reports
`add` / `update` / `unchanged` per folder, and only writes with `--apply`; it never
renames, moves or rewrites a library folder. `add-name` records a verified published name
in a supported language (`locales/`), never a translation.

---

## 5. Schema mapping

Readers accept Portuguese and English keys. Writers emit English only. The mapping below
is exhaustive for the keys named in this contract; any key not listed is already English
and keeps its name.

### 5.1 Research artifact (`<slug>.json`)

| Current key (PT) | New key (EN) | Type and notes |
|---|---|---|
| `arquivo` | `file` | Raw filename. Must exist in `INPUT_DIR` at validation. |
| `fontes` | `sources` | Object of source URL lists. |
| `fontes.creditos` | `sources.credits` | List of URLs. |
| `fontes.sinopse` | `sources.synopsis` | List of URLs. |
| `fontes.personagens` | `sources.characters` | List of URLs. |
| `fontes.tags` | `sources.tags` | Optional list of `{"tag", "url"}` objects: provenance for a tag that is not a character or an indexed entity. It does not satisfy the "at least one URL" rule. |
| `metadados` | `metadata` | Object. |
| `metadados.nucleo` | `metadata.nucleus` | String or `null`. Folder nucleus. |
| `metadados.personagem` | `metadata.character` | String or `null`. The single folder owner. |
| `metadados.serie` | `metadata.series` | String or `null`. Canonical series display name (section 4). |
| `metadados.oneshot` | `metadata.one_shot` | Boolean. |
| `metadados.seriesgroup` | `metadata.series_group` | Era display value for `LIBRARY_LANGUAGE`, from `data/taxonomy/dc/series_groups.json`. `""` when none. |
| `metadados.seriesgroupid` | `metadata.series_group_id` | Stable SeriesGroup ID from `data/taxonomy/dc/series_groups.json` (`pre_crisis`, `post_crisis`, `new_52`, `rebirth`, `infinite_frontier`, `dawn_of_dc`, `dc_all_in`, `dc_all_in_absolute`, `elseworlds`). |
| `metadados.storyarc` | `metadata.story_arc` | Canonical event display name for `LIBRARY_LANGUAGE`, `""` when none. For a new arc, the published name. |
| `metadados.storyarcid` | `metadata.story_arc_id` | Stable StoryArc ID: a slug of the display name. Known arcs keep the ID from `data/taxonomy/dc/story_arc_aliases.json`. |
| `metadados.storyarcsource` | `metadata.story_arc_source` | URL that confirms a new story arc. Required when the arc is not known; optional for a known arc. |
| `metadados.storyarcnumber` | `metadata.story_arc_number` | String. |
| `metadados.alternateseries` | `metadata.alternate_series` | String. Canonical series name. |
| `metadados.alternatenumber` | `metadata.alternate_number` | String. |
| `notas` | `notes` | String. |

Already English, unchanged: `filename`, `title`, `number`, `volume`, `year_end`, `year`,
`month`, `publisher`, `format`, `status`, `summary`, `writer`, `penciller`, `inker`,
`colorist`, `letterer`, `characters`, `tags`, `mainchar`, `gtin`, `crossover`. The
detection fields `language`, `language_confidence`, `language_pages` and
`language_source` are new and already English.

Three similar keys are distinct and must not be merged:

- `metadata.character` — the single folder-owner name.
- `metadata.characters` — the comma-separated cast of the issue.
- `sources.characters` — the list of URLs used to research the cast.

**The artifact is `<slug>.json`.** The research file is
`.data/cache/pesquisas/<slug>.json` today (`.data/cache/research/<slug>.json` after the
path rename). The word "pesquisa.json" in prose, CLI help and older docs is a synonym for
this artifact. **There is no literal `pesquisa.json` file on disk, and nothing is renamed
to `research.json`.** CLI arguments may keep the Portuguese word; only stored keys and
paths are in scope.

### 5.2 Router result

| Current key (PT) | New key (EN) | Meaning |
|---|---|---|
| `destino` | `destination` | Absolute output path of the `.cbz`. |
| `pasta_serie` | `series_folder` | Absolute series or `_oneshots` folder. |
| `nova_pasta` | `new_folder` | Boolean: the destination folder does not exist yet. |
| `nova_serie` | `new_series` | Boolean: the series folder does not exist yet. |
| `aviso` | `warning` | String or `null`. |
| `erro` | `error` | Error code string; present only on failure. |
| `mensagem` | `message` | Human-readable message; present only on failure. |

Error code values are part of the schema:

| Current value | New value | Meaning |
|---|---|---|
| `reprocessamento` | `already_processed` | The destination file already exists. |
| `missing_serie` | `missing_serie` | Unchanged; already English. |

Readers accept both code values; writers emit `already_processed`.

### 5.3 Queue statuses

The queue phase is derived from disk. The five values, their rank order and the rules
that derive them do not change; only the spelling does.

| Current value (PT) | New value (EN) | Derived when |
|---|---|---|
| `novo` | `new` | Nothing exists for the raw yet. |
| `capa_lida` | `cover_read` | The cover sidecar exists. |
| `pesquisa_parcial` | `research_partial` | The research artifact exists but is pristine or invalid. |
| `pesquisado` | `researched` | The research artifact is filled and passes validation. |
| `convertido` | `converted` | The CBZ already exists in the library. |

The queue record's `erro` field becomes `error` under the same dual-read rule. The nested
failure object is also English:

| Current key (PT) | New key (EN) | Meaning |
|---|---|---|
| `motivo` | `reason` | Failure reason (truncated to 300 characters). |
| `tentativas` | `attempts` | Number of recorded failures. |
| `quando` | `when` | Local timestamp of the last failure. |

Failure state stays in `fila_erros.json` (renamed `queue_errors.json`) and is not a
phase. A legacy record is normalized in memory on read; the next write emits the English
keys.

### 5.4 Cover sidecar (`CACHE_COVERS/<slug>.meta.json`)

The writer (`batch.py sidecars`) has always emitted the English keys; the migration
normalizes these legacy spellings for hand-written or third-party sidecars.

| Current key (PT) | New key (EN) | Type and notes |
|---|---|---|
| `selo` | `badge` | String. Issue number printed on the cover, without `#`. |
| `titulo` | `title` | String. Title read from the cover. |
| `editora` | `publisher` | String. Publisher printed on the cover. |
| `grupo_scan` | `scan_group` | String. Empty for a retail cover; non-empty marks a scan. |
| `codigo_barras` | `barcode` | String. EAN-13 or UPC-A digits. |
| `eh_capa` | `is_cover` | Boolean. `false` means the first image was an ad/splash. |

### 5.5 Files and directories

| Current path | New path | Notes |
|---|---|---|
| `.data/cache/pesquisas/` | `.data/cache/research/` | Research artifacts `<slug>.json`. |
| `.data/cache/capas/` | `.data/cache/covers/` | Extracted covers and cover sidecars `<slug>.meta.json`. |
| `.data/fila_erros.json` | `.data/queue_errors.json` | Failure state, keyed by filename. |
| `.data/logs/lotes.jsonl` | `.data/logs/batches.jsonl` | Phase timings, one JSON object per line. |
| `.data/lacunas_ignoradas.json` | `.data/ignored_gaps.json` | Accepted gaps from `audit_gaps.py`. |
| `proposta.json` / `PROPOSTA.json` | `proposal.json` | Reading-order proposal input; case-insensitive today. Mapped for completeness; applied only when reading order returns. |
| `ordem/` | `order/` | Renamed (D6). The JSON contents stay Portuguese and local; reading-order schema translation is still out of scope. |

New local path introduced by this contract: `.data/cache/languages/<slug>.json` (probe
cache, section 3), `.data/series/index.json` (series registry, section 4) and
`.data/vocabulary/tags.index.json` (tag baseline, section 5.6). All are untracked
state and may be deleted and regenerated.

### 5.6 Taxonomy pack

A taxonomy pack is the tracked data for the continuity of the works. It lives
under `data/taxonomy/<id>/`; the active pack is `dc` (`DEFAULT_TAXONOMY`).
`manifest.json` declares the pack identity, its `imprints` and the small
recognition lists, and names the two vocabularies it owns:

```
data/taxonomy/dc/
  manifest.json
  series_groups.json
  story_arc_aliases.json
```

- **Eras (`series_group`)** — closed work taxonomy in
  `data/taxonomy/dc/series_groups.json`. Every entry has `names` per supported
  language (or an explicit `null`), recognition `aliases`, and a `period`.
  Adding an era is a data edit; the list is bounded. The stable IDs are
  `pre_crisis`, `post_crisis`, `new_52`, `rebirth`, `infinite_frontier`,
  `dawn_of_dc`, `dc_all_in`, `dc_all_in_absolute`, `elseworlds`.
- **Story arcs (`story_arc`)** — open. `data/taxonomy/dc/story_arc_aliases.json`
  is an optional alias overlay, not a master list. A research artifact may
  introduce an arc when it records `metadata.story_arc` (published name),
  `metadata.story_arc_id` (slug) and `metadata.story_arc_source` (http(s) URL).
  A name close to a known arc is a warning; an unknown arc without a source is
  an error.
- **Manifest lists** — `imprints` and `nuclei_without_character` are the
  pack's small lists. `scripts/vocabulary.py` discovers packs (each directory
  with a `manifest.json`), validates the manifest and exposes it as a frozen
  `TaxonomyPack`. Unknown manifest keys are preserved in `pack.raw`.
- **Work, not publisher** — the pack ID selects the taxonomy; `Publisher` never
  does. A market publisher is validated by its locale pack; the pack's
  `imprints` are accepted in every market.
- **Derived indexes** — `DATA_DIR/vocabulary/story_arcs.index.json` and
  `DATA_DIR/vocabulary/tags.index.json`, both built by `vocabulary.sh index`
  from `CACHE_RESEARCH/*.json` and the library's `ComicInfo.xml` (`StoryArc`,
  `Tags`). They are generated state: delete and rebuild at will; never edit
  them by hand. The arc index feeds lookup and near-duplicate warnings; the
  tags index is the baseline of already accepted tags and issue titles. Both
  stay under `DATA_DIR`.
- **Display fallback** — requested language → `LIBRARY_LANGUAGE` → `en-US` →
  stable ID. Never another language.
- **Tags** — validated without a hand-written deny list
  (`scripts/tag_rules.py`). A tag is an error when it equals the artifact's own
  `story_arc` (`TAG_ARC_ECHO`), a name/alias/ID in the arc index
  (`TAG_ARC_KNOWN`), a close variant of one (`TAG_ARC_FUZZY`), an era
  (`TAG_ERA`), or when it has no provenance (`TAG_UNSOURCED`: it is not in
  `metadata.characters`, nor in the tags index, nor in `sources.tags` with an
  http(s) URL). A tag equal to another issue's title is a warning
  (`TAG_TITLE_ECHO`); the artifact's own title stays a hard error. `series`,
  `alternate_series` and `mainchar` are never used to block a tag — they are
  legitimate entity names.
- **Snapshots** — `scripts/constants.py` and `scripts/router.py` read the default
  pack at import. Restart the process, or call `vocabulary.clear_caches()`, after
  editing a pack.

---

## 6. Compatibility and safety

- **Dual read, English write.** Every reader — `research.py`, `router.py`,
  `batch.py`, `process_cbz.py`, `download_queue.py`, `reading_order.py`, `audit_gaps.py`
  and the agent skills that read these JSONs — accepts both spellings. Every writer emits
  the English key only.
- **Precedence.** If both spellings exist at the same path and hold different values, the
  English key wins and a warning is logged. If only the Portuguese key exists, its value
  is used silently. Unknown keys are preserved, never dropped.
- **No in-place surprises.** Reading a legacy file never rewrites it. The first write to
  a legacy file may normalize it to English keys; that write is part of that command's
  normal output and is reported.
- **Migration is opt-in.** The dedicated migration command (`schema migrate`, added in
  session 1 by `37f6fa1`) is dry-run by default and writes only with an explicit
  `--apply`.
  1. It creates a timestamped backup directory such as
     `.data/backups/schema-<YYYYMMDD-HHMMSS>/`, preserving each root's label
     (`research/`, `covers/`) and its relative paths.
  2. It walks both `CACHE_RESEARCH` (`*.json`) and `CACHE_COVERS` (`*.meta.json`) and
     reports per-root counts. A root inside `LIBRARY_DIR` is refused.
  3. It is idempotent: running it twice yields the same files and a report of zero
     changes.
  4. It aborts on an unknown shape instead of deleting data; no root is written when
     any file fails.
- **Never touched by any migration:** CBZs, `ComicInfo.xml`, series folders,
  `series.json`, existing metadata, `order/`, `.data/fila_erros.json`,
  `.data/lacunas_ignoradas.json` and `.data/logs/lotes.jsonl`. Those are read through the
  dual-key readers forever, or are personal state outside the schema's remit.
- **Historical records.** `docs/migrations/*` keep their Portuguese file names and their
  Portuguese content. They document what was done to the library at the time; they are
  historical records, not live schema. Do not translate, rename or "fix" them.

---

## 7. Locale packs

A locale pack is the data a language needs in order to be supported. Packs are tracked
files at `locales/<language>.json`, named with the lowercase tag (`locales/pt-br.json`).
Session 7 finalizes the file schema; the contents below are required.

| Component | Contents | Example |
|---|---|---|
| Detection codes | The Tesseract code (`tesseract`) used for OCR and the `langid` code used for identification. Both are required; detection builds its maps from the packs. | `{"tesseract": "por", "langid": "pt"}` for `pt-BR`. |
| Labels | Fixed strings the pipeline and the researcher emit: chapter markers, the collected-edition marker, note prefixes and the missing-vision note. Every key in `locales.REQUIRED_LABELS` is mandatory. | `{"chapter_part": "Parte", "chapter": "Capítulo", "collects": "Coleta:", "title_original": "Título original"}` |
| Publishers | The closed publisher list accepted for that market (`publishers.canonical`), plus optional spelling aliases. | `["DC Comics", "Panini Comics", "Eaglemoss Collections", "Editora Abril"]` |
| GTIN | Accepted code types and their priority for that market. | `{"preferred": "ean13", "accept": ["ean13", "upca"]}` |
| Taxonomy | The active pack owns the eras and the story-arc overlay: `data/taxonomy/dc/series_groups.json` and `data/taxonomy/dc/story_arc_aliases.json`. Packs do not duplicate either. Imprints come from the pack's `manifest.json`, not from a Python constant. | `{"pre_crisis": {"names": {"pt-BR": "Pré-Crise"}}}` |
| Skip-page markers | Strings that identify credits/ads/scan headers during sampling. | `["expediente", "publicidade", "anúncio", "scan"]` |
| Research sources | Domains that are useful and known to be blocked for that language. | `dc.fandom.com`, `guiadosquadrinhos.com`, `panini.com.br` |
| Tests | Fixtures per language: OCR text samples, canonical-name cases, locale lookups, one valid research artifact, `LanguageISO` casing. | — |

Rules:

- A language is supported only when its pack is complete; a missing pack is a configuration
  error, never a silent downgrade.
- `SeriesGroup` values use the `LIBRARY_LANGUAGE` display from the active taxonomy
  pack's closed era vocabulary; `StoryArc` values use the canonical display and the stable
  ID. The research artifact pairs the display value with the ID. Packs supply labels,
  market publishers, GTIN rules, skip markers and research sources, never taxonomy.
- A locale pack lists the publishers of its market (`publishers.canonical` and
  `publishers.aliases`). The active pack's `imprints` are accepted in every market.
  Publisher is edition data; it never selects a taxonomy.
- `Format` and `Status` are canonical enum identifiers and are never translated by a
  locale pack.
- **Non-Latin scripts must not be rejected as mojibake.** Mojibake detection is
  script-neutral: it flags only U+FFFD, control characters and obvious UTF-8-as-Latin-1
  sequences, never valid CJK, Cyrillic, Greek or Arabic text. Script-specific
  tokenization, transliteration rules and search normalization are future work; adding
  such a language is gated on them.

---

## 8. Adding a language later

Adding a language is a data task first and a code task second.

| Area | Effort | What it involves |
|---|---|---|
| Detection | Low | Install the Tesseract pack, add the tag to `SUPPORTED_LANGUAGES`, add a langid candidate and OCR fixtures. |
| Labels and locale JSON | Low | Translate the fixed strings; add the publisher list, GTIN rules and skip markers. |
| Research sources | Medium | Find usable sources for that market, confirm which ones block direct fetches, add GTIN/ISBN sources and a handful of verified examples. |
| Non-Latin script | High | Script-aware validation instead of the mojibake guard, tokenization, search normalization, title/name fixtures. |
| Reading-order data (if it returns) | High | Deferred with reading order itself. |

### Fallback when a language has weak sources

1. Research from English sources and say so in `notes`, in the metadata language:
   `Source language: en-US — no <language> source found.`
2. Keep `Series` as the canonical series name (section 4). If no localized edition exists,
   that is the original published name.
3. Write the synopsis in the metadata language from verified facts. Never machine-translate
   a title or a series name, and never invent a localized edition to fill a gap.

---

## 9. Supported languages and contributor path

| Language | `LanguageISO` | Tesseract | Locale pack | Status |
|---|---|---|---|---|
| `en-US` | `en-us` | `eng` | `locales/en-us.json` | Supported. |
| `pt-BR` | `pt-br` | `por` | `locales/pt-br.json` | Supported; initial `LIBRARY_LANGUAGE`. |
| `de-DE` | `de-de` | `deu` | `locales/de-de.json` | Supported. |

`docs/adding-a-language.md` is the step-by-step contributor guide: required pack
contents, detection and OCR setup, research sources, fixtures and the validation
checklist. This contract fixes what a language must provide; that guide fixes how to add
it.

---

## 10. Safety rules

- `config.py` is user-owned. Never read, edit or commit it; only `config.example.py` is
  edited. It holds API keys and personal paths.
- The user's existing library is read-only: no renaming, moving, rewriting or deleting
  CBZs, `ComicInfo.xml`, series folders, `series.json` or existing metadata.
- A language change, a `METADATA_MODE` change or a schema migration never triggers a
  folder rename, a `series.json` rewrite or a `ComicInfo.xml` rewrite.
- Personal data is untracked and never committed: `order/`, `.data/fila_erros.json`,
  `.data/cache/pesquisas/`, `.data/cache/languages/`, `.data/series/` and the rest of
  `.data/`.
- Secrets stay in `config.py` or the environment (`TERABOX_NDUS`, `SERPAPI_KEY`,
  `KOMGA_API_KEY`). Never in JSON, fixtures, docs or locale packs.
- Writers emit English schema keys; readers accept the Portuguese legacy keys. There is
  no third spelling.
