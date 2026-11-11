"""Tests for the deterministic helpers in scripts/batch.py and scripts/vision_check.py."""

import json
import os

from scripts import batch, vision_check

SAMPLE = """{{Comic
|StoryTitle1=[[Dick Grayson]]'s '''Bad Day'''
|Synopsis1=Nightwing fights<ref>x</ref> [[Blockbuster (Roland Desmond)|Blockbuster]] in [[Bludhaven]].
|Writer1_1=[[Tom Taylor]]
|Penciler1_1=[[Bruno Redondo]]
|Month=September
|Year=2021
|Appearing1=<center>'''Featured Characters:'''</center>
* [[Richard Grayson (Prime Earth)|Dick Grayson]] ([[Nightwing (Prime Earth)|Nightwing]])
'''Villains:'''
* [[Roland Desmond (Prime Earth)|Blockbuster]]
<b>Locations:</b>
* [[Bludhaven]]
}}"""


def test_run_montage_calls_mark_image_with_supported_flags(monkeypatch, tmp_path):
    captured = {}

    class Failed:
        returncode = 1
        stdout = ""
        stderr = "boom"

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Failed()

    monkeypatch.setattr(batch.subprocess, "run", fake_run)
    try:
        batch._run_montage(["a.jpg"], ["01"], "top:0.20", str(tmp_path / "out.png"))
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError when mark_image fails")
    cmd = captured["cmd"]
    assert cmd[2] == "montage"
    assert "--colors" in cmd
    assert "--colores" not in cmd


def test_parse_issue_fields():
    p = batch.parse_issue(SAMPLE)
    assert p["story_title"] == "Dick Grayson's Bad Day"
    assert p["synopsis"] == "Nightwing fights Blockbuster in Bludhaven."
    assert p["credits"]["Writer"] == "Tom Taylor"
    assert p["date"] == {"year": "2021", "month": "September", "day": ""}


def test_parse_appearing_sections_and_disambiguation():
    app = batch.parse_issue(SAMPLE)["appearing"]
    assert ("Richard Grayson", "Dick Grayson") in app["Featured Characters"]
    assert ("Roland Desmond", "Blockbuster") in app["Villains"]
    assert ("Bludhaven", "") in app["Locations"]


def test_cheatsheet_separates_locations_from_characters():
    sheet = batch.render_cheatsheet("#79", "Nightwing_Vol_4_79", batch.parse_issue(SAMPLE))
    assert "Richard Grayson (as Dick Grayson)" in sheet
    assert "not characters" in sheet and "[Locations] Bludhaven" in sheet


def test_cheatsheet_marks_unusable_page():
    sheet = batch.render_cheatsheet("#80", "X", None, "page missing")
    assert "NOT USABLE" in sheet and "page missing" in sheet


def test_issue_number_from_filename():
    assert batch.issue_number("/a/Nightwing #079 (2021).cbz") == "079"
    assert batch.issue_number("Asa Noturna #0.5.cbz") == "0.5"
    assert batch.issue_number("Batman - Ano Um (2005).cbz") == ""
    assert batch._page_number("079") == "79" and batch._page_number("0.5") == "0.5"


def test_vision_check_disables_vision_when_model_is_none():
    assert vision_check.check("", refresh=True) == ("none", "settings")
    assert vision_check.check("none", refresh=True) == ("none", "settings")


def test_sidecars_flag_badge_mismatch_and_drop_invalid_gtin(tmp_path, fake_config, capsys):
    import types
    manifest = {"files": [
        {"idx": 1, "name": "A #079.cbz", "slug": "a_079", "number": "079", "status": "READY", "sidecar": False},
        {"idx": 2, "name": "B #080.cbz", "slug": "b_080", "number": "080", "status": "READY", "sidecar": False},
    ]}
    covers = [{"idx": 1, "badge": "79", "title": "T", "publisher": "Panini Comics", "barcode": "123"},
              {"idx": 2, "badge": "85", "title": "T", "publisher": "DC Comics"}]
    mp, cp = tmp_path / "m.json", tmp_path / "c.json"
    mp.write_text(json.dumps(manifest)), cp.write_text(json.dumps(covers))
    rc = batch.cmd_sidecars(types.SimpleNamespace(manifest=str(mp), covers=str(cp)))
    out = capsys.readouterr().out
    assert rc == 2 and "MISMATCH 02" in out and "barcode dropped" in out
    meta = json.loads(open(f"{fake_config.CACHE_COVERS}/a_079.meta.json").read())
    assert meta["barcode"] == "" and meta["badge"] == "79"
    assert not os.path.exists(f"{fake_config.CACHE_COVERS}/b_080.meta.json")


def test_resolve_raw_finds_raw_inside_input_subfolder(tmp_path):
    sub = tmp_path / "Pasta da serie" / "Asa Noturna #079 (2021).cbz"
    sub.parent.mkdir(parents=True)
    sub.write_bytes(b"x")
    raiz = tmp_path / "Asa Noturna #080 (2021).cbz"
    raiz.write_bytes(b"x")

    assert batch._resolve_raw("Asa Noturna #079 (2021).cbz", str(tmp_path)) == str(sub)
    assert batch._resolve_raw("Asa Noturna #080 (2021).cbz", str(tmp_path)) == str(raiz)
    assert batch._resolve_raw("Sumido #001.cbz", str(tmp_path)) == os.path.join(str(tmp_path), "Sumido #001.cbz")



def _mkzip(path, members):
    import zipfile
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_expand_zip_batch_extracts_and_deletes(tmp_path):
    z = tmp_path / "Asa Noturna (2016).zip"
    _mkzip(z, {"Asa Noturna #079 (2021).cbr": b"x",
               "sub/Asa Noturna #080 (2021).pdf": b"y",
               "__MACOSX/._Asa Noturna #079 (2021).cbr": b"junk"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res == {"expandidos": 1, "mantidos": 0, "ignorados": 0, "erros": 0}
    assert not z.exists() # verified extraction → zip deleted
    dest = tmp_path / "Asa Noturna (2016)"
    assert (dest / "Asa Noturna #079 (2021).cbr").read_bytes() == b"x"
    assert (dest / "Asa Noturna #080 (2021).pdf").read_bytes() == b"y"


def test_expand_image_zip_stays_a_single_raw(tmp_path):
    z = tmp_path / "capas.zip"
    _mkzip(z, {"a.jpg": b"x", "b.png": b"y", "readme.txt": b"t", "__MACOSX/._a.jpg": b"j"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res["mantidos"] == 1 and res["expandidos"] == 0 and res["erros"] == 0
    assert z.exists() and not (tmp_path / "capas").exists()


def test_expand_mixed_zip_reported_not_expanded(tmp_path):
    z = tmp_path / "misto.zip"
    _mkzip(z, {"x.cbr": b"x", "img/y.png": b"p"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res["ignorados"] == 1 and res["expandidos"] == 0 and res["erros"] == 0
    assert z.exists() and not (tmp_path / "misto").exists()


def test_expand_zip_slip_rejected(tmp_path):
    z = tmp_path / "evil.zip"
    _mkzip(z, {"../escape.cbr": b"x"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res["erros"] == 1 and z.exists()
    assert not (tmp_path / "escape.cbr").exists()
    assert not (tmp_path / "evil").exists()


def test_expand_name_collision_aborts_that_zip(tmp_path):
    z = tmp_path / "dup.zip"
    _mkzip(z, {"a/x.cbr": b"1", "b/x.cbr": b"2"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res["erros"] == 1 and z.exists()
    assert not (tmp_path / "dup").exists()


def test_expand_nested_zip_loops_to_fixpoint(tmp_path):
    import io
    buf = io.BytesIO()
    import zipfile
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Lanterna #001.pdf", b"p")
    outer = tmp_path / "batch.zip"
    _mkzip(outer, {"inner.zip": buf.getvalue(), "Lanterna #002.cbr": b"q"})
    res = batch.expand_batch_zips(str(tmp_path))
    assert res["expandidos"] == 2 and res["erros"] == 0
    assert (tmp_path / "batch" / "Lanterna #002.cbr").read_bytes() == b"q"
    assert (tmp_path / "batch" / "inner" / "Lanterna #001.pdf").read_bytes() == b"p"
    assert not (tmp_path / "batch" / "inner.zip").exists()


def test_expand_dry_run_reports_but_keeps_everything(tmp_path):
    z = tmp_path / "batch.zip"
    _mkzip(z, {"x.cbr": b"x"})
    res = batch.expand_batch_zips(str(tmp_path), dry_run=True)
    assert res["expandidos"] == 1 and z.exists()
    assert not (tmp_path / "batch").exists()


def test_extract_zip_flattens_nested_pages_without_collisions(tmp_path):
    import types
    import zipfile
    from scripts import process_cbz

    archive = tmp_path / "nested.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("ch1/001.jpg", b"ch1-p1")
        zf.writestr("ch1/002.jpg", b"ch1-p2")
        zf.writestr("ch2/001.jpg", b"ch2-p1")

    dest = tmp_path / "out"
    dest.mkdir()
    logger = types.SimpleNamespace(step=lambda *a, **k: None, info=lambda *a, **k: None)
    pages = process_cbz._extract_zip(str(archive), str(dest), logger)

    assert [os.path.basename(p) for p in pages] == ["001.jpg", "002.jpg", "001__2.jpg"]
    from pathlib import Path
    assert [Path(p).read_bytes() for p in pages] == [b"ch1-p1", b"ch1-p2", b"ch2-p1"]


def test_extract_rar_keeps_same_named_pages_from_different_folders(tmp_path, monkeypatch):
    import subprocess
    import types
    from pathlib import Path
    from scripts import process_cbz

    dest = tmp_path / "out"
    dest.mkdir()
    real_run = subprocess.run

    def fake_run(cmd, **kwargs):
        if cmd[:2] == ["unrar", "lb"]:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="ch1\\001.jpg\nch1\\002.jpg\nch2\\001.jpg\n", stderr="")
        if cmd[:2] == ["unrar", "x"]:
            for sub, name, data in (("ch1", "001.jpg", b"ch1-p1"),
                                    ("ch1", "002.jpg", b"ch1-p2"),
                                    ("ch2", "001.jpg", b"ch2-p1")):
                (dest / sub).mkdir(exist_ok=True)
                (dest / sub / name).write_bytes(data)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return real_run(cmd, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake_run)
    logger = types.SimpleNamespace(step=lambda *a, **k: None, info=lambda *a, **k: None)
    pages = process_cbz._extract_rar("fake.cbr", str(dest), logger)

    assert [os.path.basename(p) for p in pages] == ["001.jpg", "002.jpg", "001__2.jpg"]
    assert [Path(p).read_bytes() for p in pages] == [b"ch1-p1", b"ch1-p2", b"ch2-p1"]


def test_extract_pdf_rasterizes_at_300dpi(tmp_path, monkeypatch):
    import types
    import sys as _sys
    from scripts import process_cbz

    calls = {}

    class FakePage:
        def save(self, out, fmt, **kw):
            with open(out, "wb") as fh:
                fh.write(b"jpg")

    def fake_convert(path, dpi=None, **kw):
        calls["dpi"] = dpi
        return [FakePage(), FakePage()]

    monkeypatch.setitem(_sys.modules, "pdf2image",
                        types.SimpleNamespace(convert_from_path=fake_convert))
    logger = types.SimpleNamespace(step=lambda *a, **k: None, info=lambda *a, **k: None)
    pages = process_cbz._extract_pdf("x.pdf", str(tmp_path), logger)
    assert calls["dpi"] == 300 and len(pages) == 2


def _comicinfo_language(meta):
    from xml.etree import ElementTree as ET
    from scripts import process_cbz
    root = ET.fromstring(process_cbz.generate_comicinfo(meta, 3))
    return root.findtext("LanguageISO")


def test_comicinfo_languageiso_is_lowercase_bcp47():
    assert _comicinfo_language({"language": "de-DE"}) == "de-de"
    assert _comicinfo_language({"language": "en-US"}) == "en-us"


def test_comicinfo_languageiso_is_empty_without_an_edition_language():
    assert _comicinfo_language({}) is None
