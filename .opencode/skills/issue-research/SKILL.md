---
name: issue-research
description: Field-by-field rules for researching ONE comic issue and filling its pesquisa.json (title, credits, summary, characters, tags, storyarc, publisher, gtin), validating it, and reporting. Load it first when acting as @issue-researcher.
---

# Issue research — fill ONE pesquisa.json

Everything below applies to **your single file only**. Never copy issue fields (title, credits, summary, characters, tags, mainchar, gtin, storyarc, month, year, number) from another issue, from the series cache, or from a file you saw earlier.

Inputs (all in your BRIEF): `RAW_FILE`, `JSON_PATH`, `COVER_SIDECAR`, `WIKITEXT_SHEET`, `SCAN_BY_FILENAME`. The wikitext cheat sheet already holds `StoryTitle1`, whether `Synopsis1` is written (+ its full text), credits, cover date, `Event` and the parsed `Appearing1` — **do not fetch or parse wikitext yourself**. A sheet marked `NOT USABLE` means: use `websearch` for that issue.

## Workflow

1. `read` the BRIEF, the wikitext sheet, and the cover sidecar (`COVER_MODE=sidecar`; with `none` there is no sidecar — see Missing vision).
2. `./scripts/cli/cache_pesquisa.sh get "<serie>" "series_info"` — fills the **stable** series fields only:
   `nucleo`, `personagem`, `serie`, `publisher`, `status`, `seriesgroup`, `volume`, `year_end`, `format`, `oneshot`, `crossover`. If it says `NAO_ENCONTRADO`, stop and report it — the orchestrator owns series-level research.
3. `./scripts/cli/criar_json.sh --formato <fmt> "<RAW_FILE>"` (skip if `JSON_PATH` already exists). Presets: `single-issue`, `annual`, `one-shot`, `tpb`, `hardcover`, `absolute`, `graphic-novel`. Publisher is never pre-filled.
4. Fill the fields (rules below), then `./scripts/cli/validar_json.sh "<JSON_PATH>"`; fix and re-run until exit 0. Never skip validation.
5. Reply with the result block (bottom). Do **not** convert — the orchestrator converts the whole batch.

## Missing vision (`COVER_MODE=none`)
No sidecar exists because the model cannot see images. Take title from `StoryTitle1` (translated), scan group from filename markers only, `gtin: ""`, and write `Capa não inspecionada: modelo sem visão` in `notas`. Never try OCR or any other workaround.

## Field rules

- `title` — PT-BR only (never `"Série #N"`, never English). Priority: (1) title from the cover sidecar (`COVER_MODE=sidecar`; with `none` skip to 2), (2) translate fandom `StoryTitle1` + `Título original: '…'` in `notas`. Never use OCR to "see" an image.
- `writer`, `penciller`, `inker`, `colorist`, `letterer` — from the wikitext cheat sheet (`Writer1_1`, `Penciler1_1`, `Inker1_1`, `Colorist1_1`, `Letterer1_1`); verify only if missing.
- `summary` — ≥ 30 chars, Portuguese, from a real source, in this order: (1) fandom `Synopsis1` (translate; do not invent) — but only when it is actually written; (2) a `websearch` recap/review of that exact issue (comicbookrevolution / thebatmanuniverse / batman-on-film …) — label it in `notas` as synthesized from reviews; (3) dcuguide "Solicitation" as a last resort, explicitly marked as solicitation in `notas`. dcuguide usually carries `Synopsis Needed` and is **not** a synopsis source. **Collected formats (TPB, Hardcover, Omnibus, Absolute, Graphic Novel): end `summary` with a blank line + last line `Coleta: <Série> (ano) #N1-#N2`** (multiple series comma-separated) stating what the volume collects — research the content first (guiadosquadrinhos / editorial page / Amazon synopsis of that volume; never invent); unconfirmable → `Coleta não confirmada: <motivo>` in `notas`. **Scans are exempt** (sidecar `scan_group` / marker in the raw filename; invariant: every scan carries `publisher: "DC Comics"`). `validar_json.sh` blocks a collected non-scan summary without the line.
- `characters` — real names only from `Appearing1` (strip codenames like Green Lantern / Lanterna Verde / Arsenal — those go to `tags`/`mainchar`).
- `tags` — must include every character (case-insensitive) plus codenames, locations, items. **Never put the issue's own title, a story-arc name, an EVENT name (PT canonical, English original or alias), or an ERA name in `tags`** (e.g. `A Noite dos Homens-Monstro`, `Zero Hour`, `Year of the Villain: Doom Rising`, `Renascimento`, `Dawn of DC`): tags are for bulk-searchable entities (people, teams, places, concepts), not for titles, events or eras — titles belong in `title` (+ `Título original` in `notas`), events in `storyarc`, eras already in `seriesgroup`. Enforced by `validar_json.sh` against `EVENT_TAG_DENY` and `SERIESGROUP_TAG_DENY` (`scripts/constants.py`).
- `storyarc` — **only multi-series events** (must span ≥2 series — the Komga reading-list use case). Rules: (1) single-series arcs and solo character arcs → always `""` (note them in `notas` instead); (2) fill even if only our series is downloaded, but only when you have the real event name + source; (3) the value must be **byte-identical** across every issue of the event; (4) PT-BR when an established name exists (e.g. `Hora Zero`, `Contágio`), otherwise the English original (e.g. `Genesis`, `Day of Judgment`); (5) no prefixes (`Evento DC:`, `Batman:`); (6) put the original English name + source in `notas`; (7) **never invent** — if unsure, `""`. Collected editions (TPB/Omnibus/GN) that are the event's content on disk **also qualify** — reading-list completeness (e.g. the *Zero Hora* TPB, *Flash de Dois Mundos* #123, *Lanterna Verde* #040). (8) **a tie-in that is its own series** — its `Series` name already contains the event name (e.g. `Terrores dos Cavaleiros: Asa Noturna`) → always `""`: the series folder already groups it and a reading list mirroring a single series is noise (overrides rule 2; that rule is for tie-ins inside *regular* series). Values are checked against the `STORYARC_EVENTS` registry in `scripts/constants.py` by `pesquisar.py::_validate` (unknown value or alias-of-canonical → validation error).
- `month` — no zero-pad; `filename` = `Lanterna Verde #NNN`.
- `publisher` — from the cover sidecar when clear (DC / Panini / Eaglemoss / Editora Abril); if scan-group scan → original US publisher via fandom research; cross-check `series_info` cache for homogeneous series batches.
- `gtin` — **scans: `""` immediately** (no barcode read, no ISBN/ASIN/GTIN lookup — the cover was still read by @cover-reader). Legitimate editions: barcode digits from the cover sidecar (read by @cover-reader from that edition's own back cover — authoritative, no web confirmation required), else **one** web source; see `docs/research-workflow.md` Step 5 for the format (12-digit UPC-A or 13-digit EAN-13/ISBN-13, check digit validated) (barcode image reads belong to @cover-reader, not to you). Fill only on exact edition match (series + number + year); else `""`. Never fill `gtin` from OCR.
- Scan group watermark (from the sidecar) → note in `notas` (filename never includes it).

## cover_lookup (last resort only)
Not used by default (prior batches returned `confidence=none` on GibiHQ/Os Impossíveis scans). Only when title/publisher cannot be found anywhere else: run `./scripts/cli/cover_lookup.sh preflight` once; if `"any": false`, never call it; stop after 2 consecutive `confidence: "none"` in the same series/scan group.

## Research rules
- **Never invent data** — a field not found in an allowed source (`docs/research-workflow.md`, *Allowed research sources*) stays empty.
- GTIN: 12-digit UPC-A or 13-digit EAN-13/ISBN-13 with a valid check digit (enforced by `validar_json.sh`).
- Never create ad-hoc scripts — `scripts/cli/*.sh` only. Parallelize independent `websearch`/`webfetch` calls in one message.
- Never call `describe_image`; never use OCR to see an image. You do not look at images at all — @cover-reader already did.

## More constraints
- `series` field and folder names must be in Portuguese when an official Brazilian title exists
- `title` must be in Portuguese — priority: (1) title from the cover sidecar, (2) translate from dc.fandom `StoryTitle1` + record `Título original: '…'` in `notas` — never `"Série #N"`, never English. **`validar_json.sh` enforces this** (English-only words / ≥50% of the words outside the pt_BR dictionary ⇒ exit 1, batch blocked); the only escape for a title that really is English (proper noun/brand) is `Título em inglês mantido: '<motivo>'` in `notas`
- `title` fallback when `StoryTitle1` is empty (routine for annuals/specials): use the official DC solicitation headline (dc.com / previewsworld.com / CBR solicit — one search per series, not per issue — the orchestrator may already have noted it), translate it to PT-BR and record `Título oficial da solicitação: '…'` in `notas`; never invent one and never OCR it off the cover
- CBZ filenames must not contain scan group markers (ZonaFantasma, HQsOnline, etc.)
- Cross-file consistency (same series with divergent `volume`/`year_end`/`status`, duplicate `filename`, …) is checked **by the orchestrator** over the whole batch via `converter_lote.sh`. Keep the stable series fields exactly as `series_info` gives them, so your JSON agrees with your siblings'.

## Result block (your final message — keep it this short)
```
RESULT <BRIEF file name>
JSON: <JSON_PATH> | VALID (validar_json exit 0)   [or: ERROR | <reason>]
Sources: <wikitext / websearch / review site …>
Notes: <gaps, synopsis synthesized from reviews, title translated, anything the owner must check>
Validator warnings: <every [AVISO] text, or none>
```
