"""Tests for scripts/wiki_prefix.py — prefix normalisation and the CLI flow.

Fandom search is faked; nothing here reaches the network.
"""

from scripts import wiki_prefix as wp
from scripts import web


def test_clean_prefix_adds_trailing_underscore_and_spaces_to_underscores():
    assert wp.clean_prefix("Batman Vol 1") == "Batman_Vol_1_"
    assert wp.clean_prefix("Batman_Vol_1_") == "Batman_Vol_1_"
    assert wp.clean_prefix("Nightwing_(2016)_") == "Nightwing_(2016)_"


def test_clean_prefix_rejects_empty_or_invalid():
    assert wp.clean_prefix(None) == ""
    assert wp.clean_prefix("") == ""
    assert wp.clean_prefix("a b c!") == ""      # '!' is not allowed


def test_prefix_from_title_derives_prefix_and_issue():
    prefix, issue = wp.prefix_from_title("Batman/Superman Vol 2 20")
    assert prefix == "Batman/Superman_Vol_2_"
    assert issue == "20"


def test_prefix_from_title_rejects_volume_page():
    # A volume page ends in a volume number, not an issue.
    prefix, issue = wp.prefix_from_title("Batman/Superman Vol 2")
    assert prefix == ""
    assert issue == ""


def test_candidate_prefixes_scores_real_issue_pages(monkeypatch):
    monkeypatch.setattr(web, "fandom_search", lambda q, limit: [
        {"title": "Batman Vol 1 1"},
        {"title": "Batman Vol 1 2"},
        {"title": "Batman Vol 1"},   # volume page -> rejected
    ])
    scores = wp.candidate_prefixes("Batman")
    assert "Batman_Vol_1_" in scores


def test_find_prefix_returns_best(monkeypatch):
    monkeypatch.setattr(web, "fandom_search", lambda q, limit: [
        {"title": "Batman Vol 1 1"},
    ])
    assert wp.find_prefix("Batman") == "Batman_Vol_1_"


def test_find_prefix_empty_when_nothing_found(monkeypatch):
    monkeypatch.setattr(web, "fandom_search", lambda q, limit: [
        {"title": "Batman (disambiguation)"},
    ])
    assert wp.find_prefix("Batman") == ""


def test_main_prints_prefix(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(web, "fandom_search", lambda q, limit: [
        {"title": "Batman Vol 1 1"},
    ])
    assert wp.main(["Batman"]) == 0
    assert "PREFIX=Batman_Vol_1_" in capsys.readouterr().out


def test_main_accepts_null_prefix_as_not_found(monkeypatch, capsys):
    monkeypatch.setattr(web, "fandom_search", lambda q, limit: [])
    assert wp.main(["Solo"]) == 2
    assert "PREFIX=" in capsys.readouterr().out


def test_main_fails_on_search_error(monkeypatch):
    def boom(q, limit):
        raise RuntimeError("network down")
    monkeypatch.setattr(web, "fandom_search", boom)
    assert wp.main(["Solo"]) == 2
