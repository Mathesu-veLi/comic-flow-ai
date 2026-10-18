# 04 — Messages and documentation

Files: `scripts/research.py`, `scripts/router.py`, `scripts/process_cbz.py`,
`scripts/batch.py`, `scripts/download_queue.py`, `.opencode/skills/*`, `.opencode/agents/*`,
`README.md`, `docs/*.md`.

---

## MSG-01 — The validator still emits Portuguese errors

**Severity:** P1 · **Status:** fixed

**Evidence**

- `scripts/research.py:1101` — `f"Campo obrigatório vazio: metadata.{field}"`.
- `scripts/research.py:1126` — `f"Use '#{n:03d}' (3 dígitos)."`.
- `scripts/research.py:1147-1148` — `"metadata.format inválido: …"`, `"Valores aceitos: …"`.
- `scripts/research.py:1170-1171` — `"metadata.status inválido: …"`.
- `scripts/research.py:1180` — `"metadata.year_end inválido: … Use 4 dígitos"`.
- `scripts/research.py:1319` — `"Use nomes reais (ex: 'Bruce Wayne', não 'Batman')"`.
- `scripts/research.py:1362` — `"sources: pelo menos uma URL é obrigatória."`.
- `scripts/research.py:1273, 1281` — the tag errors are Portuguese.
- `scripts/research.py:489` — `"JSON raiz inválido em …"`.

**Context**

The audit's earlier sessions translated the schema, the config and the docs, but the
validator — the one surface every contributor and agent reads — stayed Portuguese. The
skill even quotes the Portuguese message as the expected output
(`SKILL.md:42`: "the validator errors with `sources: pelo menos uma URL é obrigatória.`").

**Impact**

- A public English tool prints Portuguese errors; a non-Portuguese contributor cannot act
  on them.
- The skill teaches the Portuguese string, so the two are coupled and cannot be fixed
  independently.
- Mixed-language errors make it harder to grep and to test exact messages.

**Proposed fix**

1. Translate every `errors.append(...)` string and every `print(... file=sys.stderr)` in
   `research.py` to English.
2. Keep the *values* untouched (field names, IDs, publisher names, series names).
3. Update the skill quotes and any test that asserts an exact message.
4. Decide the log prefixes separately (see below).

**Acceptance criteria**

- `validate_json.sh` on a broken artifact prints only English sentences.
- No test asserts a Portuguese message.
- `grep -nE '"[^"]*(inválido|obrigatóri|aceitos|vazio|não)' scripts/research.py` returns
  no user-facing string.

### Log prefixes (`[ERRO]` / `[AVISO]`)

`[ERRO]` and `[AVISO]` are a **machine interface**, not just text:

- `.opencode/skills/comic-download/SKILL.md:3,8` — the skill loads on `[ERRO]` and parses
  `[ERRO] <file>: <reason>`.
- `.opencode/agents/orchestrator.md:55,57,102,184` — the orchestrator branches on both.

Renaming them to `[ERROR]` / `[WARN]` is the right long-term move, but it must be done in
one change that updates the skill and the agent. Until then they are a documented
exception. Add this to the contract's "code and messages are English" rule.

---

## DOC-01 — Skills and agents still say `pesquisa.json`

**Severity:** P1 · **Status:** fixed

**Evidence**

- `.opencode/skills/issue-research/SKILL.md:3,6` — "filling its pesquisa.json", "fill ONE
  pesquisa.json".
- `.opencode/agents/issue-researcher.md:2,22` — "produces one validated pesquisa.json".
- `.opencode/agents/cover-reader.md:36`, `order-planner.md:59`, `orchestrator.md:200`.
- `docs/research-workflow.md:357` — `convert_cbz.sh "<raw_file>" "<pesquisa.json>"`.
- `scripts/download_queue.py:206`, `scripts/router.py:5`, `scripts/process_cbz.py:5,350`,
  `scripts/batch.py:12`, `scripts/research.py:360` — usage strings and docstrings.

**Context**

The artifact on disk is `<slug>.json` under `CACHE_RESEARCH`
(`scripts/research.py:104-105`). The contract acknowledges the word as a prose synonym
(`docs/architecture/language-and-schema.md:286-288`) but the skills present it as a
filename, which is what a new contributor will look for.

**Impact**

- A contributor runs `ls .data/cache/research/pesquisa.json` and finds nothing.
- The skill's own workflow (`create_json.sh`, `JSON_PATH`) already uses the real path, so
  the prose contradicts the commands.
- It keeps a Portuguese term in the public, English-facing layer.

**Proposed fix**

1. Replace "pesquisa.json" with "research artifact" / `<slug>.json` in the skills, agents
   and CLI usage strings.
2. Keep one historical note in the contract explaining the old word (already there).
3. Do not rename any file on disk — this is documentation only.

**Acceptance criteria**

- `grep -rn "pesquisa.json" .opencode/ scripts/` returns nothing.
- `docs/research-workflow.md` uses `<slug>.json` in commands.
- The contract keeps the historical synonym note.

---

## DOC-02 — `README.md` and `docs/*` are still Portuguese

**Severity:** P2 · **Status:** fixed (session 7)

**Evidence**

- `README.md:1-20` — title, badges and feature list in Portuguese.
- `docs/comicinfo.md`, `docs/folder-structure.md`, `docs/research-workflow.md`,
  `docs/reading-order.md`, `docs/download.md` — Portuguese prose.
- `scripts/cli/README.md` — Portuguese.

**Context**

Session 7 ("README/docs/adding-a-language") was planned but not started. The audit's
contract is English; the user-facing entry point is not.

**Impact**

- A public tool's first page is unreadable to most contributors.
- The docs still state pt-BR-only rules (`docs/comicinfo.md` requires PT-BR titles), which
  contradicts the language-agnostic goal even though the code now supports three languages.
- The "supported languages" and "adding a language" sections do not exist.

**Proposed fix**

1. Translate `README.md` to English; keep a short "Português" note for the owner's library.
2. Translate `docs/*` and `scripts/cli/README.md`; keep `docs/migrations/*` as historical
   Portuguese records.
3. Add the DC-only / future / supported-languages contributor note.
4. Add `docs/adding-a-language.md` (or a section) that matches the pack schema after
   VOC-01 and LOC-02.

**Acceptance criteria**

- `README.md` and `docs/*.md` (except `docs/migrations/`) are English.
- A contributor can add a language by following one document and one pack, with no Python
  edit (depends on LANG-05 and VOC-01).
- The README states DC-only today and the plan for other publishers.

**Found while translating (fixed here).** `.opencode/skills/issue-research/SKILL.md` listed
the `series_info` cache fields with English keys, while `.opencode/agents/orchestrator.md`
wrote them in Portuguese (`nucleo`, `personagem`, `serie`, `oneshot`) and `batch.py`
printed a Portuguese header. The cache is free-form and inlined verbatim into the brief, so
the researcher was told to copy keys that were not there. The orchestrator now writes the
English keys, the brief header is English, and both documents note that a pre-rename cache
may still carry the Portuguese spellings.

---

## DOC-03 — Contract details that no longer match the code

**Severity:** P2 · **Status:** fixed

Beyond MIG-02 (session number), three statements in the contract are stale or incomplete:

| Contract | Reality |
|---|---|
| `:359` — migration "added in session 6" | Added in session 1 (`37f6fa1`). |
| `:359-369` — migration covers cover sidecars | `cmd_migrate` scans only `CACHE_RESEARCH`. |
| `:301` — queue field `erro` → `error` | `download_queue.py:155` still emits `erro`; `motivo`/`tentativas` are not in the table. |
| `:392` — skip markers are a pack component | `detect_language.py:39` uses a hardcoded tuple; packs are ignored. |
| `:387` — pack labels include `chapter_part` etc. | Packs ship 5 keys. |

**Impact**

- The contract is the binding source; every stale line is a trap for the next session.
- Reviewers cannot tell "not implemented yet" from "implemented differently".

**Proposed fix**

After the fixes, re-read the contract against the code and either update the contract or
file the remaining gap. Add an "implemented in" column to the status tables.

**Acceptance criteria**

- Every table row in sections 5 and 7 matches a test or a code path.
- No "added in session N" claim without a commit reference.
