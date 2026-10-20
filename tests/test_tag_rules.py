"""Tests for derived tag validation (`scripts/tag_rules.py`)."""

from scripts import tag_rules


def codes(findings):
    return [finding.code for finding in findings]


def validate(tags, *, characters="", story_arc="", title="", arc_index=None,
             tags_index=None, era_registry=None, sources=None):
    meta = {
        "tags": tags,
        "characters": characters,
        "story_arc": story_arc,
        "title": title,
    }
    return tag_rules.validate_tags(
        meta, sources or {}, arc_index or {}, tags_index or {}, era_registry or {}
    )


def test_normalize_tag_strips_accents_case_and_dashes():
    assert tag_rules.normalize_tag("  Pós-Crise & Cia. — X_Y ") == (
        "pos crise and cia. x y"
    )


def test_tag_equal_to_own_story_arc_is_an_error():
    findings = validate("Hora Zero", story_arc="hora zero")
    assert codes(findings) == ["TAG_ARC_ECHO"]


def test_tag_known_only_in_the_arc_index_is_an_error():
    arc_index = {"entries": {"hard_traveling_heroes": {
        "names": {"pt-BR": ["Hard-Traveling Heroes"]}}}}
    findings = validate("Hard-Traveling Heroes", arc_index=arc_index)
    assert codes(findings) == ["TAG_ARC_KNOWN"]


def test_tag_typo_of_an_arc_is_an_error():
    arc_index = {"entries": {"zero_hour": {"names": {"pt-BR": ["Hora Zero"]}}}}
    findings = validate("Hora Zera", arc_index=arc_index)
    assert codes(findings) == ["TAG_ARC_FUZZY"]


def test_tag_equal_to_an_era_is_an_error():
    era_registry = {"post_crisis": {
        "names": {"pt-BR": "Pós-Crise"}, "aliases": ["pós-crise"]}}
    findings = validate("Pós-Crise", era_registry=era_registry)
    assert codes(findings) == ["TAG_ERA"]


def test_tag_equal_to_another_title_is_a_warning():
    tags_index = {
        "entries": {"um dia ruim": {"tag": "Um Dia Ruim"}},
        "titles": {"um dia ruim": {"title": "Um Dia Ruim"}},
    }
    findings = validate("Um Dia Ruim", title="Outra Coisa", tags_index=tags_index)
    assert codes(findings) == ["TAG_TITLE_ECHO"]
    assert findings[0].severity == "warning"


def test_unsourced_tag_is_an_error():
    findings = validate("Time Travel")
    assert codes(findings) == ["TAG_UNSOURCED"]
    assert findings[0].severity == "error"


def test_sourced_tag_passes():
    sources = {"tags": [{"tag": "Time Travel",
                         "url": "https://dc.fandom.com/wiki/Time_Travel"}]}
    assert validate("Time Travel", sources=sources) == []


def test_tag_from_characters_passes():
    assert validate("Dick Grayson", characters="Dick Grayson, Barbara Gordon") == []


def test_tag_in_the_tags_index_passes():
    tags_index = {"entries": {"gotham city": {"tag": "Gotham City"}}}
    assert validate("Gotham City", tags_index=tags_index) == []


def test_series_and_mainchar_names_can_be_tags():
    tags_index = {"entries": {"asa noturna": {"tag": "Asa Noturna"}}}
    assert validate("Asa Noturna", tags_index=tags_index) == []


def test_arc_introduced_by_another_artifact_is_caught():
    arc_index = {"entries": {"hard_traveling_heroes": {
        "names": {"pt-BR": ["Hard-Traveling Heroes"]}}}}
    findings = validate("Hard-Traveling Heroes", arc_index=arc_index)
    assert codes(findings) in (["TAG_ARC_KNOWN"], ["TAG_ARC_FUZZY"])
