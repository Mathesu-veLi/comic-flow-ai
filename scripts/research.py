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
from scripts import config_compat
from scripts.schema import normalize_research
from scripts.constants import (
    VALID_PUBLISHERS, VALID_FORMATS, VALID_SERIES_GROUPS, VALID_STATUS,
    COLLECTED_FORMATS,
    Status, STORYARC_CANONICAL, STORYARC_ALIASES,
    EVENT_TAG_DENY, SERIESGROUP_TAG_DENY_SET,
)


_SERIES_NUMBER_PATTERN = re.compile(r"^.+\s#\d+$")

_TITLE_EN_WORDS = frozenset("""
about adventure adventures after again all always are at back been before beginning
between but by can child children city could dark day dead down eight end evil first
five for found four from had has have heart her here heroes his home house how in into
is it its just last lost man men more must never next night nine not on one only our
out over quest re-entry seven should six so still ten than their then there these they
this those three times traveling two under up war was we were what when where who whose
why with woman women would yet you your part power to will that
""".split())

_TITLE_PT_SIGNAL = frozenset("""
de da do das dos em por com sem para que nao não uma um na nas nos ao aos os entre
sobre ate até quem qual onde quando porque seu sua seus suas mais mas isso este esta
estes estas parte capitulos capítulo conclusao conclusão epilogo epílogo anual
""".split())

_PT_DICTIONARY = None      # lazy: spylls takes ~4s to load, once per process
_PT_DICTIONARY_TRIED = False


def _schema_warning(message: str) -> None:
    """Report a schema conflict (both spellings differ) on stderr."""
    print(f"[AVISO] {message}", file=sys.stderr)


def _pt_dictionary():
    """pt_BR hunspell dictionary, or None when the system dict is unavailable.

    A missing dictionary must skip this one check, never fail validation —
    _run_validate turns an exception into a blocking error for every file.
    """
    global _PT_DICTIONARY, _PT_DICTIONARY_TRIED
    if not _PT_DICTIONARY_TRIED:
        _PT_DICTIONARY_TRIED = True
        try:
            from spylls.hunspell import Dictionary
            _PT_DICTIONARY = Dictionary.from_system("pt_BR")
        except Exception as e: # missing spylls / pt_BR.aff / pt_BR.dic
            print(
                f"[AVISO] dicionario pt_BR indisponivel — teste de idioma do "
                f"title pulado: {type(e).__name__}: {e}",
                file=sys.stderr,
            )
            _PT_DICTIONARY = None
    return _PT_DICTIONARY


def _title_looks_english(title: str) -> str | None:
    """Return a reason when `title` looks like untranslated English, else None.

    Rule: >= 50% of the words are unknown to the pt_BR dictionary, OR the title
    carries English-only words while carrying no Portuguese signal at all.
    An explicit `Título em inglês mantido:` note in `notes` is the documented
    escape hatch for titles that really are English (proper nouns, brand names).
    """
    words = [w.casefold() for w in re.findall(r"[^\W\d_]+", title or "") if len(w) >= 2]
    if not words:
        return None
    if _TITLE_PT_SIGNAL & set(words):
        return None         # mixed PT/EN title: Portuguese wins, not a finding
    dic = _pt_dictionary()
    if dic is not None:
        unknown = sum(1 for w in words if not dic.lookup(w))
        if unknown / len(words) >= 0.5:
            return f"{unknown}/{len(words)} palavras fora do dicionario pt_BR"
    if _TITLE_EN_WORDS & set(words):
        hit = sorted(_TITLE_EN_WORDS & set(words))
        return f"palavras exclusivas do ingles: {', '.join(hit[:4])}"
    return None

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


def _gtin_error(value: str) -> str | None:
    """Return an error message when the GTIN is unusable, else None."""
    if not _GTIN_EAN13.fullmatch(value) and not _GTIN_UPCA.fullmatch(value):
        return (
            f"metadata.gtin inválido: '{value}'. "
            "Use EAN-13/ISBN-13 (13 dígitos) ou UPC-A (12 dígitos) — "
            "sem zeros à esquerda, sem ISBN-10."
        )
    if not _gtin_check_digit_ok(value):
        return (
            f"metadata.gtin com dígito verificador incorreto: '{value}'. "
            "Confira novamente os dígitos do código de barras da edição."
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


def load_research(path: str, warn=_schema_warning) -> dict:
    """Load a research artifact, normalizing legacy Portuguese keys.

    When the artifact has no edition language yet, the detection probe written by
    `prepare` is copied into `metadata` in memory (docs/architecture/
    language-and-schema.md, section 3). Nothing is written here.
    """
    with open(path) as f:
        data = json.load(f)
    data = normalize_research(data, warn=warn)
    meta = data.get("metadata")
    if isinstance(meta, dict) and not _s(meta, "language"):
        probe = _probe_fields_by_slug(os.path.splitext(os.path.basename(path))[0])
        if probe:
            meta.update(probe)
    return data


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

    Returns True when the file was rewritten. A file that already has a language
    (manual override, consent-based vision result) is never touched.
    """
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
        print(f"ERRO: {exc}", file=sys.stderr)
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
        "alternate_series": "",
        "alternate_number": "",
        "story_arc":        "",
        "story_arc_number": "",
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

    `data` is a free-form dict — store whatever the agent fetched
    (credits, synopsis, characters, URLs). The agent merges this
    into the pesquisa.json when filling fields.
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
        sources.get(k) for k in ("credits", "synopsis", "characters")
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
    original = args.file
    dest = json_path_for(original)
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
            print(dest)
            sys.exit(0)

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

    print(dest)


def _run_validate(data, path: str = "") -> list[str]:
    """Run _validate without letting a malformed JSON crash the CLI.

    Legacy cache files can hold `null` fields or non-dict roots; a validator
    that raises AttributeError aborts the whole batch run instead of
    reporting the offending file.
    """
    if not isinstance(data, dict):
        return [f"JSON raiz inválido em {path or '<json>'}: esperado objeto."]
    try:
        return _validate(data)
    except Exception as e:
        return [f"Validação falhou inesperadamente ({type(e).__name__}: {e})."]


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
            "INPUT_DIR sem arquivos — checagem de 'file' pulada "
            "(raws já removidos?)."
        )
    else:
        for path, data in items:
            arq = data.get("file")
            name = os.path.basename(path)
            if not isinstance(arq, str) or not arq.strip():
                warnings.append(f"{name}: 'file' vazio — o lote não identifica o raw a consumir.")
                continue
            base = os.path.basename(arq.strip())
            if base not in indexed:
                errors.append(
                    f"{name}: arquivo '{base}' não existe em INPUT_DIR "
                    "(raw errado, renomeado ou já convertido)."
                )

    events = sorted({
        _norm_key(_s(meta_of(d), "story_arc"))
        for _p, d in items
        if _s(meta_of(d), "story_arc")
    })
    if events:
        empties = []
        for path, data in items:
            meta = meta_of(data)
            if _s(meta, "story_arc") or meta.get("one_shot"):
                continue
            series_n = _norm_key(_s(meta, "series"))
            if any(ev and (ev in series_n or series_n in ev) for ev in events):
                continue
            empties.append(f"{os.path.basename(path)} ({_s(meta, 'series')})")
        if empties:
            shown = ", ".join(empties[:15])
            if len(empties) > 15:
                shown += f" … e mais {len(empties) - 15}"
            warnings.append(
                f"{len(empties)} arquivo(s) com story_arc vazio num lote que já "
                f"tem evento ({', '.join(events)}): {shown}. Se não for "
                "minissérie central do evento, preencha com o valor byte-idêntico (Step 7)."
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
                    f"{v or '(vazio)'} → {', '.join(fs)}" for v, fs in sorted(values.items())
                )
                errors.append(
                    f"Série [{label}] com {field} divergente entre arquivos do lote: "
                    f"{detail}. Isso dividiria a série em duas pastas."
                )
        for _cbz, entries in slot["names"].items():
            if len(entries) > 1:
                shown = ", ".join(f"{n} (filename '{f}')" for n, f in entries)
                errors.append(
                    f"Série [{label}] com filename duplicado: {shown} — "
                    "o segundo CBZ sobrescreveria o primeiro."
                )

    return errors, warnings


def _report_cross_checks(items: list) -> bool:
    """Print the batch-consistency section. Returns True when there is no error."""
    errors, warnings = _cross_file_checks(items)
    print(f"--- consistência do lote ({len(items)} arquivo(s)) ---")
    for line in errors[:20]:
        print(f"[ERRO]  {line}")
    if len(errors) > 20:
        print(f"[ERRO]  … e mais {len(errors) - 20} erro(s).")
    for line in warnings[:15]:
        print(f"[AVISO] {line}")
    if len(warnings) > 15:
        print(f"[AVISO] … e mais {len(warnings) - 15} aviso(s).")
    if not errors and not warnings:
        print("[OK]    arquivos coerentes entre si")
    return not errors


def cmd_validate(args):
    """Validate research JSON(s). Exits with code 1 on failure.

    One path: prints "OK" or "ERRO: …" lines (legacy behaviour).
    Several paths: prints a per-file OK / ERRO summary — validate exactly the
    JSONs of the current batch instead of `--batch <cache dir>`, whose legacy
    files (older filename/series/tags problems) would block Phase D.
    """
    paths = list(args.json)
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
            print(f"ERRO: {e}", file=sys.stderr)
            sys.exit(1)

        if override:
            _apply_override(data, override)
        errors = _run_validate(data, path)
        if errors:
            for e in errors:
                print(f"ERRO: {e}", file=sys.stderr)
            sys.exit(1)

        print("OK")
        return

    all_ok = True
    items = []
    for path in paths:
        try:
            with open(path) as f:
                data = normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        if override:
            _apply_override(data, override)
        items.append((path, data))
        errors = _run_validate(data, path)
        if errors:
            print(f"ERRO [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if len(paths) > 1 and items and not _report_cross_checks(items):
        all_ok = False

    sys.exit(0 if all_ok else 1)


def cmd_validate_batch(args):
    """
    Validate all research JSONs in a directory.

    Prints a summary of OK / ERRO per file, then the batch-consistency
    section (file vs INPUT_DIR, story_arc vs event, series coherence).
    Exits with code 1 if any JSON fails validation or the batch is
    internally inconsistent, 0 if all pass.
    """
    import glob
    pattern = os.path.join(args.dir, "*.json")
    files = sorted(glob.glob(pattern))

    if not files:
        print(f"Nenhum JSON encontrado em: {args.dir}", file=sys.stderr)
        sys.exit(1)

    all_ok = True
    items = []
    for path in files:
        try:
            with open(path) as f:
                data = normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        items.append((path, data))
        errors = _run_validate(data, path)
        if errors:
            print(f"ERRO [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if items and not _report_cross_checks(items):
        all_ok = False

    sys.exit(0 if all_ok else 1)


def cmd_cache(args):
    """
    Manage the per-issue research cache.

    research.py cache get <serie> <number>   — print cached data or "NAO_ENCONTRADO"
    research.py cache set <serie> <number>   — read JSON from stdin and store it
    research.py cache list                   — list all cached (serie, number) keys
    """
    subcmd = args.subcmd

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
            print(f"ERRO: JSON inválido no stdin: {e}", file=sys.stderr)
            sys.exit(1)
        cache_set(args.series, args.number, data)
        print(f"CACHE: {_cache_key(args.series, args.number)}")

    elif subcmd == "list":
        import glob
        cache_path = _cache_dir()
        files = sorted(glob.glob(os.path.join(cache_path, "*.json")))
        if not files:
            print("(cache vazio)")
        for f in files:
            print(os.path.basename(f).replace(".json", ""))


def cmd_verify(args):
    """
    Check if the CBZ for a raw file already exists on disk.
    Exit 0: not yet processed (or no research JSON).
    Exit 2: already processed (file exists at destination).
    """
    original = args.file
    json_path = json_path_for(original)

    if not os.path.exists(json_path):
        print("SEM REGISTRO")
        sys.exit(0)

    try:
        pesquisa = load_research(json_path)
    except json.JSONDecodeError as e:
        print(f"ERRO: JSON inválido em {json_path}: {e}", file=sys.stderr)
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
        print(f"JA PROCESSADO: {result['destination']}")
        sys.exit(2)

    print("NAO PROCESSADO")
    sys.exit(0)


def cmd_set_language(args):
    """Record a user-confirmed edition language in a research artifact.

    `--source override` is the tag the user supplied; `--source vision` is a
    result the user explicitly consented to, produced by the agent's vision
    check. Detection itself never calls a vision model.
    """
    from scripts.detect_language import LanguageDetectionError, require_language
    try:
        tag = require_language(args.lang)
    except LanguageDetectionError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    path = os.path.abspath(args.json)
    library = getattr(config, "LIBRARY_DIR", "")
    if library and _is_within(path, library):
        print(
            f"ERRO: {path} is inside LIBRARY_DIR — refusing to rewrite library metadata.",
            file=sys.stderr,
        )
        return 1
    if not os.path.isfile(path):
        print(f"ERRO: file not found: {path}", file=sys.stderr)
        return 1
    try:
        data = load_research(path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERRO: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(data, dict):
        print(f"ERRO: {path} does not hold a JSON object.", file=sys.stderr)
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


_NON_LATIN_RE = re.compile(
    r"[\u1100-\u11FF\u2E80-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF"
    r"\uFF00-\uFFEF\uFFFD\U00020000-\U0003134F]"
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
    """
    if not raw_file:
        return False
    sidecar_path = os.path.join(config_compat.cache_covers(), _slugify(raw_file) + ".meta.json")
    if os.path.exists(sidecar_path):
        try:
            with open(sidecar_path) as fh:
                sidecar = json.load(fh)
            return bool(sidecar.get("scan_group"))
        except (OSError, ValueError):
            pass # sidecar ilegível — cai para o nome bruto
    return bool(_SCAN_GROUP_PATTERNS.search(raw_file))


def _mojibake_errors(meta: dict, data: dict) -> list[str]:
    """Flag non-Latin script inside reader-visible text fields."""
    errors = []
    for field in _TEXT_FIELDS:
        text = _s(meta, field)
        if not text:
            continue
        bad = sorted(set(_NON_LATIN_RE.findall(text)))
        if bad:
            errors.append(
                f"metadata.{field} contém caracteres não-latinos/mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinto(s)). "
                "Escreva o texto em PT-BR (ex.: '蝙蝠侠' → 'Batman')."
            )
    notes = data.get("notes")
    if isinstance(notes, str) and notes.strip():
        bad = sorted(set(_NON_LATIN_RE.findall(notes)))
        if bad:
            errors.append(
                f"notes contém caracteres não-latinos/mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinto(s))."
            )
    return errors


def _validate(data: dict) -> list[str]:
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

    for field in ("title", "year", "publisher", "format", "summary", "filename"):
        val = _s(meta, field)
        if not val:
            errors.append(f"Campo obrigatório vazio: metadata.{field}")

    errors.extend(_mojibake_errors(meta, data))

    filename = _s(meta, "filename")
    raw_stem = os.path.splitext(raw_file)[0] if raw_file else ""
    if filename and raw_stem and filename == raw_stem:
        errors.append(
            f"metadata.filename é igual ao nome do arquivo original: '{filename}'. "
            "Deve ser o nome padronizado da edição (ex: 'Lanterna Verde - Amanhecer Esmeralda #004'), "
            "nunca uma cópia do nome bruto."
        )

    if filename and _SCAN_GROUP_PATTERNS.search(filename):
        errors.append(
            f"metadata.filename contém nome de grupo de scan: '{filename}'. "
            "Remova qualquer referência ao grupo de scan do filename."
        )

    _UNPADDED_NUMBER = re.compile(r"#(\d{1,2})$")
    m = _UNPADDED_NUMBER.search(filename)
    if m:
        n = int(m.group(1))
        errors.append(
            f"metadata.filename com número sem zero-padding: '#{n}'. "
            f"Use '#{n:03d}' (3 dígitos)."
        )

    _ENGLISH_SERIE_PATTERNS = [
        (re.compile(r"\bGreen Lantern\b", re.IGNORECASE), "Lanterna Verde"),
        (re.compile(r"\bNightwing\b", re.IGNORECASE), "Asa Noturna"),
        (re.compile(r"\bBatman\b.*\bRobin\b.*\bYear One\b", re.IGNORECASE), "Batman e Robin - Ano Um"),
        (re.compile(r"\bEmerald Dawn\b", re.IGNORECASE), "Amanhecer Esmeralda"),
        (re.compile(r"\bSuperman\b.*\bYear One\b", re.IGNORECASE), "Superman - Ano Um"),
        (re.compile(r"\bWonder Woman\b", re.IGNORECASE), "Mulher Maravilha"),
    ]
    series = _s(meta, "series")
    for pattern, suggestion in _ENGLISH_SERIE_PATTERNS:
        if pattern.search(series):
            errors.append(
                f"metadata.series parece estar em inglês: '{series}'. "
                f"Use o título em português (ex: contém '{suggestion}'). "
                "Verifique em guiadosquadrinhos.com o título brasileiro oficial."
            )
            break

    title = _s(meta, "title")
    if _SERIES_NUMBER_PATTERN.match(title):
        errors.append(
            f"metadata.title parece não pesquisado: '{title}'. "
            "Deve ser o título individual da edição, não 'Serie #N'."
        )

    if title:
        notes_val = data.get("notes")
        notes = notes_val if isinstance(notes_val, str) else ""
        mantido = "título em inglês mantido" in notes.casefold()
        reason = None if mantido else _title_looks_english(title)
        if reason:
            errors.append(
                f"metadata.title parece estar em inglês: '{title}' ({reason}). "
                "Traduza para PT-BR: prefira o título impresso na capa/página de "
                "título da edição, depois guiadosquadrinhos.com, e só então a "
                "tradução fiel do original (docs/research-workflow.md, Step 2). "
                "Registre o original em notes: \"Título original: '…'\". "
                "Se o título for realmente inglês (nome próprio/marca), registre "
                "em notes: \"Título em inglês mantido: '<motivo>'\"."
            )

    publisher = _s(meta, "publisher")
    if publisher and publisher not in VALID_PUBLISHERS:
        errors.append(
            f"metadata.publisher inválido: '{publisher}'. "
            f"Valores aceitos: {sorted(VALID_PUBLISHERS)}"
        )

    fmt = _s(meta, "format")
    if fmt and fmt not in VALID_FORMATS:
        errors.append(
            f"metadata.format inválido: '{fmt}'. "
            f"Valores aceitos: {sorted(VALID_FORMATS)}"
        )

    storyarc = _s(meta, "story_arc")
    if storyarc:
        sf = storyarc.casefold()
        if sf in STORYARC_CANONICAL:
            if STORYARC_CANONICAL[sf] != storyarc:
                errors.append(
                    f"metadata.story_arc fora da grafia canônica: {storyarc!r}. "
                    f"Use byte-idêntico: {STORYARC_CANONICAL[sf]!r}."
                )
        elif sf in STORYARC_ALIASES:
            errors.append(
                f"metadata.story_arc é um alias, não o canônico: {storyarc!r} "
                f"→ use {STORYARC_ALIASES[sf]!r} (join key precisa ser "
                "byte-idêntica entre as séries do evento)."
            )
        else:
            errors.append(
                f"metadata.story_arc fora do registro STORYARC_EVENTS "
                f"(scripts/constants.py): {storyarc!r}. Só eventos que "
                "abrangem ≥2 séries podem ser preenchidos: se este for um "
                "evento legítimo, adicione o canônico ao registro; se for "
                "arco de uma única série ou você não tem certeza, deixe "
                "story_arc vazio e registre o arco em notes."
            )

    gtin = _s(meta, "gtin")
    if gtin:
        gtin_err = _gtin_error(gtin)
        if gtin_err:
            errors.append(gtin_err)

    status = _s(meta, "status")
    if status and status not in VALID_STATUS:
        errors.append(
            f"metadata.status inválido: '{status}'. "
            f"Valores aceitos: {sorted(VALID_STATUS)}"
        )

    year_end = _s(meta, "year_end")
    volume   = _s(meta, "volume")
    one_shot = bool(meta.get("one_shot", False))
    if year_end:
        if not re.fullmatch(r"\d{4}", year_end):
            errors.append(
                f"metadata.year_end inválido: '{year_end}'. Use 4 dígitos (ex: '2019')."
            )
        elif volume.isdigit() and int(year_end) < int(volume):
            errors.append(
                f"metadata.year_end ({year_end}) anterior a metadata.volume ({volume}) — "
                "volume é o ano do 1º número da série."
            )
    if status == Status.ENDED.value and not one_shot and not year_end:
        errors.append(
            "metadata.year_end vazio: obrigatório quando status é 'Ended' (preencha o ano "
            "em que a série terminou, ex: '2019'). É ele que gera a pasta "
            "'<Série> (YYYY-YYYY)'. Séries de um ano só usam o mesmo ano nos dois lados."
        )
    if status == Status.CONTINUING.value and year_end:
        errors.append(
            f"metadata.year_end preenchido ({year_end}) mas status é 'Continuing' — "
            "série em curso não tem ano final. Corrija o status ou limpe year_end."
        )

    sg = _s(meta, "series_group")
    if sg not in VALID_SERIES_GROUPS:
        errors.append(
            f"metadata.series_group inválido: '{sg}'. "
            f"Valores aceitos: {sorted(v for v in VALID_SERIES_GROUPS if v)}"
        )

    summary = _s(meta, "summary")
    if summary and len(summary) < 30:
        errors.append(
            f"metadata.summary muito curta ({len(summary)} chars). Mínimo: 30."
        )

    if summary and fmt in COLLECTED_FORMATS and not _is_scan(raw_file):
        coleta_lines = [ln for ln in summary.splitlines() if ln.strip()]
        last_line = coleta_lines[-1].strip() if coleta_lines else ""
        content_ok = (
            last_line.startswith("Coleta:")
            and len(last_line[len("Coleta:"):].strip()) >= 10
        )
        sep_ok = re.search(r"\n[ \t]*\n[ \t]*Coleta:[ \t]*\S", summary) is not None
        notes_val = data.get("notes")
        notes_str = notes_val if isinstance(notes_val, str) else ""
        escape_ok = re.search(
            r"Coleta\s+n[aã]o\s+confirmada\s*:\s*\S", notes_str, re.IGNORECASE
        )
        if not (content_ok and sep_ok) and not escape_ok:
            errors.append(
                f"metadata.summary sem a linha final 'Coleta:' — formato "
                f"'{fmt}' coleta mais de uma issue e este arquivo não é scan. "
                "Pesquise o conteúdo exato (guiadosquadrinhos, página editorial, "
                "sinopse da Amazon) e anexe, após linha em branco, como ÚLTIMA "
                "linha: 'Coleta: <Série> (ano) #N1-#N2' (múltiplas séries "
                "separadas por vírgula). Se o conteúdo não puder ser confirmado, "
                "registre em notes: 'Coleta não confirmada: <motivo>'. "
                "Scans (sidecar scan_group ou marcador de grupo no nome bruto) "
                "são isentos desta linha."
            )

    characters = _s(meta, "characters")
    tags = _s(meta, "tags")
    if characters and tags:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        tags_lower = tags.lower()
        missing = [c for c in char_list if c not in tags_lower]
        if missing:
            errors.append(
                f"metadata.tags não inclui todos os personagens de characters. "
                f"Faltando (aproximado): {missing}. "
                "Tags deve conter todos os personagens de Characters mais locais e conceitos."
            )

    if tags:
        def _tnorm(s: str) -> str:
            return " ".join(str(s).replace("&", "and").split()).casefold()
        bad_event_tags = [
            t.strip() for t in tags.split(",")
            if t.strip() and _tnorm(t.strip()) in EVENT_TAG_DENY
        ]
        if bad_event_tags:
            errors.append(
                f"metadata.tags contém nome de evento/história: "
                f"{bad_event_tags}. Eventos vão em metadata.story_arc (registro "
                "STORYARC_EVENTS) e histórias em metadata.title — tags só "
                "entidades pesquisáveis (personagens, equipes, locais, "
                "organizações, conceitos; nunca eras: era é series_group)."
            )
        def _eranorm(s: str) -> str:
            return " ".join(str(s).replace("-", " ").split()).casefold()
        bad_era_tags = [
            t.strip() for t in tags.split(",")
            if t.strip() and _eranorm(t.strip()) in SERIESGROUP_TAG_DENY_SET
        ]
        if bad_era_tags:
            errors.append(
                f"metadata.tags contém nome de era (SeriesGroup): "
                f"{bad_era_tags}. A era já vive em metadata.series_group — "
                "remova a(s) tag(s); eras não são entidades de busca em Tags."
            )

    _KNOWN_CODENAMES = {
        "batman", "superman", "super-boy", "superboy", "supergirl",
        "flash", "kid flash", "reverse-flash", "reverse flash",
        "green lantern", "lanterna verde", "lanterna verde alfa",
        "wonder woman", "mulher-maravilha", "mulher maravilha",
        "green arrow", "arqueiro verde", "black canary", "canario negro",
        "aquaman", "aquaman", "martian manhunter", "caçador de marte",
        "cyborg", "martian manhunter", "hawkman", "gavião negro",
        "hawkgirl", "hawkwoman", "zatanna", "firestorm",
        "nightwing", "asa noturna", "red hood", "capuz vermelho",
        "robin", "batgirl", "batwoman", "green arrow", "arqueiro verde",
        "black lightning", "black fire", "fire", "ice",
        "captain atom", "capitão átomo", "deadman", "homem morto",
        "dr. fate", "doutor destino", "spectre", "espectro",
        "question", "a pergunta", "hawk", "dove",
        "catwoman", "mulher-gato", "penguin", "pinguim",
        "riddler", "charada", "scarecrow", "espantalho",
        "poison ivy", "hera venenosa", "mr. freeze", "senhor frio",
        "killer croc", "crocodilo", "bane", "deathstroke", "exterminador",
        "ra's al ghul", "ras al ghul", "harley quinn", "arlequina",
        "joker", "coringa", "two-face", "duas-caras",
        "sinestro", "larfleeze", "atrocitus", "dex-starr",
    }
    if characters:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        found_codenames = [c for c in char_list if c in _KNOWN_CODENAMES]
        if found_codenames:
            errors.append(
                f"metadata.characters contém codinomes: {found_codenames}. "
                "Use nomes reais (ex: 'Bruce Wayne', não 'Batman'). "
                "Codinomes vão em MainCharacterOrTeam."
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
                    f"metadata.tags contém o título da edição/arco: '{ent}'. "
                    "Tags são entidades pesquisáveis (personagens, locais, organizações, "
                    "conceitos) — nunca títulos nem eras (era é series_group). "
                    "O título vai em metadata.title "
                    "(o original, em notes)."
                )
                break

    all_urls = [
        u for key in ("credits", "synopsis", "characters")
        for u in (sources.get(key) or [])
        if isinstance(u, str)
    ]
    if not any(u.strip() for u in all_urls):
        errors.append("sources: pelo menos uma URL é obrigatória.")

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


def cmd_migrate(args):
    """Rewrite legacy Portuguese keys in every CACHE_RESEARCH JSON.

    Dry run by default; `--apply` writes. Every changed file is copied to a
    timestamped backup directory under DATA_DIR/backups before it is rewritten.
    Idempotent: a second run reports zero changes. Never touches the library.
    """
    import shutil
    import time

    root = config_compat.cache_research()
    dry_run = not getattr(args, "apply", False)
    library = getattr(config, "LIBRARY_DIR", "")
    if library and _is_within(root, library):
        print(
            f"ERRO: CACHE_RESEARCH is inside LIBRARY_DIR ({root}); refusing to migrate.",
            file=sys.stderr,
        )
        return 1
    if not os.path.isdir(root):
        print(f"schema migrate: nothing to do ({root} does not exist)")
        return 0

    files = _research_files(root)
    plans: list = []
    problems: list = []
    for path in files:
        if not _is_within(path, root):
            problems.append(f"{path}: outside CACHE_RESEARCH")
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
        normalized = normalize_research(data, warn=_schema_warning)
        if normalized != data:
            plans.append((path, normalized))

    if problems:
        print("ERRO: migration aborted — no file was written.", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    if dry_run:
        for path, _normalized in plans:
            print(f"DRY  {os.path.relpath(path, root)}")
        print(
            f"schema migrate: {len(files)} file(s), {len(plans)} need normalization "
            "(dry run; use --apply)"
        )
        return 0

    backup = ""
    if plans:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = getattr(config, "DATA_DIR", os.path.dirname(root))
        backup = _unique_dir(os.path.join(base, "backups", f"schema-{stamp}"))
        for path, normalized in plans:
            relative = os.path.relpath(path, root)
            target = os.path.join(backup, relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(path, target)
            with open(path, "w") as f:
                json.dump(normalized, f, ensure_ascii=False, indent=2)
            print(f"OK   {relative}")
        print(f"BACKUP: {backup}")
    print(
        f"schema migrate: {len(files)} file(s), {len(plans)} rewritten"
        + (f" (backup {backup})" if backup else "")
    )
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
        help="Supported BCP 47 edition-language override (e.g. pt-BR)",
    )
    p_criar.set_defaults(func=cmd_create)

    p_val = sub.add_parser("validate", help="Validate a single research JSON")
    p_val.add_argument("json", nargs="+", help="Path(s) to the JSON file(s)")
    p_val.add_argument(
        "--language", default="",
        help="Apply a supported BCP 47 language in memory for this run only",
    )
    p_val.set_defaults(func=cmd_validate)

    p_batch = sub.add_parser("validate-batch", help="Validate all JSONs in a directory at once")
    p_batch.add_argument("dir", help="Directory containing *.json files")
    p_batch.set_defaults(func=cmd_validate_batch)

    p_ver = sub.add_parser("verify", help="Check if CBZ already exists on disk")
    p_ver.add_argument("file", help="Path to the original raw file")
    p_ver.add_argument(
        "--language", default="",
        help="Apply a supported BCP 47 language in memory for this run only",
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
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
