# Reading order — characters and BIG events

Complete reading orders (every prerequisite, even the non-essential ones) for **characters** (Batman, Hal Jordan…) and **big events** (Crise nas Infinitas Terras…). The data lives in `ordem/` (JSON, versioned in git); the library on disk is the only source for "what the user owns".

## Scope

| Kind | Where it lives |
|---|---|
| Character track, big event | `ordem/` → Komga read lists `Ordem · <name>` + `index.html` (this document) |
| Small / multi-series event (e.g. *O Legado do Demônio*, *Contágio*) | `<StoryArc>` in ComicInfo, closed registry `STORYARC_EVENTS` (`docs/comicinfo.md`, `docs/research-workflow.md` Step 7) — **unchanged** |

Small events may still appear as units inside a character track; they never become targets. An event target needs `"escopo": "grande"` (validated) — add one only when the user asks.

## Why not ComicInfo (`AlternateSeries` / `StoryArc`)

- Komga builds a read list from **every** value of `AlternateSeries` and `StoryArc`, ordered by the matching `…Number`. Inserting in the middle would mean rewriting every CBZ after it.
- A list can only hold books that exist; the order must also list what the user does **not** have yet.
- A position number cannot say *what must be read first, and from whose story*.

So the order lives outside the CBZs and is published through the Komga API (`ordem.sh sync-komga`).

## Model (v2): tracks + checkpoints

```
ordem/alvos.json              targets = tracks (a character or a big event)
ordem/trilhas/<alvo>.json     {"sequencia": ["unit-id", …]}   the reading order of ONE track
ordem/unidades/<group>.json   units (what to read) and their cross-track checkpoints
```

- **Track = ordered list.** The order *is* the list; there are no "next chapter" edges. Inserting a comic = "after X" (`inserir` in a proposal).
- **A unit can sit in several tracks** (an event, a crossover, a team-up). One unit, one file on disk, listed wherever it belongs: `lendas-lv-av` is in Hal Jordan's *and* Oliver Queen's track.
- **Checkpoint = `precisa`.** `{"trilha": "clark-kent", "ate": "superman-morte-e-retorno", "tipo": "contexto", "motivo": "…"}` on a unit means: *before this unit, read the track `clark-kent` from its start up to and including `ate`.* Recursive and deduplicated: if Superman's track itself needs Oliver Queen up to some point, that comes first, once. This is how "before Lanterna Verde #36" pulls in everything that led Superman to *A Morte e o Retorno*, not only that book.
- **`completa`** (in `alvos.json`): the user confirmed the track was traced back to the true origin. A track that is a checkpoint target but not `completa` makes `validar` warn — it means prerequisites may be missing.
- **`alternativas`** on a unit: other editions of the *same* reading (TPB vs loose issues). The unit is `TEM` if any edition is complete, shows once, and Komga/`.cbl` get one edition only.

```json
{"id": "batman-sob-o-capuz", "titulo": "Batman - Sob o Capuz",
 "refs": [{"serie": "Batman", "volume": "1940", "numeros": "635-641,645-650"},
          {"serie": "Batman", "volume": "1940", "anuais": "25"}],
 "alternativas": [{"rotulo": "encadernado", "refs": [{"obra": "Batman - Sob o Capuz"}]}],
 "precisa": [{"trilha": "oliver-queen", "ate": "arqueiro-verde-quiver", "tipo": "contexto", "motivo": "audit note"}],
 "data": "2005-12", "motivo": "audit note (may contain spoilers)", "fonte": ["https://…"], "status": "proposto"}
```

- `refs` match the library by ComicInfo (`Series` + `Volume` + `Number`; `Format: Annual`), falling back to folder/file names. `{"obra": "<file name without (YYYY)>"}` matches TPBs and one-shots. **Order of `refs` = reading order** (interleave a multi-title event by repeating a series in several refs).
- `tipo` (spoiler-free, what the views show): `continuacao`, `gatilho`, `contexto`, `tie-in`, `junto`. `"opcional": true` = enriches but is not needed (skipped unless `--com-opcionais`).
- `motivo` is an **audit note**: never displayed unless `--motivos`; it may spoil.
- `status`: `proposto` (written by an agent) → `aprovado` (the user confirmed). `aprovar` refuses units whose only source is `conhecimento geral`.
- **Completeness rule:** every checkpoint is traced back through *its* track to the true origin, as units in that track. Superman's track must exist from his origin up to the checkpoint; use `@order-planner` with `MODE=backfill`.

## Commands (`scripts/cli/ordem.sh`)

| Command | Does |
|---|---|
| `validar` | Schema, ids, refs, checkpoints, tracks, cycles. Warnings: orphan units, incomplete tracks that are prerequisites, weak sources. |
| `alvos` | Targets with how much is on disk, `completa`/`incompleta`, and how many units come from other tracks. |
| `comecar "<alvo>" [--solo] [--desde U] [--ate U] [--com-opcionais] [--motivos]` | The reading order with checkpoints **expanded in place** (grouped under `↪ antes de «…»`). `TEM/PARCIAL/FALTA`, first thing to download. `--desde` skips what the user already knows. |
| `baixar "<alvo>" [mesmas opções]` | Only what is missing, in reading order, with the track each item comes from. |
| `ate <unidade>` | Everything needed to read that unit (its track up to it, checkpoints expanded). |
| `gerar [alvo…] [--saida DIR]` | In `<DATA_DIR>/ordem/`: `index.html` (visual, offline), checklist `.md` and `.cbl` per target. Generated — never edit. |
| `sync-komga [alvo…] [--aplicar]` | Per target: `Ordem · <name>` (prerequisites expanded) and, when there are any, `Ordem · <name> — só a trilha`. Summaries list where the prerequisites live. Dry-run unless `--aplicar`. |
| `novos <cbz…> [--json]` | For new CBZs: units already covering them, suggested targets, neighbouring units with their tracks. |
| `aplicar <proposta.json> [--dry-run]` | Validates everything *with* the proposal; writes only if clean. Idempotent. |
| `aprovar <id…>\|--todos [--forcar]` | `proposto` → `aprovado`. |
| `completa <alvo> [--desmarcar]` | Marks a track as traced to its origin (only after the user checked it). |
| `lacunas` | Incomplete tracks, unapproved units, weak sources. |
| `cobertura <personagem>` | Library books with that character (ComicInfo `Characters`) that no unit covers — finds missing crossovers. |

## The visual page (`index.html`)

One self-contained file (no server, no internet). Home: one card per track with a TEM/PARCIAL/FALTA bar. Track page: vertical line, one dot per unit, prerequisites from other tracks as collapsible blocks (`↪ antes de «…»`) with a link to that track, already scrolled to the required checkpoint and dimming what comes after it. Toggles: prerequisites collapsed/expanded/hidden, only what is missing, show motivos (spoilers); "Lista de downloads" copies the missing items in order. Spoiler-free by default.

## Proposal format (`@order-planner` → `aplicar`)

```json
{"destino": "superman",
 "alvos": [],
 "unidades": [ { "id": "…", "titulo": "…", "refs": [], "precisa": [], "data": "…", "motivo": "…", "fonte": ["…"] } ],
 "inserir": [ {"trilha": "clark-kent", "unidade": "id", "depois_de": "other-id"} ],
 "edicoes": [ {"id": "existing-id", "add_precisa": [ {"trilha": "…", "ate": "…", "tipo": "…", "motivo": "…"} ]} ]}
```

- `inserir` is required for every new unit: `depois_de` / `antes_de` (a unit already in that track) or `"inicio": true`. A unit listed in two tracks = two `inserir` items.
- `edicoes` add checkpoints to EXISTING units, additively. Existing units are never rewritten.

## After the pipeline (orchestrator, optional)

`komga_scan.sh` → ask the user → `ordem.sh novos` → user picks targets → `@order-planner` (one per series group) writes a proposal → user approves → `aplicar` → `aprovar` → `sync-komga` (dry-run, then `--aplicar`) → `gerar`. The agent never edits `ordem/`.

## Sources for research

Curated orders (comicbookreadingorders.com, CBL-ReadingLists/DC) are seed and cross-check only — they list "essential" reads, not every prerequisite. Chronology details come from dc.fandom.com and ComicVine. Every unit carries its `fonte`.

## Known limits

- The Komga endpoints (`/api/v1/books`, `/api/v1/readlists`) are used as documented but not exercised against the user's server: if a call is rejected, check `/swagger-ui.html` and adjust `scripts/ordem_komga.py`. Komga cannot show links between lists, so the expanded list (`Ordem · X`) is the way to read across tracks; the summary only says where the prerequisites live.
- Tracks other than Hal Jordan's are still skeletal (Superman has one unit). Run `@order-planner` with `MODE=backfill` per track, review, then `ordem.sh completa <alvo>`.
- Several seed units are `proposto`/`conhecimento geral`; verify before approving.
