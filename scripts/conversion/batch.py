"""
batch.py — Deterministic batch helpers. Everything here is work an LLM used to do
turn-by-turn (extract covers, fetch + parse fandom wikitext, build montages, write
sidecars, convert) and is now one script call.

Usage:
    python3 scripts/conversion/batch.py prepare <raw>... [--wiki-prefix P] [--wiki-title N=Title]
                                      [--series <Nome>] [--collection <N>=<Prefix_> <nums>]
                                      [--no-montage] [--language pt-BR] [--id ID]
    python3 scripts/conversion/batch.py wikitext --prefix P N... [--out DIR] [--title N=Title]
    python3 scripts/conversion/batch.py sidecars <manifest.json> <covers.json>
    python3 scripts/conversion/batch.py convert <slug>.json... [--jobs 2]
    python3 scripts/conversion/batch.py extract [--dry-run]

All state of a batch lives in /tmp/comic-flow-ai/lotes/<id>/ (manifest.json, briefs,
montages, wikitext cheat sheets). Exit codes: 0 ok · 1 error/blocked · 2 partial.
"""

# Re-export everything from the split sub-modules for backward compatibility.
from scripts.conversion.wikitext import (
    _FIELD_RE,
    _LINK_RE,
    _SECTION_NON_CHAR,
    _strip_markup,
    _base_name,
    _parse_appearing,
    parse_issue,
    render_cheatsheet,
    fetch_wikitext,
    issue_number,
    _page_number,
    wikitext_job,
    _parse_overrides,
    _parse_collection,
    collection_sheet,
    cmd_wikitext,
)
from scripts.conversion.montage import (
    _run_montage,
    _write_brief,
    _set_sidecar_section,
    cmd_sidecars,
    COLORS,
    MONTAGE_MAX_W,
)
from scripts.conversion.zip_utils import (
    _classify_zip,
    _expand_zip,
    expand_batch_zips,
    cmd_extract,
    RAW_EXTS,
    JUNK_EXTS,
    JUNK_NAMES,
    MAX_ZIP_PASSES,
)
from scripts.conversion.convert import (
    _validate,
    _resolve_raw,
    _convert_one,
    convert_all,
    cmd_convert,
)
from scripts.conversion.prepare import (
    _slug,
    _already_processed,
    cmd_prepare,
)

from scripts.cli.progress import log
import argparse
import sys

LOTES_DIR = "/tmp/comic-flow-ai/lotes"
MAX_FILES = 10


def main() -> None:
    p = argparse.ArgumentParser(description="Deterministic batch helpers.")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("prepare")
    a.add_argument("files", nargs="+")
    a.add_argument("--wiki-prefix", default="", help="fandom page prefix, e.g. Nightwing_Vol_4_")
    a.add_argument("--wiki-title", action="append", help="N=Exact_Title override (annuals/specials)")
    a.add_argument(
        "--collection",
        action="append",
        default=[],
        help="IDX=Prefix_ N1 N2 … — one combined sheet for a collected edition (TPB/Omnibus)",
    )
    a.add_argument(
        "--series",
        default="",
        help="series name: inlines the cached series_info into every brief",
    )
    a.add_argument("--no-montage", action="store_true", help="skip image montages (VISION_MODE=none)")
    a.add_argument(
        "--language",
        default="",
        help="supported BCP 47 edition-language override; skips Tesseract detection",
    )
    a.add_argument("--id", default="")
    a.set_defaults(fn=cmd_prepare)

    w = sub.add_parser("wikitext")
    w.add_argument("numbers", nargs="+")
    w.add_argument("--prefix", required=True)
    w.add_argument("--title", action="append")
    w.add_argument("--out", default="")
    w.set_defaults(fn=cmd_wikitext)

    s = sub.add_parser("sidecars")
    s.add_argument("manifest")
    s.add_argument("covers")
    s.set_defaults(fn=cmd_sidecars)

    c = sub.add_parser("convert")
    c.add_argument("jsons", nargs="+")
    c.add_argument("--jobs", type=int, default=2)
    c.set_defaults(fn=cmd_convert)

    d = sub.add_parser("extract")
    d.add_argument("--dry-run", action="store_true", help="classify only, extract nothing")
    d.set_defaults(fn=cmd_extract)

    args = p.parse_args()
    log(f"[-->] batch {args.cmd}")
    try:
        code = args.fn(args)
        log(f"[{'OK' if code == 0 else 'WARN'}] batch {args.cmd} finished (exit {code})")
        sys.exit(code)
    except Exception as exc:
        log(f"[ERROR] batch {args.cmd}: {type(exc).__name__}: {exc}")
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
