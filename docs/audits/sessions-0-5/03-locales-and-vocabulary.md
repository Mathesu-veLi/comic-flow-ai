# 03 — Locales and vocabulary

> The paths below are the state at audit time. Session 8 moved the data to
> `data/taxonomy/dc/`, which now also owns the imprints, the tag-deny extras and
> the nuclei without a character; the historical evidence is otherwise unchanged.

Files: `scripts/constants.py`, `locales/*.json`, `scripts/locales.py`,
`.opencode/skills/issue-research/SKILL.md`, `.opencode/agents/issue-researcher.md`,
`docs/research-workflow.md`.

This is the part of the system that grows with the library. Everything else is bounded by
the number of languages and fields; the event/era vocabulary is bounded only by DC's
publication history.

---

## VOC-01 — The vocabulary is a closed list duplicated in Python, three packs and the prompt

**Severity:** P1 (highest design priority) · **Status:** fixed · **Decision D7 revised**

**Resolution.** D7 was revised after the first proposal was rejected: a manually
maintained JSON master list does not scale to hundreds of arcs. Eras stay closed
(`data/vocabulary/series_groups.json`); story arcs are open
(`data/vocabulary/story_arc_aliases.json` is only an optional alias overlay). A
research artifact introduces a new arc with a published name, a slug and
`metadata.story_arc_source`; `DATA_DIR/vocabulary/story_arcs.index.json` is derived
from artifacts and the library and is never edited by hand. `scripts/vocabulary.py`
and `scripts/cli/vocabulary.sh` implement `lookup`, `eras`, `index`, `add` and
`check`. Locale packs no longer carry `story_arcs`/`series_groups` (the era map is
derived by `locales.load_locale()`), and the skill/agents contain no enumerated
vocabulary.

### Evidence

**One registry in Python, with names and aliases per language:**

- `scripts/constants.py:151` — `STORYARC_EVENTS`: **25** events, each with
  `names: {pt-BR, en-US, de-DE}` and `aliases`.
- `scripts/constants.py:51` — `SERIESGROUP_REGISTRY`: **9** eras.
- `scripts/constants.py:448` — `EVENT_TAG_DENY`: a hand-written copy of every event name
  and alias (**99** entries).
- `scripts/constants.py:463` — `SERIESGROUP_TAG_DENY` / `SERIESGROUP_TAG_DENY_SET`: the
  same duplication for eras (**57** variants).
- `scripts/constants.py:129-137, 367-381` — `*_IDS`, `*_NAMES`, `*_ALIASES_BY_ID` derived
  again at import.
- `scripts/constants.py:421-431` — `STORYARC_CANONICAL` / `STORYARC_ALIASES` are built and
  **never used** (dead code that still has to be maintained).
- `scripts/constants.py:139` — `VALID_SERIES_GROUPS` is built from the `pt-BR` names only
  and is also **never used**.

**The same IDs duplicated in every locale pack:**

- `locales/pt-br.json:56`, `locales/en-us.json:56`, `locales/de-de.json:55` —
  `story_arcs` repeats all 25 IDs with a single display string per language.
- `locales/*.json` — `series_groups` repeats the 9 eras.
- Validation does **not** read these maps: `research.py:1153` and `:1201` pass
  `STORYARC_NAMES` / `SERIESGROUP_NAMES` from `constants.py`. In fact no Python code reads
  them at all (`locales.py` has no accessor), so the pack copies are dead data that only
  the skill tells the model to use.

**The full list pasted into the researcher's context:**

- `.opencode/skills/issue-research/SKILL.md:84` — all 25 events, inline, as
  `` `Hora Zero` (`zero_hour`) · … ``.
- `.opencode/skills/issue-research/SKILL.md:92-104` — the 9-era table with pt-BR/en-US/de-DE
  columns.
- `.opencode/skills/issue-research/SKILL.md:68-74` — the tag deny-list, which repeats the
  registry plus extra event names, every era alias, and the matching rules.
- `.opencode/agents/issue-researcher.md:37` and `docs/research-workflow.md:205` repeat the
  same deny-list in prose.

**Measured prompt cost**

```
whole skill:                  20,549 chars  ≈ 5,137 tokens
vocabulary block (lines 66-104): 6,953 chars  ≈ 1,738 tokens   → 34% of the skill
```

That block is loaded for **every issue**, before the model sees the issue.

### Context

The design assumes the vocabulary is small and stable. Neither is true:

- DC has published far more than 25 crossovers. Every new event that the library reaches
  requires editing `constants.py` (names + aliases), three locale packs, the skill, the
  agent and the workflow doc — six or more files for one string, plus a code change and a
  test run.
- The list is **closed by construction**: `story_arc` may only be one of the 25 IDs, so an
  event that is not registered must be dropped to `""`. As the library grows, the correct
  answer is increasingly "not registered", which is indistinguishable from "not an event".
- The prompt grows linearly with the registry. At 100 events the vocabulary block alone
  would be ~7k tokens, and the model has to scan all of it for every issue. That is the
  classic setup for wrong matches and invented IDs — the model is asked to do a lookup over
  a long closed list instead of querying the data.
- The duplication already produced a real bug: `worlds_finest_children` is Portuguese in
  the `en-US` and `de-DE` packs (LOC-01), because the two sources drifted.

### Impact

- **Maintenance:** adding an event is a multi-file code change, not a data edit.
- **Quality:** a 1.7k-token closed list in the prompt competes with the actual issue data;
  the deny-list rules are easy to apply inconsistently.
- **Correctness:** two sources of truth disagree today; validation and the skill read
  different ones.
- **Growth:** the cost is paid on every issue, forever, and increases with the library.

### Proposed fix

> Superseded by the revised D7 resolution at the top. The original proposal kept story
> arcs in a closed tracked list; the accepted design keeps only an optional alias overlay
> and derives the index from artifacts and the library.

**1. One tracked data file per vocabulary — no Python edit to add an entry.**

```
data/vocabulary/story_arcs.json
data/vocabulary/series_groups.json
```

```json
{
  "zero_hour": {
    "kind": "event",
    "names": {"pt-BR": "Hora Zero", "en-US": "Zero Hour", "de-DE": "Zero Hour"},
    "aliases": ["zero hour", "hora zero", "evento dc: hora zero"],
    "first_year": 1994
  }
}
```

`scripts/constants.py` (or a new `scripts/vocabulary.py`) loads the file and derives
`STORYARC_IDS`, `STORYARC_NAMES`, `STORYARC_ALIASES_BY_ID`, `EVENT_TAG_DENY`,
`SERIESGROUP_TAG_DENY_SET` and the per-language display maps. Delete the dead
`STORYARC_CANONICAL`, `STORYARC_ALIASES` and `VALID_SERIES_GROUPS`.

**2. Stop duplicating the registry in the locale packs.**

A pack keeps only what is language-specific and not already in the vocabulary file: labels,
publishers, GTIN rules, skip markers, research sources. `story_arcs` / `series_groups` are
removed from the packs (or generated from the vocabulary file at load time), so there is
exactly one place to edit.

**3. Replace the inlined list with a query.**

```
./scripts/cli/vocabulary.sh lookup "Hora Zero"
→ {"id": "zero_hour", "kind": "event", "names": {...}, "aliases": [...]}

./scripts/cli/vocabulary.sh lookup "not an event"
→ exit 1, no match
```

The researcher runs it only when it has a candidate name. The prompt then contains the
*procedure*, not the data:

> `story_arc` is only a registered multi-series event. If you have a candidate, run
> `vocabulary.sh lookup "<name>"`. No match → leave it empty and record the name in
> `notes`. Never invent an ID.

The validator remains the second net: it already rejects an unknown ID and prints the
accepted IDs. It can be improved to print the closest match (`did you mean 'zero_hour'?`).

**4. Derive the deny-lists instead of writing them.**

`EVENT_TAG_DENY` and `SERIESGROUP_TAG_DENY_SET` are computed from the vocabulary file. The
skill keeps one sentence ("an event or era name is never a tag — the validator rejects it")
and no name list.

**5. Extensibility and validation.**

- Adding an event = editing one JSON (or `vocabulary.sh add --id … --name pt-BR=…`).
- A test asserts every entry has a name for every supported language, or an explicit
  `null` with an alias fallback.
- `worlds_finest_children` becomes a single entry with one verified name and the other
  languages as aliases (LOC-01).

### Acceptance criteria

- Adding a new event touches exactly **one** tracked data file; `pytest` validates it.
- `grep -rn "zero_hour" .opencode/` returns nothing — the skill and agents contain no
  enumerated list.
- `grep -rn "zero_hour" docs/` returns only the vocabulary file and its documentation.
- `vocabulary.sh lookup "Hora Zero"` returns `zero_hour`; an unknown name exits non-zero
  with no ID.
- Validation rejects an unregistered event with a "did you mean" hint.
- `locales/*.json` no longer contain `story_arcs` / `series_groups` (or they are generated
  from the vocabulary file).
- The skill's token count drops by roughly the 1.7k vocabulary block.
- `worlds_finest_children` resolves to the same name from every consumer.

---

## LOC-01 — `worlds_finest_children` is Portuguese in the English and German packs

**Severity:** P1 · **Status:** fixed (D4) · the packs no longer carry story-arc names;
the single entry lives in `data/vocabulary/story_arc_aliases.json`

**Evidence**

- `locales/en-us.json:56` — `"worlds_finest_children": "Os Melhores Filhos do Mundo"`.
- `locales/de-de.json:55` — the same Portuguese value.
- `scripts/constants.py:353-356` — the registry has only `{"pt-BR": "Os Melhores Filhos do
  Mundo"}` and no aliases.
- `.opencode/skills/issue-research/SKILL.md:84` — the skill admits it: "`worlds_finest_children`
  keeps the pt-BR name because no localized name is verified".

**Context**

The pack is the per-language display map; an `en-US` pack returning a Portuguese name means
an English library writes a Portuguese `StoryArc` value. The skill's note documents the
symptom instead of fixing it.

**Impact**

- An English or German library gets a Portuguese join key, splitting the Komga reading
  list from the Portuguese library.
- `story_arc_name()` falls back to `pt-BR` for any missing language, so the error is
  invisible in code review.
- It is the visible symptom of the two-sources-of-truth problem in VOC-01.

**Proposed fix**

1. Find the verified English and German published names (the PT name is *Os Melhores
   Filhos do Mundo*; do not guess or machine-translate), or
2. keep **one** canonical name for all languages and list the others as aliases, explicitly
   marked as "no localized name verified" in `notes` — never a machine translation.
3. Under VOC-01 this becomes one entry in one file.

**Acceptance criteria**

- The `en-US` pack never returns a Portuguese string.
- A test asserts every `story_arc` value in every pack is either the entry's name for that
  language or absent (not a fallback to another language).
- The skill no longer needs the "keeps the pt-BR name" caveat.

---

## LOC-02 — Packs ship 5 labels; the contract requires more

**Severity:** P1 · **Status:** fixed

**Evidence**

- `locales/en-us.json:4-9`, `pt-br.json:4-9`, `de-de.json:4-9` — only `annual`, `one_shot`,
  `collected_prefix`, `collected_unconfirmed`, `unknown_language`.
- `docs/architecture/language-and-schema.md:387` — the pack must carry chapter markers
  (`chapter_part`, `chapter`), the collected marker (`collects`) and the note prefixes
  (`title_original`, `title_english_kept`, `collected_unconfirmed`).

**Context**

The skill tells the researcher to write `Parte 1` / `Part 1` / `Teil 1`, `Capítulo Um`,
`Título original:` / `Original title:` / `Originaltitel:` and the collected line — all
hardcoded in prose. The pack cannot be the single source while these strings live in the
skill.

**Impact**

- A new language cannot be added without editing the skill and the validator.
- The labels that validation checks (`collected_prefix`) and the labels the researcher
  writes (`title_original`) come from different places.
- The contract's "pack is the data a language needs" claim is false.

**Proposed fix**

1. Add the missing keys to all three packs, using the exact strings already used in the
   skill and validator.
2. Read them through `locales.label(language, key)` everywhere (validator, summary check,
   notes prefixes).
3. Remove the hardcoded prose strings from the skill; keep one example per key.

**Acceptance criteria**

- `locales.label("de-DE", "chapter_part") == "Teil"`.
- Adding a label to a pack changes validation without a code edit.
- A test asserts every pack has the full key set.

---

## LOC-03 — Portuguese values remain in the English/German research rules

**Severity:** P2 · **Status:** fixed

**Evidence**

- `docs/research-workflow.md:203` — "Use consistent Portuguese accentuation".
- `.opencode/skills/issue-research/SKILL.md:52` — `Capa não inspecionada: modelo sem visão`
  is written to `notes` regardless of the metadata language.
- `.opencode/skills/issue-research/SKILL.md:62` — collected-line examples are correct per
  language, but the fallback note is Portuguese.

**Context**

Some of these are *data* examples (fine), but the ones the pipeline **emits** must follow
the metadata language. The scan note and the "no vision" note are emitted strings, not
examples.

**Impact**

- An English library gets Portuguese notes.
- The same class of bug as LOC-01: a language-specific string in a language-neutral path.

**Proposed fix**

Move the emitted strings into the locale packs (LOC-02) and reference the key from the
skill. Leave the examples in Portuguese only where they illustrate pt-BR data.

**Acceptance criteria**

- No emitted note is hardcoded in Portuguese.
- `grep -n "Capa não inspecionada" .opencode/` returns nothing.

---

## LOC-04 — Vocabulary display falls back to `pt-BR` for every language

**Severity:** P1 · **Status:** fixed (display fallback is requested language → library
language → `en-US` → stable ID)

**Evidence**

- `scripts/research.py:1012-1014` —
  `return entry.get(language) or entry.get("pt-BR") or entry_id`.
- `scripts/constants.py:383-387` — `story_arc_name()` has the same `or names.get("pt-BR")`
  fallback.
- `scripts/constants.py:353-356` — `worlds_finest_children` has only a `pt-BR` name, so the
  fallback is reached for every other language.

**Context**

The fallback order is "requested language → Portuguese → stable ID". Portuguese is
hardcoded as the universal second language, which is exactly the assumption the project is
removing. For a German library validating an English edition, a missing German name is
reported as the Portuguese value.

**Impact**

- The validator tells a German user to write a Portuguese `StoryArc`/`SeriesGroup` value.
- A German library can receive a Portuguese join key, splitting Komga lists.
- It hides missing translations instead of flagging them as data gaps.

**Proposed fix**

1. Fallback order: requested language → `LIBRARY_LANGUAGE` → the original published
   language (`en-US`) → stable ID.
2. If the library language has no name for an entry, that is a data error: report it when
   loading the vocabulary (VOC-01) instead of silently falling back.
3. Remove the `pt-BR` fallback from `story_arc_name()` and `_vocabulary_errors.display()`.

**Acceptance criteria**

- `display("worlds_finest_children", "de-DE")` never returns the Portuguese name.
- A missing library-language name fails the vocabulary completeness test.
- A test asserts the fallback order.
