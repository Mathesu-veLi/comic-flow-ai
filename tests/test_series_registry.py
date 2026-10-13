"""Tests for scripts/series_registry.py — canonical series identity."""

import json
import os
import types

import pytest

from scripts import process_cbz, router, series_registry


def _write(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def _meta(**kw) -> dict:
    meta = {
        "nucleus": "Batman",
        "character": "Dick Grayson",
        "series": "Asa Noturna",
        "one_shot": False,
        "crossover": False,
        "filename": "Asa Noturna #079",
        "volume": "2016",
        "year_end": "",
        "status": "Continuing",
        "publisher": "Panini Comics",
        "format": "Single Issue",
        "summary": "Resumo suficientemente longo para o series.json.",
    }
    meta.update(kw)
    return {"metadata": meta}


class _Log:
    def __init__(self):
        self.lines = []

    def ok(self, message):
        self.lines.append(message)

    def warn(self, message):
        self.lines.append(message)


@pytest.fixture
def data_dir(tmp_path, fake_config, monkeypatch):
    path = tmp_path / "data"
    path.mkdir()
    monkeypatch.setattr(fake_config, "DATA_DIR", str(path))
    return path


@pytest.fixture
def library(tmp_path, fake_config, monkeypatch):
    path = tmp_path / "library"
    path.mkdir()
    monkeypatch.setattr(fake_config, "LIBRARY_DIR", str(path))
    return path


def _index(data_dir) -> dict:
    with open(data_dir / "series" / "index.json", encoding="utf-8") as fh:
        return json.load(fh)


def test_missing_index_is_empty_and_saving_round_trips(data_dir):
    assert series_registry.load_index() == {"version": 1, "series": {}}

    index = series_registry.empty_index()
    index["series"]["nightwing-1996"] = {"id": "nightwing-1996"}
    series_registry.save_index(index)

    assert series_registry.load_index() == index


def test_malformed_index_is_strict_by_default(data_dir):
    path = data_dir / "series" / "index.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json")

    with pytest.raises(series_registry.SeriesRegistryError):
        series_registry.load_index()
    assert series_registry.load_index(strict=False) == {"version": 1, "series": {}}


def test_register_assigns_a_stable_id_and_canonical_language(data_dir, library):
    record = series_registry.register(_meta()["metadata"])

    assert record["id"] == "asa_noturna-2016"
    assert record["canonical_language"] == "pt-BR"
    assert record["original_name"] == "Asa Noturna"
    assert record["names"] == {"pt-BR": "Asa Noturna"}
    assert record["volume"] == "2016"
    assert _index(data_dir)["series"]["asa_noturna-2016"] == record


def test_registering_the_same_series_twice_keeps_one_record(data_dir, library):
    first = series_registry.register(_meta()["metadata"])
    second = series_registry.register(_meta()["metadata"])

    assert first["id"] == second["id"]
    assert len(_index(data_dir)["series"]) == 1


def test_volume_separates_two_series_with_the_same_name(data_dir, library):
    series_registry.register(_meta(volume="1996")["metadata"])
    series_registry.register(_meta(volume="2016")["metadata"])

    index = series_registry.load_index()
    assert len(index["series"]) == 2
    assert series_registry.find(index, "Asa Noturna", "1996")["volume"] == "1996"
    assert series_registry.find(index, "Asa Noturna", "2016")["volume"] == "2016"
    assert series_registry.find(index, "Asa Noturna", "2021") is None


def test_lookup_is_case_insensitive_and_reports_unknown_names(data_dir, library):
    record = series_registry.register(_meta()["metadata"])

    assert series_registry.lookup("asa noturna", "2016")["id"] == record["id"]
    assert series_registry.lookup("Asa Noturna")["id"] == record["id"]
    assert series_registry.lookup("Besouro Azul") is None


def test_display_name_prefers_the_canonical_language(data_dir, library):
    record = series_registry.register(_meta()["metadata"])
    series_registry.add_name(record["id"], "en-us", "Nightwing")

    record = series_registry.load_index()["series"][record["id"]]
    assert record["names"]["en-US"] == "Nightwing"
    assert series_registry.display_name(record) == "Asa Noturna"

    record["canonical_language"] = "en-US"
    assert series_registry.display_name(record) == "Nightwing"


def test_add_name_rejects_an_unsupported_language(data_dir, library):
    from scripts import locales

    record = series_registry.register(_meta()["metadata"])

    with pytest.raises(locales.LocaleError):
        series_registry.add_name(record["id"], "xx-YY", "Whatever")


def test_add_name_rejects_an_unknown_id(data_dir, library):
    with pytest.raises(series_registry.SeriesRegistryError):
        series_registry.add_name("missing-1996", "en-US", "Nightwing")


def test_register_records_only_folders_inside_the_library(data_dir, library):
    inside = library / "Batman" / "Dick Grayson" / "Asa Noturna (2016-)"
    inside.mkdir(parents=True)
    outside = data_dir / "elsewhere"

    record = series_registry.register(_meta()["metadata"], str(inside))
    record = series_registry.register(_meta()["metadata"], str(outside))

    assert record["folders"] == ["Batman/Dick Grayson/Asa Noturna (2016-)"]
    assert series_registry.existing_folder(record) == str(inside)


def test_canonicalize_metadata_uses_the_display_name(data_dir, library):
    record = series_registry.register(_meta()["metadata"])
    series_registry.add_name(record["id"], "en-US", "Nightwing")

    meta = _meta(series="nightwing")["metadata"]
    assert series_registry.canonicalize_metadata(meta)["series"] == "Asa Noturna"


def test_canonicalize_metadata_leaves_an_unknown_series_alone(data_dir, library):
    meta = _meta(series="Besouro Azul")["metadata"]
    assert series_registry.canonicalize_metadata(meta)["series"] == "Besouro Azul"


def _make_series_folder(library, relative: str, name: str, volume: str) -> str:
    folder = library / relative
    folder.mkdir(parents=True)
    (folder / "Asa Noturna #079.cbz").write_bytes(b"PK\x03\x04")
    _write(str(folder / "series.json"), {"metadata": {"name": name, "volume": volume}})
    return str(folder)


def test_sync_is_read_only_by_default(data_dir, library):
    _make_series_folder(library, "Batman/Dick Grayson/Asa Noturna (2016-)", "Asa Noturna", "2016")

    plans, problems, index = series_registry.sync(apply=False)

    assert plans == [("Batman/Dick Grayson/Asa Noturna (2016-)", "add")]
    assert problems == []
    assert "asa_noturna-2016" in index["series"]
    assert not (data_dir / "series" / "index.json").exists()


def test_sync_apply_writes_the_registry(data_dir, library):
    folder = _make_series_folder(
        library, "Batman/Dick Grayson/Asa Noturna (2016-)", "Asa Noturna", "2016"
    )

    plans, _problems, index = series_registry.sync(apply=True)

    assert plans == [("Batman/Dick Grayson/Asa Noturna (2016-)", "add")]
    assert "asa_noturna-2016" in index["series"]
    record = _index(data_dir)["series"]["asa_noturna-2016"]
    assert record["canonical_language"] == "pt-BR"
    assert record["names"] == {"pt-BR": "Asa Noturna"}
    assert record["folders"] == ["Batman/Dick Grayson/Asa Noturna (2016-)"]
    assert os.path.isdir(folder)


def test_sync_never_renames_or_moves_a_folder(data_dir, library):
    folder = _make_series_folder(library, "Asa Noturna (2016-)", "Asa Noturna", "2016")
    before = sorted(os.listdir(library))

    series_registry.sync(apply=True)

    assert sorted(os.listdir(library)) == before
    assert os.path.isdir(folder)


def test_sync_skips_oneshots_and_special_folders(data_dir, library):
    _make_series_folder(library, "_oneshots", "One Shot", "")
    _make_series_folder(library, "_crossovers", "_crossovers", "")

    plans, _problems, _index = series_registry.sync(apply=True)

    assert plans == []
    assert not (data_dir / "series" / "index.json").exists()


def test_sync_reports_an_existing_record_as_update(data_dir, library):
    _make_series_folder(library, "Batman/Dick Grayson/Asa Noturna (2016-)", "Asa Noturna", "2016")
    series_registry.sync(apply=True)

    plans, _problems, _index = series_registry.sync(apply=True)

    assert plans == [("Batman/Dick Grayson/Asa Noturna (2016-)", "unchanged")]


def test_router_uses_the_canonical_name_and_the_existing_folder(data_dir, library):
    folder = _make_series_folder(
        library, "Batman/Dick Grayson/Asa Noturna (2016-)", "Asa Noturna", "2016"
    )
    series_registry.sync(apply=True)
    record = series_registry.lookup("Asa Noturna", "2016")
    series_registry.add_name(record["id"], "en-US", "Nightwing")

    result = router.resolve(_meta(series="Nightwing", filename="Asa Noturna #080"))

    assert result["series_folder"] == folder
    assert result["destination"] == os.path.join(folder, "Asa Noturna #080.cbz")
    assert result["new_series"] is False


def test_router_does_not_write_the_registry(data_dir, library):
    _make_series_folder(library, "Batman/Dick Grayson/Asa Noturna (2016-)", "Asa Noturna", "2016")
    index = data_dir / "series" / "index.json"

    router.resolve(_meta(filename="Asa Noturna #080"))

    assert not index.exists()


def test_router_falls_back_when_the_registry_is_corrupt(data_dir, library):
    path = data_dir / "series" / "index.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json")

    result = router.resolve(_meta())

    assert "error" not in result
    assert result["destination"].endswith("Asa Noturna #079.cbz")


def test_ensure_series_json_registers_the_folder_and_writes_the_name(data_dir, library):
    folder = library / "Batman" / "Dick Grayson" / "Asa Noturna (2016-)"
    folder.mkdir(parents=True)
    meta = _meta()["metadata"]
    log = _Log()

    assert process_cbz.ensure_series_json(str(folder), meta, log) is True

    data = json.loads((folder / "series.json").read_text(encoding="utf-8"))
    assert data["metadata"]["name"] == "Asa Noturna"
    record = _index(data_dir)["series"]["asa_noturna-2016"]
    assert record["folders"] == ["Batman/Dick Grayson/Asa Noturna (2016-)"]
    assert any("series.json created" in line for line in log.lines)


def test_ensure_series_json_keeps_an_existing_file_and_still_registers(data_dir, library):
    folder = library / "Batman" / "Dick Grayson" / "Asa Noturna (2016-)"
    folder.mkdir(parents=True)
    existing = folder / "series.json"
    existing.write_text('{"metadata": {"name": "Old"}}', encoding="utf-8")

    assert process_cbz.ensure_series_json(str(folder), _meta()["metadata"], _Log()) is False

    assert json.loads(existing.read_text(encoding="utf-8")) == {"metadata": {"name": "Old"}}
    assert "asa_noturna-2016" in _index(data_dir)["series"]


def test_ensure_series_json_writes_the_canonical_display_name(data_dir, library):
    record = series_registry.register(_meta()["metadata"])
    series_registry.add_name(record["id"], "en-US", "Nightwing")
    index = series_registry.load_index()
    index["series"][record["id"]]["canonical_language"] = "en-US"
    series_registry.save_index(index)

    folder = library / "Batman" / "Dick Grayson" / "Asa Noturna (2016-)"
    folder.mkdir(parents=True)
    process_cbz.ensure_series_json(str(folder), _meta()["metadata"], _Log())

    data = json.loads((folder / "series.json").read_text(encoding="utf-8"))
    assert data["metadata"]["name"] == "Nightwing"


def test_cli_lookup_prints_not_found(data_dir, library, capsys):
    args = types.SimpleNamespace(name="Besouro Azul", volume="")

    assert series_registry.cmd_lookup(args) == 1
    assert "NOT_FOUND" in capsys.readouterr().out


def test_cli_add_name_prints_the_updated_record(data_dir, library, capsys):
    record = series_registry.register(_meta()["metadata"])
    args = types.SimpleNamespace(record=record["id"], language="en-US", name="Nightwing")

    assert series_registry.cmd_add_name(args) == 0
    assert '"en-US": "Nightwing"' in capsys.readouterr().out


def test_sync_adopts_the_folder_language_when_the_name_matches(data_dir, library):
    index = series_registry.empty_index()
    index["series"]["nightwing-2016"] = {
        "id": "nightwing-2016",
        "canonical_language": "pt-BR",
        "original_language": "en-US",
        "original_name": "Nightwing",
        "names": {"pt-BR": "Asa Noturna", "en-US": "Nightwing"},
        "volume": "2016",
    }
    series_registry.save_index(index)
    _make_series_folder(library, "Nightwing (2016-)", "Nightwing", "2016")

    plans, _problems, updated = series_registry.sync(apply=True)

    assert plans == [("Nightwing (2016-)", "update")]
    assert updated["series"]["nightwing-2016"]["canonical_language"] == "en-US"


def test_lookup_adopts_a_record_with_no_volume(data_dir, library):
    index = series_registry.empty_index()
    index["series"]["asa_noturna"] = {
        "id": "asa_noturna",
        "canonical_language": "pt-BR",
        "original_language": "pt-BR",
        "original_name": "Asa Noturna",
        "names": {"pt-BR": "Asa Noturna"},
        "volume": "",
    }
    series_registry.save_index(index)

    assert series_registry.lookup("Asa Noturna", "2016")["id"] == "asa_noturna"


def test_router_uses_the_canonical_display_name_for_a_new_folder(data_dir, library):
    index = series_registry.empty_index()
    index["series"]["nightwing-2016"] = {
        "id": "nightwing-2016",
        "canonical_language": "en-US",
        "original_language": "en-US",
        "original_name": "Nightwing",
        "names": {"pt-BR": "Asa Noturna", "en-US": "Nightwing"},
        "volume": "2016",
    }
    series_registry.save_index(index)

    result = router.resolve(_meta(series="Asa Noturna", filename="Asa Noturna #080"))

    assert result["series_folder"].endswith(os.path.join("Dick Grayson", "Nightwing (2016-)"))
    assert result["new_series"] is True


def test_ensure_series_json_survives_a_corrupt_registry(data_dir, library):
    path = data_dir / "series" / "index.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    folder = library / "Batman" / "Dick Grayson" / "Asa Noturna (2016-)"
    folder.mkdir(parents=True)
    log = _Log()

    assert process_cbz.ensure_series_json(str(folder), _meta()["metadata"], log) is True

    data = json.loads((folder / "series.json").read_text(encoding="utf-8"))
    assert data["metadata"]["name"] == "Asa Noturna"
    assert path.read_text() == "{not json"
    assert any("series registry not updated" in line for line in log.lines)
