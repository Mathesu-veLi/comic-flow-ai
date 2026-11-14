# scripts/cli — Reusable pipeline scripts

Pre-built scripts the pipeline calls (and you can call by hand).
They replace ad-hoc scripts created per session, keeping token usage low
and ensuring consistent behavior across all invocations.

All scripts must be run from the **project root** (`~/dc-comics-ai/`).

---

## Setup

```bash
source scripts/cli/setup_venv.sh
```

Run once before the first pipeline run. Safe to call repeatedly.

---

## Batch pipeline (one script call per step)

| Script | Purpose |
|--------|---------|
| `pipeline.sh process [--source URL] [--max-batches N] [--jobs 3] [--no-vision] [--no-komga] [--order] [--wiki-prefix P] [--retry] [--dry-run]` · `pipeline.sh status` | **Whole queue, no agent in the loop.** Vision preflight, queue status, optional download (`--source`), then per batch: `series_info` → `prepare_batch.sh` (with automatic Fandom-prefix recovery when every wiki column fails) → `read_covers.sh` → `research_issue.sh` in parallel → `convert_batch.sh` (fixers + one retry when validation blocks). Afterwards `clean_input.sh`, the `series.json`/folder/Komga audits, optional reading order, gaps/duplicates audits and the session summary. Exit 2 = items needing attention. |
| `read_covers.sh <manifest.json> [--model M] [--no-fallback]` | **Vision cover reading.** Sends the batch montages to the configured vision model, merges `covers.json`, runs `write_sidecars.sh`; one re-prepare/read retry per `MISMATCH`/`REEXTRACT`/`MISSING`. Exit 3 = vision unavailable (continue with `COVER_MODE=none`). |
| `research_issue.sh --brief <brief_NN.md> [--cover-mode sidecar|none] [--language tag] [--no-retry]` | **One issue artifact.** Runs the LLM agent over the brief with `read`/`write`/`edit`/`bash`/`websearch`/`webfetch`, validates, runs `fixers.sh`, retries once with the validator findings. Prints the RESULT block and `VALIDATOR: ok|fail`. |
| `series_info.sh "<series>" [--language tag]` | Researches the stable series fields once (`nucleus`, `character`, `series`, `publisher`, `status`, `volume`, `year_end`) and stores them in `research_cache.sh`. |
| `wiki_prefix.sh "<series>"` | Finds the Fandom page prefix (`PREFIX=…`) used when `prepare_batch.sh` reports `wiki=FAIL`. |
| `fixers.sh <research.json> [--dry-run] [--json]` · `fixers.sh --diagnose-download <logfile\|->` | Deterministic repairs: removes offending tags (`TAG_UNSOURCED`, `TAG_ARC_*`, `TAG_ERA`, `TAG_TITLE_ECHO`) and re-validates; diagnoses `download.sh` `[ERROR]` lines (retry / dead link / install / config). |
| `plan_order.sh --cbz <cbz>… --proposal <path> [--targets t1,t2]` · `--mode backfill\|extend --track <id> --until <unit>\|--from <unit>` | Reading-order planner: writes a proposal JSON and a RESULT block; never applies anything. |
| `fetch.sh <url>` | Fetch a URL as readable text (`scripts/web.py`). |
| `lookup.sh query "<title>" [--language L] [--provider P] [--no-browser] [--scan]` | Search the metadata providers for a title. Returns JSON candidates (title, publisher, cover date, URL, source). Order is language-aware: `en-US` or `--scan` → DC Fandom first, Guia dos Quadrinhos, ComicVine, League; `pt-BR`/unknown → Guia dos Quadrinhos, DC Fandom, ComicVine, League. `--provider gq|comicvine|log|fandom` restricts it. With a browser, solves Cloudflare Turnstile via `scripts/cloudflare.py`; `--no-browser` skips the browser (HTTP only; GQ search needs the browser because it is an ASP.NET POST). |
| `lookup.sh lookup "<title>" [--language L] [--provider P] [--no-browser] [--scan]` | Search and fetch details for the best candidate. Reranks by title relevance/periodical status, matches `#N` when present, and falls through to the next provider if the issue is not there. Prints `candidates` plus `details` (creators, publisher, date, category, pages, format, price). |
| `lookup.sh page <url> [--no-browser]` | Extract metadata (title, issue number, publisher, cover date, creators, GTIN/UPC) from a single GQ/League page or ComicVine API URL. |
| `extract_batch.sh [--dry-run]` | **Step 0 of a batch (also automatic).** Expands every zip-batch: a `.zip` whose non-junk members are all convertible raws (`.cbr/.cbz/.rar/.pdf/.zip`) → extracted into `input/<stem>/` and deleted after a verified extraction. Zips of images and mixed zips are left untouched. Exit 1 = some zip errored. |
| `prepare_batch.sh <raw>… [--wiki-prefix P] [--wiki-title N=Title] [--no-montage] [--language <tag>]` | **Step 1 of a batch.** Skip-check, parallel cover extraction + fandom wikitext fetch/parse, cover/barcode montages, Tesseract edition-language detection (`--language` overrides it), one brief per file. Prints `MANIFEST=`, a per-file table, `LOW_CONFIDENCE` lines, `READ_MONTAGES:` and `TIMING:`. State in `/tmp/dc-comics-ai/lotes/<id>/`. Exit 2 = some files `ERROR`. Detection needs the `eng+por+deu` Tesseract packs. |
| `wikitext_summary.sh --prefix P N… [--title N=Title] [--out DIR]` | The wikitext step alone: readable per-issue cheat sheets (`StoryTitle1`, `Synopsis1` present/empty + text, credits, cover date, `Event`, parsed `Appearing1`). |
| `write_sidecars.sh <manifest.json> <covers.json>` | **Called by `read_covers.sh`.** Validates the covers it transcribed (badge vs filename number, GTIN check digit, no barcode on scans) and writes `CACHE_COVERS/<slug>.meta.json`. Prints `OK` / `MISMATCH` / `REEXTRACT` / `MISSING` per file. |
| `convert_batch.sh <slug>.json… [--jobs 2]` | **Last step.** `validate_json.sh` over exactly the batch (incl. cross-file consistency) → blocks on any error → converts in parallel (`--jobs 1` = serial). Prints `OK`/`SKIP`/`FAIL` per file and `TIMING:`. |
| `download.sh <source> [--series N] [--volume YYYY] [--dry-run] [--redo] [--ids 1-12,15] [--dir /folder] [--verbose]` | **Intake (`pipeline.sh --source`).** Downloads comics from a forum page `.html` / topic URL (MediaFire, Mega, 4shared) or a TeraBox share into `INPUT_DIR`, named `<Series> #NNN (<Year>)`; skips what is in `input/` or in the same-volume library folder; resumes on re-run. One line per file, then `DOWNLOAD_ID=<id>` and `RESUMO:`. Exit 2 = failures, 3 = `PERGUNTA:` needs an answer. Needs `megatools`/`aria2` for Mega/TeraBox. See `docs/download.md`. |
| `queue.sh status [--download-only <id>]\|next [--n 10] [--retry] [--download-only <id>]\|error "<file>" "<reason>"\|time <batch> <phase> <s>\|history\|clear-errors` | **Start of each batch.** Resumable queue of `input/`; phase of each file is derived from disk. `next` picks the group furthest along (then the biggest), ≤10 files by issue number. Failures (`queue_errors.json`) block a file after 2 tries; `batches.jsonl` feeds `history` (median seconds per phase). Legacy `fila_erros.json` / `lotes.jsonl` are still read until the English file exists. |
| `audit_gaps.sh [--lib DIR] [--min 5] [--strict] \| --ignore "<relpath>" 29-31,34` | Read-only: holes in numbered runs, mixed/narrow number padding, odd numbers, folders without `series.json`, stray files. Informational. Accepted gaps are written to `ignored_gaps.json` (legacy `lacunas_ignoradas.json` is still read). |
| `audit_duplicates.sh [--lib DIR] [--fast] [--dist 10] [--limit 40]` | Read-only: exact (sha256), same-number (`#01` vs `#001`) and cover look-alike (dHash) duplicates, with a keep-suggestion. Never deletes. |
| `order.sh validate\|targets\|start "<target>"\|download "<target>"\|until <unit>\|generate\|sync-komga [--apply]\|new <cbz…>\|apply <proposal> [--dry-run]\|approve <id…>\|complete <target>\|gaps\|era\|coverage <character>` | Reading orders for characters and big events (`order/` tracks + cross-track checkpoints; disk = what you own). `start`/`download`/`until` expand prerequisites from other tracks in place; `generate` writes `index.html` (visual) + `.md`/`.cbl`; `sync-komga` publishes `Ordem · …` read lists; `new`/`apply`/`approve` are the **`plan_order.sh`** flow; `gaps`/`era`/`coverage` find what is untraced. See `docs/reading-order.md`. |
| `test.sh [-k expr]` | pytest regression suite (validator rules + helpers) on a fake config. |
| `switch_model.sh [--permitir-pago] <provider/model> [text\|vision\|all]` | Switch `LLM_MODEL` / `LLM_VISION_MODEL` in `.env` (free ids only by default) and re-check vision. |

The per-file scripts below remain available for manual runs and for the cover-reading fallback.

## Research phase (per-file scripts)

| Script | Purpose |
|--------|---------|
| `vision_check.sh [--refresh] [--model M]` · `vision_check.sh probe-make` · `vision_check.sh probe-verify <CODE>` | **Once per pipeline run.** Does the configured vision model (`LLM_VISION_MODEL` in `.env`) accept images? Prints `VISION_MODE=native\|none\|unknown` (+ model, source); exit 0/2/3. `none` when `LLM_VISION_MODEL` is empty/`none`; `unknown` → `probe-make`, ask the model with `scripts.llm.client.vision`, then `probe-verify <CODE>`. Result cached 12 h per model (`--refresh` to bypass). |
| `search.sh [-n N] "<query>"` | Web search for the research phase (Brave → Bing → Bing RSS, first engine with hits wins). Prints title / URL / snippet per hit; exit 2 = no results. |
| `export_thinking.sh <transcript.jsonl> [--out FILE] [--full] [--no-tools]` | Dump one run transcript (JSONL) to Markdown; `--latest` picks the newest. Use it to see where a slow research run spent its time. |
| `cover_lookup.sh preflight` | Check if any lookup strategy is available. Run ONCE per batch. If `"any": false`, skip all cover_lookup calls. |
| `verify.sh <raw_file>` | Check if already processed. Exit 2 = skip. |
| `extract_cover.sh <raw_file>` | Extract cover JPEG. Prints path or `ERRO:`. |
| `extract_cover.sh --rename-ad <ad_name> <raw_file>` | Rename ad page and re-extract real cover. |
| `extract_page.sh <raw_file> <page\|last>` | Extract ONE page (1-based, `last` = final page). Handles internal paths with spaces — never pipe `7z`/`unrar` output through `awk`. |
| `extract_page.sh <raw_file> --info` | List the archive's images and count. |
| `mark_image.sh <img> <label> [color] [--out DIR] [--range side:frac]` | Mark an image with a colored border + label → `/tmp/dc-comics-ai/marcas/`. **Always `read` the marked copy** (the `read` tool can return the wrong image) and verify the border color. |
| `mark_image.sh --montagem <img…> --labels L1,L2 [--colors c1,c2] [--crop bottom:0.12]` | Stack several pages into ONE image — barcode scans across a batch cost a single `read`. |
| `cover_lookup.sh <cover_jpeg> [--scan-group]` | Reverse image search. Prints JSON. Skip if preflight said `"any": false`. |
| `lookup_isbn.sh [--tsv\|--json FILE] <isbn>…` | Resolve an ISBN → title / author / years / publisher, via **exact ISBN search** on Estante Virtual (validated with the EAN-13 check digit). Read the barcode on the back cover, then confirm it here — never research from a transcribed or guessed ISBN. |
| `research_cache.sh get <series> "series_info"` | Read the series-level cache. Prints JSON or `NAO_ENCONTRADO`. |
| `research_cache.sh set <series> "series_info"` | Store the stable series fields (JSON on stdin). |
| `research_cache.sh list` | List all cached keys. |
| `create_json.sh [--format <fmt>] <raw_file>` | Create research JSON (with optional format preset). Prints JSON path. |
| `vocabulary.sh packs` · `lookup "<name>"` · `eras` · `index` · `check` | Taxonomy packs (`data/taxonomy/<id>/`, default `dc`). `packs` lists the discoverable packs; `lookup` prints the stable ID and canonical display for a known arc, or the slug and suggestions for a new one; `eras` prints the closed era list; `check` validates the active pack (`taxonomy OK (dc: 9 eras, …)`); `index` rebuilds `DATA_DIR/vocabulary/story_arcs.index.json` and `DATA_DIR/vocabulary/tags.index.json` from research artifacts and the library (read-only) and prints both counts. `lookup`, `eras`, `add` and `check` accept `--pack <id>`. |
| `series.sh list` · `show <id-or-name>` · `lookup "<name>" [--volume YYYY]` · `sync [--apply]` · `add-name <id> <lang> "<name>"` | Canonical series registry (`DATA_DIR/series/index.json`): stable ID, published names per language, canonical display name and the folders already on disk. `sync` is read-only by default and never renames or moves a library folder; `add-name` records a verified published name, never a translation. |
| `validate_json.sh <slug>.json` | Validate one research artifact. Exit 0 = OK. |
| `validate_json.sh <json1> <json2> …` | Validate this batch's JSONs in one call: per-file OK/ERRO summary **plus the trailing `--- consistência do lote ---` section** — batch assertions a single file cannot see (`file` vs `INPUT_DIR`, empty `metadata.story_arc` inside an event batch, divergent `volume`/`year_end`/`status` for one series, duplicate `filename`). `[ERROR]` ⇒ exit 1, `[WARN]` ⇒ answer before converting. **Use this for the Phase D gate** — not `--batch <cache dir>`, which also validates unrelated legacy JSONs. |
| `validate_json.sh --batch <dir>` | Validate all JSONs in a directory at once. |

**Format presets for `create_json.sh --format`:**
`single-issue` · `annual` · `one-shot` · `tpb` · `hardcover` · `absolute` · `omnibus` · `graphic-novel`

Each preset sets `format` and `metadata.one_shot` only. **Publisher is never pre-filled** — it
depends on the specific edition and must always be researched. Valid publishers come from the
edition market's locale pack (`locales/<tag>.json`) plus the active taxonomy pack's imprints
(`DC Comics` · `DC Black Label` · `DC Vertigo` · `DC Universe`); the pt-BR pack accepts
`Panini Comics` · `Eaglemoss Collections` · `Editora Abril` as well.

**Pitfalls (learned the hard way — read before the first batch):**

1. **`extract_page.sh` prints the real output path — capture stdout, never hardcode it.**
   The destination is `page_<internal_basename>` (e.g. `page_Nightwing (2016-) 009-003.jpg`, `page_page_03.jpg`),
   derived from the name **inside** the archive, and it is *the same path for every page of that file* — the file is
   silently overwritten each call. Writing `cp /tmp/dc-comics-ai/paginas/page_page_03.jpg …` from a hardcoded name
   handed back a stale page from another issue (identical md5, wrong artwork). Correct pattern:
   `P=$(./scripts/cli/extract_page.sh <raw> 3 | tail -1); cp "$P" <dest>`, extract → copy immediately.
   `mtimes` on those files are the archive's internal dates — not a freshness signal.
2. **`mark_image.sh --montagem` needs `--labels` (one label per image) and writes with `--out`.**
   There is no `-o` and no `--target-w` — both are rejected as unrecognized arguments. Colors are English
   (`green`, not `verde`). Crop spec is `[index:]side:fraction` (montage index is **1-based**), the fraction must be
   **strictly < 0.5**, and `top:X`/`bottom:X` *removes* X from that side. Single-image mode auto-adds `--crop`,
   so pass only `top:0.17` (or similar) there, never a second `--crop`.
   Because a single crop cannot strip ≥50% of a side, isolating a thin band (e.g. a cover's bottom title strip)
   needs a pre-crop: inline `python3 -c "…PIL.Image.crop((0,int(h*0.76),w,h))…"` → then `--montagem` the bands.
3. **`read` can return the wrong image** (historically: two competing vision plugins and a SHA-256 byte cache, plus intermittent failures; the plugin was removed in favour of the model's native vision — see `vision_check.sh` — so re-measure how often this still happens before keeping every workaround below).
   Mitigate: ONE `read` per message; unique label + border color per image; verify the label **and** border colour
   before trusting the content; keep montages ≤ ~1400 px wide JPEG; on a suspected stale read, wait and retry with a
   **newly written file name**. the vision prompt lives in `prompts/cover-reading.txt`.
   Single-image mode writes `<LABEL>.png` (not `.jpg`) — downscale for the read by re-saving under a **different**
   filename (e.g. `<LABEL>.jpg`): that changes both the name and the bytes, which is what breaks a stale `read`
   (re-marking the same source to the same path/label can keep returning the old image).
4. **The barcode montage is built by `prepare_batch.sh` — legitimate editions only.**
   A scan-group file is not a trackable product: the script marks it `barcode=-` (no barcode montage), so
   `read_covers.py` reads no barcode and the researcher leaves `gtin: ""` with a note in `notes`
   (fan-group scans often have no barcode at all — their own promo page sits on the last page).
   For a real retail edition the script stacks every back-cover/last-page candidate into ONE montage
   (`montagem_barcode.jpg`), which `read_covers.py` reads once.
5. **Internal archive names can disagree with reality** (`…Anual #02 (2018)…` for an issue published Dec 2019).
   The internal name tells you *which* issue it is, not *when* it was published — dates come from fandom/`dcuguide`.
6. **`validate_json.sh` accepts multiple paths in one call** — use `<json1> <json2> …` for the Phase D gate;
   `--batch <dir>` sweeps the whole cache, including unrelated legacy JSONs.


**Batch pipeline (up to 10 files; `pipeline.sh process` sequences this):**
```
Phase A — prepare + covers:
  # (prepare_batch.sh runs extract_batch.sh first: zip-batch → raws in input/<stem>/)
  prepare_batch.sh <files> --wiki-prefix <prefix>
  # skip-check, cover extraction, fandom wikitext sheets (parallel), montages
  # (montagem_top / montagem_bottom / montagem_barcode), one brief per file
  # prints: MANIFEST=… · READ_MONTAGES: … · per-file SKIP/ERROR
  read_covers.sh <MANIFEST> (once per batch)
  # reads the montages, writes covers.json → write_sidecars.sh
  # → CACHE_COVERS/<slug>.meta.json (badge, title, publisher, scan_group, barcode)
  # badge must match the filename issue; mismatch → MISMATCH/REEXTRACT handling
  # GTIN: scans get barcode=- (no montage, gtin "" + note); legit retail editions
  # only → one montagem_barcode.jpg read
  # cover_lookup.sh: preflight once; used by the researcher only as last resort

Phase B (once if all files share a series):
  research_cache.sh get <series> series_info  → skip series web research if cached
  # (series-level web research if NAO_ENCONTRADO)
  research_cache.sh set <series> series_info  → store for future batches
  # series_info may hold ONLY fields that never change inside the series run:
  #   nucleus, character, series, publisher, status, volume, year_end,
  #   format, one_shot, crossover
  # (a pre-rename cache may use nucleo/personagem/serie/oneshot; the
  # researcher maps them to the English artifact keys)
  # NEVER store here (they change as the run progresses, and a wrong cached
  # value silently corrupts every later issue):
  #   seriesgroup/era (the era of each issue's content — one run can cross
  #   eras, e.g. Asa Noturna (2016-) = Renascimento → Fronteira Infinita),
  #   mainchar and sources (they belong to each issue's research),
  #   year/month (cover date), title, credits,
  #   summary, characters, tags, storyarc, gtin, number

Phase C (one file at a time, research_issue.sh --brief <brief_NN.md>):
  # NO per-issue cache — never `research_cache.sh get/set <series> <number>`:
  # anything that can change inside a run must come from fresh research.
  # Credits are the classic trap (Asa Noturna 079-083 Bruno Redondo →
  # 084-086 Robbi Rodriguez), and so are cover date/era/status/format
  # (Renascimento → Fronteira Infinita, single → Annual).
  # Per-issue state lives in two places only:
  #   config.CACHE_COVERS/<slug>.meta.json  — facts read off the cover (badge, scan group)
  #   CACHE_RESEARCH/<slug>.json   — the researched issue itself (resume point)
  create_json.sh --format <fmt>           → JSON path
  # (research + fill fields per prompts/issue-research.txt)
  validate_json.sh             → research_issue.sh runs fixers.sh and retries once

Phase D — convert_batch.sh <json1> <json2> …
  # batch validation first (per-file + --- consistência do lote ---; blocks on
  # [ERROR]), then parallel convert → OK / Já processado=SKIP / FAIL
```

---

## Conversion phase (end of each batch — `convert_batch.sh` does this for the whole batch)

| Script | Purpose |
|--------|---------|
| `resolve_target.sh <slug>.json` | Resolve library destination path (logging). |
| `convert_cbz.sh <raw_file> <slug>.json` | Convert to CBZ and move to library. |
| `verify_cbz.sh <cbz_path>` | Verify ComicInfo.xml inside the CBZ. |
| `delete_raw.sh <raw_file>` | Delete a single raw file (only after `verify_cbz.sh` passes). |
| `clean_input.sh [--dry-run]` | **Batch Phase 2**: verify every raw in INPUT_DIR against its CBZ, delete only verified ones. One venv pass. |
| `komga_scan.sh` | Trigger Komga library rescan. |

**Phase D (after `validate_json.sh <json1> <json2> …` exits 0 — or `fixers.sh` repaired the batch):**
```
convert_batch.sh <json1> <json2> …  → re-validates the batch, then converts in parallel; ERRO: Já processado = SKIP
# (report Converted / Skipped / Convert errors in batch result)
```

**End of session (pipeline runs this before the summary):**
```
clean_input.sh           → preferred: batch verify CBZs + delete verified raws
# (per-file fallback: verify_cbz.sh → delete_raw.sh when custom logging needed)
komga_scan.sh             → rescan once at end of session
```

**`series.json` is written once, from the first file that lands in a new folder.** Its `booktype` and
`description_text` come from that file's research JSON and later conversions do not refresh them — so converting an
Annual before the regular issues leaves `booktype: "Annual"` and the Annual's synopsis on the whole series
(batch 1: `Asa Noturna (2016-)`). Convert a representative regular issue first, or batch the Annuals last.

---

## Library maintenance (renames / metadata fixes)

| Script | Purpose |
|--------|---------|
| `repair_cbz.sh --audit [path]` | Report CBZs whose `ComicInfo.xml` is not the first zip entry (`ORDEM`), whose `<Volume>` disagrees with the folder's `series.json` (`VOLUME`), or whose `<Title>` is empty / a "Série #N" placeholder (`TITLE`, needs research). Read-only, whole-library by default, exit 2 if anything is found. |
| `repair_cbz.sh --dry-run <path\|manifest.json>` | Same report, framed as the plan. With a `.json` argument it previews an `--apply` manifest instead: every candidate CBZ is built and fully verified, then discarded — nothing is replaced and no rename happens. |
| `repair_cbz.sh --fix <path>` | Rewrite only the CBZs that need it (`<path>` is required so a whole-library rewrite never happens by accident), then re-verify each one. Preserves entry order, compression method, timestamps and the archive comment; edits `<Volume>` textually so the rest of ComicInfo.xml is byte-identical. |
| `repair_cbz.sh --apply <manifest.json>` | Write researched metadata back into the CBZs listed by a manifest: `{"items": [{"cbz": "...", "renomear": "...", "tags": {...}, "substituir": {tag: [[old, new]]}}]}`. `tags` fills empty/placeholder values (empty values are refused — this mode never blanks data); `substituir` corrects a value in place and errors out if `old` is not actually present, so a bad manifest cannot silently rewrite a file. Each item is verified before it is reported as applied. |
| `restore_cbz.sh --audit <cbz> <backup>` | Report what restoring a bloated CBZ from a sibling `<name>.cbz.bak` would do (image counts, size, ComicInfo source). Read-only, exit 2 if not restorable. |
| `restore_cbz.sh --fix <cbz> <backup> [--apagar-backup]` | Rebuild `<cbz>` from the backup's entries — keeping the backup's compression method and timestamps so images are never recompressed, and `<cbz>`'s own (pipeline-validated) `ComicInfo.xml` written as the first entry. Verifies the result before replacing anything; the backup is only deleted with `--apagar-backup`. Typical accident fixed: a CBZ that is really "the good archive plus a pile of foreign images". |
| `audit_years.sh [--json <out.json>]` | Report every series folder whose year suffix disagrees with `series.json` / the CBZs (`STATUS-SUFIXO`, `VOLUME`, `RUN`, `CBZ-FORA`, `EDICAO-ANO`, `CONTINUING-VELHO`). Read-only, exit 2 if anything is off. |
| `accents.sh --baseline\|--dry-run [path] [tsv]` | Propose accent fixes for ComicInfo text using the pt_BR hunspell dictionary (only same-letters variants, unique candidate, ambiguous cases spared). Read-only; `--manifesto-tsv <in> <out>` writes a manifest for `repair_cbz.sh --apply`. |
| `generate_series_json.sh --audit` | List every series folder (any `.cbz`, excluding `_oneshots`) that has no `series.json`. Read-only, exit 2 if any are missing. |
| `generate_series_json.sh --dry-run <manifest.json>` | Plan the missing `series.json` files. Writes nothing. |
| `generate_series_json.sh --apply <manifest.json>` | Create them (create-only — never overwrites; use `migrate_folders.sh` to correct an existing file). Derives `volume` / `status` / `year_end` / `publication_run` from the folder's year suffix, so the result always satisfies `migrate_folders.sh --audit`. |
| `migrate_folders.sh --audit` | Report every series folder whose name disagrees with its `series.json` (`status` / `volume` / `publication_run`). Read-only, exit 2 if any mismatch. |
| `migrate_folders.sh --dry-run <manifest.json>` | Plan folder renames + `series.json` updates from a manifest. Writes nothing. |
| `migrate_folders.sh --apply <manifest.json>` | Perform them. Refuses paths outside `LIBRARY_DIR` and existing destinations. Manifest keys are `path`, `new_folder` / `new_path`, plus `volume`, `publication_run`, `status` and `name` — `name` corrects `series.json`'s editorial name, which may legitimately differ from the folder (folders turn `:` into ` - `, so `Batman - Silencio (2015)` carries name `Batman: Silêncio`). |
| `clean_orphans.sh [--apply] [--com-backup] [--com-desconhecidos]` | Remove debris that no other CLI touches: abandoned partial rewrites (`.cbz.tmp`, `.cbz.tmp2`, `.cbz.corrupted`, `.cbz.reparar.tmp`), random `mkstemp` leftovers, a loose `ComicInfo.xml` next to the CBZs, and empty directories. Dry-run by default. A `.cbz.tmp*` is deleted **only** after its sibling `.cbz` exists and passes `verify_cbz.sh`, so the junk is never the last copy of anything. `*.cbz.bak` (the pre-rewrite rollback copies) are skipped unless you pass `--com-backup`; a file whose extension the pipeline does not recognize is only *reported* unless you pass `--com-desconhecidos`. `.json`/`.cbz` are never touched. |

Use this when research retroactively corrects a series' `year_end`, `status` or
`volume` — folder names must follow the year suffix rules in
`docs/folder-structure.md` and `series.json` must agree. **Renames are not free:
Komga reading progress / markers are lost.**

Manifest shape (all keys except `path` optional, paths relative to `LIBRARY_DIR`):

```json
{
  "items": [
    { "path": "Lanternas/Lanterna Verde (1990)",
      "new_folder": "Lanterna Verde (1990-2004)",
      "publication_run": "1990-2004" },
    { "path": "Vril Dox/L.E.G.I.O.N. '91 (1990)",
      "new_folder": "L.E.G.I.O.N. '91 (1991)",
      "volume": "1991", "publication_run": "1991" },
    { "path": "Hawk and Dove (1989-1991)",
      "new_path": "Hawk and Dove/Hawk and Dove (1989-1991)" }
  ]
}
```

`new_folder` renames inside the current parent; `new_path` (mutually
exclusive) moves the series folder anywhere under `LIBRARY_DIR` and creates
missing parent directories — use it when the folder sits where `router.py`
would never place it (e.g. a stray series folder at the library root, which
must live under `<Character>/` or `<Nucleus>/`).

Order of operations: `--audit` → build manifest → `--dry-run` → review → `--apply`
→ `--audit` (must be clean) → `komga_scan.sh`.

---

## External metadata sources (Guia / ComicVine / League / DC Fandom) — `lookup.sh` / `scripts/sources.py`

Four sources are worth querying when the wikitext packet is not enough:
**Guia dos Quadrinhos** (pt-BR editions, publisher, issue pages), **DC Fandom
wiki** (canonical English/DC Database titles, creators, cover dates — first for
`en-US` and `--scan` rips, fallback after GQ for pt-BR), **ComicVine**
(en-US API: original credits, synopses, volume data) and **League of Comic
Geeks** (en-US, UPC/variants). GQ and League sit behind Cloudflare Turnstile, so
plain HTTP gets a `Just a moment…` / `Um momento…` page; ComicVine and Fandom
are JSON APIs (Fandom needs no key).

- `scripts/cloudflare.py` — headed Patchright browser modeled on
  `ps4-games-downloader/turnstile_solver.py`: it runs with a real window inside
  Xvfb (`-displayfd`, no Wayland), reuses a persistent profile (`cf_clearance`),
  adds no automation flags, waits for the widget, and only clicks the Turnstile
  box with mouse movement + iframe coordinates (checking the hidden
  `cf-turnstile-response` first). The challenge is non-deterministic (~15 s
  sometimes, sometimes never); `lookup` reuses one browser instance and retries,
  and callers should treat failure as "try the next source/fallback".
- `scripts/sources.py` — provider layer with language-aware order:
  **en-US** → ComicVine, League, GQ; **pt-BR/unknown** → GQ, ComicVine, League.
  An explicit `provider` (`gq`, `comicvine`, `log`/`league`) restricts the run.
  ComicVine reads `COMICVINE_API_KEY` from `.env`/the environment (free key at
  <https://comicvine.gamespot.com/api/>); without it the provider is skipped.
  GQ search is an ASP.NET POST form (`input[name="ctl00$TextBusca"]`); after the
  results landing it navigates (plain GET, not click) to `/titulos/<query>` and
  parses the edition table (title, publisher, licensor, cover date, number of
  editions) into `/capas/<slug>/<id>` candidates. `get_details` parses
  `/capas/...` (edition + issue list) and `/edicao/...` (one issue: title,
  publisher, date, creators, category, pages, format, price), and maps ComicVine
  `issue/<id>` JSON to the same `SourceResult` (creators by role, volume,
  original language). League uses `GET /search?keyword=...` and parses
  `/comic/<id>/<slug>` pages. `lookup` reranks candidates by title
  relevance/periodical status, fetches up to 8 GQ editions, matches the issue
  when the query contains `#1`, and **falls through to the next provider** if
  the requested issue is not there. It never raises; failures return no
  candidates and the pipeline falls back to `websearch`.
- Caching: plain HTML/browser HTML is cached under `.data/cache/sources/<sha1>.json`
  for 7 days; ComicVine search/detail JSON is cached the same way; challenge
  pages are never cached. Browser profile: `.data/cache/cf-profile`.
- `scripts/cli/lookup.sh` — CLI wrapper (`query`, `lookup`, `page`), auto-`xvfb-run`
  when available and no `DISPLAY`.

CLI:

```
./scripts/cli/lookup.sh query "Batman"                 # JSON candidates
./scripts/cli/lookup.sh lookup "Batman #1"             # candidates + best issue
./scripts/cli/lookup.sh lookup "Batman #1" --language en-US   # ComicVine first
./scripts/cli/lookup.sh lookup "Batman #1" --provider comicvine
./scripts/cli/lookup.sh page <gq-or-log-url>           # metadata from one page
```

Dependencies for this path: `beautifulsoup4` and `patchright` (in
`requirements.txt`), plus `patchright install chrome/chromium` if the bundled
build is missing, and `xvfb-run`/`Xvfb` on Linux without a display. ComicVine
only needs `COMICVINE_API_KEY` (no browser). Without a browser, `lookup.sh`
still works for sites that don't challenge; GQ search needs the browser because
it is an ASP.NET POST, so `--no-browser` mainly disables GQ/League.

The scraper is best-effort and never blocks the pipeline: if every provider
fails, the researcher falls back to websearch snippets and the artifact is
flagged for human review via `Items needing attention`.

---

## Logging — required in EVERY script (including temporary ones)

OpenCode's bash tool (and any terminal) shows **nothing** while a script is
quiet: a run that only prints its final report looks hung and gets killed by
the 2-minute shell timeout. Every script in this repo — the ones in
`scripts/cli/`, the Python under `scripts/`, **and any temporary/ad-hoc script
a session creates** — must log while it works:

- Announce each phase: `[-->] …` at start, `[ OK] …` when a phase lands.
- Put a heartbeat inside every per-item loop (item 1, item N, and periodic) —
  one line every few seconds, never minutes of silence.
- **Flush on every line.** Python: `print(..., flush=True)` or
  `scripts.cli.progress.log/beat`. Bash: plain `echo` plus
  `export PYTHONUNBUFFERED=1` before any `python3` heredoc.
- Greppable prefixes: `[ OK]`, `[ERROR]`, `[WARN]`, `[-->]`.

Helper for embedded Python:

```python
from scripts.cli.progress import log, beat
log("[-->] auditing 60 folders")
for i, folder in enumerate(folders, 1):
    beat(i, len(folders), "folder")   # 1, every N, last
```

## Uso no Windows (sem depender de `.sh`)

Os arquivos `scripts/cli/*.sh` são **wrappers finos de shell**: ativam o venv e chamam os scripts Python por baixo. Eles não rodam nativamente no CMD/PowerShell — precisam de Git Bash, WSL ou similar.

A lógica está toda em Python e funciona multiplataforma. No Windows, chame os scripts Python diretamente:

```
python .\scripts\download.py <fonte> [--series "Nome"] [--volume AAAA] ...
python .\scripts\lookup.sh lookup "Batman #1" --language en-US   # não, .sh não roda
python .\scripts\pipeline.py process [--max-batches N] [--jobs 3]
python .\scripts\sources.py lookup "Batman #1" --language en-US
python .\scripts\research.py create <original_file> [--language pt-BR]
python .\scripts\research_issue.py --brief <brief.md> --cover-mode sidecar --language pt-BR
python .\scripts\cli\convert_batch.sh   # também é .sh; use python scripts/cli/convert_batch.py se existir
```

Em resumo: tudo o que um `.sh` faz é `source .venv/bin/activate` + `python3 scripts/<algo.py> "$@"`. Qualquer parâmetro documentado para o `.sh` funciona igual passando para o script Python correspondente.

Se quiser evitar o `.sh` inteiramente, ative o venv uma vez e rode os módulos Python:

```
.venv\Scripts\activate
python scripts\download.py ...
python scripts\pipeline.py process
```

### Persistent log files

Every run is also saved to disk under `LOGS_DIR` (from `config.py`,
`/mnt/HDD/Document/comics/.data/logs` in production; override with
`DC_LOGS_DIR` for tests):

```
<LOGS_DIR>/YYYY-MM-DD/HHMMSS_<pid>_<script>.log          # per-process (default)
<LOGS_DIR>/YYYYMMDD-HHMMSS.log                            # one per pipeline run (DC_RUN_ID)
```

By default each process writes its own file (a shell wrapper and its child
Python have different PIDs), and all of them land in the same date folder.
Inspect the latest with `ls -t <LOGS_DIR>/$(date +%F)/ | head`.

**One log file per pipeline invocation.** `scripts/pipeline.py` exports
`DC_RUN_ID=YYYYMMDD-HHMMSS` at startup; every sub-script (shell wrapper via
`scripts/cli/log.sh`, and every Python process through `scripts.logger`)
inherits it and appends to a single `<LOGS_DIR>/YYYYMMDD-HHMMSS.log`. This
makes it trivial to follow a full pipeline run in one file instead of many
per-process files. Run an individual script without `DC_RUN_ID` and you get
the per-process behavior above.

- **Shell scripts** source `scripts/cli/log.sh` automatically: it tees the
  script's entire stdout/stderr into its log file, appends a start header and
  an exit-code line, and exports `DC_LOG_NAME` for embedded Python heredocs.
  Add phase markers with `log_step`, `log_ok`, `log_warn`, `log_error`; use
  `log_note "..."` for file-only lines so machine-readable stdout (JSON,
  `KEY=value`) is never polluted. It prints nothing extra on startup and does
  not hijack the caller when a script is itself sourced (`setup_venv.sh`).
- **Python scripts** use `scripts.logger.get_logger()`: files get timestamped
  `STEP`/`OK`/`WARN`/`ERROR`/`INFO` lines; `log.note(...)` / `log.file(...)`
  (or `console=False`) write only to the log file. `progress.log`/`beat()` keep
  stdout unchanged and copy every line to the process log. Uncaught exceptions
  are appended to the log before the normal traceback.

If you must write a throwaway script anyway, give it the same logging — a
silent temporary script has exactly the same timeout problem.

---

## Notes

- Scripts activate `.venv` automatically — no manual activation needed.
- `delete_raw.sh` and `clean_input.sh` refuse to delete paths outside `INPUT_DIR` as a safety guard.
- Prefer `clean_input.sh` over looping `delete_raw.sh` for end-of-session cleanup — one Python process instead of one subprocess per file.
- Never create ad-hoc Python or shell scripts during processing — use these instead.
- If a script is missing functionality, add it here and commit; do not inline it.
