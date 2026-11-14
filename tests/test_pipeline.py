"""Tests for scripts/pipeline.py — output parsing and the batch flow with a
scripted `cli()` router (no real queue, no network)."""

import json

import pytest

from scripts import pipeline as pl


def _args(**over):
    base = dict(source="", max_batches=0, jobs=2, no_vision=False, no_komga=True,
                order=False, wiki_prefix="", no_wiki_fix=False, retry=False,
                dry_run=False)
    base.update(over)
    return pl.argparse.Namespace(**base)


def test_field_and_fields_and_lines_with():
    text = "GRUPO: Batman (3 pendente(s); lote de 3)\nARQUIVOS: \"/a.cbr\" \"/b.cbr\"\n[ERROR] x\n"
    assert pl.field(text, "GRUPO").startswith("Batman")
    assert pl.fields(text, "ARQUIVOS") == ['"/a.cbr" "/b.cbr"']
    assert pl.lines_with(text, "[ERROR]") == ["[ERROR] x"]


def test_briefs_of_reads_manifest(tmp_path):
    manifest = {
        "files": [
            {"idx": 1, "status": "READY", "brief": "/tmp/lote/brief_01.md"},
            {"idx": 2, "status": "SKIP", "brief": "/tmp/lote/brief_02.md"},
            {"idx": 3, "status": "READY", "brief": None},
        ]
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert pl.Pipeline.briefs_of(str(path)) == ["/tmp/lote/brief_01.md"]


def test_destinations_parses_convert_output():
    out = (
        "OK     4.2s Batman #001.cbr OK: /lib/DC Comics/Batman/Batman #001.cbz\n"
        "SKIP   0.1s Batman #002.cbr Já processado: /lib/x.cbz\n"
        "FAIL   1.0s Batman #003.cbr ERRO: boom\n"
        "CONVERTED=1 SKIPPED=1 FAILED=1 TIMING: validate 1s · convert 5s\n"
    )
    assert pl.Pipeline.destinations(out) == ["/lib/DC Comics/Batman/Batman #001.cbz"]


def test_next_batch_parses_group_and_files(tmp_path):
    raw = tmp_path / "Batman #001.cbr"
    raw.write_bytes(b"x")
    out = (f'GRUPO: Batman (1 pendente(s); lote de 1)\n'
           f'01 [new] {raw}\nARQUIVOS: "{raw}"\n')
    pipe = pl.Pipeline(_args())
    pipe.cli = lambda *a, **k: (0, out)
    series, files = pipe.next_batch()
    assert series == "Batman"
    assert files == [str(raw)]


def test_next_batch_empty_queue():
    pipe = pl.Pipeline(_args())
    pipe.cli = lambda *a, **k: (0, "FILA VAZIA\n")
    assert pipe.next_batch() == ("", [])


def test_vision_mode_falls_back_to_none_when_probe_fails(monkeypatch):
    pipe = pl.Pipeline(_args())

    def router(name, *a, **k):
        if name == "vision_check.sh" and a and a[0] == "probe-make":
            return 0, "/tmp/nope.png"
        return 3, "VISION_MODE=unknown\n"

    pipe.cli = router
    monkeypatch.setattr(pl.os.path, "exists", lambda p: False)
    assert pipe.vision_mode() == "none"


def test_vision_mode_reads_the_preflight():
    pipe = pl.Pipeline(_args())
    pipe.cli = lambda name, *a, **k: (0, "VISION_MODE=native\n")
    assert pipe.vision_mode() == "native"


def test_run_batch_converts_only_valid_artifacts(tmp_path, monkeypatch):
    lote = tmp_path / "lote"
    lote.mkdir()
    brief = lote / "brief_01.md"
    artifact = tmp_path / "batman_001.json"
    artifact.write_text("{}", encoding="utf-8")
    brief.write_text(f"JSON_PATH: {artifact}\n", encoding="utf-8")
    manifest = lote / "manifest.json"
    manifest.write_text(json.dumps({"id": "1", "dir": str(lote), "files": [
        {"idx": 1, "status": "READY", "brief": str(brief), "raw": str(tmp_path / "a.cbr")},
    ]}), encoding="utf-8")

    calls = []

    def router(name, *a, **k):
        calls.append((name, a))
        if name == "research_cache.sh":
            return 0, '{"series": "Batman"}\n'
        if name == "prepare_batch.sh":
            return 0, f"MANIFEST={manifest}\nREADY=1 SKIP=0 ERROR=0\n"
        if name == "read_covers.sh":
            return 0, "COVERS DONE\nOK: 01\nERROR: none\n"
        if name == "research_issue.sh":
            return 0, "RESULT brief_01.md\nJSON: x | VALID\nVALIDATOR: ok\n"
        if name == "convert_batch.sh":
            return 0, ("OK     2.0s a.cbr OK: /lib/Batman #001.cbz\n"
                       "CONVERTED=1 SKIPPED=0 FAILED=0\n")
        return 0, ""

    pipe = pl.Pipeline(_args())
    pipe.vision = "native"
    pipe.cli = router
    pipe.run_batch("Batman", [str(tmp_path / "a.cbr")])

    names = [c[0] for c in calls]
    assert "prepare_batch.sh" in names and "convert_batch.sh" in names
    convert = [c for c in calls if c[0] == "convert_batch.sh"][0]
    assert str(artifact) in convert[1]
    assert pipe.counts["converted"] == 1
    assert pipe.converted == ["/lib/Batman #001.cbz"]


def test_run_batch_skips_convert_when_research_fails(tmp_path):
    lote = tmp_path / "lote"
    lote.mkdir()
    brief = lote / "brief_01.md"
    brief.write_text("JSON_PATH: /nope.json\n", encoding="utf-8")
    manifest = lote / "manifest.json"
    manifest.write_text(json.dumps({"id": "1", "dir": str(lote), "files": [
        {"idx": 1, "status": "READY", "brief": str(brief), "raw": str(tmp_path / "a.cbr")},
    ]}), encoding="utf-8")

    calls = []

    def router(name, *a, **k):
        calls.append(name)
        if name == "research_cache.sh":
            return 0, '{"series": "Batman"}\n'
        if name == "prepare_batch.sh":
            return 0, f"MANIFEST={manifest}\n"
        if name == "read_covers.sh":
            return 0, "COVERS DONE\nOK: 01\n"
        if name == "research_issue.sh":
            return 2, "RESULT\nJSON: ERROR | no source\n"
        return 0, ""

    pipe = pl.Pipeline(_args())
    pipe.vision = "native"
    pipe.cli = router
    pipe.run_batch("Batman", [str(tmp_path / "a.cbr")])
    assert "convert_batch.sh" not in calls
    assert pipe.counts["errors"] == 1
    assert any("research:" in item for item in pipe.needs_attention)


def test_summary_exit_code_reflects_attention():
    pipe = pl.Pipeline(_args())
    assert pipe.summary() == 0
    pipe.needs_attention.append("something")
    assert pipe.summary() == 2


def test_intake_retries_retryable_download_errors_once(tmp_path):
    pipe = pl.Pipeline(_args())
    calls = []
    outputs = [
        (2, "[ERROR] a.cbr: o servidor devolveu uma página HTML\nDOWNLOAD_ID=dl1\n"),
        (0, "[ OK] a.cbr\nDOWNLOAD_ID=dl1\n"),
    ]

    def router(name, *a, **k):
        calls.append((name, a))
        return outputs[len(calls) - 1]

    pipe.cli = router
    assert pipe.intake("http://x") is True
    assert len(calls) == 2
    assert pipe.download_id == "dl1"
    assert pipe.needs_attention == []


def test_intake_reports_non_retryable_and_retried_failures():
    pipe = pl.Pipeline(_args())
    outputs = [
        (2, "[ERROR] a.cbr: arquivo vazio\n[ERROR] b.cbr: link do CDN não encontrado\n"),
        (2, "[ERROR] a.cbr: arquivo vazio\n[ERROR] b.cbr: link do CDN não encontrado\n"),
    ]
    calls = []

    def router(name, *a, **k):
        calls.append(1)
        return outputs[len(calls) - 1]

    pipe.cli = router
    assert pipe.intake("http://x") is True
    assert len(calls) == 2
    joined = "\n".join(pipe.needs_attention)
    assert "a.cbr" in joined and "retried" in joined
    assert "dead link" in joined


def test_guess_wiki_prefix_uses_cli_and_respects_flags():
    pipe = pl.Pipeline(_args())
    seen = []

    def fake_cli(name, *a, **k):
        seen.append(name)
        return 0, "PREFIX=Batman_Vol_1_\n"

    pipe.cli = fake_cli
    assert pipe.guess_wiki_prefix("Batman") == "Batman_Vol_1_"
    assert seen == ["wiki_prefix.sh"]

    pipe2 = pl.Pipeline(_args(wiki_prefix="X_"))
    pipe2.cli = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call"))
    assert pipe2.guess_wiki_prefix("Batman") == ""

    pipe3 = pl.Pipeline(_args(no_wiki_fix=True))
    pipe3.cli = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call"))
    assert pipe3.guess_wiki_prefix("Batman") == ""


def test_convert_runs_fixers_and_retries_when_blocked():
    pipe = pl.Pipeline(_args())
    calls = []

    def router(name, *a, **k):
        calls.append((name, a))
        if name == "convert_batch.sh":
            n = sum(1 for c in calls if c[0] == "convert_batch.sh")
            if n == 1:
                return 2, "BLOCKED: validation failed — nothing converted.\n"
            return 0, "OK     1.0s a.cbr OK: /lib/a.cbz\nCONVERTED=1 SKIPPED=0 FAILED=0\n"
        return 0, "FIX  a.json: removed tag 'Crise'\n"

    pipe.cli = router
    out = pipe.convert(["/cache/a.json"])
    names = [c[0] for c in calls]
    assert names.count("convert_batch.sh") == 2
    assert "fixers.sh" in names
    assert "CONVERTED=1" in out


def test_prepare_failure_records_queue_error_for_each_file(tmp_path):
    lote = tmp_path / "lote"
    lote.mkdir()
    calls = []

    def router(name, *a, **k):
        calls.append((name, list(a)))
        if name == "research_cache.sh":
            return 0, '{"series": "Batman"}\n'
        if name == "prepare_batch.sh":
            return 1, "ERRO: Tesseract language pack(s) missing\n"
        return 0, "ERRO registrado\n"

    pipe = pl.Pipeline(_args())
    pipe.vision = "none"
    pipe.cli = router
    raw_a, raw_b = str(tmp_path / "a.cbr"), str(tmp_path / "b.cbr")
    pipe.run_batch("Batman", [raw_a, raw_b])

    errors = [a for n, a in calls if n == "queue.sh" and a[:1] == ["error"]]
    assert errors == [["error", raw_a, "prepare failed (exit 1)"],
                      ["error", raw_b, "prepare failed (exit 1)"]]
    assert pipe.counts["errors"] == 1
    assert any("prepare_batch failed" in item for item in pipe.needs_attention)


def test_ensure_series_info_researches_a_failing_series_once():
    pipe = pl.Pipeline(_args())
    calls = []

    def router(name, *a, **k):
        calls.append(name)
        if name == "research_cache.sh":
            return 0, "NAO_ENCONTRADO\n"
        if name == "series_info.sh":
            return 2, "[ERROR] no answer\n"
        return 0, ""

    pipe.cli = router
    assert pipe.ensure_series_info("Btmn - Sprmn") is False
    assert pipe.ensure_series_info("Btmn - Sprmn") is False
    assert calls.count("series_info.sh") == 1


def test_run_batch_no_series_from_filename(tmp_path):
    """run_batch must NOT research series_info from the filename.

    With vision disabled, prepare_batch runs once with --no-montage and no
    wiki_prefix guessing (there is no series name to look up).
    """
    lote = tmp_path / "lote"
    lote.mkdir()
    brief = lote / "brief_01.md"
    brief.write_text("JSON_PATH: /nope.json\n", encoding="utf-8")
    manifest = lote / "manifest.json"
    manifest.write_text(json.dumps({"id": "1", "dir": str(lote), "files": []}),
                        encoding="utf-8")
    calls = []

    def router(name, *a, **k):
        calls.append((name, list(a)))
        if name == "prepare_batch.sh":
            return 0, f"wiki=ok\nMANIFEST={manifest}\n"
        return 0, ""

    pipe = pl.Pipeline(_args(no_wiki_fix=False))
    pipe.vision = "none"
    pipe.cli = router
    pipe.run_batch("whatever", [str(tmp_path / "a.cbr")])
    prepares = [a for n, a in calls if n == "prepare_batch.sh"]
    assert len(prepares) == 1
    assert "--no-montage" in prepares[0]
    # No series_info.sh, no wiki_prefix.sh — filename is not the source of truth.
    assert "series_info.sh" not in [n for n, _ in calls]
    assert "wiki_prefix.sh" not in [n for n, _ in calls]


def test_run_batch_vision_resolves_series_from_cover(tmp_path, monkeypatch):
    """With vision enabled, run_batch reads covers first, then resolves
    series_info from the cover title (not from the filename)."""
    lote = tmp_path / "lote"
    lote.mkdir()
    sidecar = lote / "capas" / "a_meta.json"
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({"title": "BATMAN BEYOND", "badge": "1"}),
                       encoding="utf-8")
    brief = lote / "brief_01.md"
    brief.write_text("JSON_PATH: /nope.json\nRAW_FILE: /tmp/a.cbr\n"
                     "COVER_SIDECAR: " + str(sidecar) + "\n", encoding="utf-8")
    manifest = lote / "manifest.json"
    manifest.write_text(json.dumps({
        "id": "1", "dir": str(lote),
        "files": [
            {"idx": 1, "status": "READY", "brief": str(brief),
             "raw": str(tmp_path / "a.cbr"), "name": "a.cbr",
             "sidecar": str(sidecar)}
        ]
    }), encoding="utf-8")
    calls = []

    def router(name, *a, **k):
        calls.append((name, list(a)))
        if name == "prepare_batch.sh":
            return 0, f"wiki=ok\nMANIFEST={manifest}\n"
        if name == "read_covers.sh":
            return 0, "COVERS DONE\nOK: 01\nERROR: none\nScan groups seen: none\nReads: 1 (barcode: 0)\n"
        if name == "series_info.sh":
            return 0, json.dumps({"series": "Batman Beyond", "volume": "2012",
                                  "status": "Limited Series", "year_end": "1999",
                                  "nucleus": None, "character": None, "publisher": ""})
        return 0, ""

    pipe = pl.Pipeline(_args(no_wiki_fix=False))
    pipe.vision = "native"
    pipe.cli = router
    pipe.run_batch("whatever", [str(tmp_path / "a.cbr")])
    # prepare → read_covers → series_info (from cover title)
    names = [n for n, _ in calls]
    assert names.index("prepare_batch.sh") < names.index("read_covers.sh")
    assert names.index("read_covers.sh") < names.index("series_info.sh")
    # series_info.sh should be called with the cover title, not the filename.
    si_calls = [a for n, a in calls if n == "series_info.sh"]
    assert "BATMAN BEYOND" in si_calls[0]


def test_status_command_runs_preflight_and_queue(monkeypatch):
    seen = []

    def router(name, *a, **k):
        seen.append(name)
        if name == "vision_check.sh":
            return 2, "VISION_MODE=none\n"
        return 0, "INPUT: 0 arquivo(s)\n"

    monkeypatch.setattr(pl, "cli", router)
    assert pl.main(["status"]) == 0
    assert "vision_check.sh" in seen and "queue.sh" in seen
