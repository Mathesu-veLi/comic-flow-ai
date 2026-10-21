"""Tests for the English schema layer: normalization, legacy readers, creation."""

import json
import os
import sys
import types

import pytest

from scripts import config_compat, research, router, schema


def all_keys(obj):
    """Yield every mapping key in a nested JSON value."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from all_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from all_keys(item)


def test_normalize_renames_nested_keys_and_keeps_values(legacy):
    out = schema.normalize_research(legacy)
    assert out["file"] == legacy["arquivo"]
    assert out["sources"]["credits"] == legacy["fontes"]["creditos"]
    assert out["metadata"]["series"] == "Asa Noturna"
    assert out["metadata"]["one_shot"] is False
    assert out["metadata"]["series_group"] == ""
    assert out["metadata"]["series_group_id"] == ""
    assert out["metadata"]["story_arc_number"] == ""
    assert out["metadata"]["story_arc_id"] == ""
    assert out["metadata"]["alternate_series"] == ""
    assert out["notes"] == ""
    assert "arquivo" not in out and "fontes" not in out
    assert "metadados" not in out and "notas" not in out
    assert all(key in out["metadata"] for key in (
        "nucleus", "character", "one_shot", "story_arc", "story_arc_id",
        "story_arc_number", "series_group_id",
    ))


def test_normalize_is_idempotent(legacy):
    once = schema.normalize_research(legacy)
    assert schema.normalize_research(once) == once


def test_normalize_preserves_unknown_keys_at_every_depth(legacy):
    legacy["custom_top"] = {"keep": 1}
    legacy["metadados"]["custom_nested"] = ["x"]
    out = schema.normalize_research(legacy)
    assert out["custom_top"] == {"keep": 1}
    assert out["metadata"]["custom_nested"] == ["x"]


def test_normalize_does_not_touch_values(legacy):
    legacy["metadados"]["title"] = "arquivo de notas"
    out = schema.normalize_research(legacy)
    assert out["metadata"]["title"] == "arquivo de notas"


def test_english_key_wins_and_warns_on_conflict():
    warnings = []
    data = {"metadados": {"serie": "Antigo"}, "metadata": {"series": "Novo"}}
    out = schema.normalize_research(data, warn=warnings.append)
    assert out["metadata"]["series"] == "Novo"
    assert len(warnings) == 1 and "metadata.serie" in warnings[0]


def test_english_key_wins_silently_when_values_match():
    warnings = []
    data = {"metadata": {"series": "Igual"}, "metadados": {"serie": "Igual"}}
    out = schema.normalize_research(data, warn=warnings.append)
    assert out["metadata"]["series"] == "Igual"
    assert warnings == []


def test_router_result_normalization_uses_english_codes():
    out = schema.normalize_router_result({
        "destino": "/x.cbz", "pasta_serie": "/x", "nova_pasta": True,
        "nova_serie": True, "aviso": None, "erro": "reprocessamento",
        "mensagem": "already there",
    })
    assert out == {
        "destination": "/x.cbz", "series_folder": "/x", "new_folder": True,
        "new_series": True, "warning": None, "error": "already_processed",
        "message": "already there",
    }


def test_queue_status_normalization():
    assert schema.normalize_queue_status("pesquisado") == "researched"
    assert schema.normalize_queue_status("novo") == "new"
    assert schema.normalize_queue_status("researched") == "researched"


def test_legacy_research_json_validates(legacy, errors):
    assert errors(legacy) == []


def test_legacy_research_json_resolves(legacy):
    result = router.resolve(legacy)
    assert result["destination"].endswith("Asa Noturna #079.cbz")
    assert result["series_folder"].endswith("Asa Noturna (2016-)")
    assert result["new_series"] is True


def test_json_path_is_the_unchanged_slug_artifact(legacy):
    path = research.json_path_for("Asa Noturna #079 (2021).cbz")
    assert path == os.path.join(config_compat.cache_research(), "asa_noturna_079_2021.json")


def test_create_writes_only_english_keys(fake_config, tmp_path):
    raw = f"Teste Schema {tmp_path.name} #001 (2020).cbz"
    dest = research.json_path_for(raw)
    try:
        research.cmd_create(types.SimpleNamespace(file=raw, formato=None))
        with open(dest) as f:
            data = json.load(f)
    finally:
        if os.path.exists(dest):
            os.remove(dest)

    assert set(data) == {"file", "sources", "metadata", "notes"}
    assert data["file"] == raw
    assert data["metadata"]["filename"] == os.path.splitext(raw)[0]
    assert data["metadata"]["language"] == ""
    assert data["metadata"]["language_confidence"] is None
    assert data["metadata"]["language_pages"] == []
    assert data["metadata"]["language_source"] == ""
    assert data["metadata"]["series_group_id"] == ""
    assert data["metadata"]["story_arc_id"] == ""
    assert not set(all_keys(data)) & set(schema.RESEARCH_ALIASES)


def test_create_normalizes_a_legacy_file_without_overwriting_it(fake_config, legacy, tmp_path):
    raw = f"Teste Legado {tmp_path.name} #001 (2020).cbz"
    dest = research.json_path_for(raw)
    legacy["arquivo"] = raw
    legacy["metadados"]["title"] = "Pesquisa Real"
    with open(dest, "w") as f:
        json.dump(legacy, f, ensure_ascii=False, indent=2)
    try:
        with pytest.raises(SystemExit) as exc:
            research.cmd_create(types.SimpleNamespace(file=raw, formato=None))
        assert exc.value.code == 1
        with open(dest) as f:
            data = json.load(f)
    finally:
        if os.path.exists(dest):
            os.remove(dest)

    assert data["metadata"]["title"] == "Pesquisa Real"
    assert data["metadata"]["series"] == "Asa Noturna"
    assert not set(all_keys(data)) & set(schema.RESEARCH_ALIASES)


def test_pristine_template_with_sources_tags():
    data = json.loads(json.dumps(research.TEMPLATE))
    assert data["sources"]["tags"] == []
    assert research._is_pristine_template(data)
    data["sources"]["tags"].append(
        {"tag": "Bludhaven", "url": "https://dc.fandom.com/wiki/Bludhaven"})
    assert not research._is_pristine_template(data)


def test_model_applies_a_format_preset_from_the_cli(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["research.py", "model", "--format", "tpb"])
    with pytest.raises(SystemExit):
        research.main()
    data = json.loads(capsys.readouterr().out)
    assert data["metadata"]["format"] == "TPB"
    assert data["metadata"]["one_shot"] is False


def test_cache_falls_back_to_legacy_config_names(fake_config, monkeypatch, tmp_path):
    legacy_research = str(tmp_path / "pesquisas")
    legacy_covers = str(tmp_path / "capas")
    monkeypatch.setattr(fake_config, "CACHE_PESQUISAS", legacy_research, raising=False)
    monkeypatch.setattr(fake_config, "CACHE_CAPAS", legacy_covers, raising=False)
    monkeypatch.delattr(fake_config, "CACHE_RESEARCH")
    monkeypatch.delattr(fake_config, "CACHE_COVERS")
    assert config_compat.cache_research() == legacy_research
    assert config_compat.cache_covers() == legacy_covers


def test_library_language_is_required(fake_config, monkeypatch):
    monkeypatch.delattr(fake_config, "LIBRARY_LANGUAGE")
    with pytest.raises(config_compat.ConfigError) as excinfo:
        config_compat.library_language()
    assert "LIBRARY_LANGUAGE is required" in str(excinfo.value)


def test_library_language_must_be_supported(fake_config, monkeypatch):
    monkeypatch.setattr(fake_config, "LIBRARY_LANGUAGE", "xx-XX")
    with pytest.raises(config_compat.ConfigError) as excinfo:
        config_compat.library_language()
    assert "xx-XX" in str(excinfo.value)


def test_supported_languages_rejects_a_string(fake_config, monkeypatch):
    monkeypatch.setattr(fake_config, "SUPPORTED_LANGUAGES", "en-US,pt-BR")
    with pytest.raises(config_compat.ConfigError) as excinfo:
        config_compat.supported_languages()
    assert "tuple or list" in str(excinfo.value)


def test_supported_languages_rejects_a_missing_pack(fake_config, monkeypatch):
    monkeypatch.setattr(fake_config, "SUPPORTED_LANGUAGES", ("en-US", "xx-XX"))
    with pytest.raises(config_compat.ConfigError) as excinfo:
        config_compat.supported_languages()
    assert "xx-XX" in str(excinfo.value) and "missing" in str(excinfo.value)


def test_supported_languages_rejects_a_duplicate(fake_config, monkeypatch):
    monkeypatch.setattr(fake_config, "SUPPORTED_LANGUAGES", ("en-US", "en-US"))
    with pytest.raises(config_compat.ConfigError) as excinfo:
        config_compat.supported_languages()
    assert "more than once" in str(excinfo.value)


def test_metadata_mode_falls_back_to_library(fake_config, monkeypatch, capsys):
    monkeypatch.delattr(fake_config, "METADATA_MODE")
    monkeypatch.setattr(config_compat, "_warned", set())
    assert config_compat.metadata_mode() == "library"
    assert "METADATA_MODE is not set" in capsys.readouterr().err
