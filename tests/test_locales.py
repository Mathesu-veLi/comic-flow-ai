"""Tests for the locale packs and scripts/locales.py."""

import os

import pytest

from scripts import locales, vocabulary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_load_locale_accepts_canonical_and_lowercase_tags():
    pack = locales.load_locale("pt-BR")
    assert pack["language"] == "pt-BR"
    assert pack["tesseract"] == "por"
    assert locales.load_locale("de-de")["language"] == "de-DE"
    assert locales.load_locale("EN-us")["language"] == "en-US"


def test_unknown_language_is_rejected_with_the_supported_list():
    with pytest.raises(locales.LocaleError) as exc:
        locales.load_locale("pt")
    message = str(exc.value)
    assert "unsupported language" in message
    assert "en-US, pt-BR, de-DE" in message
    with pytest.raises(locales.LocaleError):
        locales.load_locale("pt_br")


def test_locale_file_name_is_lowercase_bcp47():
    assert os.path.basename(locales.locale_path("pt-BR")) == "pt-br.json"


def test_labels_are_localized():
    assert locales.label("collected_prefix", "pt-BR") == "Coleta:"
    assert locales.label("collected_prefix", "en-US") == "Collects:"
    assert locales.label("collected_prefix", "de-DE") == "Enthält:"
    assert locales.label("annual", "de-DE") == "Annual"


def test_missing_label_is_an_error():
    with pytest.raises(locales.LocaleError):
        locales.label("does_not_exist", "pt-BR")


def test_every_pack_carries_the_full_label_set():
    for tag in ("pt-BR", "en-US", "de-DE"):
        pack = locales.load_locale(tag)
        for key in locales.REQUIRED_LABELS:
            assert str(pack["labels"][key]).strip(), (tag, key)
    assert locales.label("chapter_part", "de-DE") == "Teil"
    assert locales.label("chapter", "en-US") == "Chapter"
    assert locales.label("collects", "pt-BR") == "Coleta:"


def test_collected_prefix_is_the_legacy_spelling_of_collects(tmp_path, monkeypatch):
    import json

    with open(locales.locale_path("pt-BR"), encoding="utf-8") as fh:
        pack = json.load(fh)
    pack["labels"].pop("collects")
    pack["labels"]["collected_prefix"] = "Coleta:"
    (tmp_path / "pt-br.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setattr(locales, "LOCALES_DIR", str(tmp_path))

    assert locales.label("collects", "pt-BR") == "Coleta:"
    assert locales.label("collected_prefix", "pt-BR") == "Coleta:"


def test_publisher_aliases_resolve_per_market():
    assert locales.canonical_publisher("Panini", "de-DE") == "Panini Verlags GmbH"
    assert locales.canonical_publisher("Panini", "pt-BR") == "Panini Comics"
    assert locales.canonical_publisher("Abril", "pt-BR") == "Editora Abril"
    assert locales.known_publisher("DC Black Label", "de-DE")
    assert not locales.known_publisher("Marvel", "pt-BR")


def test_pack_imprints_are_accepted_in_every_market():
    for tag in ("pt-BR", "en-US", "de-DE"):
        for imprint in vocabulary.load_pack().imprints:
            assert locales.known_publisher(imprint, tag), (tag, imprint)


def test_panini_is_accepted_without_changing_the_pack():
    assert locales.known_publisher("Panini Comics", "pt-BR")
    assert vocabulary.load_pack().id == "dc"


def test_known_publisher_any_market_accepts_every_market_and_imprint():
    imprints = vocabulary.load_pack().imprints
    for tag in ("pt-BR", "en-US", "de-DE"):
        canonical = locales.load_locale(tag)["publishers"]["canonical"]
        for name in list(canonical) + list(imprints):
            assert locales.known_publisher_any_market(name), name
    assert not locales.known_publisher_any_market("Marvel")


def test_known_publisher_any_market_resolves_aliases():
    assert locales.known_publisher_any_market("Panini")


def test_verify_cbz_has_no_closed_publisher_list():
    with open(os.path.join(ROOT, "scripts", "cli", "verify_cbz.sh"),
              encoding="utf-8") as fh:
        assert "VALID_PUBLISHERS" not in fh.read()


def test_gtin_accepts_ean13_and_upca_only():
    assert locales.gtin_accept("en-US") == ("ean13", "upca")
    pack = locales.load_locale("pt-BR")
    assert "isbn10" in pack["gtin"]["reject"]


def test_detection_codes_come_from_the_packs():
    assert locales.tesseract_map() == {
        "en-US": "eng", "pt-BR": "por", "de-DE": "deu",
    }
    lm = locales.langid_map()
    assert lm.get("en") == "en-US"
    assert lm.get("pt") == "pt-BR"
    assert lm.get("de") == "de-DE"
    # langid may return "br" for pt-BR text
    assert lm.get("br") == "pt-BR"


def test_skip_markers_union_every_pack_and_the_neutral_fallback():
    markers = set(locales.all_skip_markers())
    assert {"expediente", "impressum", "credits", "advertisement", "scan"} <= markers
    assert "expediente" not in locales.skip_markers("de-DE")


def test_pack_without_a_langid_code_is_rejected(tmp_path, monkeypatch):
    import json

    with open(locales.locale_path("pt-BR"), encoding="utf-8") as fh:
        pack = json.load(fh)
    pack.pop("langid")
    (tmp_path / "pt-br.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setattr(locales, "LOCALES_DIR", str(tmp_path))

    with pytest.raises(locales.LocaleError) as exc:
        locales.load_locale("pt-BR")
    assert "'langid'" in str(exc.value)
