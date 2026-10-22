"""Tests for the closed era vocabulary and the open story-arc vocabulary."""

import json
import os
import zipfile

import pytest

from scripts import constants, locales, research, schema, vocabulary


def has(errs, fragment):
    return any(fragment in e for e in errs)


def _pack_manifest(**overrides):
    manifest = {
        "version": 1,
        "id": "dc",
        "names": {"en-US": "DC"},
        "imprints": ["DC Comics"],
        "series_groups": "series_groups.json",
        "story_arc_aliases": "story_arc_aliases.json",
        "nuclei_without_character": [],
    }
    manifest.update(overrides)
    return manifest


def write_pack(root, manifest=None, series_groups=None, aliases=None,
               write_groups=True, write_aliases=True):
    """Write a minimal taxonomy pack under `root/dc`."""
    pack_dir = root / "dc"
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest if manifest is not None else _pack_manifest()),
        encoding="utf-8",
    )
    groups = series_groups if series_groups is not None else {
        "pre_crisis": {"names": {
            "pt-BR": "Pré-Crise", "en-US": "Pre-Crisis", "de-DE": "Pre-Crisis",
        }},
    }
    arcs = aliases if aliases is not None else {
        "zero_hour": {"names": {
            "pt-BR": "Hora Zero", "en-US": "Zero Hour", "de-DE": "Zero Hour",
        }},
    }
    if write_groups:
        (pack_dir / "series_groups.json").write_text(json.dumps(groups), encoding="utf-8")
    if write_aliases:
        (pack_dir / "story_arc_aliases.json").write_text(json.dumps(arcs), encoding="utf-8")
    return pack_dir


@pytest.fixture
def temp_taxonomy(tmp_path, monkeypatch):
    monkeypatch.setattr(vocabulary, "TAXONOMY_DIR", str(tmp_path))
    vocabulary.clear_caches()
    yield tmp_path
    vocabulary.clear_caches()


def german(valid):
    valid["metadata"].update(language="de-DE", publisher="Panini Verlags GmbH")
    return valid


def english(valid):
    valid["metadata"].update(language="en-US", publisher="DC Black Label")
    return valid


def test_series_group_ids_are_stable():
    assert constants.SERIESGROUP_IDS == (
        "pre_crisis", "post_crisis", "new_52", "rebirth",
        "infinite_frontier", "dawn_of_dc", "dc_all_in",
        "dc_all_in_absolute", "elseworlds",
    )


def test_legacy_pt_series_groups_map_to_ids():
    assert constants.series_group_id("Pré-Crise") == "pre_crisis"
    assert constants.series_group_id("Pós-Crise") == "post_crisis"
    assert constants.series_group_id("Os Novos 52") == "new_52"
    assert constants.series_group_id("Renascimento") == "rebirth"
    assert constants.series_group_id("Fronteira Infinita") == "infinite_frontier"
    assert constants.series_group_id("DC All In, Absolute Universe") == "dc_all_in_absolute"
    assert constants.series_group_id("Elseworlds / Black Label") == "elseworlds"
    assert constants.series_group_id("Era Inventada") is None


def test_known_story_arcs_map_to_ids():
    assert constants.story_arc_id("Hora Zero") == "zero_hour"
    assert constants.story_arc_id("zero hora") == "zero_hour"
    assert constants.story_arc_id("Zero Hour") == "zero_hour"
    assert constants.story_arc_id("Contágio") == "contagion"
    assert constants.story_arc_id("O Legado do Demônio") == "legacy"
    assert constants.story_arc_id("Terrores dos Cavaleiros") == "knight_terrors"


def test_open_story_arc_gets_a_stable_slug():
    assert constants.story_arc_id("Arco Inventado") == "arco_inventado"
    assert vocabulary.slugify("  Crise  Final!  ") == "crise_final"
    assert vocabulary.slugify("Ação") == "acao"
    # The same name always yields the same ID, even without the overlay.
    assert vocabulary.slugify("Arco Inventado") == vocabulary.slugify("arco inventado")


def test_non_latin_story_arc_gets_a_stable_id():
    first = vocabulary.slugify("暗黒")
    assert first.startswith("arc_")
    assert first == vocabulary.slugify("暗黒")


def test_locale_packs_do_not_duplicate_the_vocabulary():
    for tag in ("pt-BR", "en-US", "de-DE"):
        with open(locales.locale_path(tag), encoding="utf-8") as fh:
            raw = json.load(fh)
        assert "story_arcs" not in raw
        assert "series_groups" not in raw
        pack = locales.load_locale(tag)
        assert pack["series_groups"] == {
            entry_id: vocabulary.series_group_name(entry_id, tag)
            for entry_id in constants.SERIESGROUP_IDS
        }
        assert "story_arcs" not in pack


def test_vocabulary_files_cover_every_supported_language():
    assert vocabulary.validate_data_files(("pt-BR", "en-US", "de-DE")) == []


def test_vocabulary_check_reports_a_missing_language(temp_taxonomy):
    write_pack(temp_taxonomy, aliases={
        "zero_hour": {"names": {"pt-BR": "Hora Zero", "en-US": "Zero Hour"}}
    })
    errors = vocabulary.validate_data_files(("pt-BR", "en-US", "de-DE"))
    assert any("de-DE" in error for error in errors)


def test_taxonomy_pack_is_discoverable():
    assert "dc" in vocabulary.available_packs()
    pack = vocabulary.load_pack()
    assert pack.id == "dc"
    assert pack.imprints == ("DC Comics", "DC Black Label", "DC Vertigo", "DC Universe")
    assert "Lanternas" in pack.nuclei_without_character


def test_unknown_pack_lists_the_available_packs():
    with pytest.raises(vocabulary.VocabularyError, match="Available: dc"):
        vocabulary.load_pack("marvel")


def test_a_publisher_is_not_a_taxonomy_pack():
    with pytest.raises(vocabulary.VocabularyError, match="unknown taxonomy pack"):
        vocabulary.load_pack("Panini Comics")


def test_manifest_rejects_a_reference_outside_the_pack(temp_taxonomy):
    write_pack(temp_taxonomy, manifest=_pack_manifest(series_groups="../x.json"))
    with pytest.raises(vocabulary.VocabularyError, match="must stay inside the pack"):
        vocabulary.load_pack()


def test_manifest_rejects_a_missing_referenced_file(temp_taxonomy):
    write_pack(temp_taxonomy, write_groups=False)
    with pytest.raises(vocabulary.VocabularyError, match="missing file"):
        vocabulary.load_pack()


def test_manifest_rejects_a_bad_id(temp_taxonomy):
    write_pack(temp_taxonomy, manifest=_pack_manifest(id="marvel"))
    with pytest.raises(vocabulary.VocabularyError, match="does not match the directory"):
        vocabulary.load_pack()


def test_manifest_preserves_unknown_keys(temp_taxonomy):
    write_pack(temp_taxonomy, manifest=_pack_manifest(future={"selection": "work"}))
    assert vocabulary.load_pack().raw["future"] == {"selection": "work"}


def test_legacy_pt_display_values_are_unchanged(valid, errors):
    valid["metadata"].update(
        series_group="Pré-Crise", series_group_id="pre_crisis",
        story_arc="Hora Zero", story_arc_id="zero_hour",
    )
    assert errors(valid) == []
    assert constants.series_group_name("pre_crisis", "pt-BR") == "Pré-Crise"
    assert constants.story_arc_name("zero_hour", "pt-BR") == "Hora Zero"


def test_stable_ids_are_valid_values(valid, errors):
    valid["metadata"].update(
        series_group="rebirth", series_group_id="rebirth",
        story_arc="zero_hour", story_arc_id="zero_hour",
    )
    assert errors(valid) == []


def test_de_de_vocabulary_names_are_valid(valid, errors):
    data = german(valid)
    data["metadata"].update(
        series_group="Pre-Crisis", series_group_id="pre_crisis",
        story_arc="Zero Hour", story_arc_id="zero_hour",
    )
    assert errors(data) == []


def test_en_us_vocabulary_names_are_valid(valid, errors):
    data = english(valid)
    data["metadata"].update(
        series_group="The New 52", series_group_id="new_52",
        story_arc="Knight Terrors", story_arc_id="knight_terrors",
    )
    assert errors(data) == []


def test_edition_language_keeps_the_library_display_valid(valid, errors):
    data = english(valid)
    data["metadata"].update(
        series_group="Pós-Crise", series_group_id="post_crisis",
        story_arc="Contágio", story_arc_id="contagion",
    )
    assert errors(data) == []


def test_pt_br_json_rejects_an_english_story_arc_name(valid, errors):
    valid["metadata"].update(story_arc="Zero Hour", story_arc_id="zero_hour")
    assert has(errors(valid), "alias or a name from another language")


def test_unknown_series_group_is_rejected(valid, errors):
    valid["metadata"]["series_group"] = "Era Inventada"
    assert has(errors(valid), "SERIESGROUP_REGISTRY")


def test_story_arc_id_without_a_name_is_rejected(valid, errors):
    valid["metadata"]["story_arc_id"] = "zero_hour"
    assert has(errors(valid), "story_arc is empty")


def test_mismatched_display_and_id_are_rejected(valid, errors):
    valid["metadata"].update(story_arc="Hora Zero", story_arc_id="knight_terrors")
    assert has(errors(valid), "Use the matching ID")


def test_new_story_arc_is_accepted_with_a_source(valid, errors):
    valid["metadata"].update(
        story_arc="Dark Web", story_arc_id="dark_web",
        story_arc_source="https://dc.fandom.com/wiki/Dark_Web",
    )
    assert errors(valid) == []


def test_new_story_arc_requires_a_source(valid, errors):
    valid["metadata"].update(story_arc="Dark Web", story_arc_id="dark_web")
    assert has(errors(valid), "needs metadata.story_arc_source")


def test_new_story_arc_requires_the_derived_id(valid, errors):
    valid["metadata"].update(
        story_arc="Dark Web", story_arc_id="",
        story_arc_source="https://dc.fandom.com/wiki/Dark_Web",
    )
    assert has(errors(valid), "story_arc_id is empty")


def test_new_story_arc_rejects_a_mismatched_id(valid, errors):
    valid["metadata"].update(
        story_arc="Dark Web", story_arc_id="not_dark_web",
        story_arc_source="https://dc.fandom.com/wiki/Dark_Web",
    )
    assert has(errors(valid), "resolves to 'dark_web'")


def test_story_arc_source_must_be_an_http_url(valid, errors):
    valid["metadata"].update(
        story_arc="Hora Zero", story_arc_id="zero_hour",
        story_arc_source="dc.fandom.com/wiki/Zero_Hour",
    )
    assert has(errors(valid), "not an http(s) URL")


def test_near_match_is_a_warning_not_an_error(valid, errors, capsys):
    valid["metadata"].update(
        story_arc="Hora Zera", story_arc_id="hora_zera",
        story_arc_source="https://dc.fandom.com/wiki/Zero_Hour",
    )
    assert errors(valid) == []
    assert "close to a known arc" in capsys.readouterr().err


def test_legacy_id_keys_are_normalized():
    out = schema.normalize_research({
        "metadados": {
            "seriesgroupid": "rebirth",
            "storyarcid": "zero_hour",
            "storyarcsource": "https://example.test/zero-hour",
        }
    })
    assert out["metadata"]["series_group_id"] == "rebirth"
    assert out["metadata"]["story_arc_id"] == "zero_hour"
    assert out["metadata"]["story_arc_source"] == "https://example.test/zero-hour"


def test_template_writes_stable_id_fields():
    assert research.TEMPLATE["metadata"]["series_group_id"] == ""
    assert research.TEMPLATE["metadata"]["story_arc_id"] == ""
    assert research.TEMPLATE["metadata"]["story_arc_source"] == ""


def test_index_is_derived_from_artifacts_and_the_library(tmp_path):
    research_dir = tmp_path / "research"
    research_dir.mkdir()
    (research_dir / "nightwing-079.json").write_text(json.dumps({
        "metadata": {
            "story_arc": "Hora Zero",
            "story_arc_id": "zero_hour",
            "story_arc_source": "https://dc.fandom.com/wiki/Zero_Hour",
            "language": "pt-BR",
        }
    }), encoding="utf-8")

    library_dir = tmp_path / "library"
    library_dir.mkdir()
    cbz = library_dir / "Green Lantern 001.cbz"
    with zipfile.ZipFile(cbz, "w") as archive:
        archive.writestr("ComicInfo.xml", "<ComicInfo><StoryArc>Zero Hour</StoryArc></ComicInfo>")

    index = vocabulary.build_index(str(research_dir), str(library_dir))
    assert index["entries"]["zero_hour"]["count"] == 2
    assert index["entries"]["zero_hour"]["names"]["pt-BR"] == ["Hora Zero"]
    assert index["entries"]["zero_hour"]["names"][""] == ["Zero Hour"]
    assert index["entries"]["zero_hour"]["origins"] == ["research", "library"]
    assert vocabulary.story_arc_lookup("Zero Hour", index).id == "zero_hour"


def test_index_keeps_new_arcs_open(tmp_path):
    research_dir = tmp_path / "research"
    research_dir.mkdir()
    (research_dir / "issue.json").write_text(json.dumps({
        "metadata": {
            "story_arc": "Dark Web",
            "story_arc_id": "dark_web",
            "story_arc_source": "https://dc.fandom.com/wiki/Dark_Web",
            "language": "en-US",
        }
    }), encoding="utf-8")

    index = vocabulary.build_index(str(research_dir))
    assert index["entries"]["dark_web"]["count"] == 1
    assert vocabulary.story_arc_lookup("Dark Web", index).id == "dark_web"
    assert vocabulary.story_arc_lookup("dark web", index).id == "dark_web"


def test_tags_index_collects_artifact_and_library_tags(tmp_path):
    research_dir = tmp_path / "research"
    research_dir.mkdir()
    (research_dir / "nightwing-079.json").write_text(json.dumps({
        "sources": {"tags": [{"tag": "Bludhaven",
                              "url": "https://dc.fandom.com/wiki/Bludhaven"}]},
        "metadata": {"title": "Um Dia Ruim", "tags": "Gotham City, Bludhaven"},
    }), encoding="utf-8")

    library_dir = tmp_path / "library"
    library_dir.mkdir()
    cbz = library_dir / "Green Lantern 001.cbz"
    with zipfile.ZipFile(cbz, "w") as archive:
        archive.writestr("ComicInfo.xml",
                         "<ComicInfo><Tags>Gotham City, Dick Grayson</Tags></ComicInfo>")

    index = vocabulary.build_tags_index(str(research_dir), str(library_dir))
    assert index["entries"]["gotham city"]["count"] == 2
    assert index["entries"]["gotham city"]["origins"] == ["research", "library"]
    assert index["entries"]["bludhaven"]["sources"] == [
        "https://dc.fandom.com/wiki/Bludhaven"
    ]
    assert index["entries"]["dick grayson"]["origins"] == ["library"]
    assert index["titles"]["um dia ruim"]["title"] == "Um Dia Ruim"


def test_tags_index_ignores_a_missing_file(tmp_path):
    missing = tmp_path / "missing" / "tags.index.json"
    assert vocabulary.load_tags_index(str(missing)) == {
        "version": 1, "entries": {}, "titles": {},
    }


def test_codenames_index_collects_from_library_cbzs(tmp_path):
    library_dir = tmp_path / "library"
    library_dir.mkdir()
    cbz = library_dir / "Batman 001.cbz"
    with zipfile.ZipFile(cbz, "w") as archive:
        archive.writestr("ComicInfo.xml",
                         "<ComicInfo><MainCharacterOrTeam>Batman, Robin</MainCharacterOrTeam></ComicInfo>")
    cbz2 = library_dir / "Superman 001.cbz"
    with zipfile.ZipFile(cbz2, "w") as archive:
        archive.writestr("ComicInfo.xml",
                         "<ComicInfo><MainCharacterOrTeam>Superman</MainCharacterOrTeam></ComicInfo>")

    index = vocabulary.build_codenames_index(str(library_dir))
    entries = index["entries"]
    assert entries["batman"]["count"] == 1
    assert entries["robin"]["count"] == 1
    assert entries["superman"]["count"] == 1


def test_codenames_index_ignores_a_missing_library(tmp_path):
    index = vocabulary.build_codenames_index(str(tmp_path / "nonexistent"))
    assert index["version"] == 1
    assert index["entries"] == {}


def test_load_codenames_index_ignores_a_missing_file(tmp_path):
    missing = tmp_path / "missing" / "codenames.index.json"
    assert vocabulary.load_codenames_index(str(missing)) == {
        "version": 1, "entries": {},
    }
