"""Tests for scripts/fixers.py — finding parser, tag repair, download diagnosis."""

import json

from scripts import fixers


def test_parse_findings_reads_error_and_warning_lines():
    out = (
        "OK\n"
        "[ERROR]  [TAG_UNSOURCED] metadata.tags contains an event/story name: 'Crise'. Run.\n"
        "[WARN] [MONTH_MISMATCH] cover month differs\n"
        "--- Batman #001 ---\n"
        "ERROR: [TAG_ERA] metadata.tags contains an era\n"
        "something unrelated\n"
    )
    findings = fixers.parse_findings(out)
    assert [f["code"] for f in findings] == ["TAG_UNSOURCED", "MONTH_MISMATCH", "TAG_ERA"]
    assert findings[0]["severity"] == "error"
    assert findings[1]["severity"] == "warning"
    assert "Crise" in findings[0]["message"]


def test_remove_tag_drops_only_that_tag_and_notes_it():
    data = {"metadata": {"tags": "Batman, Crise, Gotham"}, "notes": "orig"}
    finding = {"code": "TAG_UNSOURCED",
               "message": "metadata.tags contains an event/story name: 'Crise'. x"}
    line = fixers.remove_tag("Crise", finding, data, dry_run=False)
    assert "Crise" in line
    assert data["metadata"]["tags"] == "Batman, Gotham"
    assert "removed tag 'Crise'" in data["notes"]


def test_remove_tag_is_noop_when_tag_absent():
    data = {"metadata": {"tags": "Batman"}}
    finding = {"code": "TAG_UNSOURCED", "message": "x"}
    assert fixers.remove_tag("Crise", finding, data, dry_run=False) is None
    assert data["metadata"]["tags"] == "Batman"


def test_apply_fixers_repairs_tag_until_clean(tmp_path, monkeypatch):
    artifact = tmp_path / "batman_001.json"
    artifact.write_text(json.dumps({
        "metadata": {"title": "X", "tags": "Batman, Crise"},
        "notes": "",
    }), encoding="utf-8")

    state = {"clean": False}

    def fake_validate(path):
        data = json.loads(open(path, encoding="utf-8").read())
        if "Crise" in data["metadata"]["tags"]:
            return False, [{
                "code": "TAG_UNSOURCED", "severity": "error",
                "message": "metadata.tags contains an event/story name: 'Crise'. x",
            }]
        state["clean"] = True
        return True, []

    monkeypatch.setattr(fixers, "validate", fake_validate)
    ok, applied, findings = fixers.apply_fixers(str(artifact))
    assert ok and state["clean"]
    assert any("Crise" in line for line in applied)
    data = json.loads(artifact.read_text(encoding="utf-8"))
    assert data["metadata"]["tags"] == "Batman"


def test_apply_fixers_dry_run_does_not_write(tmp_path, monkeypatch):
    artifact = tmp_path / "a.json"
    original = json.dumps({
        "metadata": {"title": "X", "tags": "Batman, Crise"}, "notes": "",
    })
    artifact.write_text(original, encoding="utf-8")
    monkeypatch.setattr(fixers, "validate", lambda path: (False, [{
        "code": "TAG_UNSOURCED", "severity": "error",
        "message": "metadata.tags contains an event/story name: 'Crise'. x",
    }]))
    ok, applied, _ = fixers.apply_fixers(str(artifact), dry_run=True)
    assert applied
    assert artifact.read_text(encoding="utf-8") == original


def test_diagnose_download_classifies_reasons():
    text = (
        "[ERROR] Batman #001.cbr: o servidor devolveu uma página HTML\n"
        "[ERROR] Batman #002.cbr: formato não suportado (7z)\n"
        "[ERROR] Batman #003.cbr: link do CDN não encontrado\n"
        "[ERROR] Batman #004.cbr: megadl não encontrado\n"
        "not an error line\n"
    )
    rows = fixers.diagnose_download(text)
    by_file = {r["file"]: r for r in rows}
    assert by_file["Batman #001.cbr"]["retry"] is True
    assert by_file["Batman #002.cbr"]["retry"] is False     # 7z is not retryable
    assert "hand" in by_file["Batman #002.cbr"]["action"]
    assert by_file["Batman #003.cbr"]["retry"] is False
    assert "megatools" in by_file["Batman #004.cbr"]["action"]


def test_main_diagnose_download_from_file(tmp_path, capsys):
    log = tmp_path / "dl.log"
    log.write_text("[ERROR] x.cbr: arquivo vazio\n", encoding="utf-8")
    assert fixers.main(["--diagnose-download", str(log)]) == 2
    assert "x.cbr" in capsys.readouterr().out


def test_main_requires_json(capsys):
    assert fixers.main([]) == 1
    assert "Usage" in capsys.readouterr().err
