# 02 — Schema, config and contract

Files: `scripts/download_queue.py`, `scripts/research.py`, `scripts/config_compat.py`,
`config.example.py`, `scripts/schema.py`, `docs/architecture/language-and-schema.md`.

---

## CFG-01 — The public default is `pt-BR`, and a missing value is silent

**Severity:** P0 · **Status:** open · **Needs decision D1**

**Evidence**

- `config.example.py:21` — `LIBRARY_LANGUAGE    = "pt-BR"`.
- `scripts/config_compat.py:16` — `DEFAULT_LIBRARY_LANGUAGE = "pt-BR"`.
- `scripts/config_compat.py:59-66` — a missing `LIBRARY_LANGUAGE` prints one warning and
  returns `pt-BR`.
- `docs/architecture/language-and-schema.md:67` — "`LIBRARY_LANGUAGE` is required. A
  configuration that omits it is read as `pt-BR`".

**Context**

The project is becoming a public, language-agnostic tool, but its template and its fallback
both assume the author's Brazilian library. A user in Germany who copies
`config.example.py` and forgets the key gets a Portuguese catalogue with no error — only a
warning that scrolls past in a long `prepare` log.

**Impact**

- The first-run experience for every non-Portuguese user is silently wrong: labels, era
  names, publisher lists and validation messages come from the `pt-BR` pack.
- Combined with LANG-02, `LanguageISO` is written as `pt-br` for editions whose language
  was never detected.
- The warning is not actionable: it does not stop the run, and the value it chooses looks
  intentional in the config.

**Proposed fix**

1. `config.example.py` ships `LIBRARY_LANGUAGE = ""` with a comment: "required — set to
   your library language (`pt-BR`, `en-US`, `de-DE`)".
2. `config_compat.library_language()` raises a clear error when the key is missing or
   empty: `"LIBRARY_LANGUAGE is not set in config.py — set it to pt-BR, en-US or de-DE"`.
3. Remove `DEFAULT_LIBRARY_LANGUAGE` and the warning path.
4. Update contract line 67: required means required.
5. The owner's local `config.py` already has `pt-BR`; no library change.

**Acceptance criteria**

- Any command run with `LIBRARY_LANGUAGE` unset or empty exits non-zero with that message.
- `config.example.py` contains no concrete language value.
- A config with `LIBRARY_LANGUAGE = "pt-BR"` works exactly as today.
- Tests cover the missing/empty case and the three supported values.

---

## CFG-02 — `SUPPORTED_LANGUAGES` is not validated

**Severity:** P2 · **Status:** open

**Evidence**

- `scripts/config_compat.py:85-95` — `value = getattr(_cfg(), "SUPPORTED_LANGUAGES", ())`;
  `return tuple(value)`.
- `scripts/locales.py:34-36` — `supported_languages()` returns that tuple unchecked.
- Proof: `tuple("en-US,pt-BR")` → `('e', 'n', '-', 'U', 'S', ',', …)`.

**Context**

The example uses a tuple, but nothing rejects a string, a list with a typo, a duplicate,
or a tag with no pack. The first failure is a `LocaleError` deep in detection or validation,
after cover extraction.

**Impact**

- A string config silently produces a tuple of characters; detection requests Tesseract
  packs for `e`, `n`, etc.
- An unsupported tag fails late, with a message that does not name the config key.
- Duplicates make the same language appear twice in the accepted-name lists.

**Proposed fix**

1. Validate in `config_compat.supported_languages()`: must be a tuple/list of strings,
   non-empty, no duplicates, each canonical and backed by `locales/<tag>.json`.
2. Raise a `ValueError` naming the key and the offending value.
3. Keep the default only for a missing key (and see CFG-01 for the default policy).

**Acceptance criteria**

- `SUPPORTED_LANGUAGES = "en-US,pt-BR"` fails with a clear message.
- `("en-US", "xx-XX")` fails naming `xx-XX` and the missing pack.
- `("en-US", "pt-BR")` works.
- A test covers all three.

---

## SCH-01 — The queue record still emits `"erro"`

**Severity:** P1 · **Status:** open

**Evidence**

- `docs/architecture/language-and-schema.md:301` — `| erro | error | Error code string; ... |`
- `docs/architecture/language-and-schema.md:326` — "The queue record's `erro` field becomes
  `error` under the same dual-read rule."
- `scripts/download_queue.py:155` — `"erro": errs.get(name)`.
- `scripts/download_queue.py:170, 183, 190` — the same key is read internally.
- `scripts/download_queue.py:216` — the error object itself stores `motivo` and
  `tentativas`, which are not in the contract's mapping table at all.

**Context**

The queue snapshot is consumed by `download_queue.py`, `batch.py` and the CLI. Writers are
supposed to emit English; `erro` is the only record key that never moved. The nested error
object is Portuguese too, and the contract's "any key not listed is already English" rule
does not hold for it.

**Impact**

- Any external consumer reading the documented schema gets `KeyError` on `error`.
- The contract and the implementation disagree on the most-used diagnostic record.
- The nested `motivo`/`tentativas` fields are undocumented, so they cannot be migrated
  safely later.

**Proposed fix**

1. Emit `"error"` from `snapshot()`; keep reading `"erro"` as a legacy alias (the same
   dual-read rule as the research artifact).
2. Rename the nested fields in the same pass (`motivo` → `reason`, `tentativas` →
   `attempts`) and add them to the contract's table.
3. Update `batch.py` and the CLI consumers.

**Acceptance criteria**

- `snapshot()` returns `error`, `reason`, `attempts`.
- A legacy queue file with `erro`/`motivo`/`tentativas` still loads.
- `grep -n '"erro"' scripts/` returns nothing outside the compatibility reader.

---

## SCH-02 — An unknown stored language silently falls back to the library language

**Severity:** P1 · **Status:** open

**Evidence**

- `scripts/research.py:965-980` — `_locale_for()`:

  ```python
  stored = _s(meta, "language")
  if stored:
      try:
          return locales.load_locale(stored)
      except locales.LocaleError:
          pass
  return locales.load_locale(config_compat.library_language())
  ```

- `docs/architecture/language-and-schema.md:399` — an unsupported language is "an error,
  never a silent downgrade".

**Context**

An explicit `--language` is validated and raises; a *stored* `metadata.language` is not.
A typo (`pt_br`, `de`, `en`) validates the artifact against the Portuguese pack, which is
the opposite of the contract's rule and of the "never guess a region" rule in section 2.

**Impact**

- A typo in `metadata.language` changes which publisher list, labels and GTIN rules apply,
  with no error.
- The artifact can pass validation while its language field is invalid.
- Debugging is hard because the locale pack used is not the one written in the file.

**Proposed fix**

1. Remove the `except LocaleError: pass`; let the error propagate as a validation error:
   `"metadata.language 'pt_br' is not supported; use pt-BR, en-US or de-DE"`.
2. Only fall back to `LIBRARY_LANGUAGE` when `metadata.language` is **empty**.
3. Add the invalid-stored-language case to the test matrix.

**Acceptance criteria**

- An artifact with `metadata.language: "pt_br"` fails validation with that message.
- An artifact with an empty `metadata.language` validates against the library pack.
- A test covers both paths.

---

## SCH-03 — `METADATA_MODE` is read but never applied

**Severity:** P1 · **Status:** open · **Needs decision D2**

**Evidence**

- `scripts/config_compat.py:69-78` — `metadata_mode()` exists.
- `grep -rn "metadata_mode\|METADATA_MODE" scripts/` — only `config_compat.py`; no
  consumer.
- `docs/architecture/language-and-schema.md:70-76` — the mode defines which language the
  free-text fields (`Title`, `Summary`, `Characters`, `Tags`, `MainCharacterOrTeam`) use.

**Context**

The config key and its documentation were added in session 1, but no code path reads it.
The researcher is told (skill, line 56) to write the title in "the metadata language
(`LIBRARY_LANGUAGE`, or `metadata.language` when `METADATA_MODE=edition`)" — a rule the
validator and converter do not enforce.

**Impact**

- Setting `METADATA_MODE = "edition"` has no effect: a mixed-language library cannot be
  produced as documented.
- The contract describes behaviour that does not exist, which is worse than not offering
  the mode.
- The researcher may follow the skill and write edition-language text that validation
  never checks.

**Proposed fix**

1. Either implement the mode in validation and conversion (title/summary/tags checked
   against the selected language), or remove the key and the contract section until it is
   implemented.
2. Recommended: implement it, because the per-edition language fields already exist; the
   missing piece is one `expected_language()` helper used by `_validate` and
   `generate_comicinfo`.
3. `library` stays the default and the current behaviour.

**Acceptance criteria**

- In `library` mode, an English title in a `pt-BR` library is flagged.
- In `edition` mode, the same title passes when `metadata.language` is `en-US`.
- `StoryArc`/`SeriesGroup` stay in `LIBRARY_LANGUAGE` in both modes.
- A test asserts the mode changes the expected language.

---

## SCH-04 — Publisher aliases validate but are never canonicalized

**Severity:** P1 · **Status:** open

**Evidence**

- `scripts/research.py:1137-1140` — `_validate` calls `locales.known_publisher(publisher,
  lang)`, which accepts aliases.
- `scripts/locales.py:124-133` — `canonical_publisher()` maps an alias to the canonical
  name; **no caller in `scripts/`**.
- `scripts/process_cbz.py:196-204` — `FIELD_MAP` writes `meta.get("publisher")` verbatim.
- Proof: `known_publisher("Panini", "pt-BR") is True`;
  `canonical_publisher("Panini", "pt-BR") == "Panini Comics"`.

**Context**

The skill says "Accepted aliases (`Panini`, `Abril`, `DC`, …) resolve to the canonical
value", and the contract says `Publisher` is a canonical enum. Validation only checks
membership; it never rewrites. A hand-written or legacy artifact with
`publisher: "Panini"` passes and is written as-is.

**Impact**

- `ComicInfo.xml` `Publisher` and `series.json` get the alias, so Komga groups the same
  publisher under two names.
- The cross-file consistency check compares raw strings, so two artifacts for the same
  publisher can be flagged as divergent.
- A later canonicalization would rewrite metadata, which the contract forbids.

**Proposed fix**

1. Canonicalize on read: `load_research()` (or a `normalize_publisher` step) maps the value
   with `locales.canonical_publisher(value, lang)`.
2. Or reject non-canonical aliases in `_validate` with "use 'Panini Comics'".
3. Recommended: normalize on read (the alias is useful input), and keep the canonical value
   in the artifact and the CBZ.
4. Add a test per pack alias.

**Acceptance criteria**

- `publisher: "Panini"` becomes `"Panini Comics"` in the research artifact,
  `ComicInfo.xml` and `series.json`.
- `publisher: "Abril"` becomes `"Editora Abril"`.
- No alias is written to a CBZ.
- A test covers every alias in every pack.

---

## MIG-01 — `schema migrate` scans only `CACHE_RESEARCH`

**Severity:** P1 · **Status:** open

**Evidence**

- `scripts/research.py:1397-1420` — `cmd_migrate()` sets `root = cache_research()` and
  iterates `_research_files(root)`.
- `docs/architecture/language-and-schema.md:359-369` — the migration is described as
  covering the cache JSONs, including cover sidecars.

**Context**

Cover sidecars (`CACHE_COVERS/<slug>.meta.json`) were renamed in the same contract
(`capas` → `covers`) and their keys are part of the same schema, but the migration command
never visits them. A user who runs `schema migrate` believes the cache is consistent and
still has Portuguese keys in the cover sidecars.

**Impact**

- Partial migration presented as complete.
- The backup directory is created only for research files, so a later manual cover fix has
  no safety net.
- The acceptance criterion "one command migrates the cache" is false.

**Proposed fix**

1. Extend `cmd_migrate` to walk both `CACHE_RESEARCH` and `CACHE_COVERS`, applying the
   cover key map (or explicitly documenting that cover sidecars are out of scope and
   removing them from the contract).
2. Keep the dry-run default, the backup directory and the idempotence guarantee for both.
3. Report per-root counts in the summary.

**Acceptance criteria**

- `schema migrate --apply` rewrites a legacy cover sidecar and backs it up.
- A second run reports zero changes for both roots.
- A `CACHE_COVERS` inside `LIBRARY_DIR` is refused like `CACHE_RESEARCH`.

---

## MIG-02 — The contract misdates the migration command

**Severity:** P2 · **Status:** open

**Evidence**

- `docs/architecture/language-and-schema.md:359` — "a dedicated migration command, added in
  session 6".
- `git log` — `37f6fa1 feat(research): add a migrate command for legacy key JSONs` is in
  session 1.

**Context**

The contract is the source of truth for the sessions; a wrong session number sends a
future reader looking for work that is already done.

**Impact**

- Low, but it erodes trust in the contract's status claims.
- Session 6 planning may duplicate the migration work.

**Proposed fix**

Change "added in session 6" to "added in session 1", or drop the session number and keep
the behaviour description.

**Acceptance criteria**

- The contract names the correct session (or no session).
- A short "implemented in" column is added to the contract's status table if the numbering
  is kept.

---

## D3 — Queue file name

**Severity:** decision · **Status:** open

The code and the contract use `queue_errors.json`; an earlier implementation prompt said
`error_queue.json`. `download_queue.py:42` already writes `queue_errors.json` and reads
`fila_erros.json` as the legacy alias.

**Recommendation:** keep `queue_errors.json` (matches the contract, the code and the
`queue` namespace). Record the decision in the contract so the prompt's spelling is not
reintroduced later.
