---
name: batch-processor
description: Research up to 10 raw comic files end-to-end through the dc-comics-ai research pipeline — cover extraction with Mimo V2.5, reverse image search, individual research, and pesquisa.json creation/validation. Does NOT convert to CBZ.
compatibility: opencode
---

## What I do

Run the research phase of the dc-comics-ai pipeline for a batch of up to 10 raw files:

1. Check if already processed (filesystem-based, no database)
2. Extract cover and classify with Mimo V2.5 Free (ad detection, scan group logo detection)
3. Reverse image search via SerpApi / Stealth / OCR fallback chain
4. Research each file individually from allowed sources
5. Create and validate the research JSON (`pesquisa.json`)

I do **not** convert files to CBZ. The orchestrator handles conversion after all subagent batches complete.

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
- A batch result report listing JSON paths and any errors

## Key constraints

- Maximum 10 files per invocation — this is a hard limit
- Each file is researched independently — no field sharing between files
- JSON validation must pass before the subagent moves to the next file
- `series` field and folder names must be in Portuguese when an official Brazilian title exists
- CBZ filenames must not contain scan group markers (ZonaFantasma, HQsOnline, etc.)
- Use `scripts/cli/*.sh` scripts only — never create ad-hoc scripts
