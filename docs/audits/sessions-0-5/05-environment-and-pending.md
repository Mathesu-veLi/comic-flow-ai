# 05 — Environment and pending work

---

## ENV-01 — Tesseract lacks the English and German packs

**Severity:** environment blocker · **Status:** open (local machine)

**Evidence**

```
$ tesseract --list-langs
List of available languages in "/usr/share/tessdata/" (2):
osd
por
```

`scripts/detect_language.py:109, 223` builds the OCR language set from the configured
languages, so a `prepare` run with the default `SUPPORTED_LANGUAGES` requests `eng` and
`deu` and fails.

**Impact**

- Real detection can only be exercised for Portuguese today.
- The `en-US` and `de-DE` paths are covered by mocks only, which is how LANG-01 survived.
- A user following `requirements.txt` gets the right instruction; the local machine is
  simply missing the packages.

**Fix (system, not repo)**

```bash
# Arch / CachyOS
sudo pacman -S tesseract-data-eng tesseract-data-deu
# Debian / Ubuntu
sudo apt install tesseract-ocr-eng tesseract-ocr-deu
```

Verify with `tesseract --list-langs` (expect `eng`, `por`, `deu`, `osd`).

**Acceptance**

- `tesseract --list-langs` lists all three.
- The unmocked LANG-01 test can run on this machine.
- `prepare` on one English and one German sample completes without a language error.

---

## ENV-02 — The local venv was missing `langid` and `pytesseract`

**Severity:** environment · **Status:** resolved locally

**Evidence**

- `requirements.txt:12-13` already lists `pytesseract>=0.3.10` and `langid>=1.1.6`.
- The audit venv did not have them; they were installed with
  `pip install -r requirements.txt`.

**Impact**

- Not a repository defect: a fresh environment that follows the README gets both.
- It does mean the audit's first `prepare` attempt would have failed with the module's
  install message, not with a detection result.

**Fix**

No repo change. Document the venv step in the README (session 7) and keep the module's
`ImportError` message pointing at `pip install -r requirements.txt`.

**Acceptance**

- `python -c "import langid, pytesseract"` succeeds in a fresh venv created from
  `requirements.txt`.

---

## Pending sessions

The audit covers sessions 0–5. The remaining planned work, in the order that makes sense
after the P0 fixes:

### Session 6 — Series names and folders

**Status:** implemented in `scripts/series_registry.py` (+ `scripts/cli/series.sh`), with
router and `series.json` integration and tests.

- Canonical series identity across languages (contract section 4).
- `series.json` and folder naming for a series that exists in more than one language.
- Uses the vocabulary and locale layers; VOC-01 is resolved (eras closed in
  `data/vocabulary/`, arcs open with a derived index), so this session is no longer
  blocked by the taxonomy.
- Must not rename or move anything already in the library.

### Session 7 — README, docs and `adding-a-language`

**Status:** implemented: `README.md`, `docs/*.md` and `scripts/cli/README.md` are English;
`docs/adding-a-language.md` is the contributor guide.

- English `README.md` and `docs/*` (DOC-02).
- `docs/adding-a-language.md`: required pack contents, detection/OCR setup, research
  sources, fixtures and the validation checklist (contract section 9).
- Depends on LANG-05 (pack-driven Tesseract/langid maps) and LOC-02 (complete labels),
  otherwise the guide would document fields the code ignores.

### Session 8 — DC taxonomy pack

**Status:** implemented in `data/taxonomy/dc/` (manifest + `series_groups.json` +
`story_arc_aliases.json`), loaded by `scripts/vocabulary.py`; `scripts/constants.py`,
`scripts/locales.py` and `scripts/router.py` consume the pack, and
`scripts/cli/verify_cbz.sh` validates publishers through
`locales.known_publisher_any_market()`.

- The publisher/era/event taxonomy is **data**, not code. `GLOBAL_DC_PUBLISHERS`,
  `VALID_PUBLISHERS`, `Publisher` and `SeriesGroup` no longer exist.
- `router.NUCLEI_WITHOUT_CHARACTER` is a snapshot of the default pack at import;
  session 9 removed the `STORYARC_TAG_DENY`/`SERIESGROUP_TAG_DENY` snapshots and
  replaced them with derived tag rules.
- Stable IDs were preserved; no library file, `config.py` or `order/` was touched.
- Commands: `vocabulary.sh packs`, `vocabulary.sh check`, `vocabulary.sh eras --pack dc`.

- The pack is a data directory that the loader reads, not another edit to
  `constants.py` plus three locale packs (VOC-01 pays off here).

### Session 9 — tag validation without hand-written lists

**Status:** implemented in `scripts/tag_rules.py`, integrated in
`research.py::_validate`; `vocabulary.sh index` now also builds
`DATA_DIR/vocabulary/tags.index.json`.

- Removed `STORYARC_TAG_DENY`, `EVENT_TAG_DENY`, `SERIESGROUP_TAG_DENY` and
  `SERIESGROUP_TAG_DENY_SET` from `scripts/constants.py`; removed
  `story_arc_tag_deny_extra` and `series_group_tag_deny_extra` from the manifest.
- Rules: own `story_arc` echo (`TAG_ARC_ECHO`), arc index name/alias/ID
  (`TAG_ARC_KNOWN`), fuzzy arc variant (`TAG_ARC_FUZZY`), era (`TAG_ERA`),
  another issue's title as a warning (`TAG_TITLE_ECHO`), and missing provenance
  (`TAG_UNSOURCED`, an error).
- `sources.tags` (`[{"tag", "url"}]`) is optional provenance; it does not
  satisfy the "at least one URL" rule.
- `_KNOWN_CODENAMES` stays in `research.py`; it is a rule about `characters`,
  deferred to session 10.

---

## Verification commands used by this audit

```bash
cd /home/veli/Projects/dc-comics-ai
source .venv/bin/activate

# full suite
python -m pytest tests/ -q          # 243 passed

# real langid behaviour (the LANG-01 evidence)
python - <<'PY'
import langid
for s in ("This is a test of the English language.",
          "Este é um teste da língua portuguesa.",
          "Dies ist ein Test der deutschen Sprache."):
    print(langid.classify(s), langid.rank(s)[:2])
PY

# system OCR packs
tesseract --list-langs

# registry size
python - <<'PY'
from scripts.constants import STORYARC_EVENTS, SERIESGROUP_REGISTRY
print(len(STORYARC_EVENTS), len(SERIESGROUP_REGISTRY))
PY
```

No command in this audit wrote to `config.py`, the library, `ordem/` or `.data/`.

---

## Open decisions (summary)

| ID | Decision | Recommendation | Blocks |
|---|---|---|---|
| D1 | `LIBRARY_LANGUAGE` required vs default `en-US` | Required, no silent default | CFG-01 |
| D2 | Unknown edition language: empty vs library fallback | Empty; block conversion | LANG-02, LANG-03, SCH-03 |
| D3 | `queue_errors.json` vs `error_queue.json` | `queue_errors.json` | SCH-01 |
| D4 | `worlds_finest_children` EN/DE name | Verify a source; otherwise one canonical name + aliases | LOC-01 |
| D5 | `de-DE` `annual` and `pt-BR` `one_shot` labels | Verify publisher usage | LOC-02 |
| D6 | `ordem/` → `order/` | Keep deferred | — |
| D7 | Vocabulary storage (VOC-01) | **Resolved:** one taxonomy pack per work family under `data/taxonomy/<id>/` (`manifest.json` + closed eras + open arc overlay); the default pack is `dc`. Publisher never selects the pack. | VOC-01, session 8 |
| D8 | `[ERRO]`/`[AVISO]` prefixes | Rename to `[ERROR]`/`[WARN]` in one change with the skills | MSG-01 |
