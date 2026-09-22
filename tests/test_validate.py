"""Regression tests for scripts/research.py::_validate — one test per business rule.
Each test mutates a known-good JSON and asserts the specific error appears (or not)."""

import pytest

from conftest import gtin13


def _has_pt_dict() -> bool:
    from scripts.research import _pt_dictionary
    return _pt_dictionary() is not None


HAS_PT_DICT = _has_pt_dict()


def has(errs, fragment):
    return any(fragment in e for e in errs)


def test_valid_json_has_no_errors(valid, errors):
    assert errors(valid) == []


# ---- required fields -------------------------------------------------------
@pytest.mark.parametrize("field", ["title", "year", "summary", "filename"])
def test_required_field_empty(valid, errors, field):
    valid["metadados"][field] = ""
    assert has(errors(valid), f"Campo obrigatório vazio: metadados.{field}")


def test_summary_too_short(valid, errors):
    valid["metadados"]["summary"] = "Curta demais."
    assert has(errors(valid), "summary muito curta")


def test_no_source_url(valid, errors):
    valid["fontes"] = {"creditos": [], "sinopse": [], "personagens": []}
    assert has(errors(valid), "pelo menos uma URL")


# ---- filename --------------------------------------------------------------
def test_filename_copy_of_raw_name(valid, errors):
    valid["metadados"]["filename"] = "Asa Noturna #079 (2021)"
    assert has(errors(valid), "igual ao nome do arquivo original")


def test_filename_with_scan_group(valid, errors):
    valid["metadados"]["filename"] = "Asa Noturna #079 (2021) (Darkseid Club)"
    assert has(errors(valid), "nome de grupo de scan")


def test_filename_number_must_be_three_digits(valid, errors):
    valid["metadados"]["filename"] = "Asa Noturna #79"
    assert has(errors(valid), "sem zero-padding")


# ---- closed lists ----------------------------------------------------------
def test_invalid_publisher(valid, errors):
    valid["metadados"]["publisher"] = "Panini"
    assert has(errors(valid), "publisher inválido")


def test_invalid_format(valid, errors):
    valid["metadados"]["format"] = "Comic"
    assert has(errors(valid), "format inválido")


def test_invalid_status(valid, errors):
    valid["metadados"]["status"] = "Hiatus"
    assert has(errors(valid), "status inválido")


def test_invalid_seriesgroup(valid, errors):
    valid["metadados"]["seriesgroup"] = "Era Inventada"
    assert has(errors(valid), "seriesgroup inválido")


# ---- series / title language ----------------------------------------------
def test_series_in_english(valid, errors):
    valid["metadados"]["serie"] = "Nightwing"
    assert has(errors(valid), "serie parece estar em inglês")


def test_title_looks_like_series_number(valid, errors):
    valid["metadados"]["title"] = "Asa Noturna #79"
    assert has(errors(valid), "parece não pesquisado")


@pytest.mark.skipif(not HAS_PT_DICT, reason="pt_BR hunspell dictionary not available (spylls + system pt_BR)")
def test_english_title_flagged_and_escape_hatch(valid, errors):
    valid["metadados"]["title"] = "The Dark Knight Returns"
    assert has(errors(valid), "parece estar em inglês")
    valid["notas"] = "Título em inglês mantido: nome próprio da marca"
    assert not has(errors(valid), "parece estar em inglês")


# ---- GTIN ------------------------------------------------------------------
def test_gtin_valid(valid, errors):
    valid["metadados"]["gtin"] = gtin13("978855000000")
    assert errors(valid) == []


def test_gtin_wrong_check_digit(valid, errors):
    good = gtin13("978855000000")
    valid["metadados"]["gtin"] = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert has(errors(valid), "dígito verificador incorreto")


def test_gtin_wrong_length(valid, errors):
    valid["metadados"]["gtin"] = "123"
    assert has(errors(valid), "gtin inválido")


# ---- storyarc --------------------------------------------------------------
def test_storyarc_canonical_ok(valid, errors):
    valid["metadados"]["storyarc"] = "Hora Zero"
    assert not has(errors(valid), "storyarc")


def test_storyarc_wrong_case(valid, errors):
    valid["metadados"]["storyarc"] = "hora zero"
    assert has(errors(valid), "fora da grafia canônica")


def test_storyarc_unknown_event(valid, errors):
    valid["metadados"]["storyarc"] = "Arco Inventado"
    assert has(errors(valid), "fora do registro STORYARC_EVENTS")


# ---- year_end / status -----------------------------------------------------
def test_year_end_not_four_digits(valid, errors):
    valid["metadados"].update(status="Ended", year_end="21")
    assert has(errors(valid), "year_end inválido")


def test_year_end_before_volume(valid, errors):
    valid["metadados"].update(status="Ended", volume="2016", year_end="2010")
    assert has(errors(valid), "anterior a metadados.volume")


def test_ended_requires_year_end(valid, errors):
    valid["metadados"]["status"] = "Ended"
    assert has(errors(valid), "year_end vazio")


def test_continuing_must_not_have_year_end(valid, errors):
    valid["metadados"].update(status="Continuing", year_end="2022")
    assert has(errors(valid), "mas status é 'Continuing'")


# ---- Coleta line (collected formats) ---------------------------------------
TPB_BODY = "Dick Grayson enfrenta um velho inimigo nas ruas de Bludhaven."


def tpb(valid, summary=TPB_BODY, arquivo="Asa Noturna Vol 1 (2022).cbz"):
    valid["arquivo"] = arquivo
    valid["metadados"].update(format="TPB", filename="Asa Noturna Vol 1", summary=summary)
    return valid


def test_tpb_without_collection_line(valid, errors):
    assert has(errors(tpb(valid)), "sem a linha final 'Coleta:'")


def test_tpb_with_collection_line(valid, errors):
    data = tpb(valid, TPB_BODY + "\n\nColeta: Asa Noturna (2016) #78-#83")
    assert not has(errors(data), "Coleta")


def test_tpb_collection_needs_blank_line(valid, errors):
    data = tpb(valid, TPB_BODY + "\nColeta: Asa Noturna (2016) #78-#83")
    assert has(errors(data), "sem a linha final 'Coleta:'")


def test_tpb_collection_escape_in_notes(valid, errors):
    data = tpb(valid)
    data["notas"] = "Coleta não confirmada: editora não publica o sumário"
    assert not has(errors(data), "Coleta")


def test_tpb_scan_is_exempt(valid, errors):
    data = tpb(valid, arquivo="Asa Noturna Vol 1 (Darkseid Club).cbz")
    assert not has(errors(data), "Coleta")


def test_single_issue_never_needs_collection(valid, errors):
    assert not has(errors(valid), "Coleta")


# ---- characters / tags -----------------------------------------------------
def test_tags_must_include_all_characters(valid, errors):
    valid["metadados"]["tags"] = "Dick Grayson, Bludhaven"
    assert has(errors(valid), "tags não inclui todos os personagens")


def test_characters_must_not_be_codenames(valid, errors):
    valid["metadados"]["characters"] = "Batman, Barbara Gordon"
    valid["metadados"]["tags"] = "Batman, Barbara Gordon, Bludhaven"
    assert has(errors(valid), "contém codinomes")


def test_tags_must_not_hold_event_names(valid, errors):
    valid["metadados"]["tags"] += ", Terrores dos Cavaleiros"
    assert has(errors(valid), "nome de evento/história")


def test_tags_must_not_hold_era_names(valid, errors):
    valid["metadados"]["tags"] += ", Absolute Universe"
    assert has(errors(valid), "nome de era")


def test_tags_must_not_hold_issue_title(valid, errors):
    valid["metadados"]["tags"] += ", Um Dia Ruim"
    assert has(errors(valid), "contém o título da edição")
