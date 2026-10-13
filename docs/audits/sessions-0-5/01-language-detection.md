# 01 — Language detection

Files: `scripts/detect_language.py`, `scripts/process_cbz.py`, `scripts/batch.py`,
`scripts/research.py`, `tests/test_detect_language.py`.

---

## LANG-01 — `langid` confidence is compared against the wrong scale

**Severity:** P0 · **Status:** open

**Evidence**

- `scripts/detect_language.py:38` — `MIN_SCORE = 0.80`.
- `scripts/detect_language.py:184-191` — `_identify()` returns `float(score)` straight from
  `langid.rank()`.
- `scripts/detect_language.py:268-270` — `confidence = mean(scores)` and
  `accepted = ... and confidence >= MIN_SCORE`.
- `tests/test_detect_language.py:59-68` — the fake `langid.rank()` returns scores like
  `0.94`, so the threshold is never exercised against a real value.

**Context**

`langid.rank()` and `langid.classify()` return **negative log-probabilities over the whole
text**, not a 0–1 confidence. Measured in this environment:

```
en  classify=('en', -179.13991689682007)
pt  classify=('pt', -258.3375382423401)
de  classify=('de', -432.01773262023926)
```

The mean of those values is always far below `0.80`, so `accepted` is always `False` and
every real file is flagged `needs_review`. The suite passes only because the mock feeds
positive scores that the library never produces.

**Impact**

- Every real batch lists every file under low confidence, which trains the owner to ignore
  the list.
- The `language` field is still filled with the best guess, so the pipeline *looks* like it
  works while the confidence signal is meaningless.
- Any future logic that trusts `confidence` (auto-accept, threshold tuning, vision
  fallback) is built on a value with no relation to reality.

**Proposed fix**

1. Restrict the candidate set with `langid.set_languages([...])` to the supported ISO codes
   before ranking, so the runner-up is a supported language rather than `la` or `gl`.
2. Define `confidence` as a **margin**, not an absolute score:

   ```
   confidence = 1 / (1 + exp(second_best_supported - best_supported))
   ```

   This is scale-free, always in `(0.5, 1.0]`, and close to `1.0` when the winner is far
   ahead (the measured `en` vs `pt` gap gives ≈ `1.0`).
3. Keep `MIN_SCORE = 0.80` as a **margin** threshold and document the change in
   `docs/architecture/language-and-schema.md` section 3 (the table currently says "score
   below 0.80" without defining the scale).
4. When only one language is configured, the margin is undefined: fall back to a
   per-token floor (`best / token_count`) or accept unconditionally with a warning.

**Acceptance criteria**

- A test using the **real** `langid` (no mock) on the three sample paragraphs returns
  `en-US`, `pt-BR`, `de-DE` with `confidence >= 0.80` and `needs_review is False`.
- A test with two close supported candidates returns `confidence < 0.80`.
- `MIN_SCORE` is described as a margin in the contract and in the module docstring.
- No test feeds a positive `langid` score again (see LANG-06).

---

## LANG-02 — `LanguageISO` falls back to the library language

**Severity:** P0 · **Status:** open · **Needs decision D2**

**Evidence**

- `scripts/process_cbz.py:207-209`:

  ```python
  language = str(meta.get("language") or config_compat.library_language()).strip()
  if language:
      ET.SubElement(root, "LanguageISO").text = language.lower()
  ```

- `docs/architecture/language-and-schema.md:65` — "When the edition language is unknown,
  both fall back to `LIBRARY_LANGUAGE`."
- `docs/architecture/language-and-schema.md:134` — detection failure also falls back to
  `LIBRARY_LANGUAGE`.

**Context**

The fallback is deliberate in the contract, but it is the wrong rule for a public tool.
`LanguageISO` describes the **content of the edition**; the library language describes the
**cataloguing language**. A German edition whose detection failed is written as `pt-br`,
and Komga or any other reader will classify it as Portuguese.

**Impact**

- Wrong metadata is written into `ComicInfo.xml` — the one field a reader trusts to filter
  by language.
- The error is silent: no warning, no low-confidence marker in the CBZ.
- It contradicts the stated goal ("metadata whose language is explicit and reproducible").

**Proposed fix**

1. Emit `LanguageISO` **only** from `metadata.language`.
2. If `metadata.language` is empty, omit the element and make conversion fail with a
   message naming the file and pointing at `set-language` / `--language`.
3. Update contract lines 65 and 134: unknown edition language means **empty**, not the
   library language. `EDITION_LANGUAGE` may still default to `LIBRARY_LANGUAGE` for
   *display* decisions, but never for `LanguageISO`.

**Acceptance criteria**

- `generate_comicinfo({"language": ""})` emits no `LanguageISO`.
- `convert` on an artifact with an empty `metadata.language` exits non-zero and names the
  file; it never writes `pt-br` by default.
- A test asserts `LanguageISO` equals `metadata.language.lower()` for all three supported
  languages and is absent when the field is empty.

---

## LANG-03 — A failed detection is persisted as if it were a measurement

**Severity:** P0 · **Status:** open · **Needs decision D2**

**Evidence**

- `scripts/detect_language.py:195-203` — `_default_outcome()` returns
  `language = config_compat.library_language()`, `source = "default"`, `confidence = 0.0`.
- `scripts/batch.py:487-496` — the batch writes that result to the probe **and** to the
  research JSON.
- `scripts/research.py:145-150` — `apply_language_result()` copies `language` verbatim.
- `scripts/research.py:171` — `apply_probe_to_json()` refuses to overwrite a file that
  already has `metadata.language`; a default guess therefore becomes permanent.
- `.opencode/skills/issue-research/SKILL.md:43` — the researcher is told to copy the
  language block "verbatim" from the packet.

**Context**

`source: "default"` is recorded, but nothing downstream reads it. Once the guess lands in
`metadata.language`, it is indistinguishable from an OCR result: validation picks that
locale pack, `LanguageISO` uses it, and the researcher copies it without question.

**Impact**

- A file with no usable text (cover-only scan, image-only pages) is silently labelled with
  the library language and never revisited.
- The low-confidence list is the only signal, and LANG-01 makes that list meaningless.
- Combined with LANG-02, the wrong guess reaches `ComicInfo.xml`.

**Proposed fix**

1. Persist `metadata.language` **only** when `source == "tesseract"` and
   `needs_review is False`.
2. Otherwise persist `language: ""`, plus `language_confidence`, `language_pages` and
   `language_source: "default"` (or `"tesseract"` for a low-confidence guess) so the
   history is kept without asserting a fact.
3. Validation: if `metadata.language` is empty, fail with
   `"edition language unknown — run `set-language --language <tag>` or pass --language"`.
4. `set-language` remains the explicit, auditable way to fill it.

**Acceptance criteria**

- A file with no usable text produces `metadata.language == ""`,
  `language_source == "default"`, and a validation error that names the fix.
- `apply_probe_to_json` never writes a `source: "default"` value into `language`.
- A test covers the no-text path end to end (detect → probe → JSON → validate).

---

## LANG-04 — Skip-page markers are hardcoded and only cover PT/EN

**Severity:** P1 · **Status:** fixed

**Evidence**

- `scripts/detect_language.py:39-43`:

  ```python
  DEFAULT_SKIP_MARKERS = (
      "expediente", "publicidade", "anúncio", "anuncio", "advertisement",
      "credits", "scan",
  )
  ```

- `docs/architecture/language-and-schema.md:392` already lists "Skip-page markers" as a
  locale-pack component.
- `locales/de-de.json:69` has a `skip_page_markers` array that detection never reads.

**Context**

The packs already carry per-language markers, but `_usable_text()` defaults to the
hardcoded tuple. German (`Impressum`, `Werbung`, `Anzeige`), Spanish, Italian and any
future language are not covered, so their credits/ads are sampled as story text.

**Impact**

- Detection samples contaminated text; with LANG-01 fixed, a wrong page can flip the
  result.
- Adding a language still requires a Python edit, contradicting the pack contract.

**Proposed fix**

1. Remove `DEFAULT_SKIP_MARKERS` from Python.
2. `locales.py` exposes `skip_markers(language)`; detection unions the markers of every
   supported pack plus a language-neutral fallback (`advertisement`, `scan`).
3. Pass the union into `_usable_text()`.

**Acceptance criteria**

- Adding `"Impressum"` to `locales/de-de.json` changes detection without a code edit.
- A test asserts the German markers are applied when `de-DE` is supported.
- No marker list remains in `detect_language.py`.

---

## LANG-05 — Tesseract and `langid` code maps are hardcoded

**Severity:** P1 · **Status:** fixed

**Evidence**

- `scripts/detect_language.py:33-34`:

  ```python
  TESSERACT_CODES = {"en-US": "eng", "pt-BR": "por", "de-DE": "deu"}
  LANGID_TO_BCP47 = {"en": "en-US", "pt": "pt-BR", "de": "de-DE"}
  ```

- `locales/*.json:3` already carry `"tesseract": "eng" | "por" | "deu"`, but no `langid`
  field.

**Context**

The pack is supposed to be "the data a language needs in order to be supported"
(contract section 7). Two of the three maps live in code instead, and the third
(`langid`) is missing from the pack entirely.

**Impact**

- Adding a language requires editing `detect_language.py` in two places.
- A pack can pass validation while detection silently ignores it.
- The contract's "adding a language = add a pack" claim is false.

**Proposed fix**

1. Add `"langid": "en" | "pt" | "de"` to each pack.
2. `locales.py` exposes `tesseract_code(language)` and `langid_code(language)`.
3. `detect_language.py` builds both maps from the packs at call time; delete the constants.
4. Startup validation rejects a pack missing either field.

**Acceptance criteria**

- A new pack with `tesseract` and `langid` is detected without touching Python.
- `SUPPORTED_LANGUAGES` validation fails with a clear message when a pack lacks either.
- `grep TESSERACT_CODES scripts/` returns nothing.

---

## LANG-06 — Detection tests only exercise positive scores

**Severity:** P2 · **Status:** open (fixed together with LANG-01)

**Evidence**

- `tests/test_detect_language.py:59-68` — the fake `rank()` returns `(code, 0.94)`.
- Lines `86, 105, 113, 125, 138, 151, 211` all use `0.60–0.95`.

**Context**

The mocks are useful for control flow, but they encode an assumption the library
contradicts. That is why LANG-01 shipped green.

**Impact**

- The suite cannot catch a regression in the confidence scale.
- Future contributors will copy the positive-score pattern.

**Proposed fix**

1. Keep the fake for branch tests, but feed realistic negative log-probs (e.g.
   `-179.14`, `-258.34`) and assert the normalized margin.
2. Add one unmocked test guarded by `pytest.importorskip("langid")`.
3. Add a comment in the fake explaining the sign and the scale.

**Acceptance criteria**

- At least one test runs the real `langid` and passes.
- The fake scores are negative and documented.
- Reverting the LANG-01 fix makes at least one test fail.

---

## LANG-07 — `_identify` returns the best supported language even when the global top is unsupported

**Severity:** P2 · **Status:** open

**Evidence**

- `scripts/detect_language.py:183-191` — the loop iterates `langid.rank(text)` and returns
  the first entry whose code is in `candidates`; the global top is ignored.

**Context**

`langid` ranks all 97 languages. For a Dutch or French page the top is `nl`/`fr`; the loop
skips it and returns the best *supported* language (often German or English) with a poor
score. With the LANG-01 margin fix, the margin among supported candidates can still look
confident, so a non-supported edition can be labelled as a supported one.

**Impact**

- A French/Dutch edition is assigned a supported language, with `needs_review` as the only
  signal.
- The vote can be unanimous across pages (all pages Dutch → all vote German), which defeats
  the majority rule.

**Proposed fix**

1. If `ranking[0][0]` is not in `candidates`, return `(None, 0.0)`.
2. Optionally accept "near" languages only when the user explicitly adds them to
   `SUPPORTED_LANGUAGES`.
3. Add a test with a French or Dutch sample.

**Acceptance criteria**

- A French sample returns `None` and the default outcome, not German.
- A supported sample still returns its language.
- A test covers both.
