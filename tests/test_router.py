"""Tests for scripts/router.py — where a research JSON lands on disk."""

import os
import sys

from scripts import router, vocabulary


def payload(**kw):
    meta = {
        "nucleus": None,
        "character": None,
        "series": "The Final Night",
        "one_shot": False,
        "crossover": False,
        "format": "Single Issue",
        "filename": "The Final Night #001",
        "volume": "1996",
        "status": "Ended",
        "year_end": "1996",
    }
    meta.update(kw)
    return {"metadata": meta}


def rel(path):
    root = sys.modules["config"].LIBRARY_DIR
    return os.path.relpath(path, root)


def test_ownerless_numbered_series_gets_series_folder():
    r = router.resolve(payload())
    assert rel(r["destination"]) == os.path.join(
        "_crossovers", "The Final Night (1996)", "The Final Night #001.cbz"
    )
    assert rel(r["series_folder"]) == os.path.join("_crossovers", "The Final Night (1996)")
    assert r["new_series"] is True
    assert r["new_folder"] is True


def test_ownerless_tpb_collection_is_a_series_not_a_oneshot():
    """A Saga do Batman - Fase 1 is a series of collected volumes (TPB)."""
    r = router.resolve(payload(
        series="A Saga do Batman - Fase 1",
        filename="A Saga do Batman - Fase 1 #001",
        format="Trade Paperback",
        volume="2021",
        status="Ended",
        year_end="2024",
    ))
    assert rel(r["destination"]) == os.path.join(
        "_crossovers", "A Saga do Batman - Fase 1 (2021-2024)",
        "A Saga do Batman - Fase 1 #001.cbz",
    )


def test_ownerless_volume_named_file_is_a_series():
    r = router.resolve(payload(
        series="A Saga do Batman - Fase 2",
        filename="A Saga do Batman - Fase 2 Volume 4",
        format="Trade Paperback",
        volume="2024",
        status="Continuing",
        year_end=None,
    ))
    assert rel(r["series_folder"]) == os.path.join(
        "_crossovers", "A Saga do Batman - Fase 2 (2024-)"
    )


def test_ownerless_continuing_series_uses_open_suffix():
    r = router.resolve(payload(status="Continuing", year_end=None))
    assert rel(r["series_folder"]) == os.path.join("_crossovers", "The Final Night (1996-)")


def test_lone_collectible_without_number_stays_flat():
    r = router.resolve(payload(
        series="Zero Hora: Crise no Tempo",
        filename="Zero Hora - Crise no Tempo (2020)",
        format="Trade Paperback",
    ))
    assert rel(r["destination"]) == os.path.join("_oneshots", "Zero Hora - Crise no Tempo (2020).cbz")
    assert r["new_series"] is False


def test_ownerless_oneshot_stays_flat():
    r = router.resolve(payload(
        series="Batman: A Piada Mortal",
        filename="Batman - A Piada Mortal",
        one_shot=True,
        format="One-Shot",
    ))
    assert rel(r["destination"]) == os.path.join("_oneshots", "Batman - A Piada Mortal.cbz")
    assert r["new_series"] is False


def test_oneshot_flag_beats_the_number():
    r = router.resolve(payload(one_shot=True, format="One-Shot"))
    assert rel(r["destination"]) == os.path.join("_oneshots", "The Final Night #001.cbz")


def test_missing_series_without_number_stays_flat():
    r = router.resolve(payload(series=None, filename="Evento Sem Serie"))
    assert rel(r["destination"]) == os.path.join("_oneshots", "Evento Sem Serie.cbz")
    assert r["new_series"] is False


def test_crossover_still_wins():
    r = router.resolve(payload(crossover=True, series="Batman e Superman: Os Melhores do Mundo",
                               filename="Batman e Superman - Os Melhores do Mundo #001",
                               volume="2022", status="Continuing", year_end=None))
    assert rel(r["destination"]) == os.path.join(
        "_crossovers", "Batman e Superman - Os Melhores do Mundo (2022-)",
        "Batman e Superman - Os Melhores do Mundo #001.cbz",
    )


def test_owned_series_ignores_the_new_branch():
    r = router.resolve(payload(nucleus="Batman", character="Bruce Wayne",
                               series="Asa Noturna", filename="Asa Noturna #079",
                               volume="2016", status="Continuing", year_end=None))
    assert rel(r["destination"]) == os.path.join(
        "Batman", "Bruce Wayne", "Asa Noturna (2016-)", "Asa Noturna #079.cbz"
    )


def test_new_series_folder_flips_to_false_once_it_exists():
    import config
    pasta = os.path.join(config.LIBRARY_DIR, "_crossovers", "Armageddon 2001 (1991)")
    os.makedirs(pasta, exist_ok=True)
    r = router.resolve(payload(series="Armageddon 2001", filename="Armageddon 2001 #001",
                               volume="1991", status="Ended", year_end="1991"))
    assert rel(r["series_folder"]) == os.path.join("_crossovers", "Armageddon 2001 (1991)")
    assert r["new_series"] is False and r["new_folder"] is False


def test_existing_file_reports_reprocessing():
    import config
    pasta = os.path.join(config.LIBRARY_DIR, "_oneshots")
    os.makedirs(pasta, exist_ok=True)
    open(os.path.join(pasta, "Obra Que Ja Existe.cbz"), "w").close()
    r = router.resolve(payload(series=None, filename="Obra Que Ja Existe"))
    assert r["error"] == "already_processed"


def legacy_payload(**kw):
    """The same payload in the legacy Portuguese spelling."""
    meta = {
        "nucleo": None,
        "personagem": None,
        "serie": "The Final Night",
        "oneshot": False,
        "crossover": False,
        "format": "Single Issue",
        "filename": "The Final Night #001",
        "volume": "1996",
        "status": "Ended",
        "year_end": "1996",
    }
    meta.update(kw)
    return {"metadados": meta}


def test_legacy_payload_resolves_and_returns_english_keys():
    r = router.resolve(legacy_payload(nucleo="Batman", personagem="Bruce Wayne",
                                      serie="Asa Noturna", filename="Asa Noturna #079",
                                      volume="2016", status="Continuing", year_end=None))
    assert rel(r["destination"]) == os.path.join(
        "Batman", "Bruce Wayne", "Asa Noturna (2016-)", "Asa Noturna #079.cbz"
    )
    assert rel(r["series_folder"]) == os.path.join("Batman", "Bruce Wayne", "Asa Noturna (2016-)")
    assert r["new_series"] is True
    assert r["new_folder"] is True
    assert r["warning"] is None
    assert not {"destino", "pasta_serie", "nova_pasta", "nova_serie", "aviso"} & set(r)


def test_missing_series_error_uses_english_keys():
    r = router.resolve(payload(nucleus="Batman", character="Bruce Wayne",
                               series=None, filename="Evento #001"))
    assert r == {
        "error": "missing_serie",
        "message": "Field 'series' is required for non-oneshot, non-crossover files.",
    }


def test_nuclei_without_character_comes_from_the_pack():
    assert router.NUCLEI_WITHOUT_CHARACTER == frozenset(
        vocabulary.load_pack().nuclei_without_character
    )
