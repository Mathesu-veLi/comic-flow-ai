"""Tests for the decoupled model helpers: .env updates, model switching,
vision check and transcript export (no network, no real .env)."""

import json
import os

from scripts import export_thinking as et
from scripts import switch_model as sm
from scripts import vision_check as vc
from scripts.llm import settings as settings_mod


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


