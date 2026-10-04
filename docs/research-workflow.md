# Research Workflow

This document defines the step-by-step research protocol the `@issue-researcher` agent follows for every file (cover reading is done by `@cover-reader`; field rules live in `.opencode/skills/issue-research/SKILL.md`). Each file is researched individually — never copy fields from one file to another in the same batch.

---

## Starting points

Before any web research, the agent has these inputs:

1. **The raw filename** — often contains series name, issue number, and year.
2. **Cover meta sidecar** (`config.CACHE_COVERS/<slug>.meta.json`), when present — written by @cover-reader via `write_sidecars.sh` after its cover `read`. Fields: `badge`, `title`, `publisher`, `scan_group`, `barcode`, `is_cover`. **If the sidecar exists, use it — researchers never read images** (no image `read`, no OCR); the sidecar is the only cover input.
3. **Cover lookup** (`cover_lookup.py`) — last resort only, never a default input (see *Using cover lookup results*): its JSON carries `source_urls`, `confidence` and `scan_group_logo`; the `raw_ocr` field it may contain is unusable — OCR is banned for every agent.

### Badge ↔ filename check

Enforced by @cover-reader + `write_sidecars.sh`: badge ≠ the issue number in the filename → `MISMATCH` (wrong-issue cover, no sidecar) or `REEXTRACT` (ad/splash as first page), with a single fix retry; still wrong → the file leaves the batch with an ERROR. If you received a BRIEF for a file, its badge check already passed — never research or fill a JSON from a wrong-issue cover.

### Reading a whole batch of covers (2–3 reads — @cover-reader, not you)

`prepare_batch.sh` already extracted every cover, cut the top/bottom bands and stacked them into `montagem_top.jpg` / `montagem_bottom.jpg` (plus `montagem_barcode.jpg` for legitimate editions). @cover-reader does **2–3 `read`s for the batch** (one image per message, labels verified against `MONTAGE_LABELS`) and writes the sidecars — the full procedure lives in `.opencode/skills/cover-reading/SKILL.md`, which is authoritative. Researchers never touch this step.

**Stale-image recovery (seen in batches 089–098 and 099–108, up to 4 of 10 reads wasted):** a `read` can return an *earlier* image instead of the requested one — wrong content, wrong dimensions; detection = label/border mismatch. Filename rotation alone does **not** fix it. @cover-reader's recipe, **max 2 retries**: re-run `prepare_batch.sh <same files> --id <new-id>` (fresh directory, fresh pixels) → `read` once; still stale → stop and report the gap. Never burn more reads on the same montage.

**Interior pages carry no story title.** Darkseid Club scans of *Asa Noturna* print only the scanlation header (`EDIÇÃO #NNN` + credits) inside — no story-title card (confirmed on #087, #088, #106). Do not spend reads hunting for a printed title: page 1 is a re-print of the cover (Asa Noturna #079–088) and page 2 is often a scan-group ad byte-identical across consecutive issues. Translate fandom `StoryTitle1` instead.

### Using cover lookup results

Last resort only — the `issue-research` skill owns the full rule: run `cover_lookup.sh preflight` once; if `"any": false`, never call it. Never use the `raw_ocr` field — OCR is banned for every agent (`tesseract`, `raw_ocr`, CLI text extraction); covers are seen natively by @cover-reader, never by you.

| `confidence` | Action |
|---|---|
| `high` | Fetch `source_urls` first to confirm series name and issue number. |
| `low` | Use `source_urls` as hints only. Do not pre-fill fields without independent verification. |
| `none` | Ignore entirely. Research from filename/wikitext only. Stop after 2 consecutive `none` in the same series/scan group. |

### Scan group logo detected (`scan_group_logo: true`)

- The cover may be watermarked by a scan group (Darkseid Club, HQsOnline, etc.).
- **Do NOT infer `publisher` from the cover.** Always look up the original American edition via Step 1 to determine the publisher.
- The translator (scan group) is irrelevant to the metadata — use the original publisher only.
- **Invariant: every scan ends up as `publisher: "DC Comics"`** — the original US publisher of the ripped edition, never a Brazilian one. Triage signal: Panini/Eaglemoss/Abril ⇒ provably **not** a scan; `DC Comics` ⇒ *suspected* scan (confirm on the cover — a legitimate US edition is also DC Comics). Scans are also exempt from the `Coleta:` summary line (Step 3).
- **The visual cover research is still mandatory for a scan** — the cover `read` done by @cover-reader (badge, printed series logo, banner/title, credits, into the sidecar) is what identifies the correct series and issue title. Being a scan only means Step 5 (GTIN/barcode) is skipped.

---

## Step 1 — Identify the work

Goal: determine `series`, `number`, `volume` (year of issue #1), `year_end` (year the series ended — required when `status` is `Ended`), `year` (this issue), `format`, `publisher`, `status`, `metadata.nucleus`, `metadata.character`, `metadata.one_shot`, `crossover`.

Sources to check (see *Research sources per language* for the full list per market):

1. **dc.fandom.com/wiki** — search for the series name. Confirm series existence, issue number, publication year, and whether it's an ongoing or one-shot.
2. **The edition market's database** — guiadosquadrinhos.com for pt-BR, comicguide.de / deutschercomicguide.de for de-DE, comics.org for en-US. Confirm the localized edition, publisher and publication year.
3. **dc.com** — for publisher confirmation of American originals.
4. **panini.de / panini.com.br** — the licensed publisher's own page for de-DE and pt-BR editions.

Key decisions at this step:

> **Fandom dates are cover dates, not on-sale dates.** The `Day`/`Month`/`Year` fields in the dc.fandom issue wikitext are the **cover date** (e.g. *Nightwing* #111: cover 20/04/2024, on-sale 20/02/2024; #118: cover 16/12/2024, on-sale 16/10/2024). Existing research JSONs in this library use the fandom value for `year`/`month`, so **keep using it** for a series mid-run, but note the real release date in `notes` when it differs (VerseDB, dc.com previews and review dates give the on-sale date). Two consecutive issues may legitimately share the same cover month (#118 and #119 both 12/2024) — that is a real DC double-ship, not a data error.

- **Is it a series or a one-shot?** If the publisher released (or plans) multiple numbered volumes, it is a series. Otherwise, one-shot.
- **Who is the nucleus and character?** See `folder-structure.md`. For `Lanternas`, `metadata.character` is still required (it goes into `characters`, `tags`, `mainchar`, and `series.json`), but it does **not** create a character subfolder — series go directly under `Lanternas/`. For other Lanternas multi-character works, pick the character with the most narrative focus.
- **Is it a crossover?** Two or more co-protagonists from different nuclei, published as an independent series? → `crossover: true`.
- **Is the series ongoing or ended?** Set `status` accordingly.

### `status`

| Value | When to use |
|-------|-------------|
| `"Continuing"` | Series currently being published (new issues still coming out) |
| `"Ended"` | Series completed, no new issues planned |

**How to determine:**
- Check the publication dates on dc.fandom.com or guiadosquadrinhos.com
- If the last issue was published more than 2 years ago, it's likely `"Ended"`
- If the series has a recent issue (within the last year), it's `"Continuing"`
- For collected editions (Sagas, DC Deluxe): use the status of the **original American series**, not the Brazilian collection

### `year_end` — year the series ended

**Required whenever `status` is `"Ended"`** (unless `metadata.one_shot: true`). It is what generates the `(YYYY-YYYY)` suffix in the series folder name.

- Value = year of the **last issue** of the series (publisher date, same basis as `volume`).
- Must be 4 digits and **not earlier than `volume`**.
- If the series began and ended in the same year, `year_end == volume` → folder becomes `(YYYY)`.
- Leave `year_end` **empty** when `status` is `"Continuing"` (validator rejects it there).
- **Never bend `year_end` to fit an existing folder.** If the library already holds the series under a suffix that disagrees with the run you just researched (e.g. `Superman (1987-2002)` while fandom has Superman Vol 2 running 1987–2006), the **folder** is what is wrong: keep the researched `year_end` and fix the folder with `migrate_folders.sh` (see `docs/folder-structure.md` → "Corrigindo uma pasta retroativamente"). Conforming the JSON to a stale folder stores wrong data permanently and re-splits the series on the next issue that arrives.

Where to look: the "Publication Dates" line on comics.org / dc.fandom.com series page, or the last issue's entry on Comic Vine.

### `metadata.series` — canonical series name

`metadata.series` is the canonical series display name: the published localized name when one exists, otherwise the original published name. In a pt-BR library that means the Brazilian title (the table below shows the current library's cases); in an en-US or de-DE library it means the published English or German name. **Never machine-translate a series name.**

| Wrong | Correct (pt-BR library) |
|-------|-------------------------|
| `"Green Lantern: Emerald Dawn"` | `"Lanterna Verde - Amanhecer Esmeralda"` |
| `"Green Lantern: Emerald Dawn II"` | `"Lanterna Verde - Amanhecer Esmeralda II"` |
| `"Nightwing"` | `"Asa Noturna"` |

If the work has no official release in the library language and was only distributed as a fan scan, use the original published title.

### `filename` — standardized output name

`filename` is **not** derived from the raw input filename. It is constructed from the researched metadata and defines how the CBZ will be named in the library.

**Format rules:**

| Format | Pattern | Example |
|--------|---------|---------|
| Single Issue | `<Serie> #<NNN>` | `Lanterna Verde - Amanhecer Esmeralda #004` |
| Annual | `<Serie> Annual #<NN>` | `Batman Annual #02` |
| TPB / Absolute / Omnibus / Graphic Novel | `<Serie> #<NNN>` or `<Full Title> (<Year>)` | `Lanterna Verde - DC Deluxe #001` |
| One-shot | `<Full Title> (<Year>)` | `Batman - Ano Um (2005)` |

Rules:
- Issue number: **3 digits, zero-padded** (`#004`, not `#4`)
- Never include scan group names, parenthetical years, or any part of the original filename
- `metadata.series` in `filename` must match `metadata.series` exactly
- The `.cbz` extension is added automatically by the pipeline — do not include it

**Wrong:** `"LntnVrd - AmnhcrEsmrld #04 (1990)(ZonaFantasma)"`
**Correct:** `"Lanterna Verde - Amanhecer Esmeralda #004"`

### `number` for TPBs without explicit volume numbers in the title

Some series (e.g. *Lanterna Verde - DC Deluxe*) publish TPBs without a volume number in the title. In these cases `number` must reflect **the position of the volume ordered by the first American issue it adapts**, not the release date of the Brazilian volume.

**Rule:** look up which American issues each volume collects. Sort all volumes in the series by their lowest collected issue number. Assign `number` = ordinal position in that sorted order.

Example for *Lanterna Verde - DC Deluxe*:
- *Sem Medo* adapts Green Lantern (2005) #1–6 → first issue #1 → `number: "1"`
- *Origem Secreta* adapts #29–35 → first issue #29 → `number: "2"`
- *Agente Laranja* adapts #36–42 → first issue #36 → `number: "3"`
- … and so on

**How to determine the order:** check the existing research JSONs in `CACHE_RESEARCH` for other volumes of the same series. Each JSON has `summary` ending with `Coleta: Serie #N1-#N2`. Sort by N1 across all volumes, then assign sequential numbers. If this is the first volume being processed, assign `number: "1"` and note in `notes` that the full series ordering must be verified when other volumes are processed.

**Never use release order.** The *DC Deluxe* line did not publish volumes in story order; release date is irrelevant to `number`.

---

## Step 2 — Individual issue title and credits

Goal: fill `title`, `writer`, `penciller`, `inker`, `colorist`, `letterer`.

**`title` must be the individual story title in the metadata language (`LIBRARY_LANGUAGE`, or `metadata.language` when `METADATA_MODE=edition`), not `"Series #N"` and not a machine translation.**

Sources for `title` (in order of preference):
1. **Cover meta sidecar** (`config.CACHE_COVERS/<slug>.meta.json` → `title`), written by @cover-reader. **Sanity-check it first:** sidecar `title` sometimes holds a cover *blurb* (e.g. `A bala que destruiu a vida de Dick Grayson!`) or an off-by-one story part (batch 1 found `005` saying "Parte 1" and `006` saying "Parte 2" when the covers actually read **Parte 2** / **Parte 5**). A story title band reads like `<Story Arc> Parte <N>`; advertising copy is a blurb — treat a blurb as absent (fall through to 2) and note it. You never re-read the image: researchers do not look at covers.
2. **`StoryTitle1` from your wikitext sheet** (already in your BRIEF) — translate it faithfully to the metadata language and record the original in `notes` as `Título original: '…'` (pt-BR), `Original title: '…'` (en-US) or `Originaltitel: '…'` (de-DE). Interior pages carry no printed story title — never open the raw hunting for one.
3. **The market's edition page** (guiadosquadrinhos.com for pt-BR, panini.de for de-DE, dc.com for en-US) — the published localized title for Brazilian/German/English editions.
4. **Issue genuinely has no individual title** (fandom `StoryTitle1` empty **and** League of Comic Geeks shows no story title for that issue **and** the cover prints no story title): **stop searching** — do not walk reviews, previews and dcuguide pages for one (batches 109-119 burned ~10 min doing that on *Asa Noturna* #111-113). Fill `title` with a faithful rendering of the issue's **official DC solicitation headline** (e.g. `WHAT'S WRONG WITH NIGHTWING?!` → `O Que Está Errado com o Asa Noturna?`) and record in `notes`: `Título oficial inexistente (StoryTitle1 vazio; LOCG sem título; capa sem título) — derivado da solicitação da DC: '…'`. Leave `metadata.story_arc` empty unless a named arc really exists — never invent one to fill `title`.

Rules:
- Never machine-translate a title. Use the published localized title when one exists; otherwise a faithful translation made by the researcher from the issue's own sources.
- Keep chapter markers in the metadata language (`Parte 1` / `Part 1` / `Teil 1`).
- `writer` contains only writers. Never mix with pencillers.
- If credits are not found after checking both sources, leave fields empty. Never invent credits.

---

## Step 3 — Synopsis in the metadata language

Goal: fill `summary` (≥ 30 characters, in the metadata language, from a real source).

Sources (in order of preference):
1. **The edition market's site** — guiadosquadrinhos.com (pt-BR), panini.de (de-DE), dc.com (en-US): localized synopses for that market's editions. Direct fetch of guiadosquadrinhos/amazon returns HTTP 403 → read it through `websearch` snippets.
2. **dc.fandom.com/pt** — Portuguese-language DC wiki.
3. **dc.fandom.com/wiki** — English `Synopsis1`; translate to Portuguese and label it as translated in `notes`. When `Synopsis1` is empty (pages marked "Summary Needed" — common), go to 4.
   **Parsing trap:** `Synopsis1` is a wiki template parameter — its value often starts on the line *after* `| Synopsis1 =` and runs to the next `|`. Always parse with a multi-line match (until the next `|` key); a one-line `grep` returns empty and would wrongly send you to source 4.
4. **A `websearch` recap/review of that exact issue** (comicbookrevolution.com, thebatmanuniverse.net, batman-on-film.com, darkknightnews.com …) — synthesize the Portuguese summary from it and say in `notes` that it was built from reviews.

**Not a synopsis source: dcuguide.com** — it carries `Synopsis Needed` for most issues. Its `Solicitation` is a teaser, usable only as a last resort and must be marked as solicitation in `notes`.

For collected formats (**TPB, Hardcover, Omnibus, Absolute, Graphic Novel**): after the synopsis, add a **blank line** and then the **last line** of `summary`, using the active locale pack's collected prefix:

```
Coleta: <Série original> (ano) #N1-#N2        (pt-BR)
Collects: <Series> (year) #N1-#N2             (en-US)
Enthält: <Serie> (Jahr) #N1-#N2               (de-DE)
```

Multiple series comma-separated (`Coleta: Green Lantern (1960) #76-#80, The Flash (1959) #217-#219`); the first entry carries `#N1` when issues are involved — the TPB `number` ordering (Step 1) parses it. **Research the collected content first, never invent it**: (1) the market's edition site (guiadosquadrinhos.com / panini.de / dc.com; 403 → `websearch` snippets), (2) the volume's editorial page (Panini/Eaglemoss/DC), (3) the Amazon/product synopsis of that exact volume (`websearch`), (4) fandom/League of Comic Geeks contents list. If the exact content still cannot be confirmed, register in `notes` the pack's unconfirmed label: `Coleta não confirmada: <motivo>`, `Collects not confirmed: <reason>` or `Enthält nicht bestätigt: <Grund>`.

**Scans are exempt** — a scan is a rip of a foreign edition; detection is the cover sidecar `scan_group` or a scan-group marker between parentheses in the raw filename (invariant: every scan carries `publisher: "DC Comics"`, the original US publisher — a Brazilian publisher proves non-scan, `DC Comics` alone proves nothing). **`validate_json.sh` enforces the line for the active locale**: a collected, non-scan summary without the locale prefix (and without the escape note) blocks validation and conversion.

Never leave `summary` empty. Never use a summary shorter than 30 characters.

---

## Step 4 — Characters and tags

Goal: fill `characters`, `tags`, `mainchar`.

Sources:
1. **dc.fandom.com/wiki/<issue>** — character lists.
2. Cover lookup URLs already fetched.

Rules:
- `characters`: major characters with speaking roles or plot relevance. **Always use real names** (e.g., `"Bruce Wayne, Selina Kyle"`). No codenames, no parenthetical format. **Never mix codename + real name** for the same character — if `Bruce Wayne` is listed, do NOT also list `Batman`.
- `tags`: **all characters from `characters` (real names)** + supporting characters, locations, organizations, key concepts. Tags CAN repeat characters from Characters — Komga does not index the `Characters` field, so every searchable character must appear in Tags too. Use consistent Portuguese accentuation (e.g., `Caçador de Marte`, not `Cacador de Marte`).
  **Never put a title in `tags`** — neither the issue's own `title` nor its story-arc name (`A Noite dos Homens-Monstro`, `O Intocável`, `Tecnologia de Ponta` …). Tags are for bulk-searchable *entities* (people, teams, places, organizations, concepts); titles live in `title` (+ `Título original` in `notes`). `validate_json.sh` rejects a tag that is (or contains) the issue title.
  **Never put an EVENT name in `tags` either** — not the PT canonical, not the English original, not an alias (`Hora Zero`, `Zero Hour`, `Brightest Day`, `Year of the Villain: Doom Rising`, `Green Lantern: Emerald Twilight` …). Events go in `metadata.story_arc` (or nowhere); `research.py::_validate` rejects them against `EVENT_TAG_DENY` (`scripts/constants.py`).
  **Never put an ERA name in `tags`** — the era already lives in `metadata.series_group`; a tag like `Renascimento`, `Dawn of DC`, `Alvorecer DC`, `Infinite Frontier` or `Pós-Crise` is redundant. Rejected against `SERIESGROUP_TAG_DENY` (`scripts/constants.py`).
- `mainchar`: the single most prominent character or team. **Use codename** (e.g., `"Batman"`, not `"Bruce Wayne"`).

**Examples:**

| Wrong | Correct |
|-------|---------|
| `characters: "Batman, Bruce Wayne, Coringa"` | `characters: "Bruce Wayne, Selina Kyle"` |
| `characters: "Robin (Dick Grayson), Gavião Negro (Katar Hol)"` | `characters: "Dick Grayson, Katar Hol"` |
| `characters: "Batman, Superman, Flash"` | `characters: "Bruce Wayne, Clark Kent, Jay Garrick"` |
| `tags: "Cacador de Marte, Fortaleza da Solidao"` | `tags: "Caçador de Marte, Fortaleza da Solidão"` |
| `tags: "Ras al Ghul, Talia Al Ghul"` | `tags: "Ra's al Ghul, Talia al Ghul"` |

---

## Step 5 — GTIN (optional)

Goal: fill `gtin` if found.

**Scans skip this step entirely.** If the file comes from a scan group (Darkseid Club, HQsOnline, GibiHQ, Zona Fantasma, Os Impossíveis…) it is a rip of a foreign edition, not a product you can identify by barcode: **no barcode page reads, no ISBN/ASIN/GTIN web lookups** — write `gtin: ""` plus a one-line `notes` ("scan sem contracapa/código de barras") and move on. Only a **legitimate Brazilian edition** (Panini, Eaglemoss, Editora Abril, or any other licensed BR printing) is worth researching, because there the EAN/ISBN identifies your actual product.

**Barcode reads belong to @cover-reader:** `prepare_batch.sh` builds one `montagem_barcode.jpg` per batch (legitimate editions only), @cover-reader reads it once and the digits land in each file's cover sidecar. Researchers never read images. When a sidecar barcode is missing or fails the check digit: try one web source, then leave `""`. Do not spend more effort chasing digits.

**Accepted value** (enforced by `validate_json.sh` → `research.py::_validate`):

- **13 digits** — EAN-13 / ISBN-13 (Brazilian editions, books, Panini/Eaglemoss)
- **12 digits** — UPC-A (American single issues)
- Check digit is verified; ISBN-10, 14-digit codes with leading zeros (`070989…`) and any other length are **rejected with an error**.

**Where to get it, in order:**

1. **The cover sidecar (preferred, no web needed).** @cover-reader read the barcode off this edition's own back cover — those digits identify **this exact edition**, no web confirmation required. A 10-digit ISBN-10 in the sidecar converts to ISBN-13 before filling.
2. **Web source**, when the file has no readable barcode or the digits fail the check digit:
   - BR editions: **panini.com.br**, or a `websearch` result snippet for `<title> ISBN`.
   - US editions: **leagueofcomicgeeks.com**, **comicvine.gamespot.com**, or a `websearch` result snippet for `<title> barcode`.
   - `guiadosquadrinhos.com` and `amazon.com.br` currently return **HTTP 403** — do not fetch them directly; rely on search snippets instead.
3. Still uncertain → `gtin: ""` and note it in `notes`.

The sidecar barcode digits may also be used to locate the issue during research, but the filled value must always be a valid 12/13-digit code that matches **this exact edition** (series + number + year).

---

## Step 6 — SeriesGroup

Map the publication date and context to the correct `metadata.series_group` value. Every
era has a stable ID: write the display name for `LIBRARY_LANGUAGE` into
`metadata.series_group` and the ID into `metadata.series_group_id`.

**Closed list (era of the original American content):**

| Stable ID | pt-BR | en-US | de-DE | Era |
|-----------|-------|-------|-------|-----|
| `pre_crisis` | `Pré-Crise` | `Pre-Crisis` | `Pre-Crisis` | Before *Crisis on Infinite Earths* (pre-1986) |
| `post_crisis` | `Pós-Crise` | `Post-Crisis` | `Post-Crisis` | Post-Crisis, pre-New 52 (1986–2011) |
| `new_52` | `Os Novos 52` | `The New 52` | `The New 52` | The New 52 (2011–2016) |
| `rebirth` | `Renascimento` | `DC Rebirth` | `Rebirth` | DC Rebirth (2016–2021) |
| `infinite_frontier` | `Fronteira Infinita` | `Infinite Frontier` | `Infinite Frontier` | Infinite Frontier (2021–2023) |
| `dawn_of_dc` | `Dawn of DC` | `Dawn of DC` | `Dawn of DC` | Dawn of DC (2023–2024) |
| `dc_all_in` | `DC All In` | `DC All In` | `DC All In` | DC All In (2024–) |
| `dc_all_in_absolute` | `DC All In, Absolute Universe` | `DC All In, Absolute Universe` | `DC All In, Absolute Universe` | Absolute Universe line (2024–) |
| `elseworlds` | `Elseworlds / Black Label` | `Elseworlds / Black Label` | `Elseworlds / Black Label` | Out-of-continuity stories |
| `""` (empty) | `""` | `""` | `""` | Only when the work genuinely fits no era (very rare) |

- The localized name is a display value; the stable ID is the cross-language key. A
  pt-BR artifact keeps writing `Pré-Crise` (never `Pre-Crisis`), a de-DE artifact writes
  `Pre-Crisis`; both carry `series_group_id: "pre_crisis"`.
- Validation accepts the stable ID, the library-language display, and the display of
  the artifact's own edition language; any other locale name is reported with the value
  to use.
- Brazilian collected editions (Sagas, DC Deluxe, Lendas): use the era of the **original
  content**, not the Brazilian publication date.

Authoritative copy: `docs/comicinfo.md` → `SeriesGroup` (keep the two tables in sync);
`locales/<tag>.json` → `series_groups` holds the same display for each supported language.

---

## Step 7 — StoryArc

`metadata.story_arc` = the canonical name of the **multi-series event / crossover** this issue is a verified part of. Every event also has a stable ID: write the display name for `LIBRARY_LANGUAGE` into `metadata.story_arc` and the ID into `metadata.story_arc_id`.

**Registry (only these values, or `""`):**

| Stable ID | pt-BR | en-US | de-DE |
|-----------|-------|-------|-------|
| `zero_hour` | `Hora Zero` | `Zero Hour` | `Zero Hour` |
| `crisis_on_infinite_earths` | `Crise nas Infinitas Terras` | `Crisis on Infinite Earths` | `Crisis on Infinite Earths` |
| `armageddon_2001` | `Armageddon 2001` | `Armageddon 2001` | `Armageddon 2001` |
| `no_mans_land` | `Terra de Ninguém` | `No Man's Land` | `No Man's Land` |
| `contagion` | `Contágio` | `Batman: Contagion` | `Batman: Contagion` |
| `legacy` | `O Legado do Demônio` | `Batman: Legacy` | `Batman: Legacy` |
| `reign_of_the_supermen` | `Reino dos Supermen` | `Reign of the Supermen!` | `Reign of the Supermen!` |
| `genesis` | `Genesis` | `Genesis` | `Genesis` |
| `day_of_judgment` | `Day of Judgment` | `Day of Judgment` | `Day of Judgment` |
| `jokers_last_laugh` | `Joker's Last Laugh` | `Joker's Last Laugh` | `Joker's Last Laugh` |
| `black_circle_urban_knights` | `Black Circle: Urban Knights` | `Black Circle: Urban Knights` | `Black Circle: Urban Knights` |
| `justice_league_breakdowns` | `Justice League: Breakdowns` | `Justice League: Breakdowns` | `Justice League: Breakdowns` |
| `gorilla_warfare` | `Gorilla Warfare` | `Gorilla Warfare` | `Gorilla Warfare` |
| `capital_punishment` | `Capital Punishment` | `Capital Punishment` | `Capital Punishment` |
| `siege_of_the_zi_charam` | `The Siege of the Zi Charam` | `The Siege of the Zi Charam` | `The Siege of the Zi Charam` |
| `underworld_unleashed` | `Underworld Unleashed` | `Underworld Unleashed` | `Underworld Unleashed` |
| `final_night` | `The Final Night` | `The Final Night` | `The Final Night` |
| `hard_traveling_heroes` | `Hard-Traveling Heroes: The Next Generation` | `Hard-Traveling Heroes: The Next Generation` | `Hard-Traveling Heroes: The Next Generation` |
| `dcu_trinity` | `DCU: Trinity` | `DCU: Trinity` | `DCU: Trinity` |
| `night_of_the_monster_men` | `A Noite dos Homens-Monstro` | `Night of the Monster Men` | `Night of the Monster Men` |
| `gotham_resistance` | `Resistência Gotham` | `Gotham Resistance` | `Gotham Resistance` |
| `year_of_the_villain` | `Ano do Vilão` | `Year of the Villain` | `Year of the Villain` |
| `fear_state` | `Estado de Medo` | `Fear State` | `Fear State` |
| `worlds_finest_children` | `Os Melhores Filhos do Mundo` | `Os Melhores Filhos do Mundo` | `Os Melhores Filhos do Mundo` |
| `knight_terrors` | `Terrores dos Cavaleiros` | `Knight Terrors` | `Knight Terrors` |

`worlds_finest_children` has no verified English or German published name, so those
packs keep the pt-BR name rather than inventing a translation. The registry lives in
`scripts/constants.py` (`STORYARC_EVENTS`) and is mirrored in `locales/<tag>.json` →
`story_arcs`.

- **Only events that span ≥2 series get a value.** The value is what generates a Komga reading list, and reading lists only pay off for events spread across several titles. An "event" contained inside a single series (e.g. a storyline running *Asa Noturna* #5–9) is read sequentially — filling it would just be visual noise in the reading-list tab. For those, leave `metadata.story_arc` empty; the arc name may still live in `title` and `notes`.
- **Fill it even when this batch (or this series) is the only part of the event you have downloaded.** Example: the event spans *Novos Titãs* #5–6, *Asa Noturna* #10 and *Batman* #3, and only the Asa Noturna issue is in the input → it still gets `metadata.story_arc` filled. That string is what lets the missing issues be downloaded later and tagged with the exact same value.
- **One canonical spelling per language.** The display value must be byte-identical across every series involved (same case, accents and wording) and the stable ID must match it, so `metadata.story_arc` acts as a join key. Record the original/English name and the source in `notes`.
- **Verify before filling — never assume.** Confirm from a reading order, the fandom `Event` field or an official event table that the issue is a genuine part/tie-in of a multi-series event (not merely published while the event ran) and that the story really leaves its own series. If the evidence is only "published during the event", leave it empty.
- **Do not confuse with Case 1** (`docs/folder-structure.md`): titles with two co-protagonists (e.g. *Batman e Superman*) get their own folder under `_crossovers/` and `"crossover": true` — that is a series, not a `metadata.story_arc`.
- **Standalone issues and single-series arcs** → `metadata.story_arc` empty. Never invent an event name just to fill the field.
- **A tie-in that is its own series** (its `Series` name already contains the event name, e.g. `Terrores dos Cavaleiros: Asa Noturna`, `Batman: Contagio` as a solo mini) → `metadata.story_arc` empty: the folder/series already groups it, and a reading list mirroring one single series is noise. This overrides "fill it even when only one series is downloaded" — that rule is for tie-ins **inside regular series** (e.g. an `Asa Noturna` issue of Knight Terrors).
- **Collected editions qualify too when they are the event's content on disk.** A TPB/Omnibus/Graphic Novel that compiles the event (or foundational issues readers need for it) keeps `metadata.story_arc` filled — the reading list must stay complete even when the event only exists in the library as a compiled volume (e.g. the *Zero Hora* TPB, *Flash de Dois Mundos* #123 and *Lanterna Verde* #040 inside the *Crise nas Infinitas Terras* list). All other rules (registry, byte-identical, no `Tags`) apply unchanged.

---

## Validation before submitting

Before calling `research.py validate`, verify:

- [ ] `filename` follows the standardized pattern (`Serie #NNN`, zero-padded, no scan group names, no original filename fragments)
- [ ] `metadata.series` is the canonical series name (published localized name, otherwise the original published name)
- [ ] `title` is the real story title in the metadata language (not `"Series #N"`, not a machine translation)
- [ ] `summary` is in the metadata language, ≥ 30 characters, from a real source
- [ ] `metadata.language` holds the edition language (`en-US`, `pt-BR`, `de-DE`) and is copied from `LANGUAGE`/the detection block
- [ ] `writer` contains only writers
- [ ] `volume` is the year of the series' first issue (not this issue's year)
- [ ] `year` is this specific issue's publication year
- [ ] `publisher` is a canonical name from the edition market's locale pack (or an accepted alias)
- [ ] `format` is from the closed list and in English
- [ ] `status` is `"Continuing"` or `"Ended"`
- [ ] `year_end` is set (4 digits, >= `volume`) when `status` is `"Ended"` and `metadata.one_shot` is false; empty when `"Continuing"`
- [ ] `metadata.series_group` is from the closed list or empty, and `metadata.series_group_id` is the matching stable ID when the value is filled
- [ ] `metadata.story_arc` holds the canonical (byte-identical) name of every **multi-series** event/crossover the issue is a verified part of, with the matching `metadata.story_arc_id`; `""` for standalone issues **and for single-series arcs** (Step 7)
- [ ] At least one URL in `sources`
- [ ] `metadata.nucleus` and `metadata.character` match the folder structure rules

After batch validation passes, the **orchestrator** converts the batch with `convert_batch.sh` (which runs, per file, the equivalent of):

```bash
./scripts/cli/convert_cbz.sh "<raw_file>" "<pesquisa.json>"
```

`ERRO: Já processado` means the CBZ already exists — skip and continue. Any other converter failure is a batch error to report; do not leave a validated JSON unconverted unless conversion itself failed. The orchestrator only verifies CBZs, deletes raws, and triggers `komga_scan.sh` after all batches return.

---

## Series.json rules

O `series.json` criado automaticamente pelo pipeline usa o formato Mylar (compatível com Komga).

### `total_issues`

**Deve ser o total de edições publicadas da série** (vinda do ComicVine), não a quantidade que o usuário tem na coleção.

| Exemplo | total_issues correto | Motivo |
|---------|---------------------|--------|
| Batman (1940-2011) | 715 | Série teve 715 edições |
| Detective Comics (1937-2011) | 881 | Série teve 881 edições |
| Action Comics (1938-) | 1050+ | Série continua publicando |
| Batman - Asilo do Coringa I (2008) | 5 | Minisserie de 5 edições |

**Errado:** `total_issues` com a quantidade de CBZs que o usuário tem.
**Correto:** `total_issues` com o total de edições já publicadas da série. A conversão grava `null` quando o total é desconhecido; use `generate_series_json.sh --apply` (campo `total_issues` do manifesto) para completá-lo.

### `status`

- `"Continuing"` — série em publicação
- `"Ended"` — série encerrada

`year_end` acompanha o `status`: preenchido quando `Ended`, vazio quando `Continuing`. É ele que decide se a pasta vira `Nome (YYYY-YYYY)` ou `Nome (YYYY)` (quando início e fim são o mesmo ano).

Se uma pasta existente discordar do período pesquisado no fandom, **a errada é a pasta** — mantenha o `year_end` pesquisado e corrija a pasta com `migrate_folders.sh` (nunca o contrário).

### Nomes em português

Tanto o `name` no `series.json` quanto o nome da pasta devem estar em português quando existe título brasileiro oficial.

| Errado | Correto |
|--------|---------|
| `Green Lantern: Emerald Dawn` | `Lanterna Verde - Amanhecer Esmeralda` |
| `Nightwing` | `Asa Noturna` |
| `Justice League America` | `Liga da Justiça` (se o título brasileiro for esse) |

---

## Research sources per language

The edition language (`metadata.language`, or `LANGUAGE` in the brief) selects the source
set. `locales/<tag>.json` → `research_sources` lists the same domains in machine-readable
form.

### Rules across all languages

1. **Localized published name first.** Use the name the edition's market actually printed.
2. **Original published name when no localized name exists.** Never machine-translate a
   series name, an issue title or an event name.
3. **Record the original in `notes`** whenever the metadata value is a translation:
   `Título original: '…'` (pt-BR), `Original title: '…'` (en-US) or
   `Originaltitel: '…'` (de-DE).
4. A translated synopsis is allowed when it is written by the researcher from verified
   facts (never by a translation service); say so in `notes`.
5. If the market has no usable source, research from English sources and record
   `Source language: en-US — no <language> source found.` in `notes`.

### en-US

| Domain | Use for |
|--------|---------|
| dc.fandom.com | Credits, story title, characters, issue pages (use the **API/wikitext**; direct HTML is 403) |
| dc.com | Publisher confirmation, official synopsis, solicitation headline |
| comicvine.gamespot.com | Issue/volume data, credits, synopsis, UPC — **currently HTTP 403**; use `websearch` snippets |
| comics.org (Grand Comics Database) | Issue index, credits, publication dates, cover dates |
| leagueofcomicgeeks.com | US UPC/barcode — **currently HTTP 403**; use `websearch` snippets |
| comicbookherald.com | Reading orders, crossover context |

### pt-BR

| Domain | Use for |
|--------|---------|
| guiadosquadrinhos.com | Brazilian editions, publisher, GTIN — **currently HTTP 403**; use `websearch` snippets |
| dc.fandom.com (including the `/pt-br` wiki) | Portuguese credits, titles, characters, synopses |
| panini.com.br | Panini editions, GTIN |
| amazon.com.br | GTIN, Brazilian edition confirmation — **currently HTTP 403**; use `websearch` snippets |
| comicbookherald.com | Reading orders, crossover context |

### de-DE

| Domain | Use for |
|--------|---------|
| de.wikipedia.org | German publication history, publisher and edition names |
| panini.de | Panini Deutschland editions, synopses, GTIN |
| comicguide.de | German comic database: series, issues, publication dates |
| deutschercomicguide.de | German comic guide: editions, cover dates, contents |
| dc.fandom.com | English credits, story title, characters (translate only when no German source exists) |

**Never invent data.** If a field cannot be found in the sources for the edition language,
leave it empty. The full registry of accepted event and era names is in
`scripts/constants.py` and mirrored per language in the locale packs.
