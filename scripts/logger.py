"""
logger.py — Centralized, persistent logger for dc-comics-ai.

Every invocation of a script writes its own log file under
`LOGS_DIR/YYYY-MM-DD/` (one file per process, named with time, pid and
script) and keeps the existing human-readable stdout output.

Why: scripts used to print progress only, so once a terminal/agent call
ended the steps were gone. Now every phase and every error stays on disk,
even when the script runs inside the pipeline or in the background.

Usage:
    from scripts.logger import get_logger
    log = get_logger("process_cbz")
    log.step("Extracting images")
    log.ok("Done — 24 pages")
    log.warn("No GTIN found")
    log.error("Corrupt archive")
    log.note("file-only diagnostic line")

`note()` writes only to the log file (useful for scripts whose stdout is a
machine-readable payload such as JSON).

The file itself is opened lazily on the first log call. Set `DC_LOGS_DIR`
to override `config.LOGS_DIR` (used by tests/CLI wrappers). Uncaught
exceptions are appended to the log file before the normal traceback.
"""

from __future__ import annotations

import datetime
import os
import re
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

LEVELS = {
    "STEP":  "-->",
    "OK":    " OK",
    "WARN":  "WRN",
    "ERROR": "ERR",
    "INFO":  "   ",
}

_STATE: dict = {"initialized": False, "path": None, "name": None}


def _sanitize(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name or "")).strip("-.")
    return cleaned or "python"


def _script_name() -> str:
    """Name for the log file: script basename, or DC_LOG_NAME for heredocs."""
    env_name = os.environ.get("DC_LOG_NAME", "").strip()
    argv0 = sys.argv[0] if sys.argv else ""
    base = os.path.basename(argv0) if argv0 else ""
    if base and base not in ("-", "-c", "python", "python3") and not argv0.startswith("-"):
        if base.endswith(".py"):
            base = base[:-3]
        return _sanitize(base)
    return _sanitize(env_name or "python")


def logs_dir() -> str:
    """Directory holding all log files (env override, config.LOGS_DIR, fallback)."""
    env = os.environ.get("DC_LOGS_DIR", "").strip()
    if env:
        return env
    try:
        import config  # late import: tests install a fake config module
        path = getattr(config, "LOGS_DIR", "") or ""
        if path:
            return path
    except Exception:  # noqa: BLE001 - logging must never break a script
        pass
    return os.path.join(ROOT, ".data", "logs")


def _run_id() -> str | None:
    """Run ID shared by every process of one pipeline invocation.

    When set (by ``pipeline.py``) all processes write to a single
    ``logs/<RUN_ID>.log`` file instead of one file per process per day.
    """
    return os.environ.get("DC_RUN_ID", "").strip() or None


def _install_excepthook() -> None:
    old = sys.excepthook
    if getattr(old, "_dc_logging_hook", False):
        return

    def hook(exc_type, exc, tb):  # pragma: no cover - only on crashes
        path = _STATE.get("path")
        if path:
            try:
                ts = datetime.datetime.now().strftime("%H:%M:%S")
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(f"[{ts}] ERR [logger] uncaught {exc_type.__name__}: {exc}\n")
                    fh.write("".join(traceback.format_exception(exc_type, exc, tb)))
            except OSError:
                pass
        old(exc_type, exc, tb)

    hook._dc_logging_hook = True  # type: ignore[attr-defined]
    sys.excepthook = hook


def _ensure_file(hint: str | None = None) -> str | None:
    """Create the log file once and return its path.

    When ``DC_RUN_ID`` is set (by ``pipeline.py``) every process of the same
    run writes to a single ``logs/<RUN_ID>.log`` file instead of one file per
    process per day.
    """
    if _STATE["initialized"]:
        return _STATE["path"]
    _STATE["initialized"] = True

    rid = _run_id()
    if rid:
        name = _sanitize(rid)
        _STATE["name"] = name
        log_root = logs_dir()
        path = os.path.join(log_root, f"{name}.log")
        now = datetime.datetime.now()
        try:
            os.makedirs(log_root, exist_ok=True)
            if not os.path.exists(path):
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(
                        f"# {now.strftime('%F %T')} start run={name} "
                        f"pid={os.getpid()} cwd={os.getcwd()}\n"
                    )
        except OSError:
            _STATE["path"] = None
            return None
        _STATE["path"] = path
        _install_excepthook()
        return path

    name = _script_name()
    if name == "python" and hint:
        name = _sanitize(hint)
    _STATE["name"] = name

    now = datetime.datetime.now()
    day_dir = os.path.join(logs_dir(), now.strftime("%Y-%m-%d"))
    filename = f"{now.strftime('%H%M%S')}_{os.getpid()}_{name}.log"
    path = os.path.join(day_dir, filename)
    try:
        os.makedirs(day_dir, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(
                f"# {now.strftime('%F %T')} start script={name} "
                f"pid={os.getpid()} cwd={os.getcwd()}\n"
            )
    except OSError:
        _STATE["path"] = None
        return None
    _STATE["path"] = path
    _install_excepthook()
    return path


class Logger:
    def __init__(self, name: str | None = None):
        self.name = _sanitize(name) if name else _script_name()
        self.path = _ensure_file(name)

    def _line(self, level: str, message: str) -> str:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        tag = LEVELS.get(level, "   ")
        return f"[{ts}] {tag} [{self.name}] {message}"

    def _append(self, line: str) -> None:
        path = _STATE.get("path")
        if not path:
            return
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def _write(self, level: str, message: str, console: bool = True,
               raw_console: bool = False) -> None:
        line = self._line(level, message)
        if console:
            print(message if raw_console else line, flush=True)
        self._append(line)

    def step(self, msg: str, console: bool = True):
        self._write("STEP", msg, console=console)

    def ok(self, msg: str, console: bool = True):
        self._write("OK", msg, console=console)

    def warn(self, msg: str, console: bool = True):
        self._write("WARN", msg, console=console)

    def error(self, msg: str, console: bool = True):
        self._write("ERROR", msg, console=console)

    def info(self, msg: str, console: bool = True):
        self._write("INFO", msg, console=console)

    def note(self, msg: str):
        """File-only informational line (never pollutes stdout)."""
        self._write("INFO", msg, console=False)

    def raw(self, msg: str = ""):
        """Print `msg` unchanged and persist a timestamped copy."""
        self._write("INFO", msg, console=True, raw_console=True)

    def file(self, msg: str = ""):
        """Persist a line without printing it to stdout."""
        self._write("INFO", msg, console=False)

    def close(self):
        # We append per line, so there is no handle to close; kept for API
        # compatibility with existing callers.
        return None


def get_logger(name: str | None = None) -> Logger:
    return Logger(name)


# Convenience helpers for scripts that do not need a named logger object.
def step(msg: str, console: bool = True): return get_logger().step(msg, console=console)
def ok(msg: str, console: bool = True): return get_logger().ok(msg, console=console)
def warn(msg: str, console: bool = True): return get_logger().warn(msg, console=console)
def error(msg: str, console: bool = True): return get_logger().error(msg, console=console)
def info(msg: str, console: bool = True): return get_logger().info(msg, console=console)
def note(msg: str): return get_logger().note(msg)
def raw(msg: str = ""): return get_logger().raw(msg)
