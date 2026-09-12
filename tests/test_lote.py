"""Tests for the deterministic helpers in scripts/lote.py and scripts/vision_check.py."""

import json
import os

from scripts import lote, vision_check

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


def test_parse_issue_fields():
    p = lote.parse_issue(SAMPLE)
    assert p["story_title"] == "Dick Grayson's Bad Day"
    assert p["synopsis"] == "Nightwing fights Blockbuster in Bludhaven."
    assert p["credits"]["Writer"] == "Tom Taylor"
    assert p["date"] == {"year": "2021", "month": "September", "day": ""}


def test_parse_appearing_sections_and_disambiguation():
    app = lote.parse_issue(SAMPLE)["appearing"]
    assert ("Richard Grayson", "Dick Grayson") in app["Featured Characters"]
    assert ("Roland Desmond", "Blockbuster") in app["Villains"]
    assert ("Bludhaven", "") in app["Locations"]


def test_cheatsheet_separates_locations_from_characters():
    sheet = lote.render_cheatsheet("#79", "Nightwing_Vol_4_79", lote.parse_issue(SAMPLE))
    assert "Richard Grayson (as Dick Grayson)" in sheet
    assert "not characters" in sheet and "[Locations] Bludhaven" in sheet


def test_cheatsheet_marks_unusable_page():
    sheet = lote.render_cheatsheet("#80", "X", None, "page missing")
    assert "NOT USABLE" in sheet and "page missing" in sheet


def test_issue_number_from_filename():
    assert lote.issue_number("/a/Nightwing #079 (2021).cbz") == "079"
    assert lote.issue_number("Asa Noturna #0.5.cbz") == "0.5"
    assert lote.issue_number("Batman - Ano Um (2005).cbz") == ""
    assert lote._page_number("079") == "79" and lote._page_number("0.5") == "0.5"


def test_image_flag_shapes():
    f = vision_check._image_flag
    assert f({"capabilities": {"input": {"image": True}}}) is True
    assert f({"capabilities": {"input": {"text": True, "image": False}}}) is False
    assert f({"capabilities": {"input": ["text", "image"]}}) is True
    assert f({"modalities": {"input": ["text"]}}) is False
    assert f({"capabilities": {"attachment": True}}) is True
    assert f({"id": "x"}) is None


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
    rc = lote.cmd_sidecars(types.SimpleNamespace(manifest=str(mp), covers=str(cp)))
    out = capsys.readouterr().out
    assert rc == 2 and "MISMATCH 02" in out and "barcode dropped" in out
    meta = json.loads(open(f"{fake_config.CACHE_CAPAS}/a_079.meta.json").read())
    assert meta["barcode"] == "" and meta["badge"] == "79"
    assert not os.path.exists(f"{fake_config.CACHE_CAPAS}/b_080.meta.json")


def test_resolve_raw_finds_raw_inside_input_subfolder(tmp_path):
    # research JSONs store only the basename; the raw may sit in a subfolder of INPUT_DIR
    sub = tmp_path / "Pasta da serie" / "Asa Noturna #079 (2021).cbz"
    sub.parent.mkdir(parents=True)
    sub.write_bytes(b"x")
    raiz = tmp_path / "Asa Noturna #080 (2021).cbz"
    raiz.write_bytes(b"x")

    assert lote._resolve_raw("Asa Noturna #079 (2021).cbz", str(tmp_path)) == str(sub)
    assert lote._resolve_raw("Asa Noturna #080 (2021).cbz", str(tmp_path)) == str(raiz)
    # unknown raw: direct join (process_cbz reports the missing file)
    assert lote._resolve_raw("Sumido #001.cbz", str(tmp_path)) == os.path.join(str(tmp_path), "Sumido #001.cbz")
