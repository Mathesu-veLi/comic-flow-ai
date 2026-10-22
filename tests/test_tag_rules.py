"""Tests for derived tag validation (`scripts/tag_rules.py`)."""

from scripts import constants, research, tag_rules, vocabulary


def has(errs, fragment):
    return any(fragment in e for e in errs)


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
    # R3 threshold is 0.90: "Hora Zera" vs "Hora Zero" scores 0.889, below it.
    findings = validate("Hora Zera", arc_index=arc_index)
    assert codes(findings) == ["TAG_UNSOURCED"]


def test_tag_typo_above_threshold_is_fuzzy():
    arc_index = {"entries": {"zero_hour": {"names": {"pt-BR": ["Hora Zero"]}}}}
    # 0.95 >= 0.90: fuzzy match to the known arc.
    findings = validate("Hora Zeroo", arc_index=arc_index)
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


def test_sources_tags_requires_an_http_url(valid, errors):
    valid["sources"]["tags"].append(
        {"tag": "Time Travel", "url": "ftp://example.test/time"})
    assert has(errors(valid), "sources.tags[1].url is not an http(s) URL")


def test_sources_tags_requires_tag_and_url(valid, errors):
    valid["sources"]["tags"].append({})
    assert has(errors(valid), "needs a non-empty 'tag'")
    assert has(errors(valid), "url is not an http(s) URL")


def test_sources_tags_does_not_satisfy_the_general_source_rule(valid, errors):
    valid["sources"] = {"credits": [], "synopsis": [], "characters": [],
                        "tags": [{"tag": "Bludhaven",
                                  "url": "https://dc.fandom.com/wiki/Bludhaven"}]}
    assert has(errors(valid), "at least one URL")


def test_validate_reports_the_finding_code(valid, errors):
    valid["metadata"].update(story_arc="Hora Zero", story_arc_id="zero_hour")
    valid["metadata"]["tags"] += ", Hora Zero"
    assert any(error.startswith("[TAG_") for error in errors(valid))


def test_no_manual_tag_lists_remain():
    for name in ("STORYARC_TAG_DENY", "EVENT_TAG_DENY",
                 "SERIESGROUP_TAG_DENY", "SERIESGROUP_TAG_DENY_SET"):
        assert not hasattr(constants, name)
    manifest = vocabulary.load_pack().raw
    assert "story_arc_tag_deny_extra" not in manifest
    assert "series_group_tag_deny_extra" not in manifest
