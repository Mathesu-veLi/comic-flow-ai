"""Tests for scripts/read_covers.py — merge/status parsing and the main flow
with a fake vision model (no network, no real covers)."""

import json
import os

import pytest

from scripts import read_covers as rc
from scripts.llm import client


def _manifest(tmp_path, pending=True, montages=True):
    batch = tmp_path / "lote"
    batch.mkdir()
    files = []
    if pending:
        files.append({
            "idx": 1, "raw": str(tmp_path / "Batman #001.cbr"), "name": "Batman #001.cbr",
            "slug": "batman_001", "number": "1", "sidecar": False,
            "scan_guess": False, "status": "READY", "cover": str(tmp_path / "c.png"),
        })
    mont = {"top": None, "bottom": None, "barcode": None}
    if montages and pending:
        for kind in ("top", "bottom"):
            p = batch / f"montagem_{kind}.png"
            p.write_bytes(b"png")
            mont[kind] = str(p)
    return {"id": "20260101-000000", "dir": str(batch), "files": files,
            "montages": mont}


def test_pending_filters_ready_without_sidecar(tmp_path):
    manifest = _manifest(tmp_path)
    assert [e["idx"] for e in rc.pending(manifest)] == [1]
    manifest["files"][0]["sidecar"] = True
    assert rc.pending(manifest) == []


def test_merge_fills_fields_and_flags_ads():
    covers = {}
    rc.merge(covers, [{"idx": 1, "badge": "79", "title": "Hi"}])
    rc.merge(covers, [{"idx": 1, "title": "", "scan_group": "HQsOnline"}])
    rc.merge(covers, [{"idx": 2, "ad_page": True}])
    assert covers[1]["badge"] == "79"
    assert covers[1]["title"] == "Hi"          # empty later value never erases
    assert covers[1]["scan_group"] == "HQsOnline"
    assert covers[2]["ad_page"] is True


def test_statuses_parses_write_sidecars_lines():
    lines = [
        "OK        01 Batman #001.cbr: badge=1 scan=- title=Hi",
        "MISMATCH  02 Batman #002.cbr: badge 3 != filename #2",
        "MISSING   03 Batman #003.cbr: not in covers.json",
        "REEXTRACT 04 Batman #004.cbr: first image is not the cover",
        "ERROR idx=9 not in manifest",
    ]
    parsed = rc.statuses(lines)
    assert parsed[1][0] == "OK"
    assert parsed[2][0] == "MISMATCH"
    assert parsed[3][0] == "MISSING"
    assert parsed[4][0] == "REEXTRACT"
    assert 9 not in parsed


def test_labels_and_manifest_block():
    entries = [{"idx": 1, "number": "7", "scan_guess": True, "name": "a.cbr"},
               {"idx": 2, "number": None, "scan_guess": False, "name": "b.cbr"}]
    assert rc.labels(entries) == "01=#7, 02=#?"
    block = rc.manifest_block(entries)
    assert "01 | #7 | yes | a.cbr" in block
    assert "02 | #? | no | b.cbr" in block


def test_main_without_pending_prints_done(tmp_path, capsys):
    manifest = _manifest(tmp_path, pending=False)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert rc.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "COVERS DONE" in out and "Reads: 0" in out


def test_main_reads_montages_and_writes_covers(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    prompts = []

    def fake_vision(prompt, images, model=None, max_tokens=None):
        prompts.append(prompt)
        if "TOP montage" in prompt:
            return '```json\n[{"idx": 1, "badge": "1", "title": "Rooftops"}]\n```'
        if "BOTTOM montage" in prompt:
            return '[{"idx": 1, "publisher": "Panini"}]'
        return "[]"

    monkeypatch.setattr(client, "vision", fake_vision)
    calls = []

    def fake_sidecars(manifest_path, covers_path):
        calls.append((manifest_path, covers_path))
        return 0, ["OK        01 Batman #001.cbr: badge=1 scan=- title=Rooftops"]

    monkeypatch.setattr(rc, "run_sidecars", fake_sidecars)

    assert rc.main([str(path)]) == 0
    covers_path = os.path.join(manifest["dir"], "covers.json")
    written = json.load(open(covers_path, encoding="utf-8"))
    assert written[0]["badge"] == "1"
    assert written[0]["publisher"] == "Panini"
    assert written[0]["title"] == "Rooftops"
    assert calls and calls[0][0] == str(path)
    assert len(prompts) == 2          # top + bottom, no barcode montage


def test_main_reports_vision_unavailable(tmp_path, monkeypatch, capsys):
    manifest = _manifest(tmp_path)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    def broken(prompt, images, model=None, max_tokens=None):
        raise client.LLMError("HTTP 503: content safety screening unavailable")

    monkeypatch.setattr(client, "vision", broken)
    assert rc.main([str(path)]) == 3
    captured = capsys.readouterr()
    assert "vision unavailable" in captured.out + captured.err
    assert "VISION_ERROR=" in captured.err


def test_main_marks_mismatch_as_error_without_fallback(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(client, "vision",
                        lambda *a, **k: '[{"idx": 1, "badge": "9"}]')
    monkeypatch.setattr(rc, "run_sidecars", lambda m, c: (
        2, ["MISMATCH  01 Batman #001.cbr: badge 9 != filename #1"]))

    assert rc.main([str(path), "--no-fallback"]) == 2


def test_main_falls_back_and_recovers(tmp_path, monkeypatch):
    manifest = _manifest(tmp_path)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(client, "vision",
                        lambda *a, **k: '[{"idx": 1, "badge": "9"}]')
    monkeypatch.setattr(rc, "run_sidecars", lambda m, c: (
        2, ["MISMATCH  01 Batman #001.cbr: badge 9 != filename #1"]))
    monkeypatch.setattr(rc, "fallback_one", lambda e, b, m: (True, "fixed"))

    assert rc.main([str(path)]) == 0
