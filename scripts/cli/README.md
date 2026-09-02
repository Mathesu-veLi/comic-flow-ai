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
| `verificar.sh <raw_file>` | Check if already processed. Exit 2 = skip. |
| `extrair_capa.sh <raw_file>` | Extract cover JPEG. Prints path or `ERRO:`. |
| `extrair_capa.sh --rename-ad <ad_name> <raw_file>` | Rename ad page and re-extract real cover. |
| `cover_lookup.sh <cover_jpeg> [--scan-group]` | Reverse image search. Prints JSON. |
| `criar_json.sh <raw_file>` | Create the research JSON template. Prints JSON path. |
| `validar_json.sh <pesquisa.json>` | Validate the research JSON. Exit 0 = OK. |

**Subagent workflow for each file:**
```
verificar.sh    → skip if exit 2
extrair_capa.sh → cover path
cover_lookup.sh → cover notes JSON
criar_json.sh   → JSON path
# (agent fills the JSON fields via research)
validar_json.sh → must pass before subagent finishes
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
