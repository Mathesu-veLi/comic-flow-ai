---
name: order-research
description: How to place comics in the reading-order tracks — unit granularity, ref syntax, tracks vs checkpoints (precisa), backfill of a prerequisite track, sources, the proposal JSON and the RESULT block. Load it first when acting as @order-planner.
---

# Order research — propose changes for ONE series group (or backfill ONE track)

Data lives in `ordem/` (JSON, local only — gitignored). You only write a **proposal**; scripts validate it and the orchestrator applies it after the user approves. Disk is the truth for what the user owns — never write that into the data.

## Mental model (read this once)

- A **track** is the ordered list of units of ONE character/event (`ordem/trilhas/<alvo>.json`). Order = list position. You never write "next chapter" links: you say where a unit goes (`inserir`).
- A **unit** is one reading (arc, annual, TPB, one-shot). It can be in several tracks.
- A **checkpoint** (`precisa`) says: "before this unit, read track T up to unit U". Use it ONLY when the story depends on ANOTHER character's/event's story. For the same track the list order already does it.
- **Never judge a library book by its file name.** Before counting a book as a candidate OR excluding it from a track, read its `ComicInfo.xml` inside the CBZ (`Summary`, `Series`, `Year`, `StoryArc`) — `unzip -p <arquivo> ComicInfo.xml`. A spin-off-sounding title can be a prerequisite (e.g. the annual JLA-JSA crossovers collected in *Crise nas Múltiplas Terras* established the Earth-1/Earth-2 multiverse the 1985 Crisis depends on); an official-looking banner can be a weak guest spot. Name-only exclusions are an error.

## Modes

Input has either `CBZ=` lines (**MODE=place**, default), `MODE=backfill TRACK=<id> UNTIL=<unit id>` or `MODE=extend TRACK=<id> FROM=<unit id> [TO=YYYY-MM]`.

### MODE=place
1. `./scripts/cli/ordem.sh novos <CBZ…> --json` → `ja_em_unidades`, `sugestoes`, `vizinhos` (unit + the tracks it sits in = where it probably fits).
2. All files already in a unit and targets match → write `{"destino":"<group>","unidades":[]}` and report `ALREADY_PLACED`.
3. Look at the track: `./scripts/cli/ordem.sh comecar "<target>" --solo`. Reuse existing ids; never create a second unit for something tracked.
4. Research, write `PROPOSAL`, run `./scripts/cli/ordem.sh aplicar "<PROPOSAL>" --dry-run` until exit 0, reply with RESULT.

### MODE=backfill (complete a prerequisite track)
Goal: the track `TRACK` must contain, in reading order, EVERYTHING from the character's/event's origin up to `UNTIL` (e.g. Superman from his post-Crisis start up to *A Morte e o Retorno*), so a checkpoint on `UNTIL` pulls the whole story.
1. `./scripts/cli/ordem.sh comecar "<TRACK>" --solo --ate <UNTIL>` shows what exists.
2. `./scripts/cli/ordem.sh cobertura "<TRACK>"` lists library books with that character that no unit covers — candidates.
3. Research the chronology from the true origin; propose each missing unit with `inserir` (use `antes_de`/`depois_de` relative to existing units, `inicio` for the very first). Keep going until the origin; do NOT stop at "the important parts".
4. Where a new unit depends on a different character's story, add a `precisa` to it (then that track needs the same treatment: list it under `NEEDS_BACKFILL` in RESULT; do not research it in this run).
5. Never mark a track `completa`; only the user does (`ordem.sh completa`).

### MODE=extend (take a character track forward to the current era)
Goal: the track must reach the current era (`era_atual` in `ordem/alvos.json`, today DC All In since 2024-10, with its second act DC Next Level since 2026-03). It is the forward counterpart of backfill; the work is split in windows so each run stays small.
1. `./scripts/cli/ordem.sh era "<TRACK>" --json` → `ultima_id`/`ultima_data` (where the track stops), `sem_unidade` (library books of the era in no unit = what the user owns and must be placed), `sem_unidade_paralelas` (parallel universe, never placed here).
2. `./scripts/cli/ordem.sh comecar "<TRACK>" --solo --desde <FROM>` shows the tail already there.
3. Research the chronology AFTER `FROM` up to `TO` (default: today). Cover the whole period, not only what the user owns: units the user lacks are fine (they become the download list). Insert with `depois_de` (the previous unit, so the window chains) — the first one `depois_de` = `FROM`.
4. Era units need `data` as `YYYY-MM` (a year alone does not count as reaching the era). Books listed in `sem_unidade` that fall in your window must end up in a unit, or be explained in `DOUBTS`.
5. If the window does not reach the era, the RESULT says `NEXT_WINDOW: FROM=<last unit you proposed>` so the orchestrator can launch the next one. Never mark the track `completa`.

## Unit granularity and refs

One unit = the smallest range the user reads as one piece: an arc (`Batman #635-641`), an annual, a TPB, a one-shot. Never a whole series; never split a continuous arc.
- Issues: `{"serie":"Batman","volume":"1940","numeros":"635-641,645-650"}` — `serie` = PT-BR series name **as in the library**, `volume` = start year of the run.
- Annuals: `{"serie":"Batman","volume":"1940","anuais":"25"}`.
- Collected/one-shots: `{"obra":"Batman - Ano Um"}` (file name without extension and `(YYYY)`).
- **Order of `refs` = reading order.** Crossover across several titles: one ref per contiguous range, repeating a series when needed, in published/reading order. Do not put a tie-in after the miniseries if it is read between its issues.
- Same reading in another edition (TPB vs loose issues) → `alternativas: [{"rotulo":"issues soltas","refs":[…]}]` on the SAME unit. Never two units for one reading.
- Items the user does not own are fine — they become the download list.

## `precisa` fields

`{"trilha":"clark-kent","ate":"unit-id-in-that-track","tipo":"contexto","motivo":"…"}`; optional `"opcional": true` (enriches, not needed).
- `tipo` (shown to the user, spoiler-free): `continuacao` | `gatilho` | `contexto` | `tie-in` | `junto`.
- `motivo`: audit note for the maintainer; it is hidden by default. Still write it plainly.
- `ate` must already be in that track (or be created in the same proposal and inserted).
- **Never write plot in titles, ids you invent, or `tipo`.** The titles are the published ones; the relation kind is one of the five words.

## Proposal file

```json
{"destino":"<group slug>",
 "alvos":[],
 "unidades":[{"id":"slug-a-z0-9-hifen","titulo":"PT-BR title","refs":[{"serie":"…","volume":"…","numeros":"…"}],
              "precisa":[],"data":"YYYY or YYYY-MM","motivo":"why","fonte":["https://…"]}],
  "inserir":[{"trilha":"<target id>","unidade":"slug","depois_de":"other-slug"}],
  "mover":[{"trilha":"<target id>","unidade":"id-ja-na-trilha","antes_de":"other-slug"}],
  "edicoes":[{"id":"existing-id","add_precisa":[{"trilha":"…","ate":"…","tipo":"contexto","motivo":"…"}],
              "set_fonte":["https://…"],"set_data":"YYYY","set_refs":[{"serie":"…","numeros":"…"}],
              "set_motivo":"audit note"}]}
```
- **`destino`** = file in `ordem/unidades/` (character/event group, e.g. `batman`, `lanterna-verde`, `superman`, `eventos`).
- **`inserir`** — EVERY new unit needs at least one. Position: exactly one of `depois_de`, `antes_de`, `"inicio": true` (omit all three = end of track). A unit that belongs to two tracks needs two `inserir` items. Insert between two tracked units: `depois_de` the earlier one.
- **`edicoes`** — you never re-send an existing unit (the script rejects it). To add a checkpoint use `add_precisa`; to repair a field after new research use `set_fonte` (string or list), `set_data` (`YYYY`/`YYYY-MM`), `set_refs` (ordered list) or `set_motivo`.
- **`mover`** — to fix the POSITION of a unit already in its track: same anchors as `inserir` (`depois_de`/`antes_de`) — never remove and re-insert it by hand.
- **New target:** `alvos:[{"id","tipo":"personagem","nome","personagens":["civil name as in ComicInfo Characters"],"aliases":[]}]`; events `"tipo":"evento","escopo":"grande"` — only when the user named it. Then add its `inserir` items too.
- **`status`** is forced to `proposto`.

## Sources (in this order)

1. comicbookreadingorders.com and CBL-ReadingLists (DC) — seed and cross-check only ("essential" lists, not exhaustive).
2. dc.fandom.com issue pages (`Preceded by`/`Followed by`, story arc) and ComicVine story arcs.
3. `websearch` for the rest. List every URL in `fonte`. **No URL → do not propose the unit.** "conhecimento geral" is not a source: `aprovar` rejects it.

## RESULT block

```
RESULT: OK|ALREADY_PLACED|ERROR
PROPOSAL: <path>
NEW_UNITS: <n> (<ids>)
PLACEMENT: <unit> → <track> after/before <unit>      (one line per inserir)
CHECKPOINTS: <unit> precisa <track> até <unit> — <tipo>   (one line each, including edicoes)
EDITS: <unit>: <set_* fields changed>, …                   (one line per edicoes item)
MOVES: <unit> → <track> antes/depois de <unit>             (one line per mover, or none)
NEEDS_BACKFILL: <tracks used as checkpoint that are still incomplete, or none>
MISSING_FOR_USER: <series/issues the user does not own, in reading order>
NEXT_WINDOW: <MODE=extend only: FROM=<unit id> to continue, or "reaches the era">
PARALLEL_FOR_USER: <MODE=extend only: parallel-universe books found for this character, or none>
DOUBTS: <anything unverified, or none>
```
