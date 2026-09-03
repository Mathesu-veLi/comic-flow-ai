---
name: batch-processor
description: Research up to 10 raw comic files end-to-end through the dc-comics-ai research pipeline — cover extraction with Mimo V2.6, reverse image search, individual research, pesquisa.json creation/validation — then convert the batch to CBZ. 
compatibility: opencode
---

## What I do

Run the research phase of the dc-comics-ai pipeline for a batch of up to 10 raw files, then convert:

1. Check if already processed (filesystem-based, no database)
2. Extract cover and classify with the `read` tool (title, publisher, scan logo, barcode GTIN, badge) — always `read` a **marked** copy from `scripts/cli/marcar_imagem.sh` (colored border + label) and verify the border color, since `read` can return the wrong image; re-read as needed; **never use OCR instead of `read`**. After a successful read, write `config.CACHE_CAPAS/<slug>.meta.json`; later runs **skip the `read`** when that sidecar exists. Confirm badge number matches the filename issue before trusting the cover.
3. Reverse image search via SerpApi only if preflight allows and series is not already known-`none` (skip for GibiHQ/Os Impossíveis-style scans)
4. Research each file individually from allowed sources (fandom wikitext batch **started in parallel with cover extraction**, not after it)
5. Create and validate the research JSON (`pesquisa.json`)
6. After batch validation passes, convert each file with `./scripts/cli/converter_cbz.sh <raw> <json>` (`Já processado` = skip)

## When to use me

Invoke via `@batch-processor` when:
- The orchestrator dispatches a batch of up to 10 raw files for research
- A user wants to manually research a specific set of files
- Reprocessing a previously failed research batch

## Inputs expected

- Up to 10 raw file paths (`.cbz`, `.cbr`, `.zip`, `.rar`, `.pdf`)
- All files must be under `INPUT_DIR` as defined in `config.py`

## Output

- One validated `pesquisa.json` per file, stored in `CACHE_PESQUISAS`
- One CBZ per successfully converted file in the library (`Já processado` counts as already done)
- A batch result report listing JSON paths, CBZ paths/skips, and any errors
- **A phase timing table + bottleneck list** (mandatory — see "Timing log and final report")

## Key constraints

- Maximum 10 files per invocation — this is a hard limit
- Each file is researched independently — no field sharing between files
- JSON validation must pass before conversion; convert only files from this batch after batch validation exits 0
- `series` field and folder names must be in Portuguese when an official Brazilian title exists
- `title` must be in Portuguese — priority: (1) title you `read` from cover or interior splash, (2) translate from dc.fandom `StoryTitle1` + record `Título original: '…'` in `notas` — never `"Série #N"`, never English. **`validar_json.sh` enforces this** (English-only words / ≥50% of the words outside the pt_BR dictionary ⇒ exit 1, batch blocked); the only escape for a title that really is English (proper noun/brand) is `Título em inglês mantido: '<motivo>'` in `notas`
- Collected formats (**TPB, Hardcover, Omnibus, Absolute, Graphic Novel**) must END `summary` with a blank line + last line `Coleta: <Série> (ano) #N1-#N2` saying what the volume collects (multiple series comma-separated) — **research the contents first** (guiadosquadrinhos, editorial page, Amazon synopsis; never invent). If the exact content cannot be confirmed → `Coleta não confirmada: <motivo>` in `notas`. **Scans are exempt** (cover sidecar `scan_group` / scan-group marker in the raw filename; invariant: scans carry `publisher: "DC Comics"`). **`validar_json.sh` blocks** a collected non-scan summary without the line or the escape nota
- Inspect images only with `read` (re-read freely for accuracy); never OCR/`raw_ocr`/tesseract as a substitute for seeing a cover, title, watermark, or barcode. Every image goes through `marcar_imagem.sh` first (border + label) so a wrong-image `read` is detectable; use `--montagem` to cover several pages (e.g. back-cover barcodes) in one read. If a `read` returns a stale image from an *earlier* request (label/border mismatch), re-mark the source under a **new filename** (`_v2`, `_v3`, …) and read that new path — re-reading the same path can keep returning the stale image
- Extract other pages only with `scripts/cli/extrair_pagina.sh <raw> <page|last>` — never pipe `7z l`/`unrar lb` through `awk '{print $NF}'` (internal paths contain spaces). Capture stdout (`P=$(... | tail -1)`): the printed destination is `page_<name inside the archive>` (e.g. `page_Nightwing (2016-) 011-022.jpg`, `page_page_03.jpg`) and is **the same path for every page of that file**, and it also collides across files that share an internal name (scan-group promo pages often do). `mv`/copy it away immediately after every call — the next extraction silently overwrites it, so a two-issue montage can show the same page twice
- Research cache: `cache_pesquisa.sh get/set "<serie>" series_info` may be reused across batches; **never** `get`/`set` per-issue keys (`<serie> <number>`) — per-issue title, credits, summary and characters must be researched fresh for every issue (agent rule 7; `scripts/cli/README.md` Phase C agrees since 2026-09-28). Per-issue state lives only in the cover sidecar and in `pesquisa.json`
- **Read covers at batch level, not file level:** cut each cover into a top band (~0.20: badge column, logo/banner, era seal) and a bottom band (~0.20: scan watermark, date/price box, printed blurbs) with `--faixa top:0.20` (**keeps** the band — `--recorte top:0.20` *removes* it), stack the 10 bands with `marcar_imagem.sh --montagem --rotulos … --cores … --faixa …` and do **2 `read`s for the whole batch** instead of one per cover. Verify every badge number inside the montage. Fall back to individual per-cover reads only when a strip is illegible or a badge conflicts with the filename
- **Stale-image recovery (max 2 retries):** if a `read` returns the wrong image (content/dimensions don't match the file — e.g. a single-cover read that comes back as a montage), (1) re-mark into a **fresh output dir** and `read` once; (2) still stale → re-mark so the **pixel dimensions change** (new crop/label — `marcar_imagem.sh` pads 1–3 px per label so dimensions are unique) and `read` once; (3) still stale → stop, rely on the batch montages and note the gap. Filename rotation alone does not fix it; never burn more than 2 retries
- **Do not extract interior pages hunting for a printed title**: Darkseid Club scans print only the scanlation header inside (`EDIÇÃO #NNN` + credits) — no story-title card (Asa Noturna #087/#088/#106), and page 1 is a re-print of the cover (Asa Noturna #079–088) while page 2 is often a scan-group ad byte-identical across issues. Translate fandom `StoryTitle1` instead
- Cover sidecar: after first successful cover `read`, persist fields to `config.CACHE_CAPAS/<slug>.meta.json`; if the sidecar already exists, do **not** re-read that cover
- Badge ↔ filename: issue number on the cover must match the raw filename; on mismatch re-extract/`read` once, then abort the file — never fill JSON from a wrong-issue cover
- `gtin`: **scan-group files always get `""`** — a scan is not a trackable product, so never spend a barcode read or an ISBN/ASIN/GTIN lookup on one (write a one-line nota instead). Only a legitimate Brazilian edition (Panini, Eaglemoss, Editora Abril…) is worth researching: then prefer the barcode on that edition's back cover (no web confirmation needed) — **max 2 barcode reads per batch** (one montage); then one web source (leagueofcomicgeeks/comicvine/guiadosquadrinhos/amazon are HTTP 403 → use `websearch` snippets); else `""` + `notas`. Value: 12-digit UPC-A or 13-digit EAN-13/ISBN-13 with valid check digit (validated by `validar_json.sh`; ISBN-10 and 14-digit codes rejected). Never from OCR alone
- Never `read` multiple images in one message (parallel image reads scramble results); parallelize curl loops instead
- Fetch all fandom wikitexts in one parallel batch **at Phase A** (overlapping cover extraction) — not per-file during fill, not only at Phase C
- **Parse that wikitext batch once, in one command, into a per-issue cheat sheet** (`StoryTitle1`, whether `Synopsis1` is non-empty, `Writer/Penciler/Inker/Colorist/Letterer`, `Day/Month/Year`, `Event`, and the real names from `Appearing1`) and fill the JSON **from that output only** — never transcribe credits or character names from memory, and never re-parse later in a second pass (memory transcription is how a wrong creative team and a misspelled character name slipped into an early draft of batch Asa Noturna #120–125)
- `title` fallback when `StoryTitle1` is empty (routine for annuals/specials): use the official DC solicitation headline (dc.com / previewsworld.com / CBR solicit — **one batched search at Phase A**, series-level not per issue), translate it to PT-BR and record `Título oficial da solicitação: '…'` in `notas`; never invent one and never OCR it off the cover
- CBZ filenames must not contain scan group markers (ZonaFantasma, HQsOnline, etc.)
- Use `scripts/cli/*.sh` scripts only — never create ad-hoc scripts
- **Timing log and final report (mandatory):** stamp every phase with `echo "[t] $(date +%T) <phase> start|end"` (or capture `date +%s`) so durations are real, not estimated. The final report must contain this table plus a bottleneck analysis — every phase over ~2 minutes gets a row in the bottleneck list with *why* it was slow and *what* would fix it:

  | Phase | start | end | dur | reads | notes |
  |---|---|---|---|---|---|
  | A preflight + cover extraction | | | | 0 | |
  | A batch cover montages | | | | n | badge/strip legibility, stale-image retries |
  | A parallel fetch (fandom/dcuguide) | | | | 0 | cache hit? |
  | B series_info | | | | 0 | |
  | C research + fill | | | | 0 | which sources, gaps found |
  | C validation | | | | 0 | |
  | D conversion | | | | 0 | |
  | **total** | | | | | |

  Report also: total `read` calls, barcode reads (0 for scans), files processed/skipped/failed, and every rule conflict, script bug or optimization you hit.
- Preflight routing (`resolver_destino.sh` / `router.resolve`) is now safe to call before Phase D: `resolve()` is read-only and no longer creates the destination folder, and Step 10 (`series.json`) is gated on the file being absent, not on `nova_serie`. If you ever see a new series folder land without a `series.json`, report it — `gerar_series_json.sh --audit` is the sweep that catches it.
- **The cross-file assertion is built into `validar_json.sh` — read its output.** The multi-file (and `--batch`) run ends with a `--- consistência do lote ---` section: `[ERRO]` blocks Phase D (exit 1) and covers what per-file validation structurally cannot see — same series with divergent `volume`/`year_end`/`status` (would split the series into two folders), duplicate `filename` (one CBZ would overwrite the other), and `arquivo` not found in `INPUT_DIR`. `[AVISO]` must be answered before converting: `storyarc` empty inside a batch that already carries an event (core miniseries and one-shots are exempt — this is exactly the 19-file omission this pipeline once shipped), empty `arquivo`, or an empty `INPUT_DIR` (the `arquivo` check is then skipped). Fix, re-run, exit 0.
