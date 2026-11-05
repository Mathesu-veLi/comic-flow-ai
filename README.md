# dc-comics-ai

Automation pipeline that organizes and enriches a DC Comics library, converting raw files
(CBR, CBZ, PDF) into standardized CBZs with `ComicInfo.xml` metadata, ready for
[Komga](https://komga.org/).

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Komga](https://img.shields.io/badge/Komga-compatible-6f42c1)](https://komga.org/)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![LLM](https://img.shields.io/badge/LLM-OpenAI--compatible-111)](#llm-configuration)

### What it does

- 🗂️ **Organizes by itself** — every edition lands in `Nucleus/Character/Series (YYYY-)`, no manual renaming
- 🔎 **Researches with an LLM** — fandom, cover and barcode become a complete `ComicInfo.xml` in the library language
- ⬇️ **Downloads from links** — MediaFire, Mega, 4shared and TeraBox, resumable and without duplicating what you already have
- 🧭 **Reading orders** — per-character and per-event tracks, with prerequisites across tracks and Komga lists
- 🩺 **Audits** — gaps, duplicates, `series.json` and automatic Komga rescans

> **Português:** a biblioteca do mantenedor é pt-BR. O pipeline funciona em inglês, mas os
> dados (sinopses, nomes de séries, pastas) permanecem no idioma em que foram publicados —
> veja [Supported languages](#supported-languages).

## Table of contents

- [How it works](#how-it-works)
- [Project structure](#project-structure)
- [Installation](#installation)
- [Usage](#usage)
- [Reading orders](#reading-orders)
- [Library folder structure](#library-folder-structure)
- [Metadata](#metadata)
- [Supported languages](#supported-languages)
- [License](#license)

---

## How it works

1. **You** drop raw files into `input/` — zip-batches (a `.zip` whose members are all raws) are expanded automatically to `input/<name>/` and deleted after a verified extraction
2. **The pipeline** (`./scripts/cli/pipeline.sh process`) scans the queue and processes batches of up to 10 files from the same group
3. For each batch, **scripts do the mechanical work** and **LLM calls do only what needs judgement** (through any OpenAI-compatible endpoint configured in `.env`):
   - `prepare_batch.sh` — skips what was already processed, extracts the covers, fetches and parses the fandom wikitext (in parallel), builds the cover/barcode montages and generates one *brief* per file
   - `research_issue.py` — **one per file, in parallel**: researches and fills the research artifact (`<slug>.json`), validates it, runs the deterministic fixers and retries once with the validator findings
   - `read_covers.py` — **1 run per batch**, vision only: sends the montages to the vision model → `covers.json` → `write_sidecars.sh`, with one re-prepare retry per flagged cover
   - `convert_batch.sh` — validates the whole batch (blocks on any error; a validation block triggers the fixers and one retry) and converts in parallel with `ComicInfo.xml`
   - `fixers.py` / `wiki_prefix.py` / `queue.sh` / `clean_input.sh` — automatic repair of tag errors, wikitext prefix recovery, download retry and cleanup
4. The pipeline cleans `input/`, audits folders and `series.json`, and triggers the **Komga** rescan

```
pipeline ─ prepare_batch.sh ─ series_info ─ read_covers ─┬─ research_issue #1 ─┐
                                                         ├─ research_issue #2 ─┼─ convert_batch.sh ─ clean_input ─ Komga
                                                         └─ research_issue #3 ─┘
```

---

## Project structure

```
~/dc-comics-ai/
├── config.py                    ← local configuration (never commit)
├── config.example.py            ← configuration template
├── .env.example                 ← LLM settings template (copy to .env; never commit)
├── prompts/                     ← system prompts (issue research, covers, series info, order, wiki prefix)
├── scripts/
│   ├── cli/                     ← .sh wrappers (reference: scripts/cli/README.md)
│   ├── llm/                     ← OpenAI-compatible LLM client, tools and agent loop
│   ├── pipeline.py              ← queue pipeline without an agent (process / status)
│   ├── read_covers.py           ← vision cover reading and sidecars
│   ├── research_issue.py        ← research one issue + validate/fix/retry
│   ├── series_info.py           ← cached series-level research
│   ├── plan_order.py            ← reading-order proposals
│   ├── cloudflare.py            ← headed Patchright Cloudflare Turnstile resolver
│   ├── sources.py               ← Guia dos Quadrinhos / League metadata providers
│   ├── wiki_prefix.py           ← Fandom prefix lookup (wikitext recovery)
│   ├── fixers.py                ← deterministic tag fixers + download diagnosis
│   ├── router.py                ← deterministic destination routing
│   ├── research.py              ← research JSON management
│   ├── series_registry.py       ← canonical series names and folders across languages
│   ├── extract_cover.py         ← cover extraction (classification via `read`)
│   ├── vision_check.py          ← detects whether the LLM accepts images (VISION_MODE)
│   ├── batch.py                 ← prepare / wikitext / sidecars / convert (batch)
│   ├── download_queue.py        ← resumable queue (phase derived from disk) + timing history
│   ├── download.py              ← downloads comics from a link into input/ (dl_*.py modules: source, MediaFire, Mega, 4shared, TeraBox)
│   ├── library.py               ← read-only helpers over the library on disk
│   ├── audit_gaps.py            ← missing issues, mixed padding, odd names
│   ├── audit_duplicates.py      ← duplicates by bytes, by name and by cover
│   ├── reading_order.py         ← reading orders (CLI); order_graph/disk/outputs/komga modules
│   ├── switch_model.py          ← switches LLM_MODEL / LLM_VISION_MODEL in .env
│   ├── cover_lookup.py          ← reverse image search
│   ├── process_cbz.py           ← conversion pipeline
│   └── trigger_komga_scan.py    ← triggers a Komga rescan
├── order/                       ← reading orders (local data, outside git): targets.json, tracks/, units/
├── docs/
│   ├── comicinfo.md             ← ComicInfo.xml metadata reference
│   ├── download.md              ← download by link: sources, hosts, state
│   ├── folder-structure.md      ← folder structure rules
│   ├── reading-order.md         ← reading orders (characters and big events)
│   ├── adding-a-language.md     ← contributor guide for a new language
│   └── research-workflow.md     ← research protocol
├── tests/                       ← pytest (fake config; never touches the real library)
├── requirements.txt             ← runtime dependencies
├── requirements-dev.txt         ← test dependencies
└── LICENSE                      ← MIT
```

```
/mnt/HDD/Document/comics/
├── DC Comics/                   ← organized library
│   ├── Batman/
│   │   ├── Bruce Wayne/
│   │   └── Dick Grayson/
│   ├── _crossovers/             ← series with co-protagonists from different nuclei
│   └── _oneshots/               ← multi-character events without a single owner
└── .data/
    ├── input/                   ← raw files arrive here
    ├── cache/
    │   ├── research/            ← research JSONs (<slug>.json)
    │   └── covers/              ← extracted covers (<slug>.jpg)
    └── logs/
```

---

## Installation

### 1. Clone and configure

```bash
git clone <repo> ~/dc-comics-ai
cd ~/dc-comics-ai
cp config.example.py config.py
# Edit config.py with your paths and API keys
cp .env.example .env
# Edit .env with your LLM gateway URL, key and models (see LLM configuration below)
```

`LIBRARY_LANGUAGE` is required and has no default: set it to the BCP 47 tag of the
language your library is catalogued in (`en-US`, `pt-BR` or `de-DE`). The public
`config.example.py` ships it empty on purpose.

### 2. Python dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

System dependencies (CachyOS / Arch):
```bash
sudo pacman -S unrar poppler hunspell-pt-br   # CBR, PDF and pt_BR dictionary (accents.sh)
sudo pacman -S megatools aria2 # only to download by link: Mega (megadl) and TeraBox (aria2c)
```

Tesseract is mandatory for edition-language detection. Install it with the packs of every
language in `SUPPORTED_LANGUAGES` (`eng`, `por`, `deu`):

```bash
sudo pacman -S tesseract tesseract-data-eng tesseract-data-por tesseract-data-deu
tesseract --list-langs
```

`curl_cffi` (MediaFire/4shared/TeraBox) comes with `requirements.txt`. For **TeraBox**
links, fill `TERABOX_NDUS` in `config.py` with the `ndus` cookie of a logged-in account
(DevTools → Application → Cookies); the `NDUS` environment variable is an alternative.
Never commit that value.

The agent creates and activates the venv automatically on the first run
(`./scripts/cli/setup_venv.sh`).

### 3. LLM configuration

The research and cover-reading steps call any **OpenAI-compatible** chat-completions
endpoint (the default is the [Kilo gateway](https://ai-gateway.kilo.ai), using its
`x-api-key` header). Credentials live in `.env` (gitignored; copy `.env.example`):

```bash
LLM_BASE_URL=https://ai-gateway.kilo.ai/api/v1
LLM_API_KEY_1=...                  # keys are rotated in numeric order on
# LLM_API_KEY_2=...                # 401/402/403, 429 or after 5xx retries
# LLM_API_KEY=...                  # legacy single key (tried last)
LLM_AUTH_HEADER=x-api-key          # or "authorization" for Bearer <key>
LLM_MODEL=kilo-auto/free           # text model (research, series info, orders)
LLM_VISION_MODEL=nvidia/nemotron-3.5-super-vl:free   # cover reading; empty/none disables
LLM_TIMEOUT=120
LLM_MAX_RETRIES=4
LLM_MAX_TOKENS=8192
```

For vision, `LLM_VISION_API_KEY_1`, `_2`, … rotate the same way; when a
numbered vision key is empty or absent, `LLM_API_KEY_<same number>` is used.
The legacy `LLM_VISION_API_KEY` and provider-specific variables
(`GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GOOGLE_GENERATIVE_AI_API_KEY`) remain
as fallbacks. Keys are deduplicated, so repeating a value across variables does
not cause the same key to be tried twice.

Real environment variables override `.env`; `config.py` stays untouched (paths and library
settings only). `.env` is chmod 600 when written by `switch_model.sh`.

At the start of every pipeline run the vision check runs:

```bash
./scripts/cli/vision_check.sh
```

The result (`VISION_MODE=native|none`) decides the batch flow: `native` → `read_covers.py`
reads the montages and writes the cover sidecars; `none` → skips the montages and cover
reading, and the researchers receive `COVER_MODE=none` (title comes from `StoryTitle1`,
without cover borders). If the model has no cached result (`unknown`), the pipeline runs a
one-off test with a generated image (`probe-make` / `probe-verify` via the vision model).
The result is cached for 12 h in `.data/cache/vision.json`; `--refresh` forces a new check.

**Switching models (free only):**
`./scripts/cli/switch_model.sh [--permitir-pago] <provider/model> [text|vision|all]`
updates `LLM_MODEL` and/or `LLM_VISION_MODEL` in `.env` and revalidates vision. It only
accepts `*-free` or `*:free` ids; `--permitir-pago` forces another. Different models for
text and vision are allowed (e.g. only the vision model needs image input).

### 4. SerpApi (optional, but recommended)

Sign up at [serpapi.com](https://serpapi.com) and put your key in `config.py` under
`SERPAPI_KEY`.

### 5. Create the data folders

```bash
mkdir -p /mnt/HDD/Document/comics/.data/{input,cache/{research,covers},logs}
```

---

### External metadata sources (opt-in)

`./scripts/cli/lookup.sh query "Batman"` searches the metadata providers and
prints JSON candidates (title, publisher, cover date, URL, source).
`./scripts/cli/lookup.sh lookup "Batman #1"` also fetches the best match: it
picks the edition whose title best matches the query (preferring the exact
series/periodical over variants), resolves the issue when the query contains
`#1`, and prints its full metadata (creators, publisher, date, category, pages,
format, price). `lookup.sh page <url>` extracts metadata from a single
GQ/League/ComicVine page.

Provider order is language-aware: **en-US** tries **ComicVine** first (original
credits/synopses), then League of Comic Geeks, then Guia dos Quadrinhos;
**pt-BR/unknown** tries Guia dos Quadrinhos first, then ComicVine, then League.
Pass `--language en-US` (or `--provider comicvine`) to force it. ComicVine needs
a free `COMICVINE_API_KEY` in `.env`; without it that provider is skipped.
`lookup` falls through to the next provider when the requested issue is not in
the first one.

The Cloudflare bypass (`scripts/cloudflare.py`, Patchright headed under Xvfb) is
modeled on `ps4-games-downloader/turnstile_solver.py`: no headless, no extra
Chromium args, persistent `cf_clearance` profile, and — if the widget does not
solve itself — a real mouse movement + click on the iframe coordinates, with a
`cf-turnstile-response` check before clicking. It is optional: without
`patchright`/a browser the script tries plain HTTP and reports what it could not
get. Scraping is best-effort, cached for 7 days, and the research pipeline still
falls back to websearch when it fails. See
`scripts/cli/README.md` → "External metadata sources".

## Usage

### Pipeline

```bash
cd ~/dc-comics-ai
./scripts/cli/pipeline.sh process                 # process everything in input/
./scripts/cli/pipeline.sh process --source <url>  # download from a link first, then process
./scripts/cli/pipeline.sh process --max-batches 2 --jobs 3 --no-vision --no-komga
./scripts/cli/pipeline.sh status                  # queue + vision status
```

The pipeline runs the whole queue without an interactive agent: per batch it ensures the
series cache, runs `prepare_batch.sh`, `read_covers.py`, the issue researchers in parallel
(`research_issue.py`), then `convert_batch.sh`; afterwards it cleans `input/`, audits
folders/`series.json`, triggers the Komga scan and prints a session summary with
`Items needing attention` (exit 2 when anything needs a human). Interrupting it is safe:
the queue resumes from disk.

### Queue, audits and tests

The disk is the source of truth: nothing below keeps a parallel database.

- `./scripts/cli/queue.sh status|next [--download-only <id>] [--retry]` — each file's phase in `input/` (`new` → `cover_read` → `research_partial` → `researched` → `converted`) is **derived** from sidecars, research artifacts (`<slug>.json`) and the existing CBZ; only failures (`queue_errors.json`, blocks after 2; legacy `fila_erros.json` is still read) and per-phase timings (`logs/batches.jsonl`, `queue.sh history`; legacy `logs/lotes.jsonl` is still read) are written. `--download-only` limits the queue to files that came from one `download.sh`; `--retry` removes the failure block. An interrupted session resumes where it stopped.
- `./scripts/cli/audit_gaps.sh` — holes in numbered series (≥5 issues; `Volume N` counts as issue N), mixed digit padding (the validator requires 3) and odd names. Accepted gaps: `--ignore "<relative folder>" 29-31,34` (written to `.data/ignored_gaps.json`; legacy `.data/lacunas_ignoradas.json` is still read).
- `./scripts/cli/audit_duplicates.sh [--fast]` — same bytes, same number in the same series (`#01` × `#001`) or a similar cover (dHash); suggests which one to keep, **never deletes**. Heuristic: Brazilian edition (Panini/Abril/Eaglemoss) > `DC Comics`, then more pages, then larger file.
- `pip install -r requirements-dev.txt && ./scripts/cli/test.sh` — regression tests for the validator (one business rule per test) and the helpers; they use a fake `config` and never touch the real library. Run after any change to `research.py`/`constants.py`.

**Security:** the LLM tools refuse `config.py` and `.env` (paths and API keys). The key is
never sent to the model; that reduces the risk, but it is not a sandbox.

### Downloading comics by link

Use the pipeline with `--source`:

- `./scripts/cli/pipeline.sh process --source <url>` — downloads only what is in the source into `input/` and processes **only those files**
- `./scripts/cli/download.sh <url>` then `./scripts/cli/pipeline.sh process` — processes **everything** in `input/`
- `./scripts/cli/pipeline.sh process` — without downloading

`<source>` can be the `.html` of a Darkseid Club scan page (**recommended**), the topic URL
or a TeraBox shared-folder link. Issue links can be MediaFire, Mega or 4shared (4shared
without validation).

**How to save the forum page:** open the topic in the browser → right click → **"Save page
as…"** (complete HTML, ~170 KB) → give the path to the `.html`. Do not use `view-source:`.

```bash
./scripts/cli/download.sh ~/Downloads/topic.html --dry-run   # plan only (number, host, name, download/skip)
./scripts/cli/download.sh ~/Downloads/topic.html             # downloads; rerunning resumes where it stopped
./scripts/cli/download.sh "https://terabox.com/s/1AbC..."     # TeraBox folder (needs TERABOX_NDUS)
```

Files are named `<Series> #NNN (<volume year>).cbr`; anything already in `input/` or in the
library (same number **in the folder of the same volume**) is skipped, and the state lives
in `.data/downloads/<id>.json`. Use `--series`/`--volume` when the source does not carry the
series in the name, `--ids 1-12,15` to download only part, and `--redo` to ignore the
previous state. Details and per-host parameters: `docs/download.md`.

### Commands (command line)

Complete reference for every wrapper — flags, exit codes and pitfalls:
[`scripts/cli/README.md`](scripts/cli/README.md).

**Batch pipeline**

```bash
./scripts/cli/pipeline.sh process [--source URL] [--max-batches N] [--jobs 3] [--no-vision] [--order]
./scripts/cli/extract_batch.sh --dry-run     # zip-batch → raws in input/<name>/ (automatic in prepare_batch)
./scripts/cli/prepare_batch.sh <raw>…            # phase 1: skip-check, covers, wikitext, montages, brief
./scripts/cli/read_covers.sh <manifest.json>     # vision cover reading → covers.json → sidecars
./scripts/cli/research_issue.sh --brief <brief_NN.md>   # one issue artifact, validate/fix/retry
./scripts/cli/series_info.sh "<series>"          # cached series-level research
./scripts/cli/write_sidecars.sh <manifest> <covers.json>
./scripts/cli/convert_batch.sh <slug>.json…      # validate + fix + convert
./scripts/cli/fixers.sh <slug>.json              # deterministic tag repairs (+ --diagnose-download)
./scripts/cli/clean_input.sh --dry-run          # deletes the raw only if the CBZ passes verify_cbz.sh
```

**Library maintenance**

```bash
./scripts/cli/repair_cbz.sh --audit             # ComicInfo out of order, divergent Volume, placeholder Title
./scripts/cli/restore_cbz.sh --audit <cbz> <backup>
./scripts/cli/audit_years.sh                    # year suffix x series.json/CBZs
./scripts/cli/accents.sh --dry-run               # pt_BR accents (hunspell)
./scripts/cli/generate_series_json.sh --audit       # folders without series.json
./scripts/cli/migrate_folders.sh --audit           # folder name x series.json
./scripts/cli/clean_orphans.sh --dry-run         # .cbz.tmp, backups and empty folders
```

All of them are read-only by default: `--fix` (repair/restore), `--apply` (generate/migrate)
and `--apply` (clean orphans) require an explicit path or manifest. `accents.sh` only
proposes — the fix goes through `repair_cbz.sh --apply` with the TSV manifest.

**Research and diagnostics**

```bash
./scripts/cli/search.sh "query"               # web search for the research phase
./scripts/cli/wiki_prefix.sh "<series>"        # Fandom page prefix for the wikitext
./scripts/cli/export_thinking.sh --latest      # one run's steps, tool calls and timings
```

**Direct Python scripts**

```bash
python3 scripts/research.py model
python3 scripts/research.py verify /mnt/HDD/.../input/Batman\ #007.cbr
python3 scripts/router.py resolve /mnt/HDD/.../cache/research/batman_007.json
python3 scripts/process_cbz.py <raw_file> <slug>.json
python3 scripts/trigger_komga_scan.py
```

---

### Reading orders

Complete order for **characters** and **big events** (e.g. Crisis on Infinite Earths);
small events remain only as `StoryArc`. Each character/event is a **track** (an ordered
list in `order/trilhas/`); a unit can require another track **up to a point** (e.g. before
Green Lantern #36, Superman up to *The Death and Return*, fully expanded). It becomes one
`Order · <name>` list per track in Komga via the API (only the character's track, without
expanded prerequisites) and an offline `index.html` page, without touching the CBZs.

```bash
# query and navigation
./scripts/cli/order.sh start "Green Lantern"   # order with prerequisites from other tracks expanded (HAVE / PARTIAL / MISSING)
./scripts/cli/order.sh download  "Batman"           # only what is missing, in order
./scripts/cli/order.sh until lv-finais-era-jones    # everything that must be read up to that unit
./scripts/cli/order.sh generate                      # index.html (visual), .md and .cbl in .data/order/
./scripts/cli/order.sh sync-komga --apply       # creates/updates the lists in Komga
./scripts/cli/order.sh gaps                    # incomplete tracks, proposals, weak sources and tracks that do not reach the era
./scripts/cli/order.sh era                        # each character track x current era (DC All In): where it stopped and what is missing
./scripts/cli/order.sh coverage "Batman"         # what of the character is not in any track yet
./scripts/cli/order.sh validate                    # data consistency (0 errors required)
./scripts/cli/order.sh targets                      # targets and current era
./scripts/cli/order.sh complete <target>            # marks a prerequisite track as complete

# planning flow
./scripts/cli/order.sh new <cbz>…               # what is in no track
./scripts/cli/plan_order.sh --cbz <cbz> --proposal <path>   # writes a proposal (never applies)
./scripts/cli/order.sh apply <proposal> --dry-run
./scripts/cli/order.sh approve <id>…
```

Details, data format and post-pipeline flow: `docs/reading-order.md`.

## Library folder structure

```
DC Comics/
  <Nucleus>/
    <Character>/
      <Series> (YYYY-)/
      _oneshots/
  <Nucleus without character>/
    <Series> (YYYY-)/
    _oneshots/
  <Character without nucleus>/
    <Series> (YYYY-)/
    _oneshots/
  _crossovers/
    <Series with co-protagonists from different nuclei>/
  _oneshots/
    (multi-character events and TPBs without a single owner)
```

**Nuclei without a character (current folder names):** Lanternas, Liga da Justiça, Titãs,
Lobo, Caçador de Marte, Katar Hol, Vigilante, Slade Wilson, Vril Dox, Zatanna.

See `docs/folder-structure.md` for the full rules.

---

## Metadata

See `docs/comicinfo.md` for the complete reference of every `ComicInfo.xml` field.

Accepted publishers: `DC Comics` | `Panini Comics` | `Eaglemoss Collections` | `Editora Abril`

### series.json

The `series.json` generated by the pipeline uses the Mylar format (Komga-compatible). See
`docs/comicinfo.md` for the complete structure.

**Important rule:** `total_issues` must be the total number of issues published for the
series (ComicVine), not the number the user owns. The file created automatically by the
conversion starts as `null` (unknown); fill it once the total has been researched
(`generate_series_json.sh --apply` accepts the field in the manifest).

---

## Supported languages

**Today the pipeline targets DC Comics only.** The data model is publisher-neutral (the
publisher is a field, not a code path), so other publishers can be added later without
reworking the pipeline; that is not implemented yet.

Supported languages, all with a complete locale pack:

| Language | `LanguageISO` | Tesseract | Locale pack |
|---|---|---|---|
| `en-US` | `en-us` | `eng` | `locales/en-us.json` |
| `pt-BR` | `pt-br` | `por` | `locales/pt-br.json` |
| `de-DE` | `de-de` | `deu` | `locales/de-de.json` |

Three independent settings decide the language of an artifact:

- `LIBRARY_LANGUAGE` — the language of the catalogue: series names, folders, `Series`.
- `metadata.language` — the edition language (the language printed in the comic).
- `METADATA_MODE` — `library` (metadata text follows `LIBRARY_LANGUAGE`) or `edition`
  (metadata text follows `metadata.language`).

The binding contract is
[`docs/architecture/language-and-schema.md`](docs/architecture/language-and-schema.md).
To add a language, follow [`docs/adding-a-language.md`](docs/adding-a-language.md): one
locale pack plus tests, no Python edit. A market publisher is added to the edition's
locale pack; a DC imprint, era or story arc is data in `data/taxonomy/dc/`, not a code
change. Taxonomy belongs to the work, never to the publisher.

Contributions are welcome: keep the schema keys and code in English, and keep domain data
(summaries, series names, folder names) in the language it was published in.

---

## Commits

Commits are made on behalf of `Mathesu-veLi` following
[Conventional Commits](https://www.conventionalcommits.org/).

---

## License

[MIT](LICENSE) © 2026 Mathesu-veLi
