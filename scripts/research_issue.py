"""
research_issue.py — research ONE comic issue and produce its research artifact.

Replaces the `@issue-researcher` agent: same brief, same skill (now
`prompts/issue-research.txt`), same tool surface, but driven by
`scripts.llm.agent` instead of the OpenCode runtime.

Usage:
    python3 scripts/research_issue.py --brief <brief_NN.md> [--cover-mode sidecar|none]
                                      [--language <bcp47|unknown>] [--model M]
                                      [--max-steps 40]

Stdout: the agent's final RESULT block, then a `VALIDATOR:` line.
Exit codes: 0 artifact valid · 1 bad usage · 2 research/validation failed.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log  # noqa: E402
from scripts.llm import agent  # noqa: E402

PROMPT_PATH = os.path.join(ROOT, "prompts", "issue-research.txt")

with open(PROMPT_PATH, encoding="utf-8") as _fh:
    SYSTEM_PROMPT = _fh.read().strip()


def json_path_of(brief: str) -> str:
    with open(brief, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    match = re.search(r"^JSON_PATH:\s*(.+)$", text, flags=re.M)
    return match.group(1).strip() if match else ""


def transcript_path(brief: str) -> str:
    try:
        import config
        base = getattr(config, "LOGS_DIR", "") or os.path.join(ROOT, ".data", "logs")
    except Exception:  # noqa: BLE001 - transcript is best-effort
        base = os.path.join(ROOT, ".data", "logs")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", os.path.basename(brief))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return os.path.join(base, "transcripts", f"research-{slug}-{stamp}.jsonl")


def validate(path: str) -> tuple[int, str]:
    if not path or not os.path.exists(path):
        return 2, f"artifact missing: {path or '(no JSON_PATH in brief)'}"
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "validate_json.sh"), path],
        cwd=ROOT, capture_output=True, text=True,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


def run_fixers(path: str) -> tuple[int, str]:
    """Deterministic tag fixers (scripts/fixers.py) for a failing artifact."""
    if not path or not os.path.exists(path):
        return 2, ""
    proc = subprocess.run(
        ["bash", os.path.join(ROOT, "scripts", "cli", "fixers.sh"), path],
        cwd=ROOT, capture_output=True, text=True,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Research one comic issue.")
    parser.add_argument("brief", nargs="?", help="brief_NN.md path")
    parser.add_argument("--brief", dest="brief_opt", default="")
    parser.add_argument("--cover-mode", choices=("sidecar", "none"), default="sidecar")
    parser.add_argument("--language", default="unknown")
    parser.add_argument("--model", default="")
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--no-retry", action="store_true",
                        help="do not re-run the researcher on a validation failure")
    args = parser.parse_args(argv)

    brief = args.brief or args.brief_opt
    if not brief or not os.path.exists(brief):
        print(f"Usage: {sys.argv[0]} --brief <brief_NN.md>", file=sys.stderr)
        return 1

    user = (
        f"COVER_MODE={args.cover_mode}\n"
        f"BRIEF={os.path.abspath(brief)}\n"
        f"LANGUAGE={args.language}\n"
    )
    log(f"[-->] researching {os.path.basename(brief)} "
        f"(cover={args.cover_mode}, language={args.language})")

    def on_event(event: str, data: dict) -> None:
        if event == "step":
            log(f"[-->] step {data.get('step')} · tools={data.get('tools')} "
                f"chars={data.get('chars')}")
        elif event == "tool":
            log(f"    tool: {data.get('name')}")

    prompt = user
    attempts = 1 if args.no_retry else 2
    code, out = 2, ""
    for attempt in range(1, attempts + 1):
        try:
            final = agent.run(
                system=SYSTEM_PROMPT,
                prompt=prompt,
                model=args.model or None,
                max_steps=args.max_steps,
                transcript=transcript_path(brief),
                on_event=on_event,
            )
        except agent.AgentError as exc:
            log(f"[ERROR] {exc}")
            return 2

        print(final.strip())

        if re.search(r"(?:^|JSON:\s*)ERROR\b", final, flags=re.M):
            log("[ERROR] the researcher reported ERROR — artifact not trusted")
            return 2

        path = json_path_of(brief)
        code, out = validate(path)
        if code != 0:
            log(f"[-->] validation failed (attempt {attempt}) — running fixers")
            fcode, fout = run_fixers(path)
            for line in fout.splitlines():
                log(line)
            if fcode == 0:
                code, out = validate(path)
        if code == 0:
            print("VALIDATOR: ok")
            return 0
        if attempt < attempts:
            log("[-->] retrying the researcher with the validator findings")
            prompt = (
                f"{user}\n"
                "Your previous attempt failed validation:\n"
                f"{out}\n\n"
                "Fix the artifact at JSON_PATH and answer with the RESULT block again."
            )

    print("VALIDATOR: fail")
    for line in out.splitlines():
        log(line)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
