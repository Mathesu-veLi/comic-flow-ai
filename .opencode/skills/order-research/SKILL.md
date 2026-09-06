---
name: order-research
description: How to place new comics in the reading-order graph — unit granularity, ref syntax, requer vs recomenda, completeness rule, sources, the proposal JSON and the RESULT block. Load it first when acting as @order-planner.
---

# Order research — propose graph changes for ONE series group

The graph lives in `ordem/` (JSON, versioned). You only write a **proposal**; scripts validate it and the orchestrator applies it after the user approves. Disk is the truth for what the user owns — never write that into the graph.

## Workflow

1. `./scripts/cli/ordem.sh novos <CBZ…> --json` — per file: `ja_em_unidades` (units already covering it), `sugestoes` (targets by character / big-event StoryArc), `vizinhos` (units of the same series, nearest first = where it probably fits).
2. If every file is already in a unit and the targets match: write an empty proposal (`{"destino":"<group>","unidades":[]}`) and report `ALREADY_PLACED`. Do not research.
3. Read the graph around the files: `./scripts/cli/ordem.sh comecar "<target>"` for each target and `ls ordem/unidades/`. Reuse existing ids — never create a second unit for something already tracked.
4. Research (below), then write `PROPOSAL`.
5. `./scripts/cli/ordem.sh aplicar "<PROPOSAL>" --dry-run`; fix every `[ERRO]` and re-run until exit 0. Never skip it.
6. Reply with the RESULT block (bottom). Do **not** apply.

## Unit granularity

One unit = the smallest range the user reads as one piece: an arc (`Batman #635-641`), an annual, a TPB/deluxe, a one-shot. Never one unit per whole series; never split a continuous arc.

`refs` (at least one per unit):
- Issues: `{"serie":"Batman","volume":"1940","numeros":"635-641,645-650"}` — `serie` is the PT-BR series name **as in the library** (`ordem.sh alvos` / series.json), `volume` is the start year of that run (omit only if unambiguous).
- Annuals: `{"serie":"Batman","volume":"1940","anuais":"25"}`.
- Collected/one-shots: `{"obra":"Batman - Ano Um"}` — the file name without extension and without the `(YYYY)` suffix; `ano` only when two editions exist.
Items the user does not own are fine and expected — they become the download list.

## Edges (the heart of it)

- `requer`: you cannot follow the story without it, or the story explicitly depends on it (a character's death/return, an event's cause, the previous chapter). **Needs a `motivo`.**
- `recomenda`: enriches the story but is not needed to follow it.
- Edges go **from the later unit to the earlier one** (`requer` lists what must be read before).
- **Completeness rule (the user wants every detail):** for each `requer`, also trace *its* prerequisites back to the character's/event's origin, as units with their own edges. Example: *Batman: Sob o Capuz* → talks about Oliver Queen and Superman dying and returning → units for each death and each return → each of those requires the run of stories that led up to it. Stop at the true origin, not at "everything".
- Prefer an existing unit over a new one. **Inserting between two tracked units** (new X must come before existing Y): give X its own `requer` (what precedes it) and add X to Y through `edicoes` (below). Never re-send an existing unit with changed fields — the script rejects changed duplicates.

## Fields

```json
{"id":"slug-a-z0-9-hifen","titulo":"PT-BR title","refs":[…],"alvos":["target-id"],"requer":["id"],"recomenda":["id"],
 "data":"YYYY or YYYY-MM (first publication)","motivo":"why the requer edges exist","fonte":["https://…"],"status":"proposto"}
```
- `alvos`: targets whose reading order this unit belongs to (`ordem.sh alvos`). Prerequisite units from other characters get **their own character's target**; leave `alvos` empty only for pure connectors.
- `data` is only a tie-break; chronology is expressed by edges.
- `status` is always `proposto` (the script forces it anyway).
- New target? Add it under `"alvos"` in the proposal: character → `{"id","tipo":"personagem","nome","personagens":["civil name as in ComicInfo Characters"],"aliases":[…]}`; big event → `"tipo":"evento","escopo":"grande"`. Only propose an event target when the user/orchestrator named it — never for small events.

## Sources (in this order)

1. Reading orders already curated: comicbookreadingorders.com and the CBL-ReadingLists repo (DC folder) — as seed and cross-check, they are "essential only", not exhaustive.
2. dc.fandom.com issue pages (`Preceded by` / `Followed by`, `Appearing`, story arc) and ComicVine story arcs.
3. `websearch` for the rest. List every URL used in `fonte`. No source → do not propose it.

## Proposal file

`{"destino":"<group slug>","alvos":[…optional…],"unidades":[…],"edicoes":[…optional…]}` — `destino` is the file in `ordem/unidades/` (e.g. `batman`, `lanterna-verde`, `eventos`); pick the character/event group the main unit belongs to.

`edicoes` change EXISTING units, additively only: `{"id":"existing-id","add_requer":["new-id"],"add_recomenda":[…],"add_alvos":[…],"motivo":"why the new edge exists"}`. Applied after the new units, so they may reference them.

## RESULT block

```
RESULT: OK|ALREADY_PLACED|ERROR
PROPOSAL: <path>
NEW_UNITS: <n> (<ids>)
EDGES: <id> requer <id> — <motivo curto>   (one line per new edge, including those added by edicoes)
MISSING_FOR_USER: <series/issues the user does not own and needs to download first, in order>
DOUBTS: <anything unverified, or none>
```
