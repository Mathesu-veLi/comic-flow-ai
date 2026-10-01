"""Tests for the locale packs and scripts/locales.py."""

import os

import pytest

from scripts import locales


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
    assert locales.label("annual", "de-DE") == "Jahresband"


def test_missing_label_is_an_error():
    with pytest.raises(locales.LocaleError):
        locales.label("does_not_exist", "pt-BR")


def test_publisher_aliases_resolve_per_market():
    assert locales.canonical_publisher("Panini", "de-DE") == "Panini Verlags GmbH"
    assert locales.canonical_publisher("Panini", "pt-BR") == "Panini Comics"
    assert locales.canonical_publisher("Abril", "pt-BR") == "Editora Abril"
    assert locales.known_publisher("DC Black Label", "de-DE")
    assert not locales.known_publisher("Marvel", "pt-BR")


def test_gtin_accepts_ean13_and_upca_only():
    assert locales.gtin_accept("en-US") == ("ean13", "upca")
    pack = locales.load_locale("pt-BR")
    assert "isbn10" in pack["gtin"]["reject"]
