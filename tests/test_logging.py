"""Persistent step logging: Python logger, progress helpers and shell helper."""

import glob
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def isolated_logs(tmp_path, monkeypatch):
    from scripts import logger
    from scripts.cli import progress

    old_state = dict(logger._STATE)
    old_progress_logger = progress._LOGGER
    logger._STATE.clear()
    logger._STATE.update({"initialized": False, "path": None, "name": None})
    progress._LOGGER = None
    monkeypatch.setenv("DC_LOGS_DIR", str(tmp_path))
    try:
        yield tmp_path
    finally:
        logger._STATE.clear()
        logger._STATE.update(old_state)
        progress._LOGGER = old_progress_logger


def _log_files(root):
    return sorted(glob.glob(os.path.join(str(root), "**", "*.log"), recursive=True))


def test_logger_persists_steps_and_keeps_file_only_notes_off_stdout(isolated_logs, capsys):
    from scripts.logger import get_logger

    log = get_logger("unit_test")
    log.step("starting work")
    log.ok("first phase done")
    log.warn("something odd")
    log.error("something failed")
    log.note("diagnostic only")
    out = capsys.readouterr().out

    assert "starting work" in out
    assert " OK [unit_test] first phase done" in out
    assert "WRN [unit_test] something odd" in out
    assert "ERR [unit_test] something failed" in out
    assert "diagnostic only" not in out

    files = _log_files(isolated_logs)
    assert len(files) == 1
    body = open(files[0], encoding="utf-8").read()
    assert "# " in body and "start script=" in body
    for fragment in ("starting work", "first phase done", "something odd",
                     "something failed", "diagnostic only"):
        assert fragment in body


def test_progress_log_and_beat_persist_without_changing_stdout(isolated_logs, capsys):
    from scripts.cli.progress import beat, log

    log("[-->] phase one")
    beat(1, 3, "item", every=1)
    beat(2, 3, "item", every=1)
    beat(3, 3, "item", every=1)
    out = capsys.readouterr().out

    assert out == (
        "[-->] phase one\n"
        "[-->] item 1/3\n"
        "[-->] item 2/3\n"
        "[-->] item 3/3\n"
    )
    files = _log_files(isolated_logs)
    assert files
    body = "\n".join(open(f, encoding="utf-8").read() for f in files)
    for fragment in ("phase one", "item 1/3", "item 2/3", "item 3/3"):
        assert fragment in body


def test_shell_log_sh_tees_output_and_records_exit_code(tmp_path):
    env = dict(os.environ, DC_LOGS_DIR=str(tmp_path))
    proc = subprocess.run(
        ["bash", "-c", 'source scripts/cli/log.sh demo; echo "hello out"; '
                       'log_note "hidden note"; exit 3'],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 3
    assert "hello out" in proc.stdout
    files = _log_files(tmp_path)
    assert len(files) == 1
    body = open(files[0], encoding="utf-8").read()
    assert "start script=demo" in body
    assert "hello out" in body
    assert "hidden note" in body
    assert "code=3" in body


def test_shell_log_sh_does_not_hijack_a_sourced_script(tmp_path):
    sourced = tmp_path / "sourced.sh"
    sourced.write_text(
        'source "$1" sourced\nlog_step "doing thing"\n',
        encoding="utf-8",
    )
    env = dict(os.environ, DC_LOGS_DIR=str(tmp_path / "logs"))
    proc = subprocess.run(
        ["bash", "-c", 'source "$1" "$2"; echo AFTER',
         "_", str(sourced), os.path.join(ROOT, "scripts", "cli", "log.sh")],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0
    assert "AFTER" in proc.stdout
    assert "[-->] doing thing" in proc.stdout
    files = _log_files(tmp_path / "logs")
    assert len(files) == 1
    body = open(files[0], encoding="utf-8").read()
    assert "doing thing" in body
    assert "code=" not in body


def test_json_cli_stdout_is_not_polluted_by_logging(tmp_path):
    env = dict(os.environ, DC_LOGS_DIR=str(tmp_path / "logs"))
    proc = subprocess.run(
        [sys.executable, "scripts/cover_lookup.py", "preflight"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    import json
    payload = json.loads(proc.stdout)
    assert set(payload) == {"any", "serpapi", "scraper"}
    assert _log_files(tmp_path / "logs")
