# Audit — sessions 0–5

**Date:** 2026-10-24
**Tip audited:** `b8f510f`
**Scope:** the contract `docs/architecture/language-and-schema.md` and the commits that
implemented sessions 0–5 (`7c9e29d..b8f510f`).
**Status:** findings only. No fix has been applied, and no file in the user's library was
read or touched.

## Verdict

The refactor is structurally sound: the schema layer dual-reads Portuguese and writes
English, the cache/probe paths are backward compatible, stable vocabulary IDs exist, and
the suite passes (**243 tests**). The problems are not in the architecture — they are in
the details that the tests were written around.

Four defects are release-blocking for a public, language-agnostic tool:

1. **`langid` confidence is compared against the wrong scale.** Real scores are negative
   log-probabilities; the `0.80` threshold can never be met. Every real detection is
   flagged `needs_review`, and the suite hides it by mocking `0.94`.
2. **A failed detection is persisted as if it were a measurement.** `metadata.language`
   receives the library language with `source: "default"`, and nothing downstream tells
   the two apart.
3. **`LanguageISO` silently falls back to the library language**, so an unlabelled German
   edition can ship as `pt-br`.
4. **The public default is `pt-BR`.** A user who omits `LIBRARY_LANGUAGE` gets a Brazilian
   library with no error, which defeats the language-agnostic goal.

One design issue is larger than any of them and should be decided before session 6:
**the story-arc / era vocabulary is a closed list hardcoded in Python, duplicated in three
locale packs, and pasted in full into the researcher's skill.** It does not scale with the
library, and the prompt grows with it. See `03-locales-and-vocabulary.md` → **VOC-01**.

## How to read this audit

| File | Contents |
|---|---|
| [`01-language-detection.md`](01-language-detection.md) | `langid` scoring, `LanguageISO`, persisted guesses, skip markers, language maps |
| [`02-schema-and-contract.md`](02-schema-and-contract.md) | queue field names, locale fallback, `METADATA_MODE`, migration scope |
| [`03-locales-and-vocabulary.md`](03-locales-and-vocabulary.md) | **VOC-01 registry design**, `worlds_finest_children`, incomplete labels |
| [`04-messages-and-docs.md`](04-messages-and-docs.md) | Portuguese validator messages, `pesquisa.json` terminology, Portuguese docs |
| [`05-environment-and-pending.md`](05-environment-and-pending.md) | Tesseract packs, venv state, sessions 6–8, open decisions |
| [`06-raw-sweep-traceability.md`](06-raw-sweep-traceability.md) | How the earlier ~125-observation sweep maps to these curated issues |

Each issue has the same fields: severity, evidence (`file:line`), context, impact,
proposed fix and acceptance criteria. Severity means:

- **P0** — produces wrong metadata or breaks the public goal; fix before any real batch.
- **P1** — contract drift, wrong data in an edge case, or a design that blocks growth.
- **P2** — naming, documentation or test debt; safe to batch with a later session.

## Issue index

| ID | Severity | Area | Summary |
|---|---|---|---|
| LANG-01 | P0 | detection | `langid` returns negative log-probs; `MIN_SCORE = 0.80` is unreachable |
| LANG-02 | P0 | detection | `LanguageISO` falls back to `LIBRARY_LANGUAGE` when the edition language is unknown |
| LANG-03 | P0 | detection | A `source: "default"` guess is written to `metadata.language` and treated as fact |
| CFG-01 | P0 | config | `config.example.py` ships `pt-BR`; a missing value silently means `pt-BR` |
| CFG-02 | P2 | config | `SUPPORTED_LANGUAGES` is not validated; a string becomes a tuple of characters |
| VOC-01 | P1 | vocabulary | Closed event/era registry duplicated in Python, 3 packs and the skill prompt |
| LOC-01 | P1 | locales | `worlds_finest_children` is the Portuguese name in the `en-US` and `de-DE` packs |
| LOC-02 | P1 | locales | Packs ship 5 labels; the contract requires chapter markers and note prefixes |
| LOC-03 | P2 | locales | Portuguese strings are emitted in language-neutral notes |
| LOC-04 | P1 | locales | Vocabulary display falls back to `pt-BR` for every language |
| SCH-01 | P1 | schema | `download_queue` still emits `"erro"` instead of `"error"` |
| SCH-02 | P1 | schema | An unknown stored `metadata.language` silently falls back to the library language |
| SCH-03 | P1 | schema | `METADATA_MODE` is read but never applied |
| SCH-04 | P1 | schema | Publisher aliases validate but are never canonicalized before writing |
| MIG-01 | P1 | migration | `schema migrate` scans only `CACHE_RESEARCH`; the contract also names cover sidecars |
| MIG-02 | P2 | migration | The contract says migration was added in session 6; it was session 1 |
| LANG-04 | P1 | detection | Skip-page markers are hardcoded and only cover PT/EN |
| LANG-05 | P1 | detection | Tesseract/langid code maps are hardcoded; packs have no `langid` field |
| MSG-01 | P1 | messages | The validator still emits Portuguese errors |
| DOC-01 | P1 | docs | Skills and agents still say `pesquisa.json`; the artifact is `<slug>.json` |
| DOC-02 | P2 | docs | `README.md` and `docs/*` are still Portuguese (session 7) |
| DOC-03 | P2 | docs | Contract statements that no longer match the code (session number, migration scope, queue field, labels) |
| LANG-06 | P2 | tests | Detection tests only exercise positive, 0–1 `langid` scores |
| LANG-07 | P2 | detection | `_identify` returns the best *supported* language even when the global top is unsupported |

## What the audit verified as working

- **Schema dual-read / English-write.** Legacy Portuguese keys are accepted and
  normalized on read; new artifacts are written with English keys.
- **Backward-compatible paths.** `CACHE_PESQUISAS`/`CACHE_CAPAS` are still read, and the
  legacy queue file name still loads.
- **Stable IDs.** `story_arc_id` and `series_group_id` are validated as a pair with the
  display value.
- **Migration safety.** `schema migrate` is dry-run by default, backs up under
  `DATA_DIR/backups`, refuses a `CACHE_RESEARCH` inside `LIBRARY_DIR`, and is idempotent.
- **Probe cache.** Detection results are cached per raw-file slug and reused.
- **Low-confidence batch behaviour.** The batch continues and lists `needs_review` files
  at the end, as specified.
- **No library writes.** Nothing in the audited range renames, moves or rewrites an
  existing CBZ, folder, `ComicInfo.xml` or `series.json`.
- **Tests.** `pytest tests/ -q` → **243 passed**.

## Suggested order of work

1. **LANG-01** first, with a real-score test (LANG-06). Everything else in detection
   depends on the confidence value being meaningful.
2. **LANG-03 + LANG-02**, after decision **D2**: stop persisting a guess as fact and stop
   labelling an unknown edition with the library language.
3. **CFG-01**, after decision **D1**.
4. **VOC-01**, before session 6 (series names) and session 8 (DC taxonomy pack), because
   both consume the same registry.
5. The remaining P1 data/doc fixes (LOC-01, LOC-02, LOC-04, SCH-01..04, MIG-01, MSG-01, DOC-01).
6. Sessions 6–8.

## Decisions needed before fixes

| ID | Question | Recommendation |
|---|---|---|
| D1 | Should `LIBRARY_LANGUAGE` be required, or default to `en-US` for the public tool? | **Required, no silent default.** `config.example.py` ships `""` and the pipeline refuses to run with a clear message. The owner adds `LIBRARY_LANGUAGE = "pt-BR"` to the local `config.py` once (the agent cannot read or edit it). |
| D2 | When detection fails, should `metadata.language` / `LanguageISO` stay empty or fall back to `LIBRARY_LANGUAGE`? | **Stay empty and block conversion** until `--language` or a human decision. The current fallback writes a false label. |
| D3 | `queue_errors.json` or `error_queue.json`? | **`queue_errors.json`** — it is already in the code, the contract and the legacy alias. The earlier prompt's `error_queue.json` was a typo. |
| D4 | What are the `en-US` and `de-DE` canonical names for `worlds_finest_children`? | Needs a verified source before filling. Until then, keep one name and mark the other languages as aliases, not as translations. |
| D5 | `de-DE` label for `annual` (`Jahresband` vs `Annual`) and `pt-BR` label for `one_shot` (`Edição única` vs `One-shot`)? | Needs a publisher source (Panini Deutschland / Panini Brasil), not a guess. |
| D6 | Rename `ordem/` to `order/`? | **Keep deferred.** Reading order is out of scope and the directory is personal data. |
| D7 | Where should the vocabulary live (VOC-01)? | One tracked JSON per vocabulary, loaded by code; locale packs stop duplicating it. |
| D8 | Keep `[ERRO]`/`[AVISO]` or rename to `[ERROR]`/`[WARN]`? | Rename in one change that updates the `comic-download` skill and the orchestrator; until then they are a documented exception. |

## Environment note

The audit ran against a venv that was missing `langid` and `pytesseract`; they are present
in `requirements.txt` and were installed locally. `prepare` still cannot detect English or
German because the system Tesseract packs are not installed. Details in
[`05-environment-and-pending.md`](05-environment-and-pending.md).
