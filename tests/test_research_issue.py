"""Tests for scripts/research_issue.py — brief parsing, exit codes, result flow.

The model call is faked (`client.chat`); nothing here reaches the network or
runs the real validator/fixers.
"""

import json

from scripts import research_issue as ri
from scripts.llm import client


def _brief(tmp_path, json_path="", extra=""):
    path = tmp_path / "brief_01.md"
    body = (
        "# Brief 01 — Batman #001.cbr\n"
        f"RAW_FILE: /tmp/raw/Batman #001.cbr\n"
        f"JSON_PATH: {json_path}\n"
        "ISSUE_NUMBER_IN_FILENAME: 1\n"
        "SCAN_BY_FILENAME: no\n"
        f"{extra}\n"
    )
    path.write_text(body, encoding="utf-8")
    return str(path)


def _fake_chat_response(text: str):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


def test_json_path_of_reads_the_brief(tmp_path):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    assert ri.json_path_of(brief) == "/tmp/cache/batman_001.json"


def test_json_path_of_returns_empty_when_absent(tmp_path):
    path = tmp_path / "b.md"
    path.write_text("# no json path here\n", encoding="utf-8")
    assert ri.json_path_of(str(path)) == ""


def test_main_requires_a_brief(capsys):
    assert ri.main([]) == 1
    assert "Usage" in capsys.readouterr().err


def test_main_success_prints_result_and_validator(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(client, "chat", lambda *a, **k: _fake_chat_response(""))
    monkeypatch.setattr(ri, "write_artifact", lambda a, p: None)
    monkeypatch.setattr(ri, "validate", lambda path: (0, ""))
    assert ri.main(["--brief", brief]) == 0
    out = capsys.readouterr().out
    assert "VALIDATOR: ok" in out


def test_main_fails_when_validator_rejects(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(client, "chat", lambda *a, **k: _fake_chat_response(""))
    monkeypatch.setattr(ri, "write_artifact", lambda a, p: None)
    validates = iter([(2, "[ERROR] TAG_UNSOURCED: Foo"), (2, "[ERROR] still bad")])
    monkeypatch.setattr(ri, "validate", lambda path: next(validates))
    fixers_called = []
    monkeypatch.setattr(ri, "run_fixers", lambda path: fixers_called.append(1) or (0, "removed tag 'Foo'"))

    assert ri.main(["--brief", brief]) == 2
    captured = capsys.readouterr()
    assert "VALIDATOR: fail" in captured.out
    assert "still bad" in captured.out
    assert fixers_called == [1]


def test_main_fixes_artifact_without_second_model_run(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(client, "chat", lambda *a, **k: _fake_chat_response(""))
    monkeypatch.setattr(ri, "write_artifact", lambda a, p: None)
    validates = iter([(2, "[ERROR] TAG_UNSOURCED: Foo"), (0, "")])
    monkeypatch.setattr(ri, "validate", lambda path: next(validates))
    fixers_called = []
    monkeypatch.setattr(ri, "run_fixers", lambda path: fixers_called.append(1) or (0, "removed tag 'Foo'"))
    rebuilds = []
    orig_create = ri.create_artifact
    def counting_create(*a, **k):
        rebuilds.append(1)
        return orig_create(*a, **k)
    monkeypatch.setattr(ri, "create_artifact", counting_create)

    assert ri.main(["--brief", brief]) == 0
    assert "VALIDATOR: ok" in capsys.readouterr().out
    assert fixers_called == [1]
    assert len(rebuilds) == 2  # initial + rebuild after fixers


def test_main_no_retry_fails_on_first_validation_error(tmp_path, monkeypatch):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(client, "chat", lambda *a, **k: _fake_chat_response(""))
    monkeypatch.setattr(ri, "write_artifact", lambda a, p: None)
    monkeypatch.setattr(ri, "validate", lambda path: (2, "[ERROR] TAG_UNSOURCED: Foo"))
    monkeypatch.setattr(ri, "run_fixers", lambda path: (2, ""))

    assert ri.main(["--brief", brief, "--no-retry"]) == 2


def test_filename_guard_when_cover_none_and_missing_info(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    # No series in series_info, no issue number, wiki not usable.
    extra = (
        "## series_info\n{}\n"
        "## WIKITEXT_SHEET\nNOT USABLE\n"
    )
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json", extra=extra)
    # Overwrite issue number to empty
    path = tmp_path / "brief_01.md"
    body = (
        "# Brief 01 — Batman #001.cbr\n"
        "RAW_FILE: /tmp/raw/Btmn - Sprmn #20 (2019) DarkseidClub.cbr\n"
        "JSON_PATH: /tmp/cache/x.json\n"
        "ISSUE_NUMBER_IN_FILENAME: \n"
        "SCAN_BY_FILENAME: no\n"
        "## series_info\n{}\n"
        "## WIKITEXT_SHEET\nNOT USABLE\n"
    )
    path.write_text(body, encoding="utf-8")
    monkeypatch.setattr(client, "chat", lambda *a, **k: _fake_chat_response(""))

    code = ri.main(["--brief", str(path), "--cover-mode", "none"])
    assert code == 2
    err = capsys.readouterr().err
    assert "Renomeie o arquivo" in err or "rename" in err.lower()
    assert "Batman e Superman Vol 20 (2019) - 20" in err


def test_validate_reports_missing_artifact(tmp_path):
    code, out = ri.validate(str(tmp_path / "nope.json"))
    assert code == 2
    assert "missing" in out


def test_validate_uses_the_cli_wrapper(tmp_path, monkeypatch):
    artifact = tmp_path / "a.json"
    artifact.write_text(json.dumps({"file": "x"}), encoding="utf-8")
    calls = []

    class Proc:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return Proc()

    monkeypatch.setattr(ri.subprocess, "run", fake_run)
    code, out = ri.validate(str(artifact))
    assert code == 0 and out == "ok"
    assert calls[0][1].endswith("validate_json.sh")
