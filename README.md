# dc-comics-ai

Automation pipeline that organizes and enriches a DC Comics library, converting raw files
(CBR, CBZ, PDF) into standardized CBZs with `ComicInfo.xml` metadata, ready for
[Komga](https://komga.org/).

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Komga](https://img.shields.io/badge/Komga-compatible-6f42c1)](https://komga.org/)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![Agents](https://img.shields.io/badge/agents-OpenCode-111)](https://opencode.ai)

### What it does

- 🗂️ **Organizes by itself** — every edition lands in `Nucleus/Character/Series (YYYY-)`, no manual renaming
- 🔎 **Researches with agents** — fandom, cover and barcode become a complete `ComicInfo.xml` in the library language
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
2. **The orchestrator** scans the queue and processes batches of up to 10 files from the same group
3. For each batch, **scripts do the mechanical work** and **subagents do only what needs judgement**:
   - `prepare_batch.sh` — skips what was already processed, extracts the covers, fetches and parses the fandom wikitext (in parallel), builds the cover/barcode montages and generates one *brief* per file
   - `@cover-reader` — **1 dispatch per batch**, vision only: 2–3 `read`s on the montages → `covers.json` → `write_sidecars.sh`
   - `@issue-researcher` — **1 per file, 3 in parallel**: researches and fills the research artifact (`<slug>.json`) and validates it
   - `convert_batch.sh` — validates the whole batch (blocks on any error) and converts in parallel (2 jobs) with `ComicInfo.xml`
4. **The orchestrator** cleans `input/`, audits folders and `series.json`, and triggers the **Komga** rescan

```
orchestrator ─ prepare_batch.sh ─ series_info (cache) ─ @cover-reader ─┬─ @issue-researcher #1 ─┐
                                                                        ├─ @issue-researcher #2 ─┼─ convert_batch.sh ─ clean_input ─ Komga
                                                                        └─ @issue-researcher #3 ─┘
```

---

## Project structure

```
~/dc-comics-ai/
├── config.py                    ← local configuration (never commit)
├── config.example.py            ← configuration template
├── opencode.json                ← OpenCode configuration (default_agent, build agent)
├── prompts/
│   └── build.txt                ← system prompt of the build agent
├── scripts/
│   ├── cli/                     ← .sh wrappers used by the agents (reference: scripts/cli/README.md)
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
│   ├── switch_model.py          ← switches the agents' model in one place
│   ├── cover_lookup.py          ← reverse image search
│   ├── process_cbz.py           ← conversion pipeline
│   └── trigger_komga_scan.py    ← triggers a Komga rescan
├── order/                       ← reading orders (local data, outside git): targets.json, tracks/, units/
├── docs/
│   ├── comicinfo.md             ← ComicInfo.xml metadata reference
│   ├── download.md              ← download by link: sources, hosts, state (for the agents)
│   ├── folder-structure.md      ← folder structure rules
│   ├── reading-order.md         ← reading orders (characters and big events)
│   ├── adding-a-language.md     ← contributor guide for a new language
│   └── research-workflow.md     ← agent research protocol
├── tests/                       ← pytest (fake config; never touches the real library)
├── requirements.txt             ← runtime dependencies
├── requirements-dev.txt         ← test dependencies
├── LICENSE                      ← MIT
└── .opencode/
    ├── agents/
    │   ├── orchestrator.md      ← primary: queue, batch, cleanup
    │   ├── cover-reader.md      ← vision subagent (1 per batch)
    │   ├── issue-researcher.md  ← research subagent (1 per file)
    │   ├── order-planner.md     ← reading-order subagent (1 per series, optional)
    │   └── commit.md            ← commit agent (atomic history)
    └── skills/
        ├── comic-download/      ← download.sh failure diagnosis, loaded on demand by the orchestrator
        ├── cover-reading/       ← loaded on demand by the cover-reader
        ├── issue-research/      ← loaded on demand by the issue-researcher
        └── order-research/      ← loaded on demand by the order-planner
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

### 3. Vision (no plugin)

The configured model (`opencode/mimo-v2.6-flash-free`) accepts images natively, so the
agent uses OpenCode's own `read` tool — **no vision plugin is required**, and
`describe_image` is denied in the agent permissions.

At the start of every session the orchestrator runs:

```bash
./scripts/cli/vision_check.sh
```

The result (`VISION_MODE=native|none`) decides the batch flow: `native` → the
orchestrator dispatches `@cover-reader` (the only agent that looks at images, via `read`);
`none` → skips `@cover-reader` and the montages, and the researchers receive
`COVER_MODE=none` (title comes from `StoryTitle1`, without cover borders). If the OpenCode
catalogue cannot classify the model (`unknown`), the orchestrator runs a one-off test with
a generated image (`probe-make` / `probe-verify`). The result is cached for 12 h in
`.data/cache/vision.json`; `--refresh` forces a new check.

**If you installed the plugin before** (`opencode plugin github:gitawego/opencode-vision --global`),
remove `"github:gitawego/opencode-vision"` from the `plugin` array in
`~/.config/opencode/opencode.json` and restart OpenCode.

**Switching models (free only):** `./scripts/cli/switch_model.sh <provider/model> [agent ...]`
updates `.opencode/agents/*.md` and `opencode.json` and revalidates vision. It only accepts
`*-free` ids (OpenCode Zen) or `*:free` ids (OpenRouter); `--permitir-pago` forces another.
Different models per agent are allowed (e.g. only the `cover-reader` needs vision).
Suggested free fallbacks: `opencode/mimo-v2.5-free` (OpenCode Zen) and a `:free` model with
vision on OpenRouter — confirm image support with `./scripts/cli/vision_check.sh` after
switching.

### 4. SerpApi (optional, but recommended)

Sign up at [serpapi.com](https://serpapi.com) and put your key in `config.py` under
`SERPAPI_KEY`.

### 5. Create the data folders

```bash
mkdir -p /mnt/HDD/Document/comics/.data/{input,cache/{research,covers},logs}
```

---

## Usage

### Via OpenCode (recommended)

```bash
cd ~/dc-comics-ai
opencode
```

The `orchestrator` agent is the default. Start a session and it will scan `input/` and
process the queue.

### Queue, audits and tests

The disk is the source of truth: nothing below keeps a parallel database.

- `./scripts/cli/queue.sh status|next [--download-only <id>] [--retry]` — each file's phase in `input/` (`new` → `cover_read` → `research_partial` → `researched` → `converted`) is **derived** from sidecars, research artifacts (`<slug>.json`) and the existing CBZ; only failures (`queue_errors.json`, blocks after 2; legacy `fila_erros.json` is still read) and per-phase timings (`logs/batches.jsonl`, `queue.sh history`; legacy `logs/lotes.jsonl` is still read) are written. `--download-only` limits the queue to files that came from one `download.sh`; `--retry` removes the failure block. An interrupted session resumes where it stopped.
- `./scripts/cli/audit_gaps.sh` — holes in numbered series (≥5 issues; `Volume N` counts as issue N), mixed digit padding (the validator requires 3) and odd names. Accepted gaps: `--ignore "<relative folder>" 29-31,34` (written to `.data/ignored_gaps.json`; legacy `.data/lacunas_ignoradas.json` is still read).
- `./scripts/cli/audit_duplicates.sh [--fast]` — same bytes, same number in the same series (`#01` × `#001`) or a similar cover (dHash); suggests which one to keep, **never deletes**. Heuristic: Brazilian edition (Panini/Abril/Eaglemoss) > `DC Comics`, then more pages, then larger file.
- `pip install -r requirements-dev.txt && ./scripts/cli/test.sh` — regression tests for the validator (one business rule per test) and the helpers; they use a fake `config` and never touch the real library. Run after any change to `research.py`/`constants.py`.

**Security:** the agents have `read` and `bash` denied for `config.py` (API keys). That
reduces the risk, but it is not a sandbox.

### Downloading comics by link

Ask the orchestrator in natural language:

- `process the comics from this link: <source>` — downloads only what is in the source into `input/` and processes **only those files**
- `process the input folder and the comics from this link: <source>` — downloads and processes **everything** in `input/`
- `process the input folder` — as before, without downloading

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
./scripts/cli/extract_batch.sh --dry-run     # zip-batch → raws in input/<name>/ (automatic in prepare_batch)
./scripts/cli/prepare_batch.sh <raw>…            # phase 1: skip-check, covers, wikitext, montages, brief
./scripts/cli/write_sidecars.sh <manifest> <covers.json>
./scripts/cli/convert_batch.sh <slug>.json…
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
./scripts/cli/export_thinking.sh --latest      # reasoning, tools and timings of one session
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

# @order-planner flow
./scripts/cli/order.sh new <cbz>…               # what is in no track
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
