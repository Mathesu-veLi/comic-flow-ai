"""Regression tests for scripts/research.py::_validate — one test per business rule.
Each test mutates a known-good JSON and asserts the specific error appears (or not)."""

import pytest

from conftest import gtin13


def has(errs, fragment):
    return any(fragment in e for e in errs)


def test_valid_json_has_no_errors(valid, errors):
    assert errors(valid) == []


@pytest.mark.parametrize("field", ["title", "year", "summary", "filename"])
def test_required_field_empty(valid, errors, field):
    valid["metadata"][field] = ""
    assert has(errors(valid), f"Required field is empty: metadata.{field}")


def test_summary_too_short(valid, errors):
    valid["metadata"]["summary"] = "Curta demais."
    assert has(errors(valid), "summary is too short")


def test_no_source_url(valid, errors):
    valid["sources"] = {"credits": [], "synopsis": [], "characters": []}
    assert has(errors(valid), "at least one URL")


def test_filename_copy_of_raw_name(valid, errors):
    valid["metadata"]["filename"] = "Asa Noturna #079 (2021)"
    assert has(errors(valid), "identical to the original filename")


def test_filename_with_scan_group(valid, errors):
    valid["metadata"]["filename"] = "Asa Noturna #079 (2021) (Darkseid Club)"
    assert has(errors(valid), "scan-group name")


def test_filename_number_must_be_three_digits(valid, errors):
    valid["metadata"]["filename"] = "Asa Noturna #79"
    assert has(errors(valid), "without zero-padding")


def test_invalid_publisher(valid, errors):
    valid["metadata"]["publisher"] = "Marvel"
    assert has(errors(valid), "publisher invalid")


def test_invalid_format(valid, errors):
    valid["metadata"]["format"] = "Comic"
    assert has(errors(valid), "format is invalid")


def test_invalid_status(valid, errors):
    valid["metadata"]["status"] = "Hiatus"
    assert has(errors(valid), "status is invalid")


def test_invalid_seriesgroup(valid, errors):
    valid["metadata"]["series_group"] = "Era Inventada"
    assert has(errors(valid), "series_group is not in the SERIESGROUP_REGISTRY registry")


def test_english_series_is_accepted(valid, errors):
    valid["metadata"]["series"] = "Nightwing"
    assert errors(valid) == []


def test_title_looks_like_series_number(valid, errors):
    valid["metadata"]["title"] = "Asa Noturna #79"
    assert has(errors(valid), "looks unresearched")


def test_english_title_is_accepted(valid, errors):
    valid["metadata"]["title"] = "The Dark Knight Returns"
    assert errors(valid) == []


def test_gtin_valid(valid, errors):
    valid["metadata"]["gtin"] = gtin13("978855000000")
    assert errors(valid) == []


def test_gtin_wrong_check_digit(valid, errors):
    good = gtin13("978855000000")
    valid["metadata"]["gtin"] = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert has(errors(valid), "invalid check digit")


def test_gtin_wrong_length(valid, errors):
    valid["metadata"]["gtin"] = "123"
    assert has(errors(valid), "gtin invalid")


def test_gtin_rejects_isbn10(valid, errors):
    valid["metadata"]["gtin"] = "0306406152"
    assert has(errors(valid), "ISBN-10 is not accepted")


def test_storyarc_canonical_ok(valid, errors):
    valid["metadata"].update(story_arc="Hora Zero", story_arc_id="zero_hour")
    assert not has(errors(valid), "story_arc")


def test_storyarc_wrong_case(valid, errors):
    valid["metadata"].update(story_arc="hora zero", story_arc_id="zero_hour")
    assert has(errors(valid), "non-canonical spelling")


def test_storyarc_unknown_event_requires_a_source(valid, errors):
    valid["metadata"].update(story_arc="Arco Inventado", story_arc_id="arco_inventado")
    assert has(errors(valid), "needs metadata.story_arc_source")


def test_year_end_not_four_digits(valid, errors):
    valid["metadata"].update(status="Ended", year_end="21")
    assert has(errors(valid), "year_end is invalid")


def test_year_end_before_volume(valid, errors):
    valid["metadata"].update(status="Ended", volume="2016", year_end="2010")
    assert has(errors(valid), "is earlier than metadata.volume")


def test_ended_requires_year_end(valid, errors):
    valid["metadata"]["status"] = "Ended"
    assert has(errors(valid), "year_end is empty")


def test_continuing_must_not_have_year_end(valid, errors):
    valid["metadata"].update(status="Continuing", year_end="2022")
    assert has(errors(valid), "but status is 'Continuing'")


TPB_BODY = "Dick Grayson enfrenta um velho inimigo nas ruas de Bludhaven."


def tpb(valid, summary=TPB_BODY, raw_file="Asa Noturna Vol 1 (2022).cbz"):
    valid["file"] = raw_file
    valid["metadata"].update(format="TPB", filename="Asa Noturna Vol 1", summary=summary)
    return valid


def test_tpb_without_collection_line(valid, errors):
    assert has(errors(tpb(valid)), "collection line")


def test_tpb_with_collection_line(valid, errors):
    data = tpb(valid, TPB_BODY + "\n\nColeta: Asa Noturna (2016) #78-#83")
    assert not has(errors(data), "collection line")


def test_tpb_collection_needs_blank_line(valid, errors):
    data = tpb(valid, TPB_BODY + "\nColeta: Asa Noturna (2016) #78-#83")
    assert has(errors(data), "collection line")


def test_tpb_collection_escape_in_notes(valid, errors):
    data = tpb(valid)
    data["notes"] = "Coleta não confirmada: editora não publica o sumário"
    assert not has(errors(data), "collection line")


def test_tpb_scan_is_exempt(valid, errors):
    data = tpb(valid, raw_file="Asa Noturna Vol 1 (Darkseid Club).cbz")
    assert not has(errors(data), "collection line")


def test_single_issue_never_needs_collection(valid, errors):
    assert not has(errors(valid), "collection line")


def test_tags_must_include_all_characters(valid, errors):
    valid["metadata"]["tags"] = "Dick Grayson, Bludhaven"
    assert has(errors(valid), "tags does not include every character")


def test_characters_must_not_be_codenames(valid, errors, monkeypatch):
    monkeypatch.setattr(
        "scripts.vocabulary.load_codenames_index",
        lambda: {"entries": {"batman": {"name": "Batman", "count": 1,
                                   "origins": ["library"]}}},
    )
    valid["metadata"]["characters"] = "Batman, Barbara Gordon"
    valid["metadata"]["mainchar"] = "Batman"
    valid["metadata"]["tags"] = "Batman, Barbara Gordon, Bludhaven"
    assert has(errors(valid), "contains codenames")


def test_tags_must_not_hold_event_names(valid, errors):
    valid["metadata"]["tags"] += ", Terrores dos Cavaleiros"
    assert has(errors(valid), "event/story name")


def test_tags_must_not_hold_era_names(valid, errors):
    valid["metadata"]["tags"] += ", Absolute Universe"
    assert has(errors(valid), "era name")


def test_tags_must_not_hold_issue_title(valid, errors):
    valid["metadata"]["tags"] += ", Um Dia Ruim"
    assert has(errors(valid), "contains the issue/arc title")


EN_BODY = "Dick Grayson faces an old enemy on the streets of Bludhaven."
DE_BODY = "Dick Grayson stellt sich in Bludhaven einem alten Feind und muss sich beweisen."


def english(valid):
    valid["file"] = "Nightwing #079 (2021).cbz"
    valid["metadata"].update(
        series="Nightwing", filename="Nightwing #079", title="A Bad Day",
        publisher="DC Black Label", language="en-US", summary=EN_BODY,
    )
    return valid


def german(valid):
    valid["file"] = "Nightwing #079 (2021).cbz"
    valid["metadata"].update(
        series="Nightwing", filename="Nightwing #079", title="Ein schlechter Tag",
        publisher="Panini Verlags GmbH", language="de-DE", summary=DE_BODY,
    )
    return valid


def test_en_us_json_is_valid(valid, errors, edition_mode):
    assert errors(english(valid)) == []


def test_de_de_json_is_valid(valid, errors, edition_mode):
    assert errors(german(valid)) == []


def test_de_de_publisher_alias_is_accepted(valid, errors, edition_mode):
    data = german(valid)
    data["metadata"]["publisher"] = "Panini"
    assert errors(data) == []


def test_legacy_pt_br_json_is_still_valid(legacy, errors):
    assert errors(legacy) == []


def test_en_us_tpb_requires_collects_line(valid, errors, edition_mode):
    data = english(valid)
    data["metadata"].update(format="TPB", filename="Nightwing Vol 1")
    assert has(errors(data), "collection line")


def test_en_us_tpb_with_collects_line_is_valid(valid, errors, edition_mode):
    data = english(valid)
    data["metadata"].update(format="TPB", filename="Nightwing Vol 1",
                            summary=EN_BODY + "\n\nCollects: Nightwing (2016) #78-#83")
    assert not has(errors(data), "collection line")


def test_de_de_tpb_requires_enthaelt_line(valid, errors, edition_mode):
    data = german(valid)
    data["metadata"].update(format="TPB", filename="Nightwing Band 1")
    assert has(errors(data), "collection line")


def test_de_de_tpb_with_enthaelt_line_is_valid(valid, errors, edition_mode):
    data = german(valid)
    data["metadata"].update(format="TPB", filename="Nightwing Band 1",
                            summary=DE_BODY + "\n\nEnthält: Nightwing (2016) #78-#83")
    assert not has(errors(data), "collection line")


def test_non_latin_text_is_not_mojibake(valid, errors):
    valid["metadata"]["title"] = "夜の騎士"
    valid["metadata"]["summary"] = "ディック・グレイソンはブルードヘイブンの街で古い敵と対峙する。"
    valid["notes"] = "Бэтмен и Найтвинг: источник en-US."
    assert not has(errors(valid), "mojibake")


def test_utf8_as_latin1_mojibake_is_flagged(valid, errors):
    valid["metadata"]["summary"] = "Dick Grayson enfrenta FranÃ§ois nas ruas de Bludhaven."
    assert has(errors(valid), "mojibake")


def test_replacement_character_is_flagged(valid, errors):
    valid["metadata"]["summary"] = "Dick Grayson enfrenta um inimigo \ufffd nas ruas."
    assert has(errors(valid), "mojibake")


EN_BODY = (
    "Dick Grayson faces an old enemy on the streets of Bludhaven while trying "
    "to solve a mystery that threatens the whole city."
)


def test_library_mode_flags_english_free_text(valid, errors, monkeypatch):
    import config

    monkeypatch.setattr(config, "METADATA_MODE", "library")
    valid["metadata"].update(
        title="A Bad Day", summary=EN_BODY, mainchar="Nightwing",
        characters="Dick Grayson, Barbara Gordon",
        tags="Dick Grayson, Barbara Gordon, Bludhaven",
    )
    assert has(errors(valid), "free text is written in en-US")


def test_edition_mode_accepts_english_free_text(valid, errors, monkeypatch):
    import config

    monkeypatch.setattr(config, "METADATA_MODE", "edition")
    valid["metadata"].update(
        language="en-US", publisher="DC Comics", title="A Bad Day",
        summary=EN_BODY, mainchar="Nightwing",
        characters="Dick Grayson, Barbara Gordon",
        tags="Dick Grayson, Barbara Gordon, Bludhaven",
    )
    assert errors(valid) == []


def test_edition_mode_flags_portuguese_free_text(valid, errors, monkeypatch):
    import config

    monkeypatch.setattr(config, "METADATA_MODE", "edition")
    valid["metadata"].update(language="en-US", publisher="DC Comics")
    assert has(errors(valid), "free text is written in pt-BR")


def test_invalid_metadata_mode_is_a_config_error(monkeypatch):
    import config
    from scripts import config_compat

    monkeypatch.setattr(config, "METADATA_MODE", "mixed")
    with pytest.raises(config_compat.ConfigError):
        config_compat.metadata_mode()
