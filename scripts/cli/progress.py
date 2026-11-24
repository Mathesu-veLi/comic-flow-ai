"""
progress.py — step logging for the long-running scripts in scripts/cli/.

Why this exists: OpenCode's bash tool (and any terminal) shows nothing while a
script is quiet, and a run that prints only its final report looks hung. Every
CLI script that touches more than a handful of files must emit a line while it
works — one line per phase, plus a periodic heartbeat for the per-item loop —
so the caller always sees progress and never hits a silent timeout.

Everything printed here is also appended to the process log file under
`LOGS_DIR/YYYY-MM-DD/` (via scripts.util.logger), so the full step-by-step history
stays on disk after the run.

Rules (see scripts/cli/README.md → Notes):
  * `log()`  — announce a phase: start, plan, apply, summary.
  * `beat()` — heartbeat inside a per-item loop; prints on item 1, on the last
    item and every `every` items. Pass `every=1` for short loops.
  * stdout output is preserved unchanged (callers parse it); the persistent
    copy goes to the log file with timestamp + script name.
  * Keep `[ OK]` / `[ERROR]` / `[WARN]` prefixes consistent with the other
    CLI scripts so the output stays greppable.

Usage inside a heredoc (`sys.path` already contains the project root):
    from scripts.cli.progress import log, beat
    log(f"[-->] auditing {n} folders")
    for i, folder in enumerate(folders, 1):
        beat(i, n, "folder")
"""

import os 
import sys 

ROOT =os .path .dirname (os .path .dirname (os .path .dirname (os .path .abspath (__file__ ))))
if ROOT not in sys .path :
    sys .path .insert (0 ,ROOT )

__all__ =["log","beat"]

_LOGGER =None 


def _logger ():
    global _LOGGER 
    if _LOGGER is None :
        try :
            from scripts .util .logger import get_logger 
            _LOGGER =get_logger ("progress")
        except Exception :
            _LOGGER =False 
    return _LOGGER or None 


def log (msg =""):
    """Print one phase line immediately (never buffered) and persist it."""
    print (msg ,flush =True )
    logger =_logger ()
    if logger is not None :
        logger .file (str (msg ))


def beat (i ,total ,label ="item",every =10 ,prefix ="[-->]"):
    """Heartbeat: item 1, item `total`, and every `every`-th item."""
    if total <=0 :
        return 
    if i ==1 or i ==total or i %every ==0 :
        log (f"{prefix } {label } {i }/{total }")
