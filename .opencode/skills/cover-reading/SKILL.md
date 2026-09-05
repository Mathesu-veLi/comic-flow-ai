---
name: cover-reading
description: How to read a batch's cover/barcode montages with the native-vision `read` tool, verify badges, and hand the results to gravar_sidecars.sh as one covers.json. Load it first when acting as @cover-reader.
---

# Cover reading — 2 or 3 `read`s for a whole batch

`preparar_lote.sh` already extracted every cover, cut the bands and stacked them into montages. Each cover in a montage carries a **colored border and a two-digit label** (`01`, `02`, …) that matches `idx` in the manifest. You only look and transcribe.

## Reads (one image per message — never several `read`s in the same message)
1. `montagem_top.jpg` — top ~20% of every cover: badge number (DC corner box), logo/banner, era seal.
2. `montagem_bottom.jpg` — bottom ~20%: scan-group watermark, date/price box, printed blurbs.
3. `montagem_barcode.jpg` — back-cover bottom half of legitimate editions only (non-scans). **This is the only barcode read of the batch**; skip it when the manifest shows `barcode=-`.

After each `read`, confirm the labels you see match the `MONTAGE_LABELS` line (`01=#079, 02=#080, …`). Labels missing or in the wrong order → the read returned the wrong image (known tool bug). Stale-image recovery, max 2 retries: (1) re-run `./scripts/cli/preparar_lote.sh <same files> --id <new-id>` (fresh directory, fresh pixels) → `read` once; (2) still stale → stop, report the gap. Never burn more reads on the same montage.

## What to extract per cover (`idx`)
- `badge` — the issue number in the DC corner box ("" when absent: one-shot, annual without a badge).
- `title` — story title printed on the cover, if visible ("" otherwise). Darkseid Club scans print no interior title — never hunt interior pages for one.
- `publisher` — logo seen: DC / Panini / Eaglemoss / Editora Abril ("" when unclear; never infer the publisher of a scan from its cover).
- `scan_group` — watermark/logo: Darkseid Club, HQsOnline, GibiHQ, Os Impossíveis, Zona Fantasma, … ("" for a legitimate edition).
- `barcode` — digits only, **only for non-scans**, copied from the barcode montage; "" if illegible. A scan has no trackable product: leave it "".
- `ad_page: true` when what you see is an advertisement / scan-group splash instead of a comic cover.

**Never use OCR** (tesseract, `raw_ocr`, CLI text extraction) and never call `describe_image` — the model sees images natively through `read`.

## Hand-off (one write + one script)
Write the file `<lote dir>/covers.json` (edit/write tool, ONE call):
```json
[
  {"idx": 1, "badge": "79", "title": "…", "publisher": "Panini", "scan_group": "", "barcode": "9788…", "ad_page": false},
  {"idx": 2, "badge": "80", "title": "", "publisher": "", "scan_group": "Darkseid Club", "barcode": "", "ad_page": false}
]
```
Then `./scripts/cli/gravar_sidecars.sh <manifest.json> <lote dir>/covers.json`. It writes `config.CACHE_CAPAS/<slug>.meta.json` for each good cover and prints one line per file:
- `OK` — sidecar written (an invalid barcode check digit is dropped for you).
- `MISMATCH` — badge ≠ the issue number in the filename: **wrong-issue cover**, no sidecar.
- `REEXTRACT` — the first image is an ad/splash, no sidecar.
- `MISSING` — you left the file out of covers.json.

## Fallback for MISMATCH / REEXTRACT / MISSING (only those files, one retry)
1. `./scripts/cli/extrair_pagina.sh "<raw>" --info` → internal image names; the first real comic page is the cover.
2. If page 0 is an ad: `./scripts/cli/extrair_capa.sh --rename-ad "<ad image name>" "<raw>"`.
3. `./scripts/cli/preparar_lote.sh "<raw>" --id <lote id>-fix` → `read` its top montage (and bottom if needed) → append the corrected entry to a new `covers_fix.json` → `gravar_sidecars.sh <fix manifest> covers_fix.json`.
4. Still `MISMATCH` after this single retry → report `ERROR | badge mismatch` for the file. **Never fill a JSON from a wrong-issue cover.**

## Final message (short — the orchestrator parses it)
```
COVERS DONE
OK: <idx list>
ERROR: <idx | reason>, …   (or none)
Scan groups seen: <list or none>
Reads: <n> (barcode: <0|1>)
```
