"""Tests for `research.py migrate`: dry run, backup, idempotence, safety."""

import json
import os
import types

import pytest

from scripts import config_compat, research, schema


def _write_json(path: str, data) -> bytes:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(path, "rb") as f:
        return f.read()


def _migrate(**kwargs):
    return research.cmd_migrate(types.SimpleNamespace(dry_run=False, **kwargs))


@pytest.fixture
def cache(tmp_path, monkeypatch):
    """Point CACHE_RESEARCH and DATA_DIR at an isolated tree."""
    research_dir = tmp_path / "cache" / "research"
    research_dir.mkdir(parents=True)
    monkeypatch.setattr(config_compat, "cache_research", lambda: str(research_dir))
    return research_dir


@pytest.fixture
def data_dir(tmp_path, fake_config, monkeypatch):
    path = tmp_path / "data"
    path.mkdir()
    monkeypatch.setattr(fake_config, "DATA_DIR", str(path))
    return path


def _backups(data_dir) -> list[str]:
    root = os.path.join(str(data_dir), "backups")
    if not os.path.isdir(root):
        return []
    return sorted(os.listdir(root))


def test_migrate_defaults_to_dry_run_and_writes_nothing(cache, data_dir, legacy, capsys):
    path = str(cache / "asa_noturna_079.json")
    before = _write_json(path, legacy)

    assert _migrate() == 0

    out = capsys.readouterr().out
    assert "DRY  asa_noturna_079.json" in out
    assert "1 need normalization" in out
    with open(path, "rb") as f:
        assert f.read() == before
    assert _backups(data_dir) == []


def test_migrate_apply_rewrites_and_backs_up_original_bytes(cache, data_dir, legacy, capsys):
    path = str(cache / "asa_noturna_079.json")
    legacy["metadados"]["title"] = "Pesquisa Real"
    before = _write_json(path, legacy)

    assert _migrate(apply=True) == 0

    out = capsys.readouterr().out
    assert "OK   asa_noturna_079.json" in out
    assert "1 rewritten" in out

    backup = _backups(data_dir)
    assert len(backup) == 1 and backup[0].startswith("schema-")
    backed_up = os.path.join(str(data_dir), "backups", backup[0], "asa_noturna_079.json")
    with open(backed_up, "rb") as f:
        assert f.read() == before

    with open(path) as f:
        data = json.load(f)
    assert data["file"] == legacy["arquivo"]
    assert data["metadata"]["title"] == "Pesquisa Real"
    assert data["metadata"]["series"] == "Asa Noturna"
    assert data["notes"] == ""
    assert not set(schema.RESEARCH_ALIASES) & set(_all_keys(data))


def _all_keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _all_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _all_keys(item)


def test_migrate_apply_is_idempotent(cache, data_dir, legacy, capsys):
    _write_json(str(cache / "asa_noturna_079.json"), legacy)
    assert _migrate(apply=True) == 0
    first = _backups(data_dir)
    assert len(first) == 1
    capsys.readouterr()

    assert _migrate(apply=True) == 0

    out = capsys.readouterr().out
    assert "0 rewritten" in out
    assert "BACKUP" not in out
    assert _backups(data_dir) == first


def test_migrate_aborts_without_writing_on_a_non_object_root(cache, data_dir, legacy, capsys):
    good = str(cache / "good.json")
    good_before = _write_json(good, legacy)
    bad = str(cache / "bad.json")
    bad_before = _write_json(bad, ["not", "an", "object"])

    assert _migrate(apply=True) == 1

    err = capsys.readouterr().err
    assert "migration aborted" in err
    assert "bad.json" in err
    with open(good, "rb") as f:
        assert f.read() == good_before
    with open(bad, "rb") as f:
        assert f.read() == bad_before
    assert _backups(data_dir) == []


def test_migrate_never_touches_the_library(cache, data_dir, fake_config, legacy):
    library_file = os.path.join(fake_config.LIBRARY_DIR, "Panini", "Asa Noturna", "asa_noturna_079.json")
    before = _write_json(library_file, legacy)
    _write_json(str(cache / "asa_noturna_079.json"), legacy)

    assert _migrate(apply=True) == 0

    with open(library_file, "rb") as f:
        assert f.read() == before
    assert _backups(data_dir) != []


def test_migrate_refuses_when_cache_is_inside_the_library(fake_config, monkeypatch, capsys):
    inside = os.path.join(fake_config.LIBRARY_DIR, "research")
    os.makedirs(inside, exist_ok=True)
    monkeypatch.setattr(config_compat, "cache_research", lambda: inside)

    assert _migrate(apply=True) == 1
    assert "inside LIBRARY_DIR" in capsys.readouterr().err


def test_migrate_missing_cache_directory_is_not_an_error(tmp_path, fake_config, monkeypatch, capsys):
    monkeypatch.setattr(config_compat, "cache_research", lambda: str(tmp_path / "missing"))

    assert _migrate(apply=True) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_load_research_canonicalizes_a_publisher_alias(cache, valid):
    valid["metadata"]["publisher"] = "Panini"
    path = cache / "asa_noturna_079.json"
    _write_json(str(path), valid)

    assert research.load_research(str(path))["metadata"]["publisher"] == "Panini Comics"
