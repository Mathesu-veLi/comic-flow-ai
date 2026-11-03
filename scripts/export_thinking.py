"""
export_thinking.py — Dump one agent transcript (JSONL) to Markdown.

Why: an issue-researcher run can take 10+ minutes with nothing visible of where
the time goes. `scripts/llm/agent.py` writes one JSONL transcript per run
(start, every step's content/tool calls, every tool result, end); this reads
ONE transcript and prints it in chronological order.

Usage:
    python3 scripts/export_thinking.py <transcript.jsonl> [--out FILE] [--full]
    python3 scripts/export_thinking.py --latest [--out FILE]

    <transcript>   a `.jsonl` file written by scripts/llm/agent.py
    --latest       most recently modified transcript under <LOGS_DIR>/transcripts
    --dir DIR      directory used by --latest (default: <LOGS_DIR>/transcripts)
    --out FILE     write here instead of stdout
    --full         do not truncate step content / tool outputs
    --no-tools     reasoning/content only

Exit codes: 0 ok · 1 error/not found.
"""

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

CONTENT_MAX = 4000
TOOL_OUT_MAX = 400


def _transcripts_dir() -> str:
    try:
        import config  # type: ignore
        base = getattr(config, "LOGS_DIR", "") or os.path.join(ROOT, ".data", "logs")
    except Exception:
        base = os.path.join(ROOT, ".data", "logs")
    return os.path.join(base, "transcripts")


def _latest(directory: str) -> str:
    files = glob.glob(os.path.join(directory, "*.jsonl"))
    if not files:
        raise SystemExit(f"ERRO: no transcript found in {directory}")
    return max(files, key=os.path.getmtime)


def _truncate(text: str, limit: int, full: bool) -> str:
    text = (text or "").strip()
    if full or len(text) <= limit:
        return text
    return text[:limit] + f"\n… ({len(text) - limit} chars omitted)"


def render(path: str, full: bool = False, include_tools: bool = True) -> str:
    lines: list[str] = [f"# Transcript — {os.path.basename(path)}", ""]
    seconds = None
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                event = json.loads(raw)
            except ValueError:
                lines.append(raw)
                continue
            kind = event.get("event")
            if kind == "start":
                if event.get("model"):
                    lines.append(f"model: `{event['model']}`")
                prompt = _truncate(event.get("prompt", ""), CONTENT_MAX, full)
                if prompt:
                    lines += ["", "## Prompt", "", "```", prompt, "```"]
            elif kind == "step":
                lines += ["", f"## Step {event.get('step', '?')}"]
                content = _truncate(event.get("content", ""), CONTENT_MAX, full)
                if content:
                    lines += ["", content]
                for call in event.get("tool_calls") or []:
                    fn = call.get("function") or {}
                    args = str(fn.get("arguments", ""))
                    if not full and len(args) > TOOL_OUT_MAX:
                        args = args[:TOOL_OUT_MAX] + " …"
                    lines += ["", f"- call `{fn.get('name', '?')}`: `{args}`"]
                if event.get("finish_reason"):
                    lines.append(f"- finish_reason: `{event['finish_reason']}`")
            elif kind == "tool" and include_tools:
                output = _truncate(event.get("output", ""), TOOL_OUT_MAX, full)
                lines += ["", f"### tool `{event.get('name', '?')}` "
                              f"({event.get('status', '?')})", "", "```", output, "```"]
            elif kind == "end":
                seconds = event.get("seconds")
    if seconds is not None:
        lines += ["", f"_elapsed: {float(seconds):.1f}s_"]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Dump one transcript JSONL to Markdown.")
    parser.add_argument("transcript", nargs="?")
    parser.add_argument("--latest", action="store_true")
    parser.add_argument("--dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--no-tools", action="store_true")
    args = parser.parse_args(argv)

    if args.latest:
        path = _latest(args.dir or _transcripts_dir())
    elif args.transcript:
        path = args.transcript
    else:
        print(f"Usage: {sys.argv[0]} <transcript.jsonl> | --latest", file=sys.stderr)
        return 1
    if not os.path.exists(path):
        print(f"ERRO: transcript não encontrado: {path}", file=sys.stderr)
        return 1

    text = render(path, full=args.full, include_tools=not args.no_tools)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"[ OK] {args.out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
