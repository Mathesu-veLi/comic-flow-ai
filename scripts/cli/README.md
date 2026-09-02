# scripts/cli — Reusable pipeline scripts

Pre-built scripts that agents and subagents call with arguments.
These replace ad-hoc scripts created per session, keeping token usage low
and ensuring consistent behavior across all invocations.

All scripts must be run from the **project root** (`~/dc-comics-ai/`).

---

## Setup

```bash
source scripts/cli/setup_venv.sh
```

Run once at the start of each agent session. Safe to call repeatedly.

---

## Research phase (batch-processor subagent)

| Script | Purpose |
|--------|---------|
| `cover_lookup.sh preflight` | Check if any lookup strategy is available. Run ONCE per batch. If `"any": false`, skip all cover_lookup calls. |
| `verificar.sh <raw_file>` | Check if already processed. Exit 2 = skip. |
| `extrair_capa.sh <raw_file>` | Extract cover JPEG. Prints path or `ERRO:`. |
| `extrair_capa.sh --rename-ad <ad_name> <raw_file>` | Rename ad page and re-extract real cover. |
| `cover_lookup.sh <cover_jpeg> [--scan-group]` | Reverse image search. Prints JSON. Skip if preflight said `"any": false`. |
| `cache_pesquisa.sh get <serie> <number>` | Check research cache before fetching. Prints JSON or `NAO_ENCONTRADO`. |
| `cache_pesquisa.sh set <serie> <number>` | Store research to cache after fetching (JSON on stdin). |
| `cache_pesquisa.sh list` | List all cached keys. |
| `criar_json.sh [--formato <fmt>] <raw_file>` | Create research JSON (with optional format preset). Prints JSON path. |
| `validar_json.sh <pesquisa.json>` | Validate one research JSON. Exit 0 = OK. |
| `validar_json.sh --batch <dir>` | Validate all JSONs in a directory at once. |

**Format presets for `criar_json.sh --formato`:**
`single-issue` · `annual` · `one-shot` · `tpb` · `hardcover` · `absolute` · `omnibus` · `graphic-novel`

Each preset sets `format` and `oneshot` only. **Publisher is never pre-filled** — it depends on the specific edition (American original, Panini BR license, Eaglemoss) and must always be researched. Valid publishers: `DC Comics` · `Panini Comics` · `Eaglemoss Collections`

**Subagent workflow (batch of up to 10 files):**
```
Phase A (all files):
  cover_lookup.sh preflight  → once, skip all cover_lookup if "any":false
  verificar.sh               → skip if exit 2
  extrair_capa.sh            → cover path; inspect with read tool (NOT describe_image)
  cover_lookup.sh            → only if preflight passed

Phase B (once if all files share a series):
  cache_pesquisa.sh get <serie> series_info  → skip series web research if cached
  # (series-level web research if NAO_ENCONTRADO)
  cache_pesquisa.sh set <serie> series_info  → store for future batches

Phase C (one file at a time):
  cache_pesquisa.sh get <serie> <number>  → skip issue web research if cached
  # (issue web research if NAO_ENCONTRADO)
  cache_pesquisa.sh set <serie> <number>  → store for future batches
  criar_json.sh --formato <fmt>           → JSON path
  # (fill remaining fields)
  validar_json.sh             → fix and re-run until pass

Final:
  validar_json.sh --batch <dir>  → batch validation of all JSONs
```

---

## Conversion phase (orchestrator, after all subagents complete)

| Script | Purpose |
|--------|---------|
| `resolver_destino.sh <pesquisa.json>` | Resolve library destination path. |
| `converter_cbz.sh <raw_file> <pesquisa.json>` | Convert to CBZ and move to library. |
| `verificar_cbz.sh <cbz_path>` | Verify ComicInfo.xml inside the CBZ. |
| `deletar_raw.sh <raw_file>` | Delete raw file (only after verificar_cbz passes). |
| `komga_scan.sh` | Trigger Komga library rescan. |

**Orchestrator workflow per file (after subagents finish):**
```
resolver_destino.sh → destination path (for logging)
converter_cbz.sh    → runs full conversion, moves CBZ to library
verificar_cbz.sh    → verify CBZ (exit 0 = OK, exit 1 = ERROR)
deletar_raw.sh      → delete raw (only if verificar_cbz passes)
```

---

## Notes

- Scripts activate `.venv` automatically — no manual activation needed.
- `deletar_raw.sh` refuses to delete files outside `INPUT_DIR` as a safety guard.
- Never create ad-hoc Python or shell scripts during processing — use these instead.
- If a script is missing functionality, add it here and commit; do not inline it.
