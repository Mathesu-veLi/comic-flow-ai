# Folder Structure Rules

This document defines the exact folder hierarchy for the DC Comics library. `router.py` implements these rules deterministically — the agent calls `router.py resolve` and uses the returned path without second-guessing it.

---

## Hierarchy

```
DC Comics/
  <Nucleus>/                          ← character family (Batman, Superman…)
    <Character>/                      ← alter ego or identity (Bruce Wayne…)
      <Series> (<YearStart>-)/        ← ongoing series
      <Series> (<YearStart>-<YearEnd>)/  ← completed series
      _oneshots/                      ← one-shots owned by this character

  <Character>/                        ← character WITHOUT a nucleus (Lobo, Vigilante, Zatanna…)
    <Series> (<YearStart>-)/
    _oneshots/

  _crossovers/                        ← co-protagonist series with protagonists from different nuclei
    <Series> (<YearStart>-)/

  _oneshots/                          ← multi-character events and crossovers (no single owner)
```

---

## The three multi-character cases

### Case 1 — Co-protagonist series (`_crossovers/`)
The title explicitly names two or more characters from **different nuclei** as co-protagonists, AND it was published as an independent editorial series.

```
DC Comics/
  _crossovers/
    Batman e Superman - Os Melhores do Mundo (2022-)/
    Arqueiro Verde e Lanterna Verde (1970-1972)/
```

Trigger in JSON: `"crossover": true`

### Case 2 — Cross-series event (StoryArc, no `_crossovers/` folder)
A storyline spanning multiple existing series without its own series folder (e.g., *Contágio*, *Crise nas Infinitas Terras* individual issues). Each issue goes in its own character's normal folder. The event is captured via `storyarc` in the XML.

### Case 3 — Guest appearances
One character clearly owns the story; others appear as supporting cast. Goes to the protagonist's folder. Supporting characters go in `characters`/`tags`, not `storyarc`.

**Decision rule:** Does the title explicitly name two or more characters as co-protagonists AND was it published as an independent series with different nuclei? → Case 1. Story spans multiple series as a publishing event? → Case 2. One character drives the narrative? → Case 3.

**Same nucleus** (Batman + Robin, both from the Batman nucleus) → always Case 3. Goes to the most prominent character's folder.

---

## Nuclei sem subpasta de personagem

O núcleo **`Lanternas`** é uma exceção: séries vão direto em `Lanternas/` sem subpasta de personagem. Isso ocorre porque o anel passa de mão em mão entre runs editoriais — `Lanterna Verde (1960)` começa com Hal Jordan e depois passa para Kyle Rayner, e forçar uma subpasta de personagem ficaria errado para parte do conteúdo.

```
DC Comics/
  Lanternas/
    Lanterna Verde (1960)/        ← direto no núcleo, sem Hal Jordan/ ou Kyle Rayner/
    Lanterna Verde Absoluto (2025-)/
    Lanterna Verde - DC Deluxe (2019-)/
    _oneshots/
```

`personagem` no JSON de pesquisa ainda deve ser preenchido com o personagem mais proeminente da obra específica — ele vai para `characters`, `tags`, `mainchar` e `series.json`. Só não cria subpasta no filesystem.

Para adicionar outro núcleo com esse comportamento, edite `NUCLEI_SEM_PERSONAGEM` em `scripts/router.py`.

## Routing table

| Condition | Destination |
|-----------|------------|
| `crossover: true` | `DC Comics/_crossovers/<Series> (<Year>-)/` |
| `nucleo: null`, `personagem: null` | `DC Comics/_oneshots/` |
| `oneshot: true`, núcleo sem personagem (Lanternas) | `DC Comics/<Nucleo>/_oneshots/` |
| `oneshot: true`, character has nucleus | `DC Comics/<Nucleus>/<Character>/_oneshots/` |
| `oneshot: true`, character has no nucleus | `DC Comics/<Character>/_oneshots/` |
| Regular series, núcleo sem personagem (Lanternas) | `DC Comics/<Nucleo>/<Series> (<Year>-)/` |
| Regular series, character has nucleus | `DC Comics/<Nucleus>/<Character>/<Series> (<Year>-)/` |
| Regular series, character has no nucleus | `DC Comics/<Character>/<Series> (<Year>-)/` |

---

## Nuclei

Nuclei are discovered dynamically by `router.py` from disk (not hardcoded). Currently in the library:

- `Batman` — Bruce Wayne, Dick Grayson, Tim Drake, Jason Todd, Barbara Gordon, Jean-Paul Valley, Selina Kyle, Damian Wayne
- `Superman` — Clark Kent, Kara Zor-El, Conner Kent
- `Lanternas` — Hal Jordan, Kyle Rayner, John Stewart, Guy Gardner, Simon Baz, Jessica Cruz
- `Mulher Maravilha` — Diana Prince, Donna Troy

**New nuclei are created automatically** when the research JSON specifies a nucleus not yet on disk. No user prompt required.

---

## Lanternas — picking the primary character

For Lanternas series that feature multiple Green Lanterns equally (e.g., *Eclipse Esmeralda*), pick the character with the most narrative focus as the folder owner. `metadados.personagem` must be exactly one name. Additional characters go in `characters` and `tags`.

---

## Series vs. one-shot

**Series:** multiple numbered issues or collected volumes under the same title.
Examples: `Batman (2025-)`, `Asa Noturna (1996-2009)`, `A Saga do Batman - Fase 1 (2021-2024)`

**One-shot:** standalone work not part of a numbered series.
Examples: `Batman - Ano Um`, `Batman - A Piada Mortal`

**Multi-character event TPB** (collecting the full event): → `DC Comics/_oneshots/`
**Single issue of an event** belonging to a character's series: → that character's series folder, with `storyarc` set.

---

## Annuals

Always inside the main series folder. Never a separate folder.

```
Batman (2025-)/
  Batman #001.cbz
  Batman Annual #01.cbz       ← correct
```

---

## CBZ filename patterns

| Type | Pattern |
|------|---------|
| Single Issue | `Series Name #NNN.cbz` (3-digit zero-padded) |
| Annual | `Series Name Annual #NN.cbz` |
| TPB / Absolute / Omnibus / Graphic Novel | `Full Title (Year).cbz` |
| One-Shot | `Full Title (Year).cbz` |

---

## series.json

Created automatically when a new series folder is created. **Never overwritten** if it already exists.

```json
{
  "series":     "Batman",
  "year_start": 2025,
  "year_end":   null,
  "character":  "Bruce Wayne",
  "nucleus":    "Batman"
}
```

For one-shot folders and `_crossovers/`, `series.json` is not created.

---

## Files to ignore in `input/`

The orchestrator skips files with these extensions when scanning for work:
- `.tmp` — incomplete downloads
- `.nfo` — info text files
- `.json` — already-processed metadata
- `.log` — log files
- Any file without an extension recognized as an archive (`.cbz`, `.cbr`, `.zip`, `.rar`, `.pdf`)
