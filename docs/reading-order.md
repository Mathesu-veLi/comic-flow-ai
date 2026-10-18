# Reading order — characters and BIG events

Complete reading orders (every prerequisite, even the non-essential ones) for
**characters** (Batman, Hal Jordan…) and **big events** (Crisis on Infinite Earths…). The
data lives in `order/` (JSON, **local only — gitignored**, because it records what the
user owns); the library on disk is the only source for "what the user owns".

The data files keep their own Portuguese schema (`alvos`, `trilhas`, `unidades`,
`precisa`…) because they are personal local state. The CLI, the code and this document are
English.

## Scope

| Kind | Where it lives |
|---|---|
| Character track, big event | `order/` → one Komga read list `Ordem · <name>` (own track only) + `index.html` (this document) |
| Small / multi-series event (e.g. *The Demon's Legacy*, *Contagion*) | `<StoryArc>` in ComicInfo, closed registry `STORYARC_EVENTS` (`docs/comicinfo.md`, `docs/research-workflow.md` Step 7) — **unchanged** |

Small events may still appear as units inside a character track; they never become targets.
An event target needs `"escopo": "grande"` (validated) — add one only when the user asks.

## Why not ComicInfo (`AlternateSeries` / `StoryArc`)

- Komga builds a read list from **every** value of `AlternateSeries` and `StoryArc`, ordered by the matching `…Number`. Inserting in the middle would mean rewriting every CBZ after it.
- A list can only hold books that exist; the order must also list what the user does **not** have yet.
- A position number cannot say *what must be read first, and from whose story*.

So the order lives outside the CBZs and is published through the Komga API
(`order.sh sync-komga`).

## Model (v2): tracks + checkpoints

```
order/alvos.json              targets = tracks (a character or a big event)
order/trilhas/<alvo>.json     {"sequencia": ["unit-id", …]}   the reading order of ONE track
order/unidades/<group>.json   units (what to read) and their cross-track checkpoints
```

The whole `order/` tree is local data: it is in `.gitignore` and never committed (it
reflects the user's own collection).

- **Track = ordered list.** The order *is* the list; there are no "next chapter" edges. Inserting a comic = "after X" (`inserir` in a proposal).
- **A unit can sit in several tracks** (an event, a crossover, a team-up). One unit, one file on disk, listed wherever it belongs: `lendas-lv-av` is in Hal Jordan's *and* Oliver Queen's track.
- **Checkpoint = `precisa`.** `{"trilha": "clark-kent", "ate": "superman-morte-e-retorno", "tipo": "contexto", "motivo": "…"}` on a unit means: *before this unit, read the track `clark-kent` from its start up to and including `ate`.* Recursive and deduplicated: if Superman's track itself needs Oliver Queen up to some point, that comes first, once. This is how "before Green Lantern #36" pulls in everything that led Superman to *The Death and Return*, not only that book.
- **`completa`** (in `alvos.json`): the user confirmed the track was traced back to the true origin. A track that is a checkpoint target but not `completa` makes `validate` warn — it means prerequisites may be missing.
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
- `tipo` (spoiler-free, what the views show): `continuacao`, `gatilho`, `contexto`, `tie-in`, `junto`. `"opcional": true` = enriches but is not needed (skipped unless `--with-optional`).
- `motivo` is an **audit note**: never displayed unless `--reasons`; it may spoil.
- `status`: `proposto` (written by an agent) → `aprovado` (the user confirmed). `approve` refuses units whose only source is `conhecimento geral`.
- **Completeness rule:** every checkpoint is traced back through *its* track to the true origin, as units in that track. Superman's track must exist from his origin up to the checkpoint; use `@order-planner` with `MODE=backfill`.

## Commands (`scripts/cli/order.sh`)

| Command | Does |
|---|---|
| `validate` | Schema, ids, refs, checkpoints, tracks, cycles. Warnings: orphan units, incomplete tracks that are prerequisites, weak sources. |
| `targets` | Targets with how much is on disk, `completa`/`incompleta`, and how many units come from other tracks. |
| `start "<target>" [--solo] [--since U] [--until U] [--with-optional] [--reasons]` | The reading order with checkpoints **expanded in place** (grouped under `↪ antes de «…»`). `TEM/PARCIAL/FALTA`, first thing to download. `--since` skips what the user already knows. |
| `download "<target>" [same options]` | Only what is missing, in reading order, with the track each item comes from. |
| `until <unit>` | Everything needed to read that unit (its track up to it, checkpoints expanded). |
| `generate [target…] [--output DIR]` | In `<DATA_DIR>/order/`: `index.html` (visual, offline), checklist `.md` and `.cbl` per target. Generated — never edit. |
| `sync-komga [target…] [--apply]` | One list per target, `Ordem · <name>`, with **only that character's own track** — prerequisites from other tracks are not expanded into it (it was confusing in Komga); the summary says where they live. Removes the old `Ordem · <name> — só a trilha` lists (only ones this tool created). Dry-run unless `--apply`. |
| `new <cbz…> [--json]` | For new CBZs: units already covering them, suggested targets, neighbouring units with their tracks. |
| `apply <proposal.json> [--dry-run]` | Validates everything *with* the proposal; writes only if clean. Idempotent. Legacy `proposta.json` / `PROPOSTA.json` are still read. |
| `approve <id…>\|--all [--force]` | `proposto` → `aprovado`. |
| `complete <target> [--unmark]` | Marks a track as traced to its origin (only after the user checked it). |
| `gaps` | Incomplete tracks, unapproved units, weak sources. |
| `era [target…] [--json]` | Character tracks vs the current era (`era_atual`): does the track reach it, last unit, library books of the era that sit in no unit, and parallel-universe books (Absolute) kept apart. `gaps` reports `[ERA]` for tracks that do not reach it. |
| `coverage <character>` | Library books with that character (ComicInfo `Characters`) that no unit covers — finds missing crossovers. |

## Current era (`era_atual`)

`order/alvos.json` carries the era every **character** track must reach: today *DC All In*
(since 2024-10; its second act, *DC Next Level*, started 2026-03). Fields: `id`, `nome`,
`inicio` (`YYYY-MM`), `fonte` (URLs), `paralelas` (name fragments of parallel continuities,
e.g. `absolut` = the Absolute line, which is not a continuation of a character's main track
and is listed apart).

- A track **reaches the era** when one of its units has `data` >= `inicio`. A year alone (`2024`) counts as January, so units of the era need `YYYY-MM`.
- `order.sh era` / `gaps` show where each track stops and which books of the era on disk are in no unit.
- To move a track forward, run `@order-planner` with `MODE=extend` in windows of ~3 years (`FROM` = last unit, follow `NEXT_WINDOW`), approve each proposal, repeat until `era` says it reaches. When the era changes (e.g. a new initiative), edit `era_atual` by hand and the same flow applies again.

## The visual page (`index.html`)

One self-contained file (no server, no internet). Home: one card per track with a
TEM/PARCIAL/FALTA bar. Track page: vertical line, one dot per unit, prerequisites from
other tracks as collapsible blocks (`↪ antes de «…»`) with a link to that track, already
scrolled to the required checkpoint and dimming what comes after it. Toggles: prerequisites
collapsed/expanded/hidden, only what is missing, show motivos (spoilers); `Lista de downloads`
copies the missing items in order. Spoiler-free by default.

## Proposal format (`@order-planner` → `apply`)

```json
{"destino": "superman",
 "alvos": [],
 "unidades": [ { "id": "…", "titulo": "…", "refs": [], "precisa": [], "data": "…", "motivo": "…", "fonte": ["…"] } ],
 "inserir": [ {"trilha": "clark-kent", "unidade": "id", "depois_de": "other-id"} ],
 "mover": [ {"trilha": "hal-jordan", "unidade": "id", "antes_de": "other-id"} ],
 "edicoes": [ {"id": "existing-id", "add_precisa": [ {"trilha": "…", "ate": "…", "tipo": "…", "motivo": "…"} ],
               "set_fonte": ["https://…"], "set_data": "YYYY-MM", "set_refs": [ {"serie": "…", "numeros": "…"} ],
               "set_motivo": "audit note"} ]}
```

- `inserir` is required for every new unit: `depois_de` / `antes_de` (a unit already in that track) or `"inicio": true`. A unit listed in two tracks = two `inserir` items.
- `mover` changes the position of a unit ALREADY in that track (same anchors as `inserir`; exactly one, the unit cannot be its own anchor). Nothing else about it changes.
- `edicoes` add checkpoints to EXISTING units (`add_precisa`), or repair them after fresh research: `set_fonte` (string or list), `set_data` (`YYYY`/`YYYY-MM`), `set_refs` (ordered list) and `set_motivo` replace only that field — existing units are never otherwise rewritten.

## After the pipeline (orchestrator, optional)

`komga_scan.sh` → ask the user → `order.sh new` → user picks targets → `@order-planner`
(one per series group) writes a proposal → user approves → `apply` → `approve` →
`sync-komga` (dry-run, then `--apply`) → `generate`. The agent never edits `order/`.

## Sources for research

Curated orders (comicbookreadingorders.com, CBL-ReadingLists/DC) are seed and cross-check
only — they list "essential" reads, not every prerequisite. Chronology details come from
dc.fandom.com and ComicVine. Every unit carries its `fonte`.

## Known limits

- The Komga endpoints (`/api/v1/books`, `/api/v1/readlists`) are used as documented but not exercised against the user's server: if a call is rejected, check `/swagger-ui.html` and adjust `scripts/order_komga.py`. Komga cannot show links between lists, so each list holds only the own track; to read across tracks use `order.sh start "<target>"` or `index.html` (prerequisites expanded). The list summary only says where the prerequisites live.
- Every character track stops long before the current era today (`order.sh era` shows where). Extending them is a research job for `@order-planner` `MODE=extend`, not something the scripts can do.
- Tracks other than Hal Jordan's are still skeletal (Superman has one unit). Run `@order-planner` with `MODE=backfill` per track, review, then `order.sh complete <target>`.
- Several seed units are `proposto`/`conhecimento geral`; verify before approving.
