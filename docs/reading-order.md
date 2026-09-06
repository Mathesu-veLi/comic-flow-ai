# Reading order — characters and BIG events

Complete reading orders (every prerequisite, even the non-essential ones) for **characters** (Batman, Hal Jordan…) and **big events** (Crise nas Infinitas Terras…). The graph lives in `ordem/` (JSON, versioned in git); the library on disk is the only source for "what the user owns".

## Scope

| Kind | Where it lives |
|---|---|
| Character trail, big event | `ordem/` graph → Komga read list `Ordem · <name>` (this document) |
| Small / multi-series event (e.g. *O Legado do Demônio*, *Contágio*) | `<StoryArc>` in ComicInfo, closed registry `STORYARC_EVENTS` (`docs/comicinfo.md`, `docs/research-workflow.md` Step 7) — **unchanged** |

Small events may still appear as units inside a character trail; they never become targets. An event target needs `"escopo": "grande"` (validated) — add one only when the user asks.

## Why not ComicInfo (`AlternateSeries` / `StoryArc`)

- Komga builds a read list from **every** value of `AlternateSeries` and `StoryArc` (same namespace), ordered by the matching `…Number`. An insertion in the middle of a list would mean renumbering and rewriting every CBZ after it.
- A list can only hold books that exist; the reading order must also list what the user does **not** have yet.
- A position number cannot say *why* something must be read first.

So the order lives outside the CBZs and is published through the Komga API (`ordem.sh sync-komga`). Lists are prefixed `Ordem · ` so they never collide with the `StoryArc` lists of the same event.

## Data (`ordem/`)

- `ordem/alvos.json` — targets: `{id, tipo: personagem|evento, nome, aliases[], personagens[] (civil names as in ComicInfo Characters) | escopo: "grande"}`.
- `ordem/unidades/<group>.json` — units, one file per character/event group.

A **unit** is an arc / annual / TPB / one-shot:

```json
{"id": "batman-sob-o-capuz", "titulo": "Batman - Sob o Capuz",
 "refs": [{"serie": "Batman", "volume": "1940", "numeros": "635-641,645-650"},
          {"serie": "Batman", "volume": "1940", "anuais": "25"}],
 "alvos": ["batman"], "requer": ["batman-morte-em-familia"], "recomenda": ["batman-hush"],
 "data": "2005-12", "motivo": "why the requer edges exist", "fonte": ["https://…"], "status": "proposto"}
```

- `refs` match the library by ComicInfo (`Series` + `Volume` + `Number`; `Format: Annual`), falling back to folder/file names. `{"obra": "<file name without (YYYY)>"}` matches TPBs and one-shots.
- `requer` = hard prerequisite (needs `motivo`); `recomenda` = enriches. Edges point from the later unit to the earlier one. Cycles are rejected.
- `data` (`AAAA` or `AAAA-MM`, first publication) is only a deterministic tie-break; real order is the edges.
- `status`: `proposto` (written by an agent) → `aprovado` (the user confirmed).
- **Completeness rule:** each `requer` is traced back through *its* prerequisites to the true origin (Sob o Capuz → deaths/returns of Oliver Queen and Clark Kent → the runs that led to each).

## Commands (`scripts/cli/ordem.sh`)

| Command | Does |
|---|---|
| `validar` | Schema, ids, refs, targets, missing `motivo`/`fonte`, cycles. Errors block everything else. |
| `alvos` | Targets with how much of each is on disk. |
| `comecar "<alvo>" [--profundidade N] [--com-recomenda]` | Ordered checklist: `TEM / PARCIAL / FALTA`, prerequisites from other characters marked, blockers, first thing to download. |
| `baixar "<alvo>"` | Only what is missing, in reading order. |
| `gerar [alvo…] [--saida DIR]` | Views in `<DATA_DIR>/ordem/`: checklist `.md`, Mermaid, ComicRack `.cbl`, Obsidian vault (one note per unit with `[[links]]`, open the folder in Obsidian for the graph view). Generated — never edit. |
| `sync-komga [alvo…] [--aplicar]` | Creates/updates read lists `Ordem · <name>` (ordered, only books Komga already knows). Dry-run unless `--aplicar`. |
| `novos <cbz…> [--json]` | For new CBZs: units already covering them, suggested targets (Characters / big-event StoryArc), neighbouring units. |
| `aplicar <proposta.json> [--dry-run]` | Validates the whole graph *with* the proposal and writes only if clean. Units are forced to `proposto`; `edicoes` add edges to existing units (additive). |
| `aprovar <id…>\|--todos` | `proposto` → `aprovado`. |

## After the pipeline (orchestrator, optional)

`komga_scan.sh` → ask the user → `ordem.sh novos` → user picks targets → `@order-planner` (one per series group) writes a proposal → user approves → `aplicar` → `aprovar` → `sync-komga` (dry-run, then `--aplicar`). The agent never edits `ordem/`; scripts validate and write.

## Sources for research

Curated orders (comicbookreadingorders.com, CBL-ReadingLists/DC) are seed and cross-check only — they list "essential" reads, not every prerequisite. Chronology details come from dc.fandom.com and ComicVine. Every unit carries its `fonte`.

## Known limits

- The Komga endpoints (`/api/v1/books`, `/api/v1/readlists`) are used as documented in Komga's API but have not been exercised against the user's server: if a call is rejected, check `/swagger-ui.html` and adjust `scripts/ordem_komga.py`. Whether an API-created list survives a metadata refresh is unverified; `sync-komga` is idempotent, so re-running restores it.
- `ordem/` ships with a small seed (Batman, Hal Jordan, Oliver Queen, Clark Kent, Crise nas Infinitas Terras) written from general knowledge, all `proposto` with `fonte: conhecimento geral — verificar…`. Verify before approving.
