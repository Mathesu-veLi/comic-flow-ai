"""
progress.py — step logging for the long-running scripts in scripts/cli/.

Why this exists: OpenCode's bash tool (and any terminal) shows nothing while a
script is quiet, and a run that prints only its final report looks hung. Every
CLI script that touches more than a handful of files must emit a line while it
works — one line per phase, plus a periodic heartbeat for the per-item loop —
so the caller always sees progress and never hits a silent timeout.

Rules (see scripts/cli/README.md → Notes):
  * `log()`  — announce a phase: start, plan, apply, summary.
  * `beat()` — heartbeat inside a per-item loop; prints on item 1, on the last
    item and every `every` items. Pass `every=1` for short loops.
  * Everything goes to stdout with `flush=True`; nothing is buffered.
  * Keep `[ OK]` / `[ERRO]` / `[AVISO]` prefixes consistent with the other
    CLI scripts so the output stays greppable.

Usage inside a heredoc (`sys.path` already contains the project root):
    from scripts.cli.progress import log, beat
    log(f"[-->] auditing {n} folders")
    for i, folder in enumerate(folders, 1):
        beat(i, n, "pasta")
"""

import sys

__all__ = ["log", "beat"]


def log(msg=""):
    """Print one phase line immediately (never buffered)."""
    print(msg, flush=True)


def beat(i, total, label="item", every=10, prefix="[-->]"):
    """Heartbeat: item 1, item `total`, and every `every`-th item."""
    if total <= 0:
        return
    if i == 1 or i == total or i % every == 0:
        log(f"{prefix} {label} {i}/{total}")
