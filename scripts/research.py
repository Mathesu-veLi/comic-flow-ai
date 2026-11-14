"""
research.py — Research JSON management for dc-comics-ai.

Usage:
    python3 scripts/research.py model
    python3 scripts/research.py create <original_file> [--language pt-BR]
    python3 scripts/research.py validate <file.json> [--language pt-BR]
    python3 scripts/research.py verify <original_file> [--language pt-BR]
    python3 scripts/research.py set-language <file.json> <lang> --source vision|override
    python3 scripts/research.py migrate [--dry-run|--apply]
"""

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
import scripts.router as router
from scripts import config_compat, locales, schema, tag_rules, vocabulary
from scripts.schema import normalize_research
from scripts.logger import get_logger  # noqa: E402
from scripts.constants import (
    VALID_FORMATS, VALID_STATUS,
    COLLECTED_FORMATS,
    Status,
    SERIESGROUP_REGISTRY, SERIESGROUP_IDS, SERIESGROUP_NAMES, SERIESGROUP_ALIASES_BY_ID,
    story_arc_id,
)


_SERIES_NUMBER_PATTERN = re.compile(r"^.+\s#\d+$")


def _schema_warning(message: str) -> None:
    """Report a schema conflict (both spellings differ) on stderr."""
    print(f"[WARN] {message}", file=sys.stderr)


_GTIN_EAN13 = re.compile(r"\d{13}")
_GTIN_UPCA = re.compile(r"\d{12}")


def _gtin_check_digit_ok(value: str) -> bool:
    """Verify the check digit of an EAN-13 (13) or UPC-A (12) code."""
    digits = [int(c) for c in value]
    if len(digits) == 13:
        total = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits[:12]))
        return (10 - total % 10) % 10 == digits[12]
    if len(digits) == 12:
        total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits[:11]))
        return (10 - total % 10) % 10 == digits[11]
    return False


def _gtin_accept(language: str | None) -> tuple:
    """Accepted code types for the locale, defaulting to the library language."""
    try:
        return locales.gtin_accept(language or config_compat.library_language())
    except locales.LocaleError:
        return ("ean13", "upca")


def _gtin_error(value: str, language: str | None = None) -> str | None:
    """Return an English error message when the GTIN is unusable, else None."""
    accepted = _gtin_accept(language)
    matches = (
        ("ean13", bool(_GTIN_EAN13.fullmatch(value))),
        ("upca", bool(_GTIN_UPCA.fullmatch(value))),
    )
    if not any(kind in accepted and ok for kind, ok in matches):
        return (
            f"metadata.gtin invalid: '{value}'. Use EAN-13 (13 digits) or "
            "UPC-A (12 digits) — no leading zeros, ISBN-10 is not accepted."
        )
    if not _gtin_check_digit_ok(value):
        return (
            f"metadata.gtin has an invalid check digit: '{value}'. "
            "Re-check the digits printed with the edition's barcode."
        )
    return None



def _slugify(filename: str) -> str:
    """Convert a raw filename (without extension) to a cache slug."""
    name = os.path.splitext(os.path.basename(filename))[0]
    name = unicodedata.normalize("NFD", name)
    name = "".join(c for c in name if unicodedata.category(c) != "Mn")
    name = name.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    name = name.strip("_")
    return name[:80]


def slug_for(original_file: str) -> str:
    return _slugify(original_file)


def json_path_for(original_file: str) -> str:
    return os.path.join(config_compat.cache_research(), slug_for(original_file) + ".json")


def canonicalize_publisher(data: dict) -> dict:
    """Map a publisher alias to its canonical value in `data["metadata"]`.

    The market comes from the artifact's edition language, or from
    `LIBRARY_LANGUAGE` when the edition language is unknown. An unknown
    publisher is left untouched so validation can report it.
    """
    meta = data.get("metadata") if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        return data
    value = _s(meta, "publisher")
    if not value:
        return data
    try:
        language = _s(meta, "language") or config_compat.library_language()
        canonical = locales.canonical_publisher(value, language)
    except (locales.LocaleError, config_compat.ConfigError):
        return data
    if canonical and canonical != value:
        meta["publisher"] = canonical
    return data


def load_research(path: str, warn=_schema_warning) -> dict:
    """Load a research artifact, normalizing legacy Portuguese keys.

    When the artifact has no edition language yet, the detection probe written by
    `prepare` is copied into `metadata` in memory (docs/architecture/
    language-and-schema.md, section 3). Publisher aliases are canonicalized in
    memory. Nothing is written here.
    """
    with open(path) as f:
        data = json.load(f)
    data = normalize_research(data, warn=warn)
    meta = data.get("metadata")
    if isinstance(meta, dict) and not _s(meta, "language"):
        probe = _probe_fields_by_slug(os.path.splitext(os.path.basename(path))[0])
        if probe:
            meta.update(probe)
    return canonicalize_publisher(data)


LANGUAGE_FIELDS = (
    "language", "language_confidence", "language_pages", "language_source",
)


def _probe_fields_by_slug(slug: str) -> dict:
    """The four metadata fields of a language probe, or {} when it is absent."""
    from scripts.detect_language import load_probe
    probe = load_probe(slug)
    if not probe:
        return {}
    return {
        "language": probe.get("language", ""),
        "language_confidence": probe.get("confidence", 0.0),
        "language_pages": list(probe.get("pages") or []),
        "language_source": probe.get("source", ""),
    }


def apply_language_result(meta: dict, result: dict) -> None:
    """Copy a detect_language result into `metadata` in place."""
    meta["language"] = result.get("language", "") or ""
    meta["language_confidence"] = result.get("confidence", 0.0)
    meta["language_pages"] = list(result.get("pages") or [])
    meta["language_source"] = result.get("source", "") or ""


def apply_probe_to_json(raw_file: str, result: dict) -> bool:
    """Fill the detection fields of an existing artifact that lacks a language.

    Returns True when the file was rewritten. Only an accepted result is
    persisted: a default outcome or a low-confidence guess stays diagnostic and
    must not become the edition language. A file that already has a language
    (manual override, consent-based vision result) is never touched.
    """
    if result.get("needs_review") or not result.get("language"):
        return False
    path = json_path_for(raw_file)
    if not os.path.exists(path):
        return False
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    data = normalize_research(data)
    meta = data.get("metadata")
    if not isinstance(meta, dict) or _s(meta, "language"):
        return False
    apply_language_result(meta, result)
    with open(path, "w") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    return True


def _language_override(args) -> str:
    """Canonical --language tag, or "" when the flag was not given."""
    value = getattr(args, "language", "") or ""
    if not value:
        return ""
    from scripts.detect_language import LanguageDetectionError, require_language
    try:
        return require_language(value)
    except LanguageDetectionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)


def _apply_override(data: dict, tag: str) -> None:
    """Apply an in-memory language override to a loaded artifact."""
    if not isinstance(data, dict):
        return
    meta = data.get("metadata")
    if not isinstance(meta, dict):
        meta = {}
        data["metadata"] = meta
    apply_language_result(
        meta,
        {"language": tag, "confidence": 1.0, "pages": [], "source": "override"},
    )



TEMPLATE = {
    "file": "",
    "sources": {
        "credits": [],
        "synopsis": [],
        "characters": [],
        "tags": [],
    },
    "metadata": {
        "nucleus":     None,
        "character":   None,
        "series":      None,
        "one_shot":    False,
        "crossover":   False,
        "filename":    "",

        "title":            "",
        "number":           "",
        "volume":           "",
        "year_end":         "",
        "year":             "",
        "month":            "",
        "publisher":        "DC Comics",
        "format":           "Single Issue",
        "status":           Status.CONTINUING.value,
        "series_group":     "",
        "series_group_id":  "",
        "alternate_series": "",
        "alternate_number": "",
        "story_arc":        "",
        "story_arc_id":     "",
        "story_arc_number": "",
        "story_arc_source": "",
        "summary":          "",
        "writer":           "",
        "penciller":        "",
        "inker":            "",
        "colorist":         "",
        "letterer":         "",
        "characters":       "",
        "tags":             "",
        "mainchar":         "",
        "gtin":             "",
        "language":            "",
        "language_confidence": None,
        "language_pages":      [],
        "language_source":     "",
    },
    "notes": "",
}

FORMAT_PRESETS = {
    "single-issue": {
        "metadata": {
            "format": "Single Issue",
            "one_shot": False,
        }
    },
    "annual": {
        "metadata": {
            "format": "Annual",
            "one_shot": False,
        }
    },
    "one-shot": {
        "metadata": {
            "format": "One-Shot",
            "one_shot": True,
        }
    },
    "tpb": {
        "metadata": {
            "format": "TPB",
            "one_shot": False,
        }
    },
    "hardcover": {
        "metadata": {
            "format": "Hardcover",
            "one_shot": False,
        }
    },
    "absolute": {
        "metadata": {
            "format": "Absolute",
            "one_shot": False,
        }
    },
    "omnibus": {
        "metadata": {
            "format": "Omnibus",
            "one_shot": False,
        }
    },
    "graphic-novel": {
        "metadata": {
            "format": "Graphic Novel",
            "one_shot": True,
        }
    },
}


def _apply_preset(data: dict, formato: str) -> dict:
    """Merge a format preset into a template dict (in-place). Returns data."""
    preset = FORMAT_PRESETS.get(formato)
    if not preset:
        return data
    for section, fields in preset.items():
        if section in data and isinstance(data[section], dict):
            data[section].update(fields)
    return data



def _cache_dir() -> str:
    """Per-series web-research cache, a sibling of the research artifacts.

    It is not CACHE_RESEARCH: that directory holds the <slug>.json artifacts
    (and validate-batch globs every *.json there), so the fetched series_info
    data lives in a sibling directory instead of colliding with them.
    """
    return os.path.join(os.path.dirname(config_compat.cache_research()), "series")


def _cache_key(series: str, number: str) -> str:
    """Stable filesystem key for a (series, number) pair."""
    slug = _slugify(f"{series}_{number}")
    return slug


def cache_get(series: str, number: str) -> dict | None:
    """
    Return cached web research data for (series, number), or None if not found.

    Cache stores per-issue research results so the same issue is never
    re-fetched across batches. Keys: series + issue number.
    """
    key = _cache_key(series, number)
    path = os.path.join(_cache_dir(), key + ".json")
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def cache_set(series: str, number: str, data: dict) -> None:
    """
    Store web research data for (series, number) to disk cache.

    `data` is a free-form dict — store whatever the research script fetched
    (credits, synopsis, characters, URLs). The research script merges this
    into the research artifact when filling fields.
    """
    cache_path = _cache_dir()
    os.makedirs(cache_path, exist_ok=True)
    key = _cache_key(series, number)
    path = os.path.join(cache_path, key + ".json")
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)



def cmd_model(args):
    """Print the JSON template to stdout, optionally with a format preset applied."""
    data = json.loads(json.dumps(TEMPLATE))
    fmt = getattr(args, "formato", None)
    if fmt:
        data = _apply_preset(data, fmt)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _is_pristine_template(data) -> bool:
    """True when an existing JSON is still the untouched blank template.

    Lets `create` be re-runnable: a batch that created templates and then died
    does not turn every re-run into `EXISTENTE` (exit 1). Any filled field, a
    source URL or a note disqualifies it — real research is never overwritten.
    Legacy keys are normalized first; the language fields added later are
    optional, so an older pristine template still counts as pristine.
    """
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
    expected = json.loads(json.dumps(TEMPLATE["metadata"]))
    expected["filename"] = meta.get("filename", "") or ""
    return all(
        key in expected and value == expected[key]
        for key, value in meta.items()
        if key not in LANGUAGE_FIELDS
    )


def cmd_create(args):
    """Create a blank research JSON for the given raw file.

    `--language` records a manual override; otherwise the detection probe written
    by `prepare` is copied into the new artifact.
    """
    rlog = get_logger()
    original = args.file
    dest = json_path_for(original)
    rlog.step(f"research create: {os.path.basename(original)} -> {dest}", console=False)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fmt = getattr(args, "formato", None)
    override = _language_override(args)
    probe = {} if override else _probe_fields_by_slug(slug_for(original))

    if os.path.exists(dest):
        try:
            with open(dest) as f:
                raw = json.load(f)
        except (OSError, json.JSONDecodeError):
            raw = None

        existing = normalize_research(raw, warn=_schema_warning)
        if isinstance(existing, dict) and existing != raw:
            with open(dest, "w") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
            print(f"NORMALIZED: {dest}", file=sys.stderr)

        if _is_pristine_template(existing):
            changed = False
            if fmt:
                existing = _apply_preset(existing, fmt)
                changed = True
            meta = existing.get("metadata")
            if isinstance(meta, dict):
                if override:
                    apply_language_result(
                        meta, {"language": override, "confidence": 1.0,
                               "pages": [], "source": "override"})
                    changed = True
                elif probe and not _s(meta, "language"):
                    meta.update(probe)
                    changed = True
            if changed:
                with open(dest, "w") as f:
                    json.dump(existing, f, ensure_ascii=False, indent=2)
            rlog.ok(f"pristine template updated: {dest}", console=False)
            print(dest)
            sys.exit(0)

        rlog.warn(f"research JSON already exists: {dest}", console=False)
        print(f"EXISTENTE: {dest}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(json.dumps(TEMPLATE)) # deep copy
    data["file"] = os.path.basename(original)
    data["metadata"]["filename"] = os.path.splitext(os.path.basename(original))[0]
    if override:
        apply_language_result(
            data["metadata"],
            {"language": override, "confidence": 1.0, "pages": [], "source": "override"},
        )
    elif probe:
        data["metadata"].update(probe)

    if fmt:
        data = _apply_preset(data, fmt)

    with open(dest, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    rlog.ok(f"research template created: {dest}", console=False)
    print(dest)


def _run_validate(data, path: str = "", language: str | None = None) -> list[str]:
    """Run _validate without letting a malformed JSON crash the CLI.

    Legacy cache files can hold `null` fields or non-dict roots; a validator
    that raises AttributeError aborts the whole batch run instead of
    reporting the offending file.
    """
    if not isinstance(data, dict):
        return [f"Invalid JSON root in {path or '<json>'}: expected an object."]
    try:
        return _validate(data, language)
    except Exception as e:
        return [f"Validation failed unexpectedly ({type(e).__name__}: {e})."]


def _norm_key(text: str) -> str:
    """Casefold + strip accents + collapse whitespace — pairs variants of a name."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()


def _input_basenames() -> set | None:
    """Basenames of the raws sitting in INPUT_DIR now; None when it's empty."""
    root = getattr(config, "INPUT_DIR", "")
    if not root or not os.path.isdir(root):
        return None
    names = set()
    for _dp, _dn, files in os.walk(root):
        names.update(files)
    return names or None


def _cross_file_checks(items: list) -> tuple[list, list]:
    """Assertions that need the whole batch — per-file validation cannot see them.

    `items` is [(path, data), …] for every JSON of the batch. Returns
    (errors, warnings); only errors make the command exit non-zero.
    """
    errors: list = []
    warnings: list = []
    if len(items) < 2:
        return errors, warnings

    def meta_of(data: dict) -> dict:
        m = data.get("metadata")
        return m if isinstance(m, dict) else {}

    indexed = _input_basenames()
    if indexed is None:
        warnings.append(
            "INPUT_DIR has no files — skipping the 'file' check "
            "(raws already removed?)."
        )
    else:
        for path, data in items:
            arq = data.get("file")
            name = os.path.basename(path)
            if not isinstance(arq, str) or not arq.strip():
                warnings.append(f"{name}: 'file' is empty — the batch cannot identify the raw to consume.")
                continue
            base = os.path.basename(arq.strip())
            if base not in indexed:
                errors.append(
                    f"{name}: file '{base}' does not exist in INPUT_DIR "
                    "(wrong, renamed or already converted raw)."
                )

    events: dict[str, set] = {}
    for _path, _data in items:
        arc = _s(meta_of(_data), "story_arc")
        if not arc:
            continue
        known = vocabulary.story_arc_lookup(arc)
        key = known.id if known else (story_arc_id(arc) or _norm_key(arc))
        variants = events.setdefault(key, set())
        variants.add(_norm_key(arc))
        if known:
            variants.update(_norm_key(name) for name in known.names.values())
    if events:
        empties = []
        for path, data in items:
            meta = meta_of(data)
            if _s(meta, "story_arc") or meta.get("one_shot"):
                continue
            series_n = _norm_key(_s(meta, "series"))
            if any(
                ev and (ev in series_n or series_n in ev)
                for variants in events.values()
                for ev in variants
            ):
                continue
            empties.append(f"{os.path.basename(path)} ({_s(meta, 'series')})")
        if empties:
            shown = ", ".join(empties[:15])
            if len(empties) > 15:
                shown += f" … and {len(empties) - 15} more"
            known_arcs = vocabulary.load_story_arc_aliases()
            library = config_compat.library_language()
            labels = sorted(
                known_arcs[key].display(library) if key in known_arcs else key
                for key in events
            )
            warnings.append(
                f"{len(empties)} file(s) have an empty story_arc in a batch that "
                f"already has an event ({', '.join(labels)}): {shown}. If a file is "
                "not the event's central miniseries, fill it with the byte-identical "
                "value (Step 7)."
            )

    series: dict = {}
    for path, data in items:
        meta = meta_of(data)
        key = tuple(_norm_key(_s(meta, f)) for f in ("nucleus", "character", "series"))
        if not key[2]:
            continue
        slot = series.setdefault(
            key, {"fields": {f: {} for f in ("volume", "year_end", "status")}, "names": {}}
        )
        fname = os.path.basename(path)
        for field, values in slot["fields"].items():
            values.setdefault(_s(meta, field), []).append(fname)
        cbz = _s(meta, "filename")
        if cbz:
            slot["names"].setdefault(cbz.casefold(), []).append((fname, cbz))

    for key, slot in series.items():
        label = " / ".join(k or "-" for k in key)
        for field, values in slot["fields"].items():
            if len(values) > 1:
                detail = "; ".join(
                    f"{v or '(empty)'} → {', '.join(fs)}" for v, fs in sorted(values.items())
                )
                errors.append(
                    f"Series [{label}] has a divergent {field} across the batch "
                    f"files: {detail}. This would split the series into two folders."
                )
        for _cbz, entries in slot["names"].items():
            if len(entries) > 1:
                shown = ", ".join(f"{n} (filename '{f}')" for n, f in entries)
                errors.append(
                    f"Series [{label}] has a duplicated filename: {shown} — "
                    "the second CBZ would overwrite the first."
                )

    return errors, warnings


def _report_cross_checks(items: list) -> bool:
    """Print the batch-consistency section. Returns True when there is no error."""
    errors, warnings = _cross_file_checks(items)
    print(f"--- batch consistency ({len(items)} file(s)) ---")
    for line in errors[:20]:
        print(f"[ERROR]  {line}")
    if len(errors) > 20:
        print(f"[ERROR]  … and {len(errors) - 20} more error(s).")
    for line in warnings[:15]:
        print(f"[WARN] {line}")
    if len(warnings) > 15:
        print(f"[WARN] … and {len(warnings) - 15} more warning(s).")
    if not errors and not warnings:
        print("[OK]    files are consistent with each other")
    return not errors


def cmd_validate(args):
    """Validate research JSON(s). Exits with code 1 on failure.

    One path: prints "OK" or "ERROR: …" lines.
    Several paths: prints a per-file OK / ERROR summary — validate exactly the
    JSONs of the current batch instead of `--batch <cache dir>`, whose legacy
    files (older filename/series/tags problems) would block Phase D.
    """
    rlog = get_logger()
    paths = list(args.json)
    rlog.step(f"research validate: {len(paths)} file(s)", console=False)
    override = _language_override(args)
    if override:
        print(
            f"[INFO] --language {override} applied in memory only; "
            "use `research.py set-language` to persist it.",
            file=sys.stderr,
        )

    if len(paths) == 1:
        path = paths[0]
        try:
            with open(path) as f:
                data = normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

        if override:
            _apply_override(data, override)
        errors = _run_validate(data, path, override or None)
        if errors:
            rlog.warn(f"validation failed: {len(errors)} error(s) in {path}", console=False)
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

        rlog.ok(f"validation passed: {path}", console=False)
        print("OK")
        return

    all_ok = True
    items = []
    for path in paths:
        try:
            with open(path) as f:
                data = normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        if override:
            _apply_override(data, override)
        items.append((path, data))
        errors = _run_validate(data, path, override or None)
        if errors:
            print(f"ERROR [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if len(paths) > 1 and items and not _report_cross_checks(items):
        all_ok = False

    if all_ok:
        rlog.ok(f"validated {len(paths)} file(s): all OK", console=False)
    else:
        rlog.warn(f"validated {len(paths)} file(s): errors found", console=False)
    sys.exit(0 if all_ok else 1)


def cmd_validate_batch(args):
    """
    Validate all research JSONs in a directory.

    Prints a summary of OK / ERROR per file, then the batch-consistency
    section (file vs INPUT_DIR, story_arc vs event, series coherence).
    Exits with code 1 if any JSON fails validation or the batch is
    internally inconsistent, 0 if all pass.
    """
    import glob
    rlog = get_logger()
    pattern = os.path.join(args.dir, "*.json")
    files = sorted(glob.glob(pattern))
    rlog.step(f"research validate-batch: {args.dir} ({len(files)} file(s))", console=False)

    if not files:
        rlog.error(f"no JSON found in {args.dir}", console=False)
        print(f"No JSON found in: {args.dir}", file=sys.stderr)
        sys.exit(1)

    all_ok = True
    items = []
    for path in files:
        try:
            with open(path) as f:
                data = normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        items.append((path, data))
        errors = _run_validate(data, path)
        if errors:
            print(f"ERROR [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if items and not _report_cross_checks(items):
        all_ok = False

    if all_ok:
        rlog.ok(f"batch validation passed ({len(files)} file(s))", console=False)
    else:
        rlog.warn(f"batch validation failed ({len(files)} file(s))", console=False)
    sys.exit(0 if all_ok else 1)


def cmd_cache(args):
    """
    Manage the per-issue research cache.

    research.py cache get <serie> <number>   — print cached data or "NAO_ENCONTRADO"
    research.py cache set <serie> <number>   — read JSON from stdin and store it
    research.py cache list                   — list all cached (serie, number) keys
    """
    rlog = get_logger()
    subcmd = args.subcmd
    rlog.step(f"research cache {subcmd} {args.series if hasattr(args, 'series') else ''}",
              console=False)

    if subcmd == "get":
        data = cache_get(args.series, args.number)
        if data is None:
            print("NAO_ENCONTRADO")
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))

    elif subcmd == "set":
        try:
            data = json.load(sys.stdin)
        except json.JSONDecodeError as e:
            print(f"ERROR: invalid JSON on stdin: {e}", file=sys.stderr)
            sys.exit(1)
        cache_set(args.series, args.number, data)
        rlog.ok(f"cache stored: {_cache_key(args.series, args.number)}", console=False)
        print(f"CACHE: {_cache_key(args.series, args.number)}")

    elif subcmd == "list":
        import glob
        cache_path = _cache_dir()
        files = sorted(glob.glob(os.path.join(cache_path, "*.json")))
        if not files:
            print("(empty cache)")
        for f in files:
            print(os.path.basename(f).replace(".json", ""))


def cmd_verify(args):
    """
    Check if the CBZ for a raw file already exists on disk.
    Exit 0: not yet processed (or no research JSON).
    Exit 2: already processed (file exists at destination).
    """
    rlog = get_logger()
    original = args.file
    json_path = json_path_for(original)
    rlog.step(f"research verify: {os.path.basename(original)}", console=False)

    if not os.path.exists(json_path):
        print("SEM REGISTRO")
        sys.exit(0)

    try:
        pesquisa = load_research(json_path)
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON in {json_path}: {e}", file=sys.stderr)
        sys.exit(1)

    override = _language_override(args)
    if override:
        print(
            f"[INFO] --language {override} applied in memory only; "
            "use `research.py set-language` to persist it.",
            file=sys.stderr,
        )
        _apply_override(pesquisa, override)

    result = router.resolve(pesquisa)

    if result.get("error") == "already_processed":
        rlog.ok(f"already processed: {result['destination']}", console=False)
        print(f"JA PROCESSADO: {result['destination']}")
        sys.exit(2)

    rlog.ok("raw file not processed yet", console=False)
    print("NAO PROCESSADO")
    sys.exit(0)


def cmd_set_language(args):
    """Record a user-confirmed edition language in a research artifact.

    `--source override` is the tag the user supplied; `--source vision` is a
    result the user explicitly consented to, produced by the vision check
    (`scripts/cli/vision_check.sh`). Detection itself never calls a vision model.
    """
    rlog = get_logger()
    rlog.step(f"research set-language: {args.json} -> {args.lang} ({args.source})",
              console=False)
    from scripts.detect_language import LanguageDetectionError, require_language
    try:
        tag = require_language(args.lang)
    except LanguageDetectionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    path = os.path.abspath(args.json)
    library = getattr(config, "LIBRARY_DIR", "")
    if library and _is_within(path, library):
        print(
            f"ERROR: {path} is inside LIBRARY_DIR — refusing to rewrite library metadata.",
            file=sys.stderr,
        )
        return 1
    if not os.path.isfile(path):
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 1
    try:
        data = load_research(path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(data, dict):
        print(f"ERROR: {path} does not hold a JSON object.", file=sys.stderr)
        return 1
    meta = data.get("metadata")
    if not isinstance(meta, dict):
        meta = {}
        data["metadata"] = meta
    apply_language_result(
        meta,
        {"language": tag, "confidence": 1.0, "pages": [], "source": args.source},
    )
    with open(path, "w") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    rlog.ok(f"language recorded: {tag} ({args.source})", console=False)
    print(f"OK: {path} language={tag} source={args.source}")
    return 0



def _s(meta: dict, field: str) -> str:
    """Read a string field defensively: null/absent/non-str → ''.

    Legacy JSONs in the cache contain `"campo": null` — without this, .strip()
    crashes the whole `validar-batch` run with AttributeError.
    """
    v = meta.get(field, "")
    if v is None:
        return ""
    if isinstance(v, bool):
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v.strip()
    return ""


_MOJIBAKE_RE = re.compile(
    r"\uFFFD"
    r"|[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]"
    r"|[ÃÂ][\u0080-\u00BF]"
    r"|â€[\u0080-\u00BF\u2018-\u2122]"
    r"|ï»¿"
)

_TEXT_FIELDS = (
    "title", "summary", "series", "filename", "tags", "characters",
    "mainchar", "story_arc", "series_group", "writer", "penciller", "inker",
    "colorist", "letterer", "editor", "format",
)

_SCAN_GROUP_PATTERNS = re.compile(
    r"\(.*?(?:ZonaFantasma|HQsOnline|DarkseidClub|Darkseid|Circulo|SQ|"
    r"GibiHQ|Imposs[ií]veis|MultiversoHQ|Tropa\s*BR|SoQuadrinhos|EpistarSeis|"
    r"zona.?fantasma|hqsonline|darkseid|circulo)\b.*?\)",
    re.IGNORECASE,
)


def _is_scan(raw_file: str) -> bool:
    """True when the raw file is a scan-group rip.

    Precedence: cover sidecar `scan_group` (authoritative — written after the
    mandatory cover read) → scan-group marker in the raw filename → not a scan.
    When the sidecar exists but reports no scan group, fall back to the raw
    filename so a sidecar written with an empty `scan_group` does not hide a
    filename scan marker.
    """
    if not raw_file:
        return False
    sidecar_path = os.path.join(config_compat.cache_covers(), _slugify(raw_file) + ".meta.json")
    if os.path.exists(sidecar_path):
        try:
            with open(sidecar_path) as fh:
                sidecar = json.load(fh)
            if sidecar.get("scan_group"):
                return True
        except (OSError, ValueError):
            pass # sidecar ilegível — cai para o nome bruto
    return bool(_SCAN_GROUP_PATTERNS.search(raw_file))


def _mojibake_errors(meta: dict, data: dict) -> list[str]:
    """Flag replacement characters, control characters and obvious mojibake.

    Script-neutral: valid CJK, Cyrillic, Greek or Arabic text is not corruption.
    Script-specific tokenization and transliteration rules are future work
    (docs/architecture/language-and-schema.md, section 7).
    """
    errors = []
    for field in _TEXT_FIELDS:
        text = _s(meta, field)
        if not text:
            continue
        bad = sorted(set(_MOJIBAKE_RE.findall(text)))
        if bad:
            errors.append(
                f"metadata.{field} contains U+FFFD, control characters or mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinct). "
                "Re-encode the text as UTF-8."
            )
    notes = data.get("notes")
    if isinstance(notes, str) and notes.strip():
        bad = sorted(set(_MOJIBAKE_RE.findall(notes)))
        if bad:
            errors.append(
                f"notes contains U+FFFD, control characters or mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinct)."
            )
    return errors


def expected_metadata_language(meta: dict, edition_language: str | None = None) -> str:
    """Language the free-text fields must be written in.

    `library` (default) uses `LIBRARY_LANGUAGE`; `edition` uses the confirmed
    edition language. The edition language must never be guessed here: when the
    mode is `edition` and the field is empty, the caller's existing
    `metadata.language` validation reports it.
    """
    if config_compat.metadata_mode() == "edition":
        return str(edition_language or _s(meta, "language") or "").strip()
    return config_compat.library_language()


def free_text_language(meta: dict) -> str | None:
    """Best supported language of the free-text fields, or None when unclear.

    Short or mixed text is not judged: the check needs enough letters and a
    clear margin, so a proper noun or a bilingual tag list never produces a
    false error. An unsupported top language also returns None.
    """
    text = " ".join(
        _s(meta, field)
        for field in ("title", "summary", "characters", "tags", "mainchar")
    )
    letters = len(re.findall(r"[^\W\d_]", text, re.UNICODE))
    if letters < 60:
        return None
    try:
        import langid
    except ImportError:
        return None
    try:
        ranking = langid.rank(text)
    except Exception: # noqa: BLE001
        return None
    if not ranking:
        return None
    mapping = locales.langid_map()
    supported = [(code, float(score)) for code, score in ranking if code in mapping]
    if not supported or ranking[0][0] not in mapping:
        return None
    best_code, best_score = supported[0]
    if len(supported) > 1:
        margin = (best_score - supported[1][1]) / max(1, letters)
        if margin < 0.10:
            return None
    return mapping[best_code]


def _locale_for(meta: dict, language: str | None) -> dict:
    """Locale pack for validation: explicit tag, stored edition language, library.

    An unknown stored edition language is an error: readers never guess a
    region or silently fall back to the library language. An unknown explicit
    tag is also an error (the CLI validates the flag before reaching here).
    """
    explicit = str(language or "").strip()
    if explicit:
        return locales.load_locale(explicit)
    stored = _s(meta, "language")
    if stored:
        return locales.load_locale(stored)
    return locales.load_locale(config_compat.library_language())


def _vocabulary_errors(
    meta: dict,
    field: str,
    id_field: str,
    ids: tuple,
    names: dict,
    aliases: dict,
    languages: tuple,
    registry: str,
    hint: str = "",
) -> list[str]:
    """Validate a localized vocabulary value and its stable ID.

    `languages` lists the accepted display languages, most canonical first (the
    library language, then the artifact locale). A stable ID is always accepted.
    The pt-BR names remain valid legacy input; an alias, a name from any other
    language and a wrong-cased spelling are reported with the exact value to use.
    """
    errors: list[str] = []
    value = _s(meta, field)
    stored = _s(meta, id_field)
    if stored and stored not in ids:
        errors.append(
            f"metadata.{id_field} is not a known stable ID: '{stored}'. "
            f"Accepted IDs: {', '.join(ids)}."
        )
    if not value:
        return errors

    def display(entry_id: str, language: str) -> str:
        entry = names.get(entry_id) or {}
        for candidate in (language, config_compat.library_language(), "en-US"):
            name = entry.get(candidate)
            if name:
                return name
        return entry_id

    def canonical(entry_id: str) -> str:
        return display(entry_id, languages[0])

    if value in ids:
        if stored and stored != value:
            errors.append(
                f"metadata.{field} holds the stable ID '{value}' but "
                f"metadata.{id_field} holds '{stored}'. Use the same ID in both fields."
            )
        return errors

    for entry_id in ids:
        accepted = {display(entry_id, language) for language in languages}
        if value in accepted:
            if stored and stored != entry_id:
                errors.append(
                    f"metadata.{field} = '{value}' is the {entry_id!r} value but "
                    f"metadata.{id_field} is '{stored}'. Use the matching ID."
                )
            return errors

    for entry_id in ids:
        if value.casefold() == canonical(entry_id).casefold():
            errors.append(
                f"metadata.{field} has a non-canonical spelling: '{value}'. "
                f"Use exactly '{canonical(entry_id)}' (stable ID '{entry_id}')."
            )
            return errors

    for entry_id in ids:
        accepted = {display(entry_id, language) for language in languages}
        variants = [
            name for name in (names.get(entry_id) or {}).values()
            if name not in accepted
        ]
        variants.extend(aliases.get(entry_id) or ())
        if any(
            value == variant or value.casefold() == variant.casefold()
            for variant in variants
        ):
            errors.append(
                f"metadata.{field} is an alias or a name from another language: "
                f"'{value}'. Use the {languages[0]} value "
                f"'{canonical(entry_id)}' (stable ID '{entry_id}')."
            )
            return errors

    shown = ", ".join(canonical(entry_id) for entry_id in ids)
    message = (
        f"metadata.{field} is not in the {registry} registry "
        f"(scripts/constants.py): '{value}'. Accepted for {languages[0]}: {shown}. "
        f"Stable IDs: {', '.join(ids)}."
    )
    if hint:
        message = f"{message} {hint}"
    errors.append(message)
    return errors


def _is_http_url(value: str) -> bool:
    """True for an absolute http(s) URL."""
    from urllib.parse import urlparse

    parsed = urlparse(str(value or "").strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _story_arc_errors(meta: dict, languages: tuple) -> list[str]:
    """Validate the open story-arc vocabulary.

    A known arc keeps the canonical display for the library language and its
    stable ID. A new arc is accepted when the artifact records the published
    name and a source URL; its ID is the slug of that name. A name close to a
    known arc produces a warning, never an error.
    """
    errors: list[str] = []
    value = _s(meta, "story_arc").strip()
    stored = _s(meta, "story_arc_id").strip()
    source = _s(meta, "story_arc_source").strip()
    library = languages[0] if languages else "en-US"
    edition = languages[1] if len(languages) > 1 else library

    if not value:
        if stored:
            errors.append(
                "metadata.story_arc_id is filled but metadata.story_arc is empty. "
                "Fill both or clear both."
            )
        return errors

    index = vocabulary.load_index()
    known = vocabulary.story_arc_lookup(value, index)
    expected = known.id if known else vocabulary.slugify(value)

    if known:
        canonical = known.display(library, edition)
        accepted = {known.display(tag, edition) for tag in languages} | {known.id}
        if value not in accepted:
            if value.casefold() == canonical.casefold():
                errors.append(
                    f"metadata.story_arc has a non-canonical spelling: '{value}'. "
                    f"Use exactly '{canonical}' (stable ID '{known.id}')."
                )
            else:
                errors.append(
                    f"metadata.story_arc is an alias or a name from another language: "
                    f"'{value}'. Use the {library} value '{canonical}' "
                    f"(stable ID '{known.id}')."
                )
            return errors
    else:
        if not source:
            errors.append(
                f"metadata.story_arc '{value}' is not a known arc. A new story arc "
                "needs metadata.story_arc_source with the URL that confirms it. "
                "If it is not a multi-series event, leave story_arc empty and "
                "record the name in notes."
            )
        matches = vocabulary.near_matches(value, index)
        if matches:
            shown = ", ".join(f"'{name}' ({entry_id})" for entry_id, name, _ in matches)
            _schema_warning(
                f"metadata.story_arc '{value}' is close to a known arc: {shown}. "
                "Use the existing name and ID if this is the same event."
            )

    if stored and stored != expected:
        errors.append(
            f"metadata.story_arc_id is '{stored}' but metadata.story_arc "
            f"'{value}' resolves to '{expected}'. Use the matching ID."
        )
    elif not stored:
        errors.append(
            f"metadata.story_arc_id is empty. Use '{expected}' for "
            f"metadata.story_arc '{value}'."
        )

    if source and not _is_http_url(source):
        errors.append(
            f"metadata.story_arc_source is not an http(s) URL: '{source}'."
        )
    return errors


def _arc_index_with_overlay() -> dict:
    """Generated story-arc index plus the pack's alias overlay.

    The overlay is the tracked vocabulary of known arcs (open, stable IDs); the
    generated index adds the names seen in artifacts and the library. Tag
    validation needs both: a tag matching any known name, alias or ID is an
    event name, not a searchable entity.
    """
    index = vocabulary.load_index()
    entries = index.setdefault("entries", {})
    for entry_id, entry in vocabulary.load_story_arc_aliases().items():
        spec = entries.setdefault(
            entry_id, {"names": {}, "sources": [], "origins": [], "count": 0})
        names = spec.setdefault("names", {})
        for language, name in entry.names.items():
            values = names.setdefault(language, [])
            if name not in values:
                values.append(name)
        aliases = spec.setdefault("aliases", [])
        for alias in entry.aliases:
            if alias not in aliases:
                aliases.append(alias)
    return index


def _sources_tags_errors(sources: dict) -> list[str]:
    """Shape and URL errors for the optional `sources.tags` provenance list."""
    errors: list[str] = []
    items = sources.get("tags")
    if items is None:
        return errors
    if not isinstance(items, list):
        return ["sources.tags must be a list of {'tag', 'url'} objects."]
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(
                f"sources.tags[{index}] must be an object with 'tag' and 'url'."
            )
            continue
        tag = item.get("tag")
        url = item.get("url")
        if not isinstance(tag, str) or not tag.strip():
            errors.append(f"sources.tags[{index}] needs a non-empty 'tag'.")
        if not isinstance(url, str) or not _is_http_url(url):
            errors.append(
                f"sources.tags[{index}].url is not an http(s) URL: {url!r}."
            )
    return errors


def _validate(data: dict, language: str | None = None) -> list[str]:
    data = normalize_research(data, warn=_schema_warning)
    errors = []
    meta = data.get("metadata") or {}
    sources = data.get("sources") or {}
    raw_file = data.get("file") or ""
    if not isinstance(meta, dict):
        meta = {}
    if not isinstance(sources, dict):
        sources = {}
    if not isinstance(raw_file, str):
        raw_file = ""

    try:
        pack = _locale_for(meta, language)
    except locales.LocaleError as exc:
        return [str(exc)]
    lang = pack["language"]
    labels = pack.get("labels") or {}
    vocabulary_languages = tuple(dict.fromkeys(
        (config_compat.library_language(), lang)
    ))

    for field in ("title", "year", "publisher", "format", "summary", "filename"):
        val = _s(meta, field)
        if not val:
            errors.append(f"Required field is empty: metadata.{field}")

    if not _s(meta, "language") and not str(language or "").strip():
        errors.append(
            "metadata.language is empty. The edition language is required; "
            "run `research.py set-language --lang <tag>` or pass --language "
            "once the edition language is confirmed."
        )

    expected_text_language = expected_metadata_language(meta, lang)
    actual_text_language = free_text_language(meta)
    if (
        expected_text_language
        and actual_text_language
        and actual_text_language != expected_text_language
    ):
        mode = config_compat.metadata_mode()
        errors.append(
            f"metadata free text is written in {actual_text_language}, but "
            f"METADATA_MODE={mode} expects {expected_text_language}. Write "
            "Title, Summary, Characters, Tags and MainCharacterOrTeam in the "
            "expected language (series, proper names and identifiers stay as "
            "published)."
        )

    errors.extend(_mojibake_errors(meta, data))

    filename = _s(meta, "filename")
    raw_stem = os.path.splitext(raw_file)[0] if raw_file else ""
    if filename and raw_stem and filename == raw_stem:
        errors.append(
            f"metadata.filename is identical to the original filename: '{filename}'. "
            "Use the standardized edition name (for example "
            "'Green Lantern - Emerald Dawn #004'), never a copy of the raw name."
        )

    if filename and _SCAN_GROUP_PATTERNS.search(filename):
        errors.append(
            f"metadata.filename contains a scan-group name: '{filename}'. "
            "Remove any scan-group reference from the filename."
        )

    _UNPADDED_NUMBER = re.compile(r"#(\d{1,2})$")
    m = _UNPADDED_NUMBER.search(filename)
    if m:
        n = int(m.group(1))
        errors.append(
            f"metadata.filename has a number without zero-padding: '#{n}'. "
            f"Use '#{n:03d}' (3 digits)."
        )

    title = _s(meta, "title")
    if _SERIES_NUMBER_PATTERN.match(title):
        errors.append(
            f"metadata.title looks unresearched: '{title}'. "
            "It must be the issue's own title, not 'Series #N'."
        )

    publisher = _s(meta, "publisher")
    if publisher and not locales.known_publisher(publisher, lang):
        accepted = sorted(locales.canonical_publishers(lang))
        errors.append(
            f"metadata.publisher invalid for {lang}: '{publisher}'. "
            f"Accepted: {accepted}"
        )

    fmt = _s(meta, "format")
    if fmt and fmt not in VALID_FORMATS:
        errors.append(
            f"metadata.format is invalid: '{fmt}'. "
            f"Accepted values: {sorted(VALID_FORMATS)}"
        )

    errors.extend(_story_arc_errors(meta, vocabulary_languages))

    gtin = _s(meta, "gtin")
    if gtin:
        gtin_err = _gtin_error(gtin, lang)
        if gtin_err:
            errors.append(gtin_err)

    status = _s(meta, "status")
    if status and status not in VALID_STATUS:
        errors.append(
            f"metadata.status is invalid: '{status}'. "
            f"Accepted values: {sorted(VALID_STATUS)}"
        )

    year_end = _s(meta, "year_end")
    volume   = _s(meta, "volume")
    one_shot = bool(meta.get("one_shot", False))
    if year_end:
        if not re.fullmatch(r"\d{4}", year_end):
            errors.append(
                f"metadata.year_end is invalid: '{year_end}'. "
                "Use 4 digits (for example '2019')."
            )
        elif volume.isdigit() and int(year_end) < int(volume):
            errors.append(
                f"metadata.year_end ({year_end}) is earlier than metadata.volume "
                f"({volume}) — volume is the year of the series' first issue."
            )
    if status == Status.ENDED.value and not one_shot and not year_end:
        errors.append(
            "metadata.year_end is empty: required when status is 'Ended' (fill the "
            "year the series ended, for example '2019'). It produces the folder "
            "'<Series> (YYYY-YYYY)'. One-year series use the same year on both sides."
        )
    if status == Status.CONTINUING.value and year_end:
        errors.append(
            f"metadata.year_end is filled ({year_end}) but status is 'Continuing' — "
            "an ongoing series has no end year. Fix the status or clear year_end."
        )

    errors.extend(_vocabulary_errors(
        meta, "series_group", "series_group_id",
        SERIESGROUP_IDS, SERIESGROUP_NAMES, SERIESGROUP_ALIASES_BY_ID,
        vocabulary_languages, "SERIESGROUP_REGISTRY",
        hint="Leave series_group empty only when the work fits no era.",
    ))

    summary = _s(meta, "summary")
    if summary and len(summary) < 30:
        errors.append(
            f"metadata.summary is too short ({len(summary)} chars). Minimum: 30."
        )

    prefix = str(labels.get("collects") or labels.get("collected_prefix") or "").strip()
    prefixes = [prefix] if prefix else []
    if lang == "pt-BR" and "Coleta:" not in prefixes:
        prefixes.append("Coleta:")
    if summary and fmt in COLLECTED_FORMATS and prefixes and not _is_scan(raw_file):
        lines = [ln for ln in summary.splitlines() if ln.strip()]
        last_line = lines[-1].strip() if lines else ""
        content_ok = any(
            last_line.startswith(item) and len(last_line[len(item):].strip()) >= 10
            for item in prefixes
        )
        sep_ok = any(
            re.search(
                r"\n[ \t]*\n[ \t]*" + re.escape(item) + r"[ \t]*\S", summary
            )
            for item in prefixes
        )
        notes_val = data.get("notes")
        notes_str = notes_val if isinstance(notes_val, str) else ""
        escape_label = str(labels.get("collected_unconfirmed") or "").strip()
        escape_ok = bool(escape_label) and re.search(
            re.escape(escape_label) + r"\s*:\s*\S", notes_str, re.IGNORECASE
        ) is not None
        if not (content_ok and sep_ok) and not escape_ok:
            shown = " or ".join(repr(item) for item in prefixes)
            example = prefixes[0] if prefixes else "Collects:"
            errors.append(
                f"metadata.summary is missing the final collection line {shown}: "
                f"format '{fmt}' collects more than one issue and this file is not a "
                "scan. Research the exact content and append it after a blank line as "
                f"the LAST line: '{example} <Series> (year) #N1-#N2' (multiple series "
                f"comma-separated). If the content cannot be confirmed, record "
                f"'{escape_label or 'Collects not confirmed'}: <reason>' in notes. "
                "Scans (sidecar scan_group or a scan-group marker in the raw name) "
                "are exempt."
            )

    characters = _s(meta, "characters")
    tags = _s(meta, "tags")
    if characters and tags:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        tags_lower = tags.lower()
        missing = [c for c in char_list if c not in tags_lower]
        if missing:
            errors.append(
                f"metadata.tags does not include every character from characters. "
                f"Missing (approximate): {missing}. "
                "Tags must contain every Character plus locations and concepts."
            )

    if tags:
        findings = tag_rules.validate_tags(
            meta, sources, _arc_index_with_overlay(),
            vocabulary.load_tags_index(), SERIESGROUP_REGISTRY,
        )
        for finding in findings:
            if finding.severity == "error":
                errors.append(f"[{finding.code}] {finding.message}")
            else:
                _schema_warning(f"[{finding.code}] {finding.message}")

    codenames_index = vocabulary.load_codenames_index()
    codenames = set((codenames_index.get("entries") or {}).keys())
    if characters:
        char_list = [vocabulary.fold(c.strip()) for c in characters.split(",") if c.strip()]
        found_codenames = [c for c in char_list if c in codenames]
        if found_codenames:
            errors.append(
                f"metadata.characters contains codenames: {found_codenames}. "
                "Use real names (for example 'Bruce Wayne', not 'Batman'). "
                "Codenames belong in MainCharacterOrTeam."
            )

    if title and tags:
        title_cf = title.strip().casefold()
        title_root = re.split(r"\s+-\s+", title.strip(), maxsplit=1)[0]
        title_root = re.sub(r"[!.:…]+$", "", title_root).strip().casefold()
        series_cf = _s(meta, "series").strip().casefold()
        mainchar_cf = _s(meta, "mainchar").strip().casefold()
        part_re = re.compile(
            r"(?i)\b(parte|cap[ií]tulo|chapter|part)\s+"
            r"(\d+|[ivx]+|um|dois|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|"
            r"final|conclus[aã]o|ep[ií]logo)\b"
        )
        for ent in (e.strip() for e in tags.split(",") if e.strip()):
            ent_cf = ent.casefold()
            if len(ent_cf) < 5 or ent_cf in (series_cf, mainchar_cf):
                continue # series/mainchar legitimately repeat inside `title`
            words = len(ent.split())
            is_title = (
                ent_cf == title_cf
                or title_cf in ent_cf
                or bool(part_re.search(ent))
                or (ent_cf == title_root and words >= 2)
                or (ent_cf in title_cf and words >= 3)
            )
            if is_title:
                errors.append(
                    f"[TAG_TITLE_ECHO] metadata.tags contains the issue/arc title: '{ent}'. "
                    "Tags are searchable entities (characters, locations, "
                    "organizations, concepts) — never titles or eras (an era is "
                    "series_group). The title belongs in metadata.title "
                    "(the original in notes)."
                )
                break

    all_urls = [
        u for key in ("credits", "synopsis", "characters")
        for u in (sources.get(key) or [])
        if isinstance(u, str)
    ]
    if not any(u.strip() for u in all_urls):
        errors.append("sources: at least one URL is required.")

    errors.extend(_sources_tags_errors(sources))

    nucleus = meta.get("nucleus")
    if nucleus is not None:
        from scripts.router import _discover_nuclei
        known = _discover_nuclei()
        if known and nucleus not in known:
            pass # new nucleus — router handles creation automatically

    return errors



def _is_within(path: str, root: str) -> bool:
    """True when `path` is `root` or lives under it (no library escapes)."""
    path = os.path.abspath(path)
    root = os.path.abspath(root)
    return path == root or path.startswith(root + os.sep)


def _unique_dir(path: str) -> str:
    """Return `path`, or `path-1`, `path-2`… when it already exists."""
    if not os.path.exists(path):
        return path
    index = 1
    while os.path.exists(f"{path}-{index}"):
        index += 1
    return f"{path}-{index}"


def _research_files(root: str) -> list[str]:
    import glob
    return sorted(glob.glob(os.path.join(root, "*.json")))


def _cover_files(root: str) -> list[str]:
    import glob
    return sorted(glob.glob(os.path.join(root, "*.meta.json")))


def _migration_plan(root: str, files: list[str], normalize) -> tuple[list, list]:
    """Normalize every file of one cache root, collecting plans and problems."""
    plans: list = []
    problems: list = []
    for path in files:
        if not _is_within(path, root):
            problems.append(f"{path}: outside the cache root")
            continue
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{os.path.basename(path)}: unreadable JSON ({exc})")
            continue
        if not isinstance(data, dict):
            problems.append(f"{os.path.basename(path)}: expected a JSON object at the root")
            continue
        normalized = normalize(data)
        if normalized != data:
            plans.append((path, normalized))
    return plans, problems


def _research_normalizer(data: dict) -> dict:
    return canonicalize_publisher(normalize_research(data, warn=_schema_warning))


def cmd_migrate(args):
    """Rewrite legacy Portuguese keys in the research artifacts and cover sidecars.

    Dry run by default; `--apply` writes. Every changed file is copied to a
    timestamped backup directory under DATA_DIR/backups before it is rewritten.
    Idempotent: a second run reports zero changes. Never touches the library.
    """
    import shutil
    import time

    dry_run = not getattr(args, "apply", False)
    rlog = get_logger()
    rlog.step(f"research migrate dry_run={dry_run}", console=False)
    roots = [
        ("research", config_compat.cache_research(), _research_files, _research_normalizer),
        ("covers", config_compat.cache_covers(), _cover_files, schema.normalize_cover),
    ]

    library = getattr(config, "LIBRARY_DIR", "")
    for label, root, _list_files, _normalize in roots:
        if library and _is_within(root, library):
            print(
                f"ERROR: CACHE_{label.upper()} is inside LIBRARY_DIR ({root}); "
                "refusing to migrate.",
                file=sys.stderr,
            )
            return 1

    existing = [(label, root, list_files, normalize)
                for label, root, list_files, normalize in roots
                if os.path.isdir(root)]
    if not existing:
        print("schema migrate: nothing to do (no cache directory exists)")
        return 0

    scanned: dict[str, int] = {}
    plans: list = []
    problems: list = []
    for label, root, list_files, normalize in existing:
        files = list_files(root)
        scanned[label] = len(files)
        root_plans, root_problems = _migration_plan(root, files, normalize)
        plans.extend((label, root, path, normalized) for path, normalized in root_plans)
        problems.extend(f"{label}: {problem}" for problem in root_problems)

    if problems:
        print("ERROR: migration aborted — no file was written.", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    def summary(verb: str) -> str:
        parts = [
            f"{label} {scanned.get(label, 0)} file(s), "
            f"{sum(1 for item in plans if item[0] == label)} {verb}"
            for label, _root, _list_files, _normalize in roots
        ]
        return "schema migrate: " + "; ".join(parts)

    if dry_run:
        for label, root, path, _normalized in plans:
            print(f"DRY  {label}/{os.path.relpath(path, root)}")
        rlog.ok(f"migration dry run: {len(plans)} file(s) need normalization",
                console=False)
        print(summary("need normalization") + " (dry run; use --apply)")
        return 0

    backup = ""
    if plans:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = getattr(config, "DATA_DIR", os.path.dirname(existing[0][1]))
        backup = _unique_dir(os.path.join(base, "backups", f"schema-{stamp}"))
        for label, root, path, normalized in plans:
            relative = os.path.relpath(path, root)
            target = os.path.join(backup, label, relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(path, target)
            with open(path, "w") as f:
                json.dump(normalized, f, ensure_ascii=False, indent=2)
            print(f"OK   {label}/{relative}")
        print(f"BACKUP: {backup}")
    rlog.ok(f"migration applied: {len(plans)} file(s) rewritten", console=False)
    print(summary("rewritten") + (f" (backup {backup})" if backup else ""))
    return 0


def main():
    FORMATS = sorted(FORMAT_PRESETS.keys())

    parser = argparse.ArgumentParser(description="Research JSON management.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_modelo = sub.add_parser("model", help="Print JSON template (optionally with format preset)")
    p_modelo.add_argument("--format", dest="formato", choices=FORMATS,
                          help="Apply a format preset to the template")
    p_modelo.set_defaults(func=cmd_model)

    p_criar = sub.add_parser("create", help="Create blank JSON for a raw file")
    p_criar.add_argument("file", help="Path to the raw file")
    p_criar.add_argument(
        "--format", dest="formato", choices=FORMATS,
        help="Apply a format preset (single-issue, annual, one-shot, tpb, hardcover, absolute, omnibus, graphic-novel)"
    )
    p_criar.add_argument(
        "--language", default="",
        help="Supported BCP 47 edition-language override (e.g. de-DE). "
             "Without it the detection probe is copied; the validation locale "
             "defaults to metadata.language, then LIBRARY_LANGUAGE.",
    )
    p_criar.set_defaults(func=cmd_create)

    p_val = sub.add_parser("validate", help="Validate a single research JSON")
    p_val.add_argument("json", nargs="+", help="Path(s) to the JSON file(s)")
    p_val.add_argument(
        "--language", default="",
        help="Apply a supported BCP 47 edition language in memory for this run "
             "only; it also selects the locale pack (default: metadata.language, "
             "then LIBRARY_LANGUAGE)",
    )
    p_val.set_defaults(func=cmd_validate)

    p_batch = sub.add_parser("validate-batch", help="Validate all JSONs in a directory at once")
    p_batch.add_argument("dir", help="Directory containing *.json files")
    p_batch.set_defaults(func=cmd_validate_batch)

    p_ver = sub.add_parser("verify", help="Check if CBZ already exists on disk")
    p_ver.add_argument("file", help="Path to the original raw file")
    p_ver.add_argument(
        "--language", default="",
        help="Apply a supported BCP 47 edition language in memory for this run "
             "only (default: metadata.language, then LIBRARY_LANGUAGE)",
    )
    p_ver.set_defaults(func=cmd_verify)

    p_set = sub.add_parser(
        "set-language",
        help="Record a user-confirmed edition language (override or consented vision)",
    )
    p_set.add_argument("json", help="Path to the research JSON")
    p_set.add_argument("lang", help="Supported BCP 47 tag (e.g. de-DE)")
    p_set.add_argument(
        "--source", required=True, choices=("vision", "override"),
        help="vision = after explicit user consent; override = the user supplied the tag",
    )
    p_set.set_defaults(func=cmd_set_language)

    p_mig = sub.add_parser("migrate", help="Rewrite legacy Portuguese keys as English (dry run by default)")
    mig_group = p_mig.add_mutually_exclusive_group()
    mig_group.add_argument("--dry-run", action="store_true", help="Report changes without writing (default)")
    mig_group.add_argument("--apply", action="store_true", help="Write the changes and create a backup")
    p_mig.set_defaults(func=cmd_migrate)

    p_cache = sub.add_parser("cache", help="Manage per-issue research cache")
    cache_sub = p_cache.add_subparsers(dest="subcmd", required=True)
    p_cache_get = cache_sub.add_parser("get", help="Get cached research for (serie, number)")
    p_cache_get.add_argument("series")
    p_cache_get.add_argument("number")
    p_cache_set = cache_sub.add_parser("set", help="Store research from stdin for (serie, number)")
    p_cache_set.add_argument("series")
    p_cache_set.add_argument("number")
    cache_sub.add_parser("list", help="List all cached keys")
    p_cache.set_defaults(func=cmd_cache)

    args = parser.parse_args()
    rlog = get_logger()
    rlog.step(f"research command={args.command}", console=False)
    try:
        rc = args.func(args)
        rlog.ok(f"research {args.command} exit={rc}", console=False)
        sys.exit(rc)
    except config_compat.ConfigError as exc:
        rlog.error(str(exc), console=False)
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
