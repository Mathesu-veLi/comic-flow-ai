"""cli.py — Command-line interface for research JSON management.

Commands:
    model       Print JSON template (optionally with format preset)
    create      Create blank JSON for a raw file
    validate    Validate research JSON(s)
    validate-batch  Validate all research JSONs in a directory
    cache       Manage per-issue web research cache
    verify      Check if the CBZ for a raw file already exists on disk
    set-language  Record a user-confirmed edition language in a research artifact
    migrate     Rewrite legacy Portuguese keys in research artifacts / covers
"""

import argparse
import glob
import json
import os
import sys

import config as cfg

from scripts.research.cache import cache_get, cache_set, cache_dir, cache_key
from scripts.research.slug import slug_for, json_path_for
from scripts.research.template import TEMPLATE, FORMAT_PRESETS, apply_preset, is_pristine_template
from scripts.research.validation import (
    run_validate, report_cross_checks, _schema_warning, _norm_key,
    expected_metadata_language,
)
from scripts.research.migration import _is_within, cmd_migrate
from scripts.util import config_compat
from scripts.util.logger import get_logger
from scripts.research import validation as val_mod


def _language_override(args) -> str:
    """Canonical --language tag, or "" when the flag was not given."""
    value = getattr(args, "language", "") or ""
    if not value:
        return ""
    from scripts.language.detect_language import LanguageDetectionError, require_language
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
    from scripts.research.validation import _s
    val_mod.apply_language_result(meta, {"language": tag, "confidence": 1.0, "pages": [], "source": "override"})


def _probe_fields_by_slug(slug: str) -> dict:
    """The four metadata fields of a language probe, or {} when it is absent."""
    from scripts.language.detect_language import load_probe
    probe = load_probe(slug)
    if not probe:
        return {}
    return {
        "language": probe.get("language", ""),
        "language_confidence": probe.get("confidence", 0.0),
        "language_pages": list(probe.get("pages") or []),
        "language_source": probe.get("source", ""),
    }


def _load_research(path: str, warn=_schema_warning) -> dict:
    """Load a research artifact, normalizing legacy Portuguese keys.

    When the artifact has no edition language yet, the detection probe written
    by `prepare` is copied into `metadata` in memory (docs/architecture/
    language-and-schema.md, section 3). Publisher aliases are canonicalized in
    memory. Nothing is written here.
    """
    from scripts.language.schema import normalize_research
    with open(path) as f:
        data = json.load(f)
    data = normalize_research(data, warn=warn)
    meta = data.get("metadata")
    if isinstance(meta, dict) and not _s(meta, "language"):
        probe = _probe_fields_by_slug(os.path.splitext(os.path.basename(path))[0])
        if probe:
            meta.update(probe)
    from scripts.research.template import canonicalize_publisher
    return canonicalize_publisher(data)


def _s(meta: dict, field: str) -> str:
    """Read a string field defensively: null/absent/non-str → ''."""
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


def cmd_model(args) -> None:
    """Print the JSON template to stdout, optionally with a format preset applied."""
    data = json.loads(json.dumps(TEMPLATE))
    fmt = getattr(args, "formato", None)
    if fmt:
        data = apply_preset(data, fmt)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_create(args) -> int:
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

        existing = val_mod.normalize_research(raw, warn=_schema_warning)
        if isinstance(existing, dict) and existing != raw:
            with open(dest, "w") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2)
            print(f"NORMALIZED: {dest}", file=sys.stderr)

        if is_pristine_template(existing):
            changed = False
            if fmt:
                existing = apply_preset(existing, fmt)
                changed = True
            meta = existing.get("metadata")
            if isinstance(meta, dict):
                if override:
                    from scripts.research.validation import apply_language_result
                    apply_language_result(
                        meta, {"language": override, "confidence": 1.0, "pages": [], "source": "override"}
                    )
                    changed = True
                elif probe and not _s(meta, "language"):
                    meta.update(probe)
                    changed = True
            if changed:
                with open(dest, "w") as f:
                    json.dump(existing, f, ensure_ascii=False, indent=2)
            rlog.ok(f"pristine template updated: {dest}", console=False)
            print(dest)
            return 0

        rlog.warn(f"research JSON already exists: {dest}", console=False)
        print(f"EXISTENTE: {dest}", file=sys.stderr)
        return 1

    data = json.loads(json.dumps(TEMPLATE))
    data["file"] = os.path.basename(original)
    data["metadata"]["filename"] = os.path.splitext(os.path.basename(original))[0]
    if override:
        from scripts.research.validation import apply_language_result
        apply_language_result(
            data["metadata"],
            {"language": override, "confidence": 1.0, "pages": [], "source": "override"},
        )
    elif probe:
        data["metadata"].update(probe)

    if fmt:
        data = apply_preset(data, fmt)

    with open(dest, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    rlog.ok(f"research template created: {dest}", console=False)
    print(dest)
    return 0


def cmd_validate(args) -> int:
    """Validate research JSON(s). Exits with code 1 on failure."""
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
                data = val_mod.normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

        if override:
            _apply_override(data, override)
        errors = run_validate(data, path, override or None)
        if errors:
            rlog.warn(f"validation failed: {len(errors)} error(s) in {path}", console=False)
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

        rlog.ok(f"validation passed: {path}", console=False)
        print("OK")
        return 0

    all_ok = True
    items = []
    for path in paths:
        try:
            with open(path) as f:
                data = val_mod.normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        if override:
            _apply_override(data, override)
        items.append((path, data))
        errors = run_validate(data, path, override or None)
        if errors:
            print(f"ERROR [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if len(paths) > 1 and items and not report_cross_checks(items):
        all_ok = False

    if all_ok:
        rlog.ok(f"validated {len(paths)} file(s): all OK", console=False)
    else:
        rlog.warn(f"validated {len(paths)} file(s): errors found", console=False)
    sys.exit(0 if all_ok else 1)


def cmd_validate_batch(args) -> int:
    """Validate all research JSONs in a directory."""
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
                data = val_mod.normalize_research(json.load(f), warn=_schema_warning)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERROR [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        items.append((path, data))
        errors = run_validate(data, path)
        if errors:
            print(f"ERROR [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if items and not report_cross_checks(items):
        all_ok = False

    if all_ok:
        rlog.ok(f"batch validation passed ({len(files)} file(s))", console=False)
    else:
        rlog.warn(f"batch validation failed ({len(files)} file(s))", console=False)
    sys.exit(0 if all_ok else 1)


def cmd_cache(args) -> int:
    """Manage the per-issue research cache.

    research.py cache get <series> <number>   — print cached data or "NOT_FOUND"
    research.py cache set <series> <number>   — read JSON from stdin and store it
    research.py cache list                   — list all cached (series, number) keys
    """
    rlog = get_logger()
    subcmd = args.subcmd
    rlog.step(f"research cache {subcmd} {args.series if hasattr(args, 'series') else ''}", console=False)

    if subcmd == "get":
        data = cache_get(args.series, args.number)
        if data is None:
            print("NOT_FOUND")
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))

    elif subcmd == "set":
        try:
            data = json.load(sys.stdin)
        except json.JSONDecodeError as e:
            print(f"ERROR: invalid JSON on stdin: {e}", file=sys.stderr)
            sys.exit(1)
        cache_set(args.series, args.number, data)
        rlog.ok(f"cache stored: {cache_key(args.series, args.number)}", console=False)
        print(f"CACHE: {cache_key(args.series, args.number)}")

    elif subcmd == "list":
        cache_path = cache_dir()
        files = sorted(glob.glob(os.path.join(cache_path, "*.json")))
        if not files:
            print("(empty cache)")
        for f in files:
            print(os.path.basename(f).replace(".json", ""))

    return 0


def cmd_verify(args) -> int:
    """Check if the CBZ for a raw file already exists on disk.

    Exit 0: not yet processed (or no research JSON).
    Exit 2: already processed (file exists at destination).
    """
    rlog = get_logger()
    original = args.file
    json_path = json_path_for(original)
    rlog.step(f"research verify: {os.path.basename(original)}", console=False)

    if not os.path.exists(json_path):
        print("NOT_REGISTERED")
        return 0

    try:
        pesquisa = _load_research(json_path)
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON in {json_path }: {e}", file=sys.stderr)
        return 1

    override = _language_override(args)
    if override:
        print(
            f"[INFO] --language {override} applied in memory only; "
            "use `research.py set-language` to persist it.",
            file=sys.stderr,
        )
        _apply_override(pesquisa, override)

    import scripts.routing.router as router
    result = router.resolve(pesquisa)

    if result.get("error") == "already_processed":
        rlog.ok(f"already processed: {result['destination']}", console=False)
        print(f"ALREADY_PROCESSED: {result['destination']}")
        return 2

    rlog.ok("raw file not processed yet", console=False)
    print("NOT_PROCESSED")
    return 0


def cmd_set_language(args) -> int:
    """Record a user-confirmed edition language in a research artifact.

    `--source override` is the tag the user supplied; `--source vision` is a
    result the user explicitly consented to, produced by the vision check
    (`scripts/cli/vision_check.sh`). Detection itself never calls a vision model.
    """
    rlog = get_logger()
    rlog.step(f"research set-language: {args.json} -> {args.lang} ({args.source})", console=False)
    from scripts.language.detect_language import LanguageDetectionError, require_language
    try:
        tag = require_language(args.lang)
    except LanguageDetectionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    path = os.path.abspath(args.json)
    library = getattr(cfg, "LIBRARY_DIR", "")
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
        data = _load_research(path)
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
    from scripts.research.validation import apply_language_result
    apply_language_result(
        meta,
        {"language": tag, "confidence": 1.0, "pages": [], "source": args.source},
    )
    with open(path, "w") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    rlog.ok(f"language recorded: {tag} ({args.source})", console=False)
    print(f"OK: {path} language={tag} source={args.source}")
    return 0


def main(argv: list[str] | None = None) -> int:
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
        help="Force edition language (BCP 47 tag, e.g. en-US, pt-BR, de-DE)"
    )
    p_criar.set_defaults(func=cmd_create)

    p_validar = sub.add_parser("validate", help="Validate research JSON(s)")
    p_validar.add_argument("json", nargs="+", help="Path(s) to research JSON file(s)")
    p_validar.add_argument(
        "--language", default="",
        help="Force edition language for validation"
    )
    p_validar.set_defaults(func=cmd_validate)

    p_batch = sub.add_parser("validate-batch", help="Validate all research JSONs in a directory")
    p_batch.add_argument("--dir", required=True, help="Directory containing research JSONs")
    p_batch.set_defaults(func=cmd_validate_batch)

    p_cache = sub.add_parser("cache", help="Manage per-issue web research cache")
    p_cache.add_argument("subcmd", choices=["get", "set", "list"])
    p_cache.add_argument("series", nargs="?")
    p_cache.add_argument("number", nargs="?")
    p_cache.set_defaults(func=cmd_cache)

    p_verify = sub.add_parser("verify", help="Check if CBZ already exists for a raw file")
    p_verify.add_argument("file", help="Path to the raw file")
    p_verify.add_argument(
        "--language", default="",
        help="Force edition language for verification"
    )
    p_verify.set_defaults(func=cmd_verify)

    p_set_lang = sub.add_parser("set-language", help="Record edition language in a research artifact")
    p_set_lang.add_argument("json", help="Path to research JSON file")
    p_set_lang.add_argument("lang", help="Edition language (BCP 47 tag)")
    p_set_lang.add_argument("--source", choices=["vision", "override"], default="override",
                            help="Source of the language determination")
    p_set_lang.set_defaults(func=cmd_set_language)

    p_migrate = sub.add_parser("migrate", help="Rewrite legacy keys in research artifacts / covers")
    p_migrate.add_argument("--apply", action="store_true", help="Apply changes (default: dry run)")
    p_migrate.set_defaults(func=cmd_migrate)

    args = parser.parse_args(argv)
    return args.func(args)
