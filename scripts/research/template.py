"""template.py — Blank research JSON template and format presets.

The `TEMPLATE` dict is the canonical shape of a `<slug>.json` research
artifact. `FORMAT_PRESETS` merges format-specific metadata overrides
(single-issue, annual, one-shot, tpb, hardcover, absolute, omnibus,
graphic-novel) into a template.
"""

import copy
import json

from scripts.taxonomy.constants import Status

TEMPLATE = {
    "file": "",
    "sources": {
        "credits": [],
        "synopsis": [],
        "characters": [],
        "tags": [],
    },
    "metadata": {
        "nucleus": None,
        "character": None,
        "series": None,
        "one_shot": False,
        "crossover": False,
        "filename": "",
        "title": "",
        "number": "",
        "volume": "",
        "year_end": "",
        "year": "",
        "month": "",
        "publisher": "DC Comics",
        "format": "Single Issue",
        "status": Status.CONTINUING.value,
        "series_group": "",
        "series_group_id": "",
        "alternate_series": "",
        "alternate_number": "",
        "story_arc": "",
        "story_arc_id": "",
        "story_arc_number": "",
        "story_arc_source": "",
        "summary": "",
        "writer": "",
        "penciller": "",
        "inker": "",
        "colorist": "",
        "letterer": "",
        "characters": "",
        "tags": "",
        "mainchar": "",
        "gtin": "",
        "language": "",
        "language_confidence": None,
        "language_pages": [],
        "language_source": "",
    },
    "notes": "",
}

FORMAT_PRESETS = {
    "single-issue": {"metadata": {"format": "Single Issue", "one_shot": False}},
    "annual": {"metadata": {"format": "Annual", "one_shot": False}},
    "one-shot": {"metadata": {"format": "One-Shot", "one_shot": True}},
    "tpb": {"metadata": {"format": "TPB", "one_shot": False}},
    "hardcover": {"metadata": {"format": "Hardcover", "one_shot": False}},
    "absolute": {"metadata": {"format": "Absolute", "one_shot": False}},
    "omnibus": {"metadata": {"format": "Omnibus", "one_shot": False}},
    "graphic-novel": {"metadata": {"format": "Graphic Novel", "one_shot": True}},
}


def apply_preset(data: dict, formato: str) -> dict:
    """Merge a format preset into a template dict (in-place). Returns data."""
    preset = FORMAT_PRESETS.get(formato)
    if not preset:
        return data
    for section, fields in preset.items():
        if section in data and isinstance(data[section], dict):
            data[section].update(fields)
    return data


def is_pristine_template(data: dict) -> bool:
    """True when an existing JSON is still the untouched blank template.

    Lets `create` be re-runnable: a batch that created templates and then died
    does not turn every re-run into `EXISTENTE` (exit 1). Any filled field, a
    source URL or a note disqualifies it — real research is never overwritten.
    Legacy keys are normalized first; the language fields added later are
    optional, so an older pristine template still counts as pristine.
    """
    from scripts.language.schema import normalize_research

    data = normalize_research(data)
    if not isinstance(data, dict):
        return False
    if data.get("notes"):
        return False
    sources = data.get("sources") or {}
    if not isinstance(sources, dict) or any(
        sources.get(k) for k in ("credits", "synopsis", "characters", "tags")
    ):
        return False
    meta = data.get("metadata")
    if not isinstance(meta, dict) or not meta:
        return False
    from scripts.language.detect_language import LANGUAGE_FIELDS

    expected = json.loads(json.dumps(TEMPLATE["metadata"]))
    expected["filename"] = meta.get("filename", "") or ""
    return all(
        key in expected and value == expected[key]
        for key, value in meta.items()
        if key not in LANGUAGE_FIELDS
    )
