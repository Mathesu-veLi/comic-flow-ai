"""migration.py — Schema migration for research artifacts and cover sidecars.

Rewrites legacy Portuguese keys in research JSONs and cover sidecars.
Dry run by default; `--apply` writes. Every changed file is copied to a
timestamped backup directory under DATA_DIR/backups before it is rewritten.
Idempotent: a second run reports zero changes. Never touches the library.
"""

import json
import os
import shutil
import sys
import time

from scripts.util import config_compat
from scripts.util import logger as logger_mod
from scripts.language import schema as schema_mod
from scripts.research.slug import slugify
from scripts.research.template import is_pristine_template
from scripts.research.validation import _s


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


def _research_files(root: str) -> list:
    import glob
    return sorted(glob.glob(os.path.join(root, "*.json")))


def _cover_files(root: str) -> list:
    import glob
    return sorted(glob.glob(os.path.join(root, "*.meta.json")))


def _research_normalizer(data: dict) -> dict:
    from scripts.research.validation import canonicalize_publisher
    return canonicalize_publisher(schema_mod.normalize_research(data, warn=_schema_warning))


def _schema_warning(message: str) -> None:
    """Report a schema conflict (both spellings differ) on stderr."""
    print(f"[WARN] {message}", file=sys.stderr)


def _migration_plan(root: str, files: list, normalize) -> tuple:
    """Normalize every file of one cache root, collecting plans and problems."""
    plans = []
    problems = []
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


def cmd_migrate(args) -> int:
    """Rewrite legacy Portuguese keys in the research artifacts and cover sidecars."""
    dry_run = not getattr(args, "apply", False)
    rlog = logger_mod.get_logger()
    rlog.step(f"research migrate dry_run={dry_run}", console=False)
    roots = [
        ("research", config_compat.cache_research(), _research_files, _research_normalizer),
        ("covers", config_compat.cache_covers(), _cover_files, schema_mod.normalize_cover),
    ]

    import config as cfg
    library = getattr(cfg, "LIBRARY_DIR", "")
    for label, root, _list_files, _normalize in roots:
        if library and _is_within(root, library):
            print(
                f"ERROR: CACHE_{label.upper()} is inside LIBRARY_DIR ({root}); "
                "refusing to migrate.",
                file=sys.stderr,
            )
            return 1

    existing = [
        (label, root, list_files, normalize)
        for label, root, list_files, normalize in roots
        if os.path.isdir(root)
    ]
    if not existing:
        print("schema migrate: nothing to do (no cache directory exists)")
        return 0

    scanned = {}
    plans = []
    problems = []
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
        rlog.ok(f"migration dry run: {len(plans)} file(s) need normalization", console=False)
        print(summary("need normalization") + " (dry run; use --apply)")
        return 0

    backup = ""
    if plans:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = getattr(cfg, "DATA_DIR", os.path.dirname(existing[0][1]))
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
