# Taxonomy data

A **taxonomy pack** is the tracked data for the continuity of the works in the
library: the closed era list, the open story-arc overlay and the small lists the
validators recognise. The binding contract is
[`docs/architecture/language-and-schema.md`](../../docs/architecture/language-and-schema.md),
section 5.6.

## Work versus publisher

Taxonomy belongs to the **work**, never to the **publisher**:

| Question | Field | Source |
|---|---|---|
| Who published this edition? | `metadata.publisher` | The edition market's locale pack (`locales/<tag>.json`) |
| Which continuity/event is the work part of? | `metadata.series_group`, `metadata.story_arc` | The active taxonomy pack (`data/taxonomy/<id>/`) |

A publisher cannot select a taxonomy: Panini publishes DC, Marvel and Invincible,
and a DC imprint can publish out-of-continuity work (`elseworlds`). The loader
takes a pack ID, never a publisher. The default pack is `dc`
(`vocabulary.DEFAULT_TAXONOMY`); `metadata.taxonomy` and multi-pack selection are
future work.

## Layout

```
data/
  taxonomy/
    README.md                 # this file
    dc/
      manifest.json           # identity, imprints, references and small lists
      series_groups.json      # closed eras
      story_arc_aliases.json  # optional story-arc alias overlay
```

There is one source of truth: no symlink and no copy of a pack exists elsewhere.

## `manifest.json`

```json
{
  "version": 1,
  "id": "dc",
  "names": {"en-US": "DC", "pt-BR": "DC", "de-DE": "DC"},
  "imprints": ["DC Comics", "DC Black Label", "DC Vertigo", "DC Universe"],
  "series_groups": "series_groups.json",
  "story_arc_aliases": "story_arc_aliases.json",
  "nuclei_without_character": ["Lanternas", "..."]
}
```

- `id` must match the directory name and `version` must be `1`.
- `names` must carry `en-US`; every other language may be a name or `null`.
- `imprints` are the publisher names of this work taxonomy, accepted in every
  market by the publisher validator.
- `series_groups` and `story_arc_aliases` are relative paths inside the pack;
  absolute paths, `..` and missing files are rejected.
- `nuclei_without_character` lists the nuclei whose series folders sit directly
  under the nucleus, with no character folder.
- Unknown keys are preserved in the loaded pack (`pack.raw`); they are never
  discarded.

`scripts/vocabulary.py` discovers every directory under `data/taxonomy/` that has
a `manifest.json`.

## `series_groups.json` — closed eras

DC publishing eras are a small, bounded work taxonomy. Each entry has:

```json
"pre_crisis": {
  "names": {"pt-BR": "Pré-Crise", "en-US": "Pre-Crisis", "de-DE": "Pre-Crisis"},
  "aliases": ["pré-crise", "pre-crisis"],
  "period": "before Crisis on Infinite Earths (pre-1986)"
}
```

The stable IDs and their order are frozen:
`pre_crisis`, `post_crisis`, `new_52`, `rebirth`, `infinite_frontier`,
`dawn_of_dc`, `dc_all_in`, `dc_all_in_absolute`, `elseworlds`. Every supported
language must have a name or an explicit `null` ("no localized name verified").
`period` is the boundary the researcher uses to pick the era. Display fallback
is requested language → `LIBRARY_LANGUAGE` → `en-US` → stable ID; it never falls
back to another language.

## `story_arc_aliases.json` — optional alias overlay

Story arcs are **open**. This file is not a master list: it only records known
cross-language names and aliases so the same event keeps one stable ID. A new
arc does not require an edit here. Each entry has the same `names` and `aliases`
shape as an era.

New arcs are introduced by research artifacts:

- `metadata.story_arc` — published display name, never machine-translated;
- `metadata.story_arc_id` — slug of the name (`vocabulary.slugify`);
- `metadata.story_arc_source` — URL that confirms the event.

A name close to a known entry produces a warning, not an error. Use the existing
entry when it is the same event.

## Tags

There is no tag/era/event deny list. `scripts/tag_rules.py` derives the rules
from the artifact (`story_arc`, `title`, `characters`), the story-arc index and
overlay, the closed era list and the tags index. A tag equal to an arc name,
alias or ID, an era, or the issue's own title is an error; another issue's title
is a warning; a tag with no provenance needs a `sources.tags` entry.

## Derived indexes

Two generated indexes live under `DATA_DIR/vocabulary/`, built by:

```bash
./scripts/cli/vocabulary.sh index
```

- `story_arcs.index.json` scans `CACHE_RESEARCH/*.json` and the library's
  `ComicInfo.xml` (`StoryArc`) read-only and records names, languages, sources
  and counts.
- `tags.index.json` records the already accepted tags (`ComicInfo/Tags` and
  artifact `metadata.tags`) with their origins and `sources.tags` URLs, plus the
  issue titles. It is the baseline for the `TAG_UNSOURCED` rule in
  `scripts/tag_rules.py`.

Delete either at any time; both are rebuilt. Never edit them by hand and never
rebuild the tags index just to silence a new unsourced tag. The paths stay under
`DATA_DIR` so existing state keeps working.

## Snapshots

`scripts/constants.py` and `scripts/router.py` load the default pack at import.
A pack edit is visible to a new process; a long-running one must restart or call
`vocabulary.clear_caches()`.

## Commands

```bash
./scripts/cli/vocabulary.sh packs                  # discover taxonomy packs
./scripts/cli/vocabulary.sh check                  # validate the default pack
./scripts/cli/vocabulary.sh eras --pack dc         # closed era list with periods
./scripts/cli/vocabulary.sh lookup "Hora Zero"     # known arc: ID + canonical name
./scripts/cli/vocabulary.sh lookup "New Event"     # unknown: slug + suggestions
./scripts/cli/vocabulary.sh index                  # rebuild the derived index
./scripts/cli/vocabulary.sh add <id> --name pt-BR="..." --alias "..."
```

`lookup`, `eras`, `add` and `check` accept `--pack <id>` (default `dc`).
