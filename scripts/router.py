"""
router.py — Deterministic folder routing for dc-comics-ai.

Usage:
    python3 scripts/router.py resolve <pesquisa.json>
    python3 scripts/router.py list-nuclei
    python3 scripts/router.py list-characters --nucleus <name>
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

from scripts import biblioteca as bib  # noqa: E402


# ---------------------------------------------------------------------------
# Disk discovery
# ---------------------------------------------------------------------------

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
            # Check if this directory contains character subfolders
            has_char_subdirs = False
            try:
                for child in os.scandir(entry.path):
                    if child.is_dir() and not child.name.startswith("_"):
                        # A character folder contains series folders or _oneshots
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


# ---------------------------------------------------------------------------
# Path builders
# ---------------------------------------------------------------------------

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


# Nuclei where series go directly under the nucleus folder (no character subfolder).
# These are nuclei where the main character rotates across the editorial run
# and forcing a single character subfolder would be misleading.
NUCLEI_SEM_PERSONAGEM = {
    "Lanternas",
    "Liga da Justiça",
    "Titãs",
    "Lobo",
    "Caçador de Marte",
    "Katar Hol",
    "Vigilante",
    "Slade Wilson",
    "Vril Dox",
    "Zatanna",
}


def _resolve_path(meta: dict) -> dict:
    """
    Given the 'metadados' dict from a research JSON, return the full
    destination path for the processed CBZ.

    Returns a dict with keys:
        destino       — absolute path to the output .cbz
        pasta_serie   — absolute path to the series/oneshot folder
        nova_pasta    — True if the destination folder doesn't exist yet
        nova_serie    — True if the series folder doesn't exist yet
        aviso         — warning string or None
    """
    filename: str = _safe_fs_name(meta.get("filename", "").strip())
    if not filename.endswith(".cbz"):
        filename = filename + ".cbz"

    nucleo: str | None     = meta.get("nucleo")
    personagem: str | None = meta.get("personagem")
    serie: str | None      = meta.get("serie")
    oneshot: bool          = bool(meta.get("oneshot", False))
    crossover: bool        = bool(meta.get("crossover", False))
    year_start: str | None = meta.get("volume")          # volume = year of issue #1
    year_end: str | None   = meta.get("year_end")        # year the series ended
    status: str | None     = meta.get("status")          # status of the series

    aviso = None

    # ------------------------------------------------------------------
    # Case: multi-character crossover series (protagonists from different nuclei)
    # ------------------------------------------------------------------
    if crossover:
        folder = os.path.join(
            config.LIBRARY_DIR,
            "_crossovers",
            _series_folder_name(serie, year_start, status, year_end) if serie else "_crossovers",
        )
        destino = os.path.join(folder, filename)
        nova_pasta = not os.path.isdir(folder)
        return {
            "destino": destino,
            "pasta_serie": folder,
            "nova_pasta": nova_pasta,
            "nova_serie": nova_pasta,
            "aviso": aviso,
        }

    # ------------------------------------------------------------------
    # Case: no single owner (no nucleus and no character)
    # ------------------------------------------------------------------
    if nucleo is None and personagem is None:
        # A numbered title is a series even when nobody owns it: an event
        # mini-series (The Final Night), a multi-volume TPB collection
        # (A Saga do Batman - Fase 1) or an unowned ongoing. It gets a real
        # series folder under _crossovers, like any other series. A lone
        # collectible or a true one-shot has no issue number and stays flat
        # in _oneshots.
        if serie and not oneshot and bib.parse_name(filename)["kind"] != "other":
            folder = os.path.join(
                config.LIBRARY_DIR,
                "_crossovers",
                _series_folder_name(serie, year_start, status, year_end),
            )
            nova_pasta = not os.path.isdir(folder)
            return {
                "destino": os.path.join(folder, filename),
                "pasta_serie": folder,
                "nova_pasta": nova_pasta,
                "nova_serie": nova_pasta,
                "aviso": aviso,
            }

        folder = os.path.join(config.LIBRARY_DIR, "_oneshots")
        destino = os.path.join(folder, filename)
        nova_pasta = not os.path.isdir(folder)
        return {
            "destino": destino,
            "pasta_serie": folder,
            "nova_pasta": nova_pasta,
            "nova_serie": False,
            "aviso": aviso,
        }

    # ------------------------------------------------------------------
    # Case: one-shot belonging to a character
    # ------------------------------------------------------------------
    if oneshot:
        if nucleo and nucleo in NUCLEI_SEM_PERSONAGEM:
            folder = os.path.join(config.LIBRARY_DIR, nucleo, "_oneshots")
        elif nucleo:
            folder = os.path.join(config.LIBRARY_DIR, nucleo, personagem, "_oneshots")
        else:
            # Character without a nucleus (e.g. Lobo, Vigilante)
            folder = os.path.join(config.LIBRARY_DIR, personagem, "_oneshots")
        destino = os.path.join(folder, filename)
        nova_pasta = not os.path.isdir(folder)
        return {
            "destino": destino,
            "pasta_serie": folder,
            "nova_pasta": nova_pasta,
            "nova_serie": False,
            "aviso": aviso,
        }

    # ------------------------------------------------------------------
    # Case: regular series issue / TPB / annual belonging to a character
    # ------------------------------------------------------------------
    if not serie:
        return {
            "erro": "missing_serie",
            "mensagem": "Field 'serie' is required for non-oneshot, non-crossover files.",
        }

    if nucleo and nucleo in NUCLEI_SEM_PERSONAGEM:
        # Series goes directly under the nucleus folder — no character subfolder
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            nucleo,
            _series_folder_name(serie, year_start, status, year_end),
        )
    elif nucleo:
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            nucleo,
            personagem,
            _series_folder_name(serie, year_start, status, year_end),
        )
    else:
        # Character without a nucleus
        series_folder = os.path.join(
            config.LIBRARY_DIR,
            personagem,
            _series_folder_name(serie, year_start, status, year_end),
        )

    destino = os.path.join(series_folder, filename)
    nova_serie = not os.path.isdir(series_folder)
    nova_pasta = nova_serie

    return {
        "destino": destino,
        "pasta_serie": series_folder,
        "nova_pasta": nova_pasta,
        "nova_serie": nova_serie,
        "aviso": aviso,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def resolve(pesquisa: dict) -> dict:
    """
    Given a full research JSON dict, return the routing result.

    If the destination file already exists on disk, returns an error dict
    with key 'erro': 'reprocessamento'.

    Read-only by design: this never creates a folder. `nova_serie` is derived
    from the filesystem, so a resolve that pre-created the destination folder
    (e.g. a resolver_destino.sh preflight) would make a later conversion see
    `nova_serie: false` and skip series.json creation. The destination folder
    is created by process_cbz.py Step 9, at the moment the CBZ is moved.
    """
    meta = pesquisa.get("metadados", {})
    result = _resolve_path(meta)

    if "erro" in result:
        return result

    destino = result["destino"]

    # Reprocessing guard
    if os.path.exists(destino):
        return {
            "erro": "reprocessamento",
            "destino": destino,
            "mensagem": "File already exists at destination. Not processing again.",
        }

    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cmd_resolve(args):
    path = args.json
    with open(path) as f:
        pesquisa = json.load(f)
    result = resolve(pesquisa)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _cmd_list_nuclei(args):
    nuclei = _discover_nuclei()
    print(json.dumps(nuclei, ensure_ascii=False, indent=2))


def _cmd_list_characters(args):
    chars = _discover_characters(args.nucleus)
    print(json.dumps(chars, ensure_ascii=False, indent=2))


def main():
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
    args.func(args)


if __name__ == "__main__":
    main()
