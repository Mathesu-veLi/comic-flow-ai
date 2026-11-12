"""
plan_order.py — plan reading-order changes (replaces @order-planner).

Same contract as the old agent: a mode (place / backfill / extend), the same
input block, and a final RESULT block. It only writes the proposal JSON — never
applies it. The model is called once, directly, through `scripts.llm.client`;
there is no tool-calling loop.

Usage:
    python3 scripts/plan_order.py --cbz <a.cbz> [--cbz <b.cbz>] [--targets t1,t2] \
        --proposal /tmp/order/grupo.json
    python3 scripts/plan_order.py --mode backfill --track <id> --until <unit> \
        --proposal /tmp/order/x.json
    python3 scripts/plan_order.py --mode extend --track <id> --from <unit> \
        [--to YYYY-MM] --proposal /tmp/order/y.json
    python3 scripts/plan_order.py --input <block.txt>     # KEY=VALUE block

Exit codes: 0 proposal OK / ALREADY_PLACED · 1 usage · 2 ERROR.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log  # noqa: E402
from scripts.llm import client  # noqa: E402

PROMPT_PATH = os.path.join(ROOT, "prompts", "order-research.txt")

with open(PROMPT_PATH, encoding="utf-8") as _fh:
    SYSTEM_PROMPT = _fh.read().strip()


def build_input(args: argparse.Namespace) -> str:
    if args.input:
        with open(args.input, encoding="utf-8") as fh:
            return fh.read().strip()
    lines = []
    mode = args.mode
    if mode == "backfill":
        if not (args.track and args.until):
            raise SystemExit("backfill needs --track and --until")
        lines += ["MODE=backfill", f"TRACK={args.track}", f"UNTIL={args.until}"]
    elif mode == "extend":
        if not (args.track and args.from_):
            raise SystemExit("extend needs --track and --from")
        lines += ["MODE=extend", f"TRACK={args.track}", f"FROM={args.from_}"]
        if args.to:
            lines.append(f"TO={args.to}")
    else:
        targets = ",".join(args.targets) if args.targets else "none"
        lines.append(f"TARGETS={targets}")
        for cbz in args.cbz:
            lines.append(f"CBZ={os.path.abspath(cbz)}")
    lines.append(f"PROPOSAL={os.path.abspath(args.proposal)}")
    return "\n".join(lines)


def result_of(final: str) -> str:
    match = re.search(r"^RESULT:\s*(\w+)", final, flags=re.M)
    return match.group(1).upper() if match else ""


def _proposal_path(final: str, fallback: str) -> str:
    match = re.search(r"^PROPOSAL:\s*(\S+)", final, flags=re.M)
    if match:
        return match.group(1).strip()
    return fallback


def _write_proposal(final: str, path: str) -> bool:
    """Extract a fenced JSON proposal from the model's answer and write it."""
    try:
        data = client.extract_json(final)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    try:
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    except OSError:
        return False
    return True


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Plan reading-order changes.")
    parser.add_argument("--mode", choices=("place", "backfill", "extend"),
                        default="place")
    parser.add_argument("--cbz", action="append", default=[])
    parser.add_argument("--targets", action="append", default="",
                        help="comma-separated target ids (repeatable)")
    parser.add_argument("--track", default="")
    parser.add_argument("--until", default="")
    parser.add_argument("--from", dest="from_", default="")
    parser.add_argument("--to", default="")
    parser.add_argument("--proposal", default="")
    parser.add_argument("--input", default="", help="KEY=VALUE block file")
    parser.add_argument("--model", default="")
    parser.add_argument("--max-steps", type=int, default=60,
                        help="kept for compatibility; single-turn call")
    args = parser.parse_args(argv)

    if not args.proposal and not args.input:
        print(f"Usage: {sys.argv[0]} --cbz <file> --proposal <path>", file=sys.stderr)
        return 1
    try:
        block = build_input(args)
    except SystemExit as exc:
        print(f"Usage error: {exc}", file=sys.stderr)
        return 1

    log(f"[-->] planning order ({args.mode}): "
        f"{os.path.basename(args.proposal) or os.path.basename(args.input)}")
    try:
        resp = client.chat([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": block},
        ], model=args.model or None)
    except client.LLMError as exc:
        log(f"[ERROR] {exc}")
        return 2

    final = client.content_of(resp)
    print(final.strip())
    status = result_of(final)
    if status in ("OK", "ALREADY_PLACED"):
        proposal = _proposal_path(final, args.proposal)
        if proposal and not os.path.exists(proposal):
            # The model is expected to emit the proposal as a fenced JSON
            # block; persist it here so the orchestrator can apply it.
            if not _write_proposal(final, proposal):
                log(f"[ERROR] RESULT says {status} but no proposal JSON was "
                    f"returned and {proposal} does not exist")
                return 2
        if proposal and not os.path.exists(proposal):
            log(f"[ERROR] RESULT says {status} but the proposal file is missing")
            return 2
        return 0
    if not status:
        log("[ERROR] the planner did not return a RESULT line")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
