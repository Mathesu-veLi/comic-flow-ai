"""Tests for scripts/wiki_prefix.py — prefix normalisation and the CLI flow."""

from scripts import wiki_prefix as wp
from scripts.llm import agent


def test_clean_prefix_adds_trailing_underscore_and_spaces_to_underscores():
    assert wp.clean_prefix("Batman Vol 1") == "Batman_Vol_1_"
    assert wp.clean_prefix("Batman_Vol_1_") == "Batman_Vol_1_"
    assert wp.clean_prefix("Nightwing_(2016)_") == "Nightwing_(2016)_"


def test_clean_prefix_rejects_empty_or_invalid():
    assert wp.clean_prefix(None) == ""
    assert wp.clean_prefix("") == ""
    assert wp.clean_prefix("a b c!") == ""      # '!' is not allowed


def test_web_schemas_only_web_tools():
    names = {s["function"]["name"] for s in wp.WEB_SCHEMAS}
    assert names == {"websearch", "webfetch"}


def test_main_prints_prefix(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(wp.agent, "run",
                        lambda **kw: '{"prefix": "Batman_Vol_1_"}')
    assert wp.main(["Batman"]) == 0
    assert "PREFIX=Batman_Vol_1_" in capsys.readouterr().out


def test_main_accepts_null_prefix_as_not_found(monkeypatch, capsys):
    monkeypatch.setattr(wp.agent, "run", lambda **kw: '{"prefix": null}')
    assert wp.main(["Solo"]) == 2
    assert "PREFIX=\n" in capsys.readouterr().out


def test_main_fails_on_non_json_answer(monkeypatch):
    monkeypatch.setattr(wp.agent, "run", lambda **kw: "I could not find it.")
    assert wp.main(["Solo"]) == 2


def test_main_fails_on_agent_error(monkeypatch):
    def boom(**kw):
        raise agent.AgentError("step limit reached")
    monkeypatch.setattr(wp.agent, "run", boom)
    assert wp.main(["Solo"]) == 2
