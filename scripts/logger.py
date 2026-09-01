"""
logger.py — Centralized logger for dc-comics-ai.

Writes timestamped, leveled log lines to both stdout (for the agent's
shell to see, keeping it alive) and to a dated log file under LOGS_DIR.

Usage:
    from scripts.logger import get_logger
    log = get_logger("process_cbz")
    log.step("Extracting images")
    log.ok("Done — 24 pages")
    log.warn("No GTIN found")
    log.error("Corrupt archive")
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

LEVELS = {
    "STEP":  "-->",
    "OK":    " OK",
    "WARN":  "WRN",
    "ERROR": "ERR",
    "INFO":  "   ",
}


class Logger:
    def __init__(self, name: str):
        self.name = name
        self._file = None
        self._open_log_file()

    def _open_log_file(self):
        now = datetime.datetime.now()
        day_dir = os.path.join(config.LOGS_DIR, now.strftime("%Y-%m-%d"))
        os.makedirs(day_dir, exist_ok=True)
        log_path = os.path.join(day_dir, now.strftime("%H%M%S") + f"_{self.name}.log")
        self._file = open(log_path, "a", buffering=1)  # line-buffered

    def _write(self, level: str, message: str):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        tag = LEVELS.get(level, "   ")
        line = f"[{ts}] {tag} [{self.name}] {message}"
        # stdout: flush immediately so the shell sees it and stays alive
        print(line, flush=True)
        if self._file:
            print(line, file=self._file, flush=True)

    def step(self, msg: str):  self._write("STEP", msg)
    def ok(self, msg: str):    self._write("OK",   msg)
    def warn(self, msg: str):  self._write("WARN", msg)
    def error(self, msg: str): self._write("ERROR", msg)
    def info(self, msg: str):  self._write("INFO", msg)

    def close(self):
        if self._file:
            self._file.close()
            self._file = None


def get_logger(name: str) -> Logger:
    return Logger(name)
