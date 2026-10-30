"""Tests for scripts/research_issue.py — brief parsing, exit codes, result flow.

The agent loop and the validator are faked; nothing here reaches the network.
"""

import json

from scripts import research_issue as ri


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
    monkeypatch.setattr(ri.agent, "run", lambda **kw: "RESULT brief_01.md\nJSON: x | VALID")
    monkeypatch.setattr(ri, "validate", lambda path: (0, ""))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief]) == 0
    out = capsys.readouterr().out
    assert "RESULT brief_01.md" in out
    assert "VALIDATOR: ok" in out


def test_main_fails_when_researcher_reports_error(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(ri.agent, "run",
                        lambda **kw: "RESULT brief_01.md\nJSON: ERROR | no source")
    monkeypatch.setattr(ri, "validate", lambda path: (0, ""))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief]) == 2
    assert "VALIDATOR" not in capsys.readouterr().out


def test_main_fails_when_validator_rejects(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    monkeypatch.setattr(ri.agent, "run",
                        lambda **kw: "RESULT brief_01.md\nJSON: x | VALID")
    monkeypatch.setattr(ri, "validate", lambda path: (2, "[ERROR] TAG_UNSOURCED: Foo"))
    monkeypatch.setattr(ri, "run_fixers", lambda path: (2, ""))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief]) == 2
    captured = capsys.readouterr()
    assert "VALIDATOR: fail" in captured.out
    assert "TAG_UNSOURCED" in captured.out


def test_main_retries_researcher_with_validator_text(tmp_path, monkeypatch):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    prompts = []
    validates = iter([(2, "[ERROR] TAG_UNSOURCED: Foo"), (0, "")])

    def fake_run(**kw):
        prompts.append(kw["prompt"])
        return "RESULT brief_01.md\nJSON: x | VALID"

    monkeypatch.setattr(ri.agent, "run", fake_run)
    monkeypatch.setattr(ri, "validate", lambda path: next(validates))
    monkeypatch.setattr(ri, "run_fixers", lambda path: (2, ""))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief]) == 0
    assert len(prompts) == 2
    assert "TAG_UNSOURCED" in prompts[1]


def test_main_fixes_artifact_without_second_run(tmp_path, monkeypatch, capsys):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    runs = []
    validates = iter([(2, "[ERROR] TAG_UNSOURCED: Foo"), (0, "")])

    def fake_run(**kw):
        runs.append(kw["prompt"])
        return "RESULT brief_01.md\nJSON: x | VALID"

    monkeypatch.setattr(ri.agent, "run", fake_run)
    monkeypatch.setattr(ri, "validate", lambda path: next(validates))
    monkeypatch.setattr(ri, "run_fixers", lambda path: (0, "removed tag 'Foo'"))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief]) == 0
    assert len(runs) == 1
    assert "VALIDATOR: ok" in capsys.readouterr().out


def test_main_no_retry_fails_on_first_validation_error(tmp_path, monkeypatch):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")
    calls = []

    def fake_run(**kw):
        calls.append(1)
        return "RESULT brief_01.md\nJSON: x | VALID"

    monkeypatch.setattr(ri.agent, "run", fake_run)
    monkeypatch.setattr(ri, "validate", lambda path: (2, "[ERROR] TAG_UNSOURCED: Foo"))
    monkeypatch.setattr(ri, "run_fixers", lambda path: (2, ""))
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")

    assert ri.main(["--brief", brief, "--no-retry"]) == 2
    assert len(calls) == 1


def test_main_fails_on_agent_error(tmp_path, monkeypatch):
    brief = _brief(tmp_path, json_path="/tmp/cache/batman_001.json")

    def boom(**kwargs):
        raise ri.agent.AgentError("step limit reached (3)")

    monkeypatch.setattr(ri.agent, "run", boom)
    monkeypatch.setattr(ri, "transcript_path", lambda b: "")
    assert ri.main(["--brief", brief]) == 2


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
