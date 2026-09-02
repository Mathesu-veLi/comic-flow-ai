# Research Workflow

This document defines the step-by-step research protocol the `batch-processor` agent follows for every file. Each file is researched individually — never copy fields from one file to another in the same batch.

---

## Starting points

Before any web research, the agent has two inputs:

1. **The raw filename** — often contains series name, issue number, and year.
2. **Cover lookup result** from `cover_lookup.py` — a JSON with:
   - `source_urls` — relevant URLs to fetch first
   - `raw_ocr` — text extracted from the cover image
   - `confidence` — `"high"` | `"low"` | `"none"`
   - `scan_group_logo` — `true` | `false`

### Using cover lookup results

| `confidence` | Action |
|---|---|
| `high` | Fetch `source_urls` first. Use `raw_ocr` to confirm series name and issue number. |
| `low` | Use `raw_ocr` as a hint only. Do not pre-fill fields without independent verification. |
| `none` | Ignore entirely. Research from filename only. |

### Scan group logo detected (`scan_group_logo: true`)

- The cover may be watermarked by a scan group (Darkseid Club, HQsOnline, etc.).
- **Do NOT infer `publisher` from the cover.** Always look up the original American edition via Step 1 to determine the publisher.
- The translator (scan group) is irrelevant to the metadata — use the original publisher only.

---

## Step 1 — Identify the work

Goal: determine `series`, `number`, `volume` (year of issue #1), `year` (this issue), `format`, `publisher`, `status`, `nucleo`, `personagem`, `oneshot`, `crossover`.

Sources to check:

1. **dc.fandom.com/wiki** — search for the series name. Confirm series existence, issue number, publication year, and whether it's an ongoing or one-shot.
2. **guiadosquadrinhos.com** — search for the Brazilian title to confirm if it's a Panini edition (`publisher: "Panini Comics"`).
3. **dc.com** — for publisher confirmation of American originals.

Key decisions at this step:

- **Is it a series or a one-shot?** If the publisher released (or plans) multiple numbered volumes, it is a series. Otherwise, one-shot.
- **Who is the nucleus and character?** See `estrutura-pastas.md`. For `Lanternas`, `personagem` is still required (it goes into `characters`, `tags`, `mainchar`, and `series.json`), but it does **not** create a character subfolder — series go directly under `Lanternas/`. For other Lanternas multi-character works, pick the character with the most narrative focus.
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

### `serie` — always in Portuguese

`serie` must be the **Portuguese title** of the series, not the English original. Research the Brazilian title via `guiadosquadrinhos.com` or the Panini/DC Brasil publication.

| Wrong | Correct |
|-------|---------|
| `"Green Lantern: Emerald Dawn"` | `"Lanterna Verde - Amanhecer Esmeralda"` |
| `"Green Lantern: Emerald Dawn II"` | `"Lanterna Verde - Amanhecer Esmeralda II"` |
| `"Nightwing"` | `"Asa Noturna"` |

If the work has no official Brazilian release and was only distributed as a fan scan, use the original English title.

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
- `serie` in `filename` must match `metadados.serie` exactly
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

**How to determine the order:** check the existing research JSONs in `CACHE_PESQUISAS` for other volumes of the same series. Each JSON has `summary` ending with `Coleta: Serie #N1-#N2`. Sort by N1 across all volumes, then assign sequential numbers. If this is the first volume being processed, assign `number: "1"` and note in `notas` that the full series ordering must be verified when other volumes are processed.

**Never use release order.** The *DC Deluxe* line did not publish volumes in story order; release date is irrelevant to `number`.

---

## Step 2 — Individual issue title and credits

Goal: fill `title`, `writer`, `penciller`, `inker`, `colorist`, `letterer`.

**`title` must be the individual story title, not `"Series #N"`.**

Sources:
1. **dc.fandom.com/wiki/<series>** → navigate to the specific issue's page for credits.
2. **guiadosquadrinhos.com** — often has PT-BR title and credits for Brazilian editions.

Rules:
- `writer` contains only writers. Never mix with pencillers.
- If credits are not found after checking both sources, leave fields empty. Never invent credits.

---

## Step 3 — Synopsis in Portuguese

Goal: fill `summary` (≥ 30 characters, in PT-BR, from a real source).

Sources (in order of preference):
1. **guiadosquadrinhos.com** — PT-BR synopses for Brazilian editions.
2. **dc.fandom.com/pt** — Portuguese-language DC wiki.
3. **dc.fandom.com/wiki** — translate the English synopsis to Portuguese as a last resort (label it as translated in `notas`).

For TPBs, Omnibus, Absolutes: after the synopsis, add on a new line: `Coleta: Serie #N1-#N2`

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

Sources:
1. **guiadosquadrinhos.com** — ISBN/EAN for Brazilian editions.
2. **amazon.com.br** — barcode listed on product page.
3. **panini.com.br** — for Panini editions.

Only fill if the GTIN matches **this exact edition** (series + number + year). Leave empty if uncertain.

---

## Step 6 — SeriesGroup

Map the publication date and context to the correct `seriesgroup` value. See `comicinfo.md` for the full table.

Brazilian collected editions (Sagas, DC Deluxe, Lendas): use the era of the **original content**, not the Brazilian publication date.

---

## Step 7 — StoryArc

Fill `storyarc` only if this issue is part of a crossover spanning **multiple different series**.

- Single-series batches: `storyarc` must be empty.
- Never use `storyarc` to group issues of the same series.

---

## Validation before submitting

Before calling `pesquisar.py validar`, verify:

- [ ] `filename` follows the standardized pattern (`Serie #NNN`, zero-padded, no scan group names, no original filename fragments)
- [ ] `serie` is in Portuguese (not the English original title)
- [ ] `title` is the real story title, not `"Series #N"`
- [ ] `summary` is in Portuguese, ≥ 30 characters, from a real source
- [ ] `writer` contains only writers
- [ ] `volume` is the year of the series' first issue (not this issue's year)
- [ ] `year` is this specific issue's publication year
- [ ] `publisher` is from the closed list
- [ ] `format` is from the closed list and in English
- [ ] `status` is `"Continuing"` or `"Ended"`
- [ ] `seriesgroup` is from the closed list or empty
- [ ] `storyarc` is empty if all batch files share the same `series`
- [ ] At least one URL in `fontes`
- [ ] `nucleo` and `personagem` match the folder structure rules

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
**Correto:** `total_issues` com o total de edições já publicadas da série.

### `status`

- `"Continuing"` — série em publicação
- `"Ended"` — série encerrada

### Nomes em português

Tanto o `name` no `series.json` quanto o nome da pasta devem estar em português quando existe título brasileiro oficial.

| Errado | Correto |
|--------|---------|
| `Green Lantern: Emerald Dawn` | `Lanterna Verde - Amanhecer Esmeralda` |
| `Nightwing` | `Asa Noturna` |
| `Justice League America` | `Liga da Justiça` (se o título brasileiro for esse) |

---

## Allowed research sources

| Domain | Use for |
|--------|---------|
| dc.fandom.com | Credits, individual title, characters, issue pages |
| guiadosquadrinhos.com | Brazilian editions, GTIN, PT-BR synopsis |
| dc.com | Publisher confirmation, English synopsis |
| amazon.com.br | GTIN, Brazilian edition confirmation |
| panini.com.br | Panini editions, GTIN |
| comicbookherald.com | Reading orders, crossover context |
| wikipedia.org | Historical context |

**Never invent data.** If a field cannot be found in any of the above sources, leave it empty.
