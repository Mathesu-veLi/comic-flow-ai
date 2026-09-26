"""Tests for the read-only library audits (gaps, padding, duplicates)."""

import io
import json
import os
import shutil
import sys
import zipfile

import pytest
from PIL import Image, ImageDraw

from scripts import audit_duplicates as dup
from scripts import audit_gaps as lac
from scripts import library as bib


def touch(root, rel):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write("x")


def build_series(root, series, numbers, fmt="Asa Noturna #{:03d}.cbz"):
    for n in numbers:
        touch(root, f"{series}/{fmt.format(n)}")
    touch(root, f"{series}/series.json")


def test_parse_name_kinds():
    p = bib.parse_name("Asa Noturna #079.cbz")
    assert (p["kind"], p["number"], p["width"]) == ("issue", 79, 3)
    assert bib.parse_name("Asa Noturna Annual #002.cbz")["kind"] == "annual"
    assert bib.parse_name("Batman Absoluto Anual #01.cbz")["kind"] == "annual"
    v = bib.parse_name("A Saga do Batman - Fase 2 Volume 4 (2024).cbz")
    assert (v["kind"], v["number"]) == ("volume", 4)
    d = bib.parse_name("Asa Noturna #0.5.cbz")
    assert d["number"] is None and d["decimal"]
    assert bib.parse_name("Batman - Ano Um (2005).cbz")["kind"] == "other"


def test_compress_and_ranges():
    assert bib.compress([4, 5, 6, 9, 12, 13]) == "4-6, 9, 12-13"
    assert bib.parse_ranges("70-77, 110") == set(range(70, 78)) | {110}


def test_gap_detection_and_ignore(tmp_path):
    root = str(tmp_path)
    build_series(root, "Batman/Asa Noturna (2016-)", [1, 2, 3, 4, 7, 8, 12])
    res = lac.analyse(root, min_run=5)
    assert res["gaps"][0][4] == [5, 6, 9, 10, 11]
    res = lac.analyse(root, 5, {"Batman/Asa Noturna (2016-)": ["5-6", "9-11"]})
    assert res["gaps"] == [] and res["hidden"] == 5


def test_ignored_gaps_fall_back_to_the_legacy_file(fake_config, tmp_path, monkeypatch):
    monkeypatch.setattr(fake_config, "DATA_DIR", str(tmp_path))
    with open(tmp_path / "lacunas_ignoradas.json", "w", encoding="utf-8") as fh:
        json.dump({"S/Serie (2020)": ["5-6"]}, fh)
    assert lac.ignore_path() == str(tmp_path / "ignored_gaps.json")
    assert lac.load_ignored() == {"S/Serie (2020)": ["5-6"]}


def test_english_ignore_file_wins_over_the_legacy_one(fake_config, tmp_path, monkeypatch):
    monkeypatch.setattr(fake_config, "DATA_DIR", str(tmp_path))
    with open(tmp_path / "ignored_gaps.json", "w", encoding="utf-8") as fh:
        json.dump({"new": ["1"]}, fh)
    with open(tmp_path / "lacunas_ignoradas.json", "w", encoding="utf-8") as fh:
        json.dump({"old": ["2"]}, fh)
    assert lac.load_ignored() == {"new": ["1"]}


def test_ignore_writes_the_english_file(fake_config, tmp_path, monkeypatch):
    monkeypatch.setattr(fake_config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["audit_gaps.py", "--ignore", "S/Serie (2020)", "5-6"])
    lac.main()
    with open(tmp_path / "ignored_gaps.json", encoding="utf-8") as fh:
        assert json.load(fh) == {"S/Serie (2020)": ["5-6"]}
    assert not os.path.exists(tmp_path / "lacunas_ignoradas.json")


def test_short_collections_are_not_gap_checked(tmp_path):
    build_series(str(tmp_path), "Robin (1993)", [27, 35])
    assert lac.analyse(str(tmp_path), min_run=5)["gaps"] == []


def test_volumes_cover_issue_numbers(tmp_path):
    root = str(tmp_path)
    series = "Saga (2024)"
    for n in (1, 2, 3):
        touch(root, f"{series}/Saga #{n:03d}.cbz")
    for n in (4, 5, 6):
        touch(root, f"{series}/Saga Volume {n} (2024).cbz")
    touch(root, f"{series}/series.json")
    assert lac.analyse(root, min_run=5)["gaps"] == []


def test_mixed_and_uniform_padding(tmp_path):
    root = str(tmp_path)
    build_series(root, "A/Mixed (2020)", [1, 2], fmt="Mixed #{:02d}.cbz")
    touch(root, "A/Mixed (2020)/Mixed #010.cbz")
    build_series(root, "A/Mini (2008)", [1, 2, 3], fmt="Mini #{:02d}.cbz")
    build_series(root, "A/Ok (2020)", [1, 2, 3])
    res = lac.analyse(root)
    assert [m[0] for m in res["mixed"]] == ["A/Mixed (2020)"]
    assert [n[0] for n in res["narrow"]] == ["A/Mini (2008)"]


def test_odd_numbers_missing_json_and_stray_files(tmp_path):
    root = str(tmp_path)
    touch(root, "S/Serie (2020)/Serie #1000000.cbz")
    touch(root, "S/Serie (2020)/lixo.tmp")
    res = lac.analyse(root)
    assert res["odd"] and res["no_json"] == ["S/Serie (2020)"] and res["stray"]


def _img(kind: int) -> bytes:
    im = Image.new("RGB", (300, 450), (240, 240, 240))
    d = ImageDraw.Draw(im)
    if kind == 0:     # horizontal stripes
        for y in range(0, 450, 30):
            d.rectangle([0, y, 300, y + 12], fill=(10, 10, 10))
    elif kind == 1:   # vertical stripes
        for x in range(0, 300, 25):
            d.rectangle([x, 0, x + 10, 450], fill=(10, 10, 10))
    else:             # big diagonal block
        d.polygon([(0, 0), (300, 450), (0, 450)], fill=(10, 10, 10))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def make_cbz(root, rel, cover_kind, publisher="DC Comics", pages=3, extra=b""):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for i in range(pages):
            z.writestr(f"{i:03d}.jpg", _img(cover_kind) if i == 0 else _img((cover_kind + i) % 3))
        z.writestr("ComicInfo.xml", f"<ComicInfo><Publisher>{publisher}</Publisher></ComicInfo>")
        if extra:
            z.writestr("zz.txt", extra)
    return path


def kinds(groups):
    return sorted(k for k, _ in groups)


def run(root, **kw):
    return dup.find_groups(dup.collect(root, with_cover=True), True, 10), kw


@pytest.fixture(autouse=True)
def _clean_hash_cache(fake_config):
    p = dup.cache_path()
    if os.path.exists(p):
        os.remove(p)


def test_name_duplicate_and_suggestion(tmp_path):
    root = str(tmp_path)
    make_cbz(root, "S/Serie (2020)/Serie #001.cbz", 0, "Panini Comics")
    make_cbz(root, "S/Serie (2020)/Serie #01.cbz", 0, "DC Comics", pages=4, extra=b"rezip")
    groups, _ = run(root)
    assert kinds(groups) == ["NOME"]           # CAPA pair is explained by NOME, not repeated
    best, why = dup.suggest(groups[0][1])
    assert best["name"] == "Serie #001.cbz" and "brasileira" in why


def test_exact_duplicate_across_folders(tmp_path):
    root = str(tmp_path)
    src = make_cbz(root, "S/Serie (2020)/Serie #002.cbz", 1)
    os.makedirs(os.path.join(root, "_oneshots"))
    shutil.copy(src, os.path.join(root, "_oneshots", "Outro.cbz"))
    groups, _ = run(root)
    assert "EXATO" in kinds(groups)


def test_cover_lookalike_with_different_name_and_series(tmp_path):
    root = str(tmp_path)
    make_cbz(root, "A/Alpha (2020)/Alpha #005.cbz", 2, extra=b"v1")
    make_cbz(root, "B/Beta (2021)/Beta #050.cbz", 2, extra=b"another zip")
    groups, _ = run(root)
    assert kinds(groups) == ["CAPA"]


def test_different_covers_are_not_flagged(tmp_path):
    root = str(tmp_path)
    for i, kind in enumerate((0, 1, 2)):
        make_cbz(root, f"S/Serie (2020)/Serie #{i + 1:03d}.cbz", kind)
    groups, _ = run(root)
    assert groups == []


def test_corrupt_zip_does_not_crash(tmp_path):
    root = str(tmp_path)
    touch(root, "S/Serie (2020)/Serie #001.cbz")
    assert dup.find_groups(dup.collect(root, True), True, 10) == []
