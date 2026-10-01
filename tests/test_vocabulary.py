"""Tests for the localized DC vocabularies: stable IDs, aliases and validation."""

import pytest

from scripts import constants, locales, research, schema


def has(errs, fragment):
    return any(fragment in e for e in errs)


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


def test_legacy_pt_story_arcs_map_to_ids():
    assert constants.story_arc_id("Hora Zero") == "zero_hour"
    assert constants.story_arc_id("zero hora") == "zero_hour"
    assert constants.story_arc_id("Zero Hour") == "zero_hour"
    assert constants.story_arc_id("Contágio") == "contagion"
    assert constants.story_arc_id("O Legado do Demônio") == "legacy"
    assert constants.story_arc_id("Terrores dos Cavaleiros") == "knight_terrors"
    assert constants.story_arc_id("Arco Inventado") is None


@pytest.mark.parametrize("tag", ["pt-BR", "en-US", "de-DE"])
def test_locale_packs_carry_the_vocabulary_names(tag):
    pack = locales.load_locale(tag)
    expected_groups = {
        group_id: constants.series_group_name(group_id, tag)
        for group_id in constants.SERIESGROUP_IDS
    }
    expected_arcs = {
        arc_id: constants.story_arc_name(arc_id, tag)
        for arc_id in constants.STORYARC_IDS
    }
    assert pack["series_groups"] == expected_groups
    assert pack["story_arcs"] == expected_arcs


def test_legacy_pt_display_values_are_unchanged(valid, errors):
    valid["metadata"].update(series_group="Pré-Crise", story_arc="Hora Zero")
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
    valid["metadata"]["story_arc"] = "Zero Hour"
    assert has(errors(valid), "alias or a name from another language")


def test_unknown_story_arc_is_rejected(valid, errors):
    valid["metadata"]["story_arc"] = "Arco Inventado"
    assert has(errors(valid), "STORYARC_EVENTS")


def test_unknown_series_group_is_rejected(valid, errors):
    valid["metadata"]["series_group"] = "Era Inventada"
    assert has(errors(valid), "SERIESGROUP_REGISTRY")


def test_unknown_stable_id_is_rejected(valid, errors):
    valid["metadata"]["story_arc_id"] = "not_an_event"
    assert has(errors(valid), "not a known stable ID")


def test_mismatched_display_and_id_are_rejected(valid, errors):
    valid["metadata"].update(story_arc="Hora Zero", story_arc_id="knight_terrors")
    assert has(errors(valid), "Use the matching ID")


def test_legacy_id_keys_are_normalized():
    out = schema.normalize_research({
        "metadados": {"seriesgroupid": "rebirth", "storyarcid": "zero_hour"}
    })
    assert out["metadata"]["series_group_id"] == "rebirth"
    assert out["metadata"]["story_arc_id"] == "zero_hour"


def test_template_writes_stable_id_fields():
    assert research.TEMPLATE["metadata"]["series_group_id"] == ""
    assert research.TEMPLATE["metadata"]["story_arc_id"] == ""
