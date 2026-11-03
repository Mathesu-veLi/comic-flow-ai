"""Tests for the decoupled model helpers: .env updates, model switching,
vision check and transcript export (no network, no real .env)."""

import json
import os

from scripts import export_thinking as et
from scripts import switch_model as sm
from scripts import vision_check as vc
from scripts.llm import settings as settings_mod


# ------------------------------------------------------------------ .env ----

def test_update_env_replaces_existing_and_appends_missing(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comment\nLLM_MODEL=old\nLLM_API_KEY=secret\n", encoding="utf-8")
    settings_mod.update_env({"LLM_MODEL": "new/model", "LLM_VISION_MODEL": "v/model"}, str(env))
    text = env.read_text(encoding="utf-8")
    assert "# comment" in text
    assert "LLM_MODEL=new/model" in text
    assert "LLM_API_KEY=secret" in text
    assert "LLM_VISION_MODEL=v/model" in text
    assert "LLM_MODEL=old" not in text
    assert oct(os.stat(env).st_mode & 0o777) == "0o600"


def test_update_env_creates_file_when_missing(tmp_path):
    env = tmp_path / ".env"
    settings_mod.update_env({"LLM_MODEL": "x/free"}, str(env))
    assert env.read_text(encoding="utf-8") == "LLM_MODEL=x/free\n"


# --------------------------------------------------------- switch_model ----

def test_switch_model_updates_target_keys():
    assert sm.updates_for("a/b:free", "text") == {"LLM_MODEL": "a/b:free"}
    assert sm.updates_for("a/b:free", "vision") == {"LLM_VISION_MODEL": "a/b:free"}
    assert sm.updates_for("a/b:free", "all") == {
        "LLM_MODEL": "a/b:free", "LLM_VISION_MODEL": "a/b:free",
    }


def test_is_free_detection():
    assert sm.is_free("kilo-auto/free") is True
    assert sm.is_free("model-free") is True
    assert sm.is_free("vendor/model:free") is True
    assert sm.is_free("openai/gpt-4o") is False


def test_switch_model_writes_env_and_skips_vision_when_text_only(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    monkeypatch.setattr(settings_mod, "ENV_PATH", str(env))
    monkeypatch.setattr(sm.settings_mod, "ENV_PATH", str(env))
    monkeypatch.setattr(sm.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no vision check")))
    monkeypatch.setattr(sm.sys, "argv", ["switch_model.py", "vendor/model:free", "text"])
    sm.main()
    assert env.read_text(encoding="utf-8") == "LLM_MODEL=vendor/model:free\n"


def test_switch_model_rejects_paid_without_flag(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    monkeypatch.setattr(sm.settings_mod, "ENV_PATH", str(env))
    monkeypatch.setattr(sm.sys, "argv", ["switch_model.py", "openai/gpt-4o"])
    try:
        sm.main()
        raise AssertionError("expected SystemExit")
    except SystemExit as exc:
        assert exc.code == 1
    assert "free" in capsys.readouterr().err


def test_switch_model_rejects_unknown_target(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sm.settings_mod, "ENV_PATH", str(tmp_path / ".env"))
    monkeypatch.setattr(sm.sys, "argv", ["switch_model.py", "vendor/model:free", "audio"])
    try:
        sm.main()
        raise AssertionError("expected SystemExit")
    except SystemExit as exc:
        assert exc.code == 1
    assert "unknown target" in capsys.readouterr().err


# ----------------------------------------------------------- vision_check ----

def test_vision_disabled_when_model_empty():
    assert vc.check("", refresh=True) == ("none", "settings")
    assert vc.check("none", refresh=True) == ("none", "settings")


def test_vision_unknown_then_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(vc, "_cache_path", lambda: str(tmp_path / "vision.json"))
    assert vc.check("vendor/vl:free", refresh=False) == ("unknown", "none")
    vc._cache_store("vendor/vl:free", "native", "probe")
    assert vc.check("vendor/vl:free", refresh=False) == ("native", "cache")
    assert vc.check("vendor/vl:free", refresh=True) == ("unknown", "none")


def test_probe_make_and_verify(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(vc, "PROBE_DIR", str(tmp_path / "probe"))
    monkeypatch.setattr(vc, "_cache_path", lambda: str(tmp_path / "vision.json"))
    path = vc.probe_make()
    assert os.path.exists(path)
    expected = open(os.path.join(str(tmp_path / "probe"), "expected.txt")).read().strip()
    assert vc.probe_verify(expected.lower(), "m/v") is True
    assert vc._cache_get("m/v") == "native"
    assert vc.probe_verify("WRONG", "m/v") is False
    assert vc._cache_get("m/v") == "none"


