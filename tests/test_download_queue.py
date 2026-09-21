"""Tests for scripts/download_queue.py — phases are derived from disk; only errors/timings are stored."""

import json
import os
import shutil

import pytest

from scripts import download_queue, research


@pytest.fixture(autouse=True)
def clean(fake_config, monkeypatch):
    for d in (fake_config.INPUT_DIR, fake_config.CACHE_CAPAS, fake_config.CACHE_PESQUISAS, fake_config.LOGS_DIR):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    for f in (download_queue.errors_path(),):
        if os.path.exists(f):
            os.remove(f)
    monkeypatch.setattr("scripts.batch._already_processed", lambda raw: "")


def add(fake_config, name):
    path = os.path.join(fake_config.INPUT_DIR, name)
    open(path, "w").write("x")
    return path


def write_json(path, data):
    jp = research.json_path_for(path)
    os.makedirs(os.path.dirname(jp), exist_ok=True)
    json.dump(data, open(jp, "w"))


def test_phases_are_derived_from_disk(fake_config, valid):
    new = add(fake_config, "Asa Noturna #001 (2021).cbz")
    cover = add(fake_config, "Asa Noturna #002 (2021).cbz")
    partial = add(fake_config, "Asa Noturna #003 (2021).cbz")
    done = add(fake_config, "Asa Noturna #004 (2021).cbz")
    open(os.path.join(fake_config.CACHE_CAPAS, research.slug_for(cover) + ".meta.json"), "w").write("{}")
    write_json(partial, json.loads(json.dumps(research.TEMPLATE)))     # pristine template
    valid["arquivo"] = os.path.basename(done)
    write_json(done, valid)
    phases = {i["name"]: i["phase"] for i in download_queue.snapshot()}
    assert phases == {os.path.basename(new): "novo", os.path.basename(cover): "capa_lida",
                      os.path.basename(partial): "pesquisa_parcial", os.path.basename(done): "pesquisado"}


def test_converted_files_are_excluded_from_next_batch(fake_config, monkeypatch, capsys):
    add(fake_config, "Asa Noturna #001.cbz")
    monkeypatch.setattr("scripts.batch._already_processed", lambda raw: "/lib/x.cbz")
    download_queue.cmd_proximo(10, False)
    assert "FILA VAZIA" in capsys.readouterr().out


def test_next_batch_resumes_most_advanced_group_sorted_and_capped(fake_config, capsys):
    for n in (12, 3, 7):
        add(fake_config, f"Batman #{n:03d} (2020).cbz")
    for n in range(1, 16):
        add(fake_config, f"Asa Noturna #{n:03d} (2021).cbz")
    # Batman is smaller, but one of its files already has a cover sidecar -> resume it first
    b3 = os.path.join(fake_config.INPUT_DIR, "Batman #003 (2020).cbz")
    open(os.path.join(fake_config.CACHE_CAPAS, research.slug_for(b3) + ".meta.json"), "w").write("{}")
    download_queue.cmd_proximo(10, False)
    out = capsys.readouterr().out
    assert out.startswith("GRUPO: Batman (3 pendente(s); lote de 3)")
    assert out.index("#003") < out.index("#007") < out.index("#012")
    download_queue.cmd_proximo(4, False)  # still Batman (resume wins) but capped by --n
    assert "lote de 3" in capsys.readouterr().out


def test_batch_never_exceeds_ten(fake_config, capsys):
    for n in range(1, 16):
        add(fake_config, f"Asa Noturna #{n:03d} (2021).cbz")
    download_queue.cmd_proximo(50, False)
    assert "lote de 10" in capsys.readouterr().out


def test_errors_block_after_two_failures_and_retry_flag(fake_config, capsys):
    add(fake_config, "Asa Noturna #001 (2021).cbz")
    add(fake_config, "Batman #001 (2020).cbz")
    download_queue.cmd_error("Asa Noturna #001 (2021).cbz", "badge mismatch")
    download_queue.cmd_error("Asa Noturna #001 (2021).cbz", "badge mismatch")
    capsys.readouterr()
    download_queue.cmd_proximo(10, False)
    assert "GRUPO: Batman" in capsys.readouterr().out
    os.remove(os.path.join(fake_config.INPUT_DIR, "Batman #001 (2020).cbz"))
    download_queue.cmd_proximo(10, False)
    assert "FILA VAZIA" in capsys.readouterr().out
    download_queue.cmd_proximo(10, True)
    assert "GRUPO: Asa Noturna" in capsys.readouterr().out


def test_errors_for_vanished_files_are_forgotten(fake_config):
    path = add(fake_config, "Asa Noturna #001 (2021).cbz")
    download_queue.cmd_error(path, "x")
    os.remove(path)
    download_queue.snapshot()
    assert download_queue.load_errors() == {}


def test_timing_history_median(fake_config, capsys):
    for s in (10, 20, 60):
        download_queue.registrar_tempo("l1", "pesquisa", s)
    download_queue.cmd_historico()
    out = capsys.readouterr().out
    assert "pesquisa" in out and "20s" in out
