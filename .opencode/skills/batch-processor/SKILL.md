---
name: batch-processor
description: Process up to 5 raw comic files end-to-end through the dc-comics-ai pipeline: cover extraction with Mimo V2.5, reverse image search, individual research, ComicInfo.xml generation, CBZ packaging, validation, and filing into the Komga library.
compatibility: opencode
---

## What I do

Run the complete dc-comics-ai pipeline for a batch of up to 5 raw files:

1. Check if already processed (filesystem-based, no database)
2. Extract cover and classify with Mimo V2.5 Free (ad detection, scan group logo detection)
3. Reverse image search via SerpApi / Stealth / OCR fallback chain
4. Research each file individually from allowed sources
5. Create and validate the research JSON
6. Resolve the deterministic destination path via `router.py`
7. Convert to CBZ with `ComicInfo.xml` metadata
8. Verify the XML inside the CBZ
9. Delete the raw file after successful verification
10. Log the result and report

## When to use me

Invoke via `@batch-processor` when:
- The orchestrator dispatches a batch of up to 5 raw files for processing
- A user wants to manually process a specific set of files
- Reprocessing a previously failed batch

## Inputs expected

- Up to 5 raw file paths (`.cbz`, `.cbr`, `.zip`, `.rar`, `.pdf`)
- All files must be under `INPUT_DIR` as defined in `config.py`

## Key constraints

- Maximum 5 files per invocation — this is a hard limit
- Each file is researched independently — no field sharing between files
- JSON validation must pass before CBZ conversion begins
- Raw file is only deleted after XML verification succeeds
- `series.json` uses Mylar format (compatible with Komga)
- `total_issues` must be the total issues published in the series (from ComicVine), not the user's collection count
- Folder names and `serie` field must be in Portuguese when an official Brazilian title exists
- CBZ filenames must not contain scan group markers (ZonaFantasma, HQsOnline, etc.)
