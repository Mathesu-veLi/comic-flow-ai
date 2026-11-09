"""
router.py — Deterministic folder routing for dc-comics-ai.

Usage:
    python3 scripts/router.py resolve <slug>.json
    python3 scripts/router.py list-nuclei
    python3 scripts/router.py list-characters --nucleus <name>
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config # noqa: E402

from scripts import library as bib# noqa: E402
from scripts import series_registry # noqa: E402
from scripts import vocabulary # noqa: E402
from scripts.schema import normalize_research # noqa: E402
from scripts.logger import get_logger  # noqa: E402



def _discover_nuclei() -> list[str]:
    """
    Return nucleus names found on disk.
    A nucleus is a direct child of LIBRARY_DIR whose immediate children are
    themselves directories (i.e., it contains character subfolders, not series
    folders directly).

    Special folders (_oneshots, _crossovers) are excluded.
    """
    nuclei = []
    try:
        for entry in os.scandir(config.LIBRARY_DIR):
            if not entry.is_dir() or entry.name.startswith("_"):
                continue
            has_char_subdirs = False
            try:
                for child in os.scandir(entry.path):
                    if child.is_dir() and not child.name.startswith("_"):
                        has_char_subdirs = True
                        break
            except PermissionError:
                pass
            if has_char_subdirs:
                nuclei.append(entry.name)
    except FileNotFoundError:
        pass
    return sorted(nuclei)


def _discover_characters(nucleus: str) -> list[str]:
    """Return character subfolder names found under a nucleus directory."""
    nucleus_path = os.path.join(config.LIBRARY_DIR, nucleus)
    characters = []
    try:
        for entry in os.scandir(nucleus_path):
            if entry.is_dir() and not entry.name.startswith("_"):
                characters.append(entry.name)
    except FileNotFoundError:
        pass
    return sorted(characters)



def _safe_fs_name(name: str) -> str:
    """Map a series/file name onto characters the filesystem actually allows.

    The library lives on an NTFS volume, where ':' cannot appear in a name at
    all. Metadata keeps the publisher's original ':' — <Series> and
    series.json `name` are unchanged — but on-disk names use ' - ' instead,
    which is what 55 of the 56 ':' series already do on disk.
    """
    return name.replace(": ", " - ").replace(":", "-")


def _series_folder_name(
    serie: str,
    year_start: str | None,
    status: str | None = None,
    year_end: str | None = None,
) -> str:
    """Format the series folder name.

    Ongoing:        'Series Name (YYYY-)'
    Ended, span:    'Series Name (YYYY-YYYY)'
    Ended, 1 year:  'Series Name (YYYY)'
    No year:        'Series Name'

    `year_end` is the year the series ended and only differs from `year_start`
    for multi-year runs. One-shots never reach this function — they are routed
    to a `_oneshots/` folder, which is why a bare '(YYYY)' can only ever be a
    completed single-year series.
    """
    if not serie:
        return serie
    serie = _safe_fs_name(serie)
    if not year_start:
        return serie
    from scripts.constants import Status
    if status == Status.ENDED.value:
        end = (year_end or "").strip()
        if end and end != str(year_start).strip():
            return f"{serie} ({year_start}-{end})"
        return f"{serie} ({year_start})"
    return f"{serie} ({year_start}-)"


NUCLEI_WITHOUT_CHARACTER = frozenset(
    vocabulary.load_pack().nuclei_without_character
)


def _success(destination: str, series_folder: str, new_folder: bool, new_series: bool) -> dict:
    """Build a successful router result with the canonical English keys."""
    return {
        "destination": destination,
        "series_folder": series_folder,
        "new_folder": new_folder,
        "new_series": new_series,
        "warning": None,
    }


def _registry_target(meta: dict) -> tuple[str, str]:
    """Read-only registry lookup: (canonical display name, existing folder).

    The registry is local state; a missing or unreadable index must never break
    routing, so every failure degrades to ("", "").
    """
    try:
        record = series_registry.lookup_for(meta)
    except Exception: # noqa: BLE001 — the index is optional local state
        return "", ""
    if not record:
        return "", ""
    return series_registry.display_name(record), series_registry.existing_folder(record)


def _resolve_path(meta: dict) -> dict:
    """
    Given the 'metadata' dict from a research JSON, return the full
    destination path for the processed CBZ.

    Returns a dict with keys:
        destination    — absolute path to the output .cbz
        series_folder  — absolute path to the series/oneshot folder
        new_folder     — True if the destination folder doesn't exist yet
        new_series     — True if the series folder doesn't exist yet
        warning        — warning string or None
    """
    filename: str = _safe_fs_name(meta.get("filename", "").strip())
    if not filename.endswith(".cbz"):
        filename = filename + ".cbz"

    nucleus: str | None    = meta.get("nucleus")
    character: str | None  = meta.get("character")
    series: str | None     = meta.get("series")
    one_shot: bool         = bool(meta.get("one_shot", False))
    crossover: bool        = bool(meta.get("crossover", False))
    year_start: str | None = meta.get("volume")         # volume = year of issue #1
    year_end: str | None   = meta.get("year_end")       # year the series ended
    status: str | None     = meta.get("status")         # status of the series

    # The registry is the authority for an existing series: its canonical name
    # is displayed and its folder is reused, so a later research pass can never
    # split one series into two folders (contract section 4).
    canonical_series, known_folder = _registry_target(meta)
    if canonical_series:
        series = canonical_series

    if crossover:
        folder = known_folder or os.path.join(
            config.LIBRARY_DIR,
            "_crossovers",
            _series_folder_name(series, year_start, status, year_end) if series else "_crossovers",
        )
        destination = os.path.join(folder, filename)
        new_folder = not os.path.isdir(folder)
        return _success(destination, folder, new_folder, new_folder)

    if nucleus is None and character is None:
        if series and not one_shot and bib.parse_name(filename)["kind"] != "other":
            folder = known_folder or os.path.join(
                config.LIBRARY_DIR,
                "_crossovers",
                _series_folder_name(series, year_start, status, year_end),
            )
            new_folder = not os.path.isdir(folder)
            return _success(os.path.join(folder, filename), folder, new_folder, new_folder)

        folder = os.path.join(config.LIBRARY_DIR, "_oneshots")
        destination = os.path.join(folder, filename)
        new_folder = not os.path.isdir(folder)
        return _success(destination, folder, new_folder, False)

    if one_shot:
        if nucleus and nucleus in NUCLEI_WITHOUT_CHARACTER:
            folder = os.path.join(config.LIBRARY_DIR, nucleus, "_oneshots")
        elif nucleus:
            folder = os.path.join(config.LIBRARY_DIR, nucleus, character, "_oneshots")
        else:
            folder = os.path.join(config.LIBRARY_DIR, character, "_oneshots")
        destination = os.path.join(folder, filename)
        new_folder = not os.path.isdir(folder)
        return _success(destination, folder, new_folder, False)

    if not series:
        return {
            "error": "missing_serie",
            "message": "Field 'series' is required for non-oneshot, non-crossover files.",
        }

    if known_folder:
        series_folder = known_folder
    elif nucleus and nucleus in NUCLEI_WITHOUT_CHARACTER:
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            nucleus,
            _series_folder_name(series, year_start, status, year_end),
        )
    elif nucleus:
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            nucleus,
            character,
            _series_folder_name(series, year_start, status, year_end),
        )
    else:
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            character,
            _series_folder_name(series, year_start, status, year_end),
        )

    destination = os.path.join(series_folder, filename)
    new_series = not os.path.isdir(series_folder)

    return _success(destination, series_folder, new_series, new_series)



def resolve(pesquisa: dict) -> dict:
    """
    Given a full research JSON dict, return the routing result.

    Legacy Portuguese keys are normalized on read; the result always uses the
    English keys. If the destination file already exists on disk, returns an
    error dict with key 'error': 'already_processed'.

    Read-only by design: this never creates a folder. `new_series` is derived
    from the filesystem, so a resolve that pre-created the destination folder
    (e.g. a resolve_target.sh preflight) would make a later conversion see
    `new_series: false` and skip series.json creation. The destination folder
    is created by process_cbz.py Step 9, at the moment the CBZ is moved.
    """
    pesquisa = normalize_research(pesquisa)
    meta = pesquisa.get("metadata", {})
    result = _resolve_path(meta)

    if "error" in result:
        return result

    destination = result["destination"]

    if os.path.exists(destination):
        return {
            "error": "already_processed",
            "destination": destination,
            "message": "File already exists at destination. Not processing again.",
        }

    return result



def _cmd_resolve(args):
    log = get_logger()
    path = args.json
    log.step(f"router resolve: {path}", console=False)
    with open(path) as f:
        pesquisa = normalize_research(json.load(f))
    log.note(f"metadata: series={pesquisa.get('metadata', {}).get('series')!r} "
             f"number={pesquisa.get('metadata', {}).get('number')!r}")
    result = resolve(pesquisa)
    if result.get("error"):
        log.warn(f"resolve error: {result['error']}", console=False)
    else:
        log.ok(f"destination: {result.get('destination')}", console=False)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _cmd_list_nuclei(args):
    log = get_logger()
    log.step("router list-nuclei", console=False)
    nuclei = _discover_nuclei()
    log.ok(f"found {len(nuclei)} nuclei", console=False)
    print(json.dumps(nuclei, ensure_ascii=False, indent=2))


def _cmd_list_characters(args):
    log = get_logger()
    log.step(f"router list-characters nucleus={args.nucleus}", console=False)
    chars = _discover_characters(args.nucleus)
    log.ok(f"found {len(chars)} character(s)", console=False)
    print(json.dumps(chars, ensure_ascii=False, indent=2))


def main():
    log = get_logger()
    parser = argparse.ArgumentParser(description="Deterministic folder router for dc-comics-ai.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_resolve = sub.add_parser("resolve", help="Return destination path for a research JSON")
    p_resolve.add_argument("json", help="Path to the research JSON file")
    p_resolve.set_defaults(func=_cmd_resolve)

    p_nuclei = sub.add_parser("list-nuclei", help="List nuclei found on disk")
    p_nuclei.set_defaults(func=_cmd_list_nuclei)

    p_chars = sub.add_parser("list-characters", help="List characters under a nucleus")
    p_chars.add_argument("--nucleus", required=True)
    p_chars.set_defaults(func=_cmd_list_characters)

    args = parser.parse_args()
    log.step(f"router command={args.command}", console=False)
    args.func(args)


if __name__ == "__main__":
    main()
