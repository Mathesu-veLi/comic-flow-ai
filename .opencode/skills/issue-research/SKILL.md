---
name: issue-research
description: Field-by-field rules for researching ONE comic issue and filling its research artifact (`<slug>.json`: title, credits, summary, characters, tags, story_arc, publisher, gtin), validating it, and reporting. Load it first when acting as @issue-researcher.
---

# Issue research — fill ONE research artifact

Everything below applies to **your single file only**. Never copy issue fields (title, credits, summary, characters, tags, mainchar, gtin, story_arc, series_group, month, year, number) from another issue, from the series cache, or from a file you saw earlier.

**Everything you need is in ONE file: your BRIEF packet.** It carries `RAW_FILE`, `JSON_PATH`, `ISSUE_NUMBER_IN_FILENAME`, `SCAN_BY_FILENAME`, the cached `series_info` block, the wikitext cheat sheet and the cover sidecar — all inline. One `read` gets you every input. The wikitext cheat sheet already holds `StoryTitle1`, whether `Synopsis1` is written (+ its full text), credits, cover date, `Event` and the parsed `Appearing1` — **do not fetch or parse wikitext yourself**. A sheet marked `NOT USABLE` means: use `websearch` for that issue.

## Workflow

1. `read` the BRIEF once. It inlines the cover sidecar, the `series_info` cache and the wikitext sheet — open no other input file (`COVER_MODE=sidecar`; with `none` there is no sidecar — see Missing vision).
2. Take the **stable** series fields from the packet's `## series_info` block: `nucleus`, `character`, `series`, `publisher`, `status`, `volume`, `year_end`, `format`, `one_shot`, `crossover` — copy them verbatim. If that block says `MISSING`, stop and report it — the orchestrator owns series-level research. `series_group` is never in the cache: derive it per issue (see Field rules).
3. `./scripts/cli/create_json.sh --format <fmt> "<RAW_FILE>"` (skip if `JSON_PATH` already exists). Presets: `single-issue`, `annual`, `one-shot`, `tpb`, `hardcover`, `absolute`, `omnibus`, `graphic-novel`. Publisher is never pre-filled.
4. **Write the whole JSON in ONE `write` call.** Compose every field first, then issue a single `write` that creates `JSON_PATH` with the complete object — never assemble it from a sequence of `edit`s (each extra call is latency and a chance to drift). Then `./scripts/cli/validate_json.sh "<JSON_PATH>"`; fix each error with one targeted `edit` and re-run until exit 0. Never skip validation. Validation uses `metadata.language` to pick the locale pack; `--language` on `validate` overrides it for that run only.
5. Reply with the result block (bottom). Do **not** convert — the orchestrator converts the whole batch.

## JSON shape (complete — never grep the project source to reconstruct it)

```json
{
  "file": "<basename do RAW_FILE>",
  "sources": { "credits": ["<url>", "…"], "synopsis": ["<url>", "…"], "characters": ["<url>", "…"] },
  "metadata": {
    "nucleus": null, "character": null, "series": null,
    "one_shot": false, "crossover": false,
    "filename": "", "title": "", "number": "", "volume": "", "year_end": "",
    "year": "", "month": "", "publisher": "DC Comics", "format": "Single Issue",
    "status": "Continuing", "series_group": "", "series_group_id": "",
    "alternate_series": "", "alternate_number": "",
    "story_arc": "", "story_arc_id": "", "story_arc_number": "", "summary": "",
    "writer": "", "penciller": "", "inker": "", "colorist": "", "letterer": "",
    "characters": "", "tags": "", "mainchar": "", "gtin": "",
    "language": "", "language_confidence": null, "language_pages": [], "language_source": ""
  },
  "notes": ""
}
```

- **`sources` is mandatory and is a dict of URL lists — exactly three keys**: `credits`, `synopsis`, `characters`. Each value is a list of source URLs (strings). **At least one URL in total** or the validator errors with `sources: pelo menos uma URL é obrigatória.` Put the fandom page under `credits` and `synopsis`, plus whichever page you actually used for characters.
- **`language` / `language_confidence` / `language_pages` / `language_source`** — the edition language block. Copy it verbatim from `LANGUAGE` or from the packet's `## Detected language` block. It selects the locale pack during validation and becomes `LanguageISO` at conversion.
- **`year_end`** — required, 4 digits and ≥ `volume`, when `status` is `Ended` **and** `one_shot` is false; `""` when `status` is `Continuing`. It comes from `series_info`; if the block omits it, research the series' last issue year once and record the source in `notes`.
- **`status`** — only `Continuing` or `Ended`; from `series_info`, never guessed.
- **`nucleus` / `character`** — `nucleus` is a team/lane key (`Lanternas`, `Batman`, …) or `null`; a solo character gets `nucleus: null` + `character` set. Both come verbatim from `series_info`.
- **`mainchar`** — the **codename** (not the real name): `"Batman"`, `"Lanterna Verde"`, `"Liga da Justiça"`.
- **`series_group` / `story_arc`** — write the display name for the metadata language and the matching stable ID (`series_group_id`, `story_arc_id`). Both fields describe the same row of the registry below; never fill one without the other.
- **`notes`** — free text; every escape hatch (`Título original: '…'` / `Original title: '…'` / `Originaltitel: '…'`, `Coleta não confirmada: …` / `Collects not confirmed: …`, scan watermark, synthesized summary) is recorded here.

## Missing vision (`COVER_MODE=none`)
No sidecar exists because the model cannot see images. Take the title from `StoryTitle1` (in the metadata language), scan group from filename markers only, `gtin: ""`, and write `Capa não inspecionada: modelo sem visão` in `notes`. Never try OCR or any other workaround.

## Field rules

- `title` — in the metadata language (`LIBRARY_LANGUAGE`, or `metadata.language` when `METADATA_MODE=edition`); never `"Série #N"` / `"Series #N"`. Priority: (1) title from the cover sidecar (`COVER_MODE=sidecar`; with `none` skip to 2), (2) the published localized title for the edition's language, (3) a faithful translation of fandom `StoryTitle1` made by you, with `Título original: '…'` (pt-BR), `Original title: '…'` (en-US) or `Originaltitel: '…'` (de-DE) in `notes`. **Never machine-translate a title** and never use OCR to "see" an image.
- `writer`, `penciller`, `inker`, `colorist`, `letterer` — from the wikitext cheat sheet (`Writer1_1`, `Penciler1_1`, `Inker1_1`, `Colorist1_1`, `Letterer1_1`); verify only if missing.
- `summary` — ≥ 30 chars, in the metadata language, from a real source. Source priority:
  1. fandom `Synopsis1` (translate; do not invent) — but only when it is actually written;
  2. a `websearch` recap/review of that exact issue (comicbookrevolution / thebatmanuniverse / batman-on-film …) — label it in `notes` as synthesized from reviews;
  3. dcuguide "Solicitation" as a last resort, explicitly marked as solicitation in `notes`. dcuguide usually carries `Synopsis Needed` and is **not** a synopsis source.
  - **Collected formats (TPB, Hardcover, Omnibus, Absolute, Graphic Novel):** end `summary` with a blank line + the locale pack's collected line: `Coleta: <Série> (ano) #N1-#N2` (pt-BR), `Collects: <Series> (year) #N1-#N2` (en-US), `Enthält: <Serie> (Jahr) #N1-#N2` (de-DE). Multiple series comma-separated. Research the content first (guiadosquadrinhos / editorial page / Amazon synopsis of that volume; never invent); unconfirmable → the pack's unconfirmed label (`Coleta não confirmada:`, `Collects not confirmed:`, `Enthält nicht bestätigt:`) in `notes`.
    - When the packet's `## WIKITEXT_SHEET` starts with `# Coleta —` it already holds every collected issue's number, title, credits and date: derive the collected line from it first and only search the web to confirm the range's edges. No collection sheet → websearch the volume's contents.
  - **Scans are exempt** (sidecar `scan_group` / marker in the raw filename; invariant: every scan carries `publisher: "DC Comics"`).
  - `validate_json.sh` blocks a collected non-scan summary without the line for the active locale.
- `characters` — real names only from `Appearing1` (strip codenames like Green Lantern / Lanterna Verde / Arsenal — those go to `tags`/`mainchar`).
- `tags` — must include every character (case-insensitive) plus codenames, locations, items.
  - **Never put in `tags`:** the issue's own title, a story-arc name, an EVENT name (PT canonical, English original or alias), or an ERA name (e.g. `A Noite dos Homens-Monstro`, `Zero Hour`, `Year of the Villain: Doom Rising`, `Renascimento`, `Dawn of DC`).
  - Why: tags are for bulk-searchable entities (people, teams, places, concepts), not for titles, events or eras — titles belong in `title` (+ the original-title label in `notes`), events in `story_arc`, eras already in `series_group`.
  - **`tags` deny-list — never put these in `tags`, in any spelling:**
    - **every event name**: all `story_arc` registry values listed below, their aliases, the `Evento DC: <X>` form, and these major events that are *not* in the `story_arc` registry — `Emerald Twilight`, `Emerald Knights`, `Brightest Day`, `Blackest Night`, `Sinestro Corps War`, `War of the Light`, `Knightfall`, `Knight Terrors`, `Dark Crisis`, `Dark Nights: Metal`, `Dark Nights: Death Metal`, `Year of the Villain`, `Flashpoint`, `Infinite Crisis`, `Final Crisis`, `The Final Night`, `Reign of the Supermen!`, `No Man's Land`, `Zero Hour`, `Dark Web`, `Fear State`, `Gang War`, `Shadow War`, `Beast World`, `Lazarus Planet`.
    - **every era name and its aliases**: `Renascimento`, `DC Rebirth`, `Rebirth`, `Dawn of DC`, `Alvorecer DC`, `Fronteira Infinita`, `Infinite Frontier`, `Os Novos 52`, `Novos 52`, `The New 52`, `New 52`, `Pré-Crisis`, `Pre-Crisis`, `Pós-Crise`, `Post-Crisis`, `DC All In`, `DC All-In`, `All In`, `Absolute Universe`, `Elseworlds / Black Label`, `Elseworlds`, `Black Label`, `Saga do Batman`.
    - the issue's own title, and any story-arc name.
    - Matching is case-insensitive and treats `&`/`and`/hyphens as equal — so `Pré Crise`, `pré-crisis` and `Pós-Crise` are all rejected. When in doubt, leave it out: a missing tag is free, a denied one is a validation error.
- `story_arc` — **only multi-series events** (must span ≥2 series — the Komga reading-list use case):
  1. single-series arcs and solo character arcs → always `""` (note them in `notes` instead);
  2. fill even if only our series is downloaded, but only when you have the real event name + source;
  3. write the `LIBRARY_LANGUAGE` display into `story_arc` and the stable ID into `story_arc_id`; the display must be **byte-identical** across every issue of the event;
  4. use the `LIBRARY_LANGUAGE` pack (`locales/<tag>.json` → `story_arcs`) for the display (pt-BR: `Hora Zero`, `Contágio`); other packs' names are recognition aliases only;
  5. no prefixes (`Evento DC:`, `Batman:`);
  6. put the original published name + source in `notes`;
  7. **never invent** — if unsure, `""`. Collected editions (TPB/Omnibus/GN) that are the event's content on disk **also qualify** — reading-list completeness (e.g. the *Zero Hora* TPB, *Flash de Dois Mundos* #123, *Lanterna Verde* #040);
  8. **a tie-in that is its own series** — its `Series` name already contains the event name (e.g. `Terrores dos Cavaleiros: Asa Noturna`) → always `""`: the series folder already groups it and a reading list mirroring a single series is noise (overrides rule 2; that rule is for tie-ins inside *regular* series).
  - **`story_arc` may only be one of these values, or `""`**, and `story_arc_id` must be the matching ID. Any other string is a validation error. These are the only multi-series events the registry knows — if your event is not here, it is not a registered `story_arc`: leave `""` and put the name in `notes`:

    `Hora Zero` (`zero_hour`) · `Crise nas Infinitas Terras` (`crisis_on_infinite_earths`) · `Armageddon 2001` (`armageddon_2001`) · `Terra de Ninguém` (`no_mans_land`) · `Contágio` (`contagion`) · `O Legado do Demônio` (`legacy`) · `Reino dos Supermen` (`reign_of_the_supermen`) · `Genesis` (`genesis`) · `Day of Judgment` (`day_of_judgment`) · `Joker's Last Laugh` (`jokers_last_laugh`) · `Black Circle: Urban Knights` (`black_circle_urban_knights`) · `Justice League: Breakdowns` (`justice_league_breakdowns`) · `Gorilla Warfare` (`gorilla_warfare`) · `Capital Punishment` (`capital_punishment`) · `The Siege of the Zi Charam` (`siege_of_the_zi_charam`) · `Underworld Unleashed` (`underworld_unleashed`) · `The Final Night` (`final_night`) · `Hard-Traveling Heroes: The Next Generation` (`hard_traveling_heroes`) · `DCU: Trinity` (`dcu_trinity`) · `A Noite dos Homens-Monstro` (`night_of_the_monster_men`) · `Resistência Gotham` (`gotham_resistance`) · `Ano do Vilão` (`year_of_the_villain`) · `Estado de Medo` (`fear_state`) · `Os Melhores Filhos do Mundo` (`worlds_finest_children`) · `Terrores dos Cavaleiros` (`knight_terrors`)

    These lists show the pt-BR display; en-US and de-DE packs map the same IDs to their own names (mostly the original English event name; `worlds_finest_children` keeps the pt-BR name because no localized name is verified). Write the `LIBRARY_LANGUAGE` display. Rejecting aliases and adding a new canonical name is the owner's job — you only use the list above.
- `month` — no zero-pad; `filename` = `Lanterna Verde #NNN`.
- `publisher` — the canonical name from the edition market's locale pack (`locales/<tag>.json`): pt-BR `DC Comics`, `Panini Comics`, `Eaglemoss Collections`, `Editora Abril`; en-US `DC Comics`, `DC Black Label`, `DC Vertigo`, `DC Universe`; de-DE `DC Comics`, `DC Black Label`, `Panini Deutschland`, `Panini Verlags GmbH`. Accepted aliases (`Panini`, `Abril`, `DC`, …) resolve to the canonical value. If scan-group scan → original US publisher via fandom research; cross-check `series_info` cache for homogeneous series batches.
- `series_group` — the era of **this issue's original content**, from its publication date. Write the `LIBRARY_LANGUAGE` display into `series_group` and the stable ID into `series_group_id`. Closed list:

  | stable ID | pt-BR | en-US | de-DE | era |
  |---|---|---|---|---|
  | `pre_crisis` | `Pré-Crise` | `Pre-Crisis` | `Pre-Crisis` | antes da Crise nas Infinitas Terras (pre-1986) |
  | `post_crisis` | `Pós-Crise` | `Post-Crisis` | `Post-Crisis` | 1986–2011 |
  | `new_52` | `Os Novos 52` | `The New 52` | `The New 52` | 2011–2016 |
  | `rebirth` | `Renascimento` | `DC Rebirth` | `Rebirth` | 2016–2021 |
  | `infinite_frontier` | `Fronteira Infinita` | `Infinite Frontier` | `Infinite Frontier` | 2021–2023 |
  | `dawn_of_dc` | `Dawn of DC` | `Dawn of DC` | `Dawn of DC` | 2023–2024 |
  | `dc_all_in` | `DC All In` | `DC All In` | `DC All In` | 2024– |
  | `dc_all_in_absolute` | `DC All In, Absolute Universe` | `DC All In, Absolute Universe` | `DC All In, Absolute Universe` | linha Absolute Universe (2024–) |
  | `elseworlds` | `Elseworlds / Black Label` | `Elseworlds / Black Label` | `Elseworlds / Black Label` | fora da continuidade |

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
- **Name rules:** use the published localized name first; the original published name when no localized name exists; never machine-translate a series, title or event name. Record the original in `notes` as `Título original: '…'` (pt-BR), `Original title: '…'` (en-US) or `Originaltitel: '…'` (de-DE).
- The locale pack (`locales/<tag>.json`) lists the research sources for the edition's market and the localized vocabulary names (`series_groups`, `story_arcs`). When that market has weak sources, research from English sources and say so in `notes`: `Source language: en-US — no <language> source found.`
- GTIN: 12-digit UPC-A or 13-digit EAN-13/ISBN-13 with a valid check digit (enforced by `validate_json.sh`). ISBN-10 is not accepted.
- Never create ad-hoc scripts — `scripts/cli/*.sh` only. Parallelize independent `websearch`/`webfetch` calls in one message.
- Never call `describe_image`; never use OCR to see an image. You do not look at images at all — @cover-reader already did.

## More constraints
- `series` and folder names use the canonical series name: the published localized name when one exists, otherwise the original published name. **Never machine-translate a series name.**
- `title` follows the metadata language — priority: (1) title from the cover sidecar, (2) the published localized title, (3) a faithful translation of `StoryTitle1` by you + `Título original: '…'` / `Original title: '…'` / `Originaltitel: '…'` in `notes` — never `"Série #N"`, never a machine translation.
  - Fallback when `StoryTitle1` is empty (routine for annuals/specials): use the official DC solicitation headline (dc.com / previewsworld.com / CBR solicit — one search per series, not per issue — the orchestrator may already have noted it), render it faithfully in the metadata language and record `Título oficial da solicitação: '…'` in `notes`; never invent one and never OCR it off the cover.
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
