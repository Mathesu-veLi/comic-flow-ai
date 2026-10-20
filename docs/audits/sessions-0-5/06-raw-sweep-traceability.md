# 06 — From the raw sweep to the curated audit

## Why this file exists

An earlier audit pass produced a raw, numbered sweep of **~125 observations**
(`ISSUE-01` … `ISSUE-125`). It was a working document, not a defect count. It mixed:

- duplicates and sub-points of the same defect;
- observations explicitly marked "not an issue" / "fine" / "not critical";
- environment and setup notes;
- naming decisions that need the owner;
- work deferred to sessions 6–8;
- speculative claims that were later verified or dropped.

The files `01`–`05` are the curated audit. This file maps the sweep to them so the count
can be checked instead of trusted.

## Count

| Class | Count |
|---|---:|
| **Actionable issues (curated)** | **24** |
| — P0 | 4 |
| — P1 | 13 |
| — P2 | 7 |
| Environment notes (ENV-01, ENV-02) | 2 |
| Open decisions (D1–D8) | 8 |
| Raw observations that were duplicates, sub-points, non-issues or pending | ~100 |

The raw list is therefore not "100+ issues"; it is ~125 observations that collapse to
24 actionable ones.

## Mapping

| Raw | Curated | Note |
|---|---|---|
| `ISSUE-01` | LANG-01 | Same defect; the curated entry adds the measured values and the margin formula. |
| `ISSUE-02` | LANG-02 + LANG-03 | Split: the `LanguageISO` fallback and the persisted guess are different failures. |
| `ISSUE-03` | LANG-04 | Same; the curated entry adds the German markers. |
| `ISSUE-04` | CFG-01 | Same; the curated entry recommends "required, no default". |
| `ISSUE-05` | D3 | Naming decision, not an issue. |
| `ISSUE-06` | SCH-01 | Same; the nested `motivo`/`tentativas` fields were added. |
| `ISSUE-07` | LOC-01 | Same; speculation about the English name was removed (needs a source). |
| `ISSUE-08` | MSG-01 | Same; the curated entry lists the exact lines. |
| `ISSUE-09` | **SCH-04** | **Added during reconciliation.** Publisher aliases pass validation but are never canonicalized. |
| `ISSUE-10` | ENV-01 | Environment blocker. |
| `ISSUE-11` | ENV-02 | Environment note; resolved locally. |
| `ISSUE-12` | MIG-02 | Same. |
| `ISSUE-13` | LOC-02 | Same; the missing label keys were enumerated. |
| `ISSUE-14` | DOC-01 | Same; the contract's "synonym" allowance is part of the problem. |
| `ISSUE-15` | MSG-01 | Folded in as the `[ERRO]`/`[AVISO]` prefix decision. |
| `ISSUE-16` | D5 | German `annual` label needs a source. |
| `ISSUE-17` | D5 | Portuguese `one_shot` label needs a source. |
| `ISSUE-18` | D3 + D6 | Two naming decisions. |
| `ISSUE-19` | MSG-01 | Duplicate of 08. |
| `ISSUE-22` | **LANG-07** | **Added during reconciliation.** `_identify` ignores the global top language. |
| `ISSUE-24` | **CFG-02** | **Added during reconciliation.** `SUPPORTED_LANGUAGES` is not validated. |
| `ISSUE-31` | LANG-03 | Folded in: the generic-exception fallback is the same "guess as fact" path. |
| `ISSUE-36` | MIG-01 | Same. |
| `ISSUE-38` | **LOC-04** | **Added during reconciliation.** The vocabulary display falls back to `pt-BR`. |
| `ISSUE-70` | SCH-03 | Same. |
| `ISSUE-85` | LANG-05 | Same. |
| `ISSUE-88` | SCH-02 | Same. |

## Classified as not actionable

| Raw | Classification | Reason |
|---|---|---|
| `ISSUE-20`, `21`, `23`, `28`, `29`, `33`, `49` | Not an issue | The raw text itself says "not an issue", "fine" or "not critical"; each was checked against the code. |
| `ISSUE-35` | Wording only | "Before the cover read" refers to the agent's cover read, not the extraction order. |
| `ISSUE-42` | No action | `personagens` (plural) exists only under `sources`; the singular `personagem` is the folder owner. The mapping is unambiguous. |
| `ISSUE-44`, `47` | Session 7 | Portuguese queue/README text is the documentation pass. |
| `ISSUE-46`, `104`, `107` | Deferred | Reading order (`ordem/`) is out of scope and its schema is untouched. |
| `ISSUE-48` | Keep | `docs/migrations/*` are historical records; they stay Portuguese. |
| `ISSUE-59` | Out of contract | A direct `process_cbz.py` call bypasses validation; the supported path is `convert`, which validates first. |
| `ISSUE-62` | Verified consistent | `batch._slug()` delegates to `research.slug_for()`, so the probe and the artifact share the slug. |
| `ISSUE-82` | Cleanup | `VALID_PUBLISHERS` was not dead code — `verify_cbz.sh` imported it. Session 8 replaced it with `locales.known_publisher_any_market()`. |
| `ISSUE-117`, `118` | Agent-level | The vision-consent rule is enforced by the orchestrator, not by Python. |
| `ISSUE-119`, `120` | Session 6 | `series.json` and `.data/series/index.json` are the series-identity work. |

## What reconciliation changed

The first curated pass had 20 issues. Comparing it with the raw sweep surfaced four real
ones that had been dropped:

1. **SCH-04** — publisher aliases validate but are written verbatim.
2. **LANG-07** — `_identify` ignores the global top language.
3. **CFG-02** — `SUPPORTED_LANGUAGES` is not validated.
4. **LOC-04** — the vocabulary display falls back to `pt-BR`.

It also folded the generic-exception fallback into LANG-03, and confirmed that the probe
slug and the `personagens` alias were not defects.

## Rule for future audits

A raw sweep is an input, not a deliverable. Before publishing a count:

1. deduplicate by root cause, not by symptom;
2. verify each claim against the code (a line reference or a reproduction);
3. separate issues from decisions, environment notes and deferred work;
4. keep a mapping like this one so the count is auditable.
