# Folder Structure Rules

This document defines the exact folder hierarchy for the DC Comics library. `router.py` implements these rules deterministically — the agent calls `router.py resolve` and uses the returned path without second-guessing it.

---

## Hierarchy

```
DC Comics/
  <Nucleus>/                          ← character family (Batman, Superman…)
    <Character>/                      ← alter ego or identity (Bruce Wayne…)
      <Series> (<YearStart>-)/               ← ongoing series (status Continuing)
      <Series> (<YearStart>-<YearEnd>)/      ← completed series spanning years
      <Series> (<YearStart>)/                ← completed series that began AND ended in the same year
      _oneshots/                      ← one-shots owned by this character

  <Character>/                        ← character WITHOUT a nucleus (Lobo, Vigilante, Zatanna…)
    <Series> (<YearStart>-)/
    _oneshots/

  _crossovers/                        ← series with no owner at all: co-protagonists from different
                                        nuclei (`crossover: true`) OR a numbered series nobody owns
    <Series> (<YearStart>-<YearEnd>)/

  _oneshots/                          ← standalone one-shots and lone collectibles (no issue number)
```

### Year suffix rules (`_series_folder_name`)

| `status` | `year_end` | Folder suffix |
|----------|-----------|---------------|
| `Continuing` | (ignored) | `(YYYY-)` |
| `Ended` | different from `volume` | `(YYYY-YYYY)` |
| `Ended` | same as `volume`, or empty | `(YYYY)` |

`volume` is the year of the series' first issue; `year_end` is the year it ended and is **required in the research JSON whenever `status` is `Ended`** (except one-shots).

**One-shots never get a series folder** — they are routed to a `_oneshots/` directory. So a bare `<Series> (YYYY)` can only ever be a completed single-year series; there is no ambiguity with one-shots.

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

**Ownerless numbered series (no `crossover` flag):** a title whose research JSON has
`metadata.nucleus: null` and `metadata.character: null` but a `metadata.series` and a numbered filename
(`#NNN` / `Volume N`) is still a series, so it gets a folder here too. Examples:
`The Final Night (1996)`, `Armageddon 2001 (1991)`, `Armageddon - Inferno (1992)`.

The **format never decides this** — a TPB collection is a series exactly like a
monthly: `A Saga do Batman - Fase 1 #001` (Trade Paperback) would land in a
`_crossovers/` folder if it had no owner. What keeps a file in `_oneshots/` is
having **no issue number at all** (a lone collectible such as
`Zero Hora - Crise no Tempo (2020).cbz`) or `metadata.one_shot: true`.

### Case 2 — Cross-series event (StoryArc, no `_crossovers/` folder)
A storyline spanning multiple existing series without its own series folder (e.g., *Contágio*, *Crise nas Infinitas Terras* individual issues). Each issue goes in its own character's normal folder. The event is captured via `metadata.story_arc` in the XML.

### Case 3 — Guest appearances
One character clearly owns the story; others appear as supporting cast. Goes to the protagonist's folder. Supporting characters go in `characters`/`tags`, not `metadata.story_arc`.

**Decision rule:** Does the title explicitly name two or more characters as co-protagonists AND was it published as an independent series with different nuclei? → Case 1. Story spans multiple series as a publishing event? → Case 2. One character drives the narrative? → Case 3.

**Same nucleus** (Batman + Robin, both from the Batman nucleus) → always Case 3. Goes to the most prominent character's folder.

---

## Nuclei sem subpasta de personagem

Alguns núcleos têm séries direto na raiz, sem subpasta de personagem. Esses núcleos devem estar em `NUCLEI_SEM_PERSONAGEM` em `scripts/router.py`.

**Motivos comuns:**
- O anel/título passa de mão em mão entre runs editoriais (Lanternas)
- Equipe sem personagem principal fixo (Liga da Justiça, Titãs)
- Personagem solo que é o próprio núcleo (Lobo, Zatanna, Vigilante, etc.)

```
DC Comics/
  Lanternas/
    Lanterna Verde (1960)/
    Lanterna Verde Absoluto (2025-)/
  Liga da Justiça/
    A Saga da Liga da Justica - Fase 1 (2022-2023)/
    Justice League America (1987-)/
  Titãs/
    New Titans (1988)/
  Lobo/
    Lobo (2026-)/
```

`metadata.character` no JSON de pesquisa ainda deve ser preenchido com o personagem mais proeminente da obra — ele vai para `characters`, `tags`, `mainchar` e `series.json`. Só não cria subpasta no filesystem.

Para adicionar outro núcleo com esse comportamento, edite `NUCLEI_SEM_PERSONAGEM` em `scripts/router.py`.

## Routing table

| Condition | Destination |
|-----------|------------|
| `crossover: true` | `DC Comics/_crossovers/<Series> (<Year>…)/` |
| `metadata.nucleus: null`, `metadata.character: null`, `metadata.series` + `metadata.one_shot: false`, numbered filename (`#NNN` / `Volume N`) | `DC Comics/_crossovers/<Series> (<Year>…)/` |
| `metadata.nucleus: null`, `metadata.character: null` — anything else (no `metadata.series`, no number in the filename, or `metadata.one_shot: true`) | `DC Comics/_oneshots/` |
| `metadata.one_shot: true`, núcleo sem personagem | `DC Comics/<Nucleo>/_oneshots/` |
| `metadata.one_shot: true`, character has nucleus | `DC Comics/<Nucleus>/<Character>/_oneshots/` |
| `metadata.one_shot: true`, character has no nucleus | `DC Comics/<Character>/_oneshots/` |
| Regular series, núcleo sem personagem | `DC Comics/<Nucleo>/<Series> (<Year>…)/` |
| Regular series, character has nucleus | `DC Comics/<Nucleus>/<Character>/<Series> (<Year>…)/` |
| Regular series, character has no nucleus | `DC Comics/<Character>/<Series> (<Year>…)/` |

`<Year>…` = the year suffix resolved by `_series_folder_name` — see [Year suffix rules](#year-suffix-rules-_series_folder_name) above.


**Núcleos sem personagem (atuais):** Lanternas, Liga da Justiça, Titãs, Lobo, Caçador de Marte, Katar Hol, Vigilante, Slade Wilson, Vril Dox, Zatanna.

---

## Nuclei

Nuclei are discovered dynamically by `router.py` from disk (not hardcoded). Currently in the library:

**Com subpasta de personagem:**
- `Batman` — Bruce Wayne, Dick Grayson, Tim Drake, Barbara Gordon, Jean-Paul Valley, Selina Kyle
- `Superman` — Clark Kent, Kara Zor-El
- `Mulher Maravilha` — Diana Prince, Donna Troy
- `Flash` — Barry Allen

**Sem subpasta de personagem (NUCLEI_SEM_PERSONAGEM):**
- `Lanternas`
- `Liga da Justiça`
- `Titãs`
- `Lobo`
- `Caçador de Marte`
- `Katar Hol`
- `Vigilante`
- `Slade Wilson`
- `Vril Dox`
- `Zatanna`

**New nuclei are created automatically** when the research JSON specifies a nucleus not yet on disk. No user prompt required.

---

## Lanternas — picking the primary character

For Lanternas series that feature multiple Green Lanterns equally (e.g., *Eclipse Esmeralda*), pick the character with the most narrative focus as the folder owner. `metadata.character` must be exactly one name. Additional characters go in `characters` and `tags`.

---

## Series vs. one-shot

**Series:** multiple numbered issues or collected volumes under the same title.
Examples: `Batman (2025-)`, `Asa Noturna (1996-2009)`, `A Saga do Batman - Fase 1 (2021-2024)`

**One-shot:** standalone work not part of a numbered series.
Examples: `Batman - Ano Um`, `Batman - A Piada Mortal`

**Series with no owner** (`metadata.nucleus: null` and `metadata.character: null`, but numbered filename):
→ `DC Comics/_crossovers/<Series> (<Year>…)/` — see [Case 1](#case-1--co-protagonist-series-_crossovers).

**Multi-character event TPB** (collecting the full event, filename without an issue number): → `DC Comics/_oneshots/`
**Single issue of an event** belonging to a character's series: → that character's series folder, with `metadata.story_arc` set — **only when the event spans ≥2 series** (the value becomes a Komga reading list; single-series arcs leave it empty, see `docs/research-workflow.md` Step 7).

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

**Importante:** Nomes de CBZs não devem conter:
- Marcadores de grupo de scan: `(ZonaFantasma)`, `(HQsOnline)`, `(DarkseidClub)`, etc.
- Nomes abreviados: `LntnVrd - AmnhcrEsmrld` em vez de `Lanterna Verde - Amanhecer Esmeralda`
- Anos entre parênteses quando já estão no nome da série

Ao processar arquivos existentes com nomes inválidos, renomeie os CBZs para o padrão correto.

---

## series.json

Created automatically when a new series folder is created. **Never overwritten** if it already exists.

Formato Mylar (compatível com Komga):

```json
{
  "metadata": {
    "type": "comicSeries",
    "publisher": "DC Comics",
    "imprint": null,
    "name": "Batman",
    "comicid": null,
    "year": 2025,
    "volume": 2025,
    "booktype": "Print",
    "status": "Continuing",
    "description_text": "Sinopse da série...",
    "description_formatted": "Sinopse da série...",
    "total_issues": 11,
    "publication_run": "2025",
    "ComicImage": "",
    "collects": null
  },
  "character": "Bruce Wayne",
  "nucleus": "Batman"
}
```

**Campos importantes:**
- `total_issues`: total de edições **publicadas da série** (vinda do ComicVine), não a quantidade que o usuário tem. Ex: Batman (1940-2011) tem `total_issues: 715`, mesmo que o usuário tenha apenas 4 CBZs. A conversão grava `null` enquanto o total é desconhecido; `generate_series_json.sh --apply` preenche o campo a partir do manifesto.
- `status`: `"Continuing"` para séries em publicação, `"Ended"` para séries encerradas. Quando `Ended`, `year_end` deve indicar o ano da última edição (gera o sufixo `(YYYY-YYYY)`); se a série começou e terminou no mesmo ano, `year_end == volume` e a pasta fica `(YYYY)`.
- `publication_run`: reproduz o sufixo da pasta — `"2025"` para `(2025-)` e para `(YYYY)` de série encerrada, `"1990-2004"` para `(1990-2004)`. `process_cbz.py` grava ele junto do `series.json`.
- `character` e `nucleus`: campos internos do projeto, não usados pelo Komga.

For one-shot folders (`_oneshots/`), `series.json` is not created — the router
returns `new_series: false` there, because those folders are not series
folders. `_crossovers/` folders **do** get one: the router treats the first
file in a new crossover folder as a new series.

Use `./scripts/cli/generate_series_json.sh --audit` to find series folders that
are missing theirs.

### Corrigindo uma pasta retroativamente

Quando a pesquisa muda `year_end`, `status` ou `volume` de uma série que já
existe no disco, o nome da pasta e o `series.json` precisam ser corrigidos
juntos. Não faça isso na mão — use:

```bash
./scripts/cli/migrate_folders.sh --audit                          # o que está divergente
./scripts/cli/migrate_folders.sh --dry-run manifest.json          # planejar
./scripts/cli/migrate_folders.sh --apply   manifest.json          # executar
./scripts/cli/migrate_folders.sh --audit                          # precisa sair limpo
./scripts/cli/komga_scan.sh                                     # rescan
```

O formato do `manifest.json` está em `scripts/cli/README.md`. **Renomear custa
caro:** o progresso de leitura / marcadores do Komga daquela pasta se perde.

---

## Files to ignore in `input/`

The orchestrator skips files with these extensions when scanning for work:
- `.tmp` — incomplete downloads
- `.json` — already-processed metadata
- `.log` — log files
- Any file without an extension recognized as an archive (`.cbz`, `.cbr`, `.zip`, `.rar`, `.pdf`)

A `.zip` is not always a single raw: if **every** non-junk member is a convertible
raw (`.cbr/.cbz/.rar/.pdf/.zip`), it is a *zip-lote* — `extract_batch.sh`
(also run automatically at the head of `prepare_batch.sh`) extracts it into
`input/<stem>/` and deletes the zip after a verified extraction. A zip of images
is **not** expanded: it stays one raw that `process_cbz.py` opens at conversion.
Mixed zips (raws + images) are reported and left untouched for a human decision.
