"""Tests for scripts/detect_language.py and its integration into prepare/research.

Tesseract and langid are always mocked: the suite never needs the system binary
or a language pack, and it never touches the user's library.
"""

import ast
import io
import json
import os
import sys
import types
import zipfile

import pytest

from scripts import batch, config_compat, detect_language, research

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ocr")


def ocr_text(name: str) -> str:
    with open(os.path.join(FIXTURES, f"{name}.txt"), encoding="utf-8") as fh:
        return fh.read()


EN, PT, DE = ocr_text("en"), ocr_text("pt"), ocr_text("de")


def make_cbz(path, pages: int = 8) -> str:
    """A real ZIP of tiny images, so extract_page.py works without mocking."""
    from PIL import Image
    with zipfile.ZipFile(path, "w") as zf:
        for number in range(1, pages + 1):
            image = Image.new("L", (40, 60), 255)
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            zf.writestr(f"page_{number:02d}.png", buffer.getvalue())
    return str(path)


def fake_pytesseract(monkeypatch, texts, packs=("eng", "por", "deu")):
    """Install a fake pytesseract that returns `texts` in call order."""
    module = types.ModuleType("pytesseract")
    module.get_tesseract_version = lambda: "5.3.0"
    module.get_languages = lambda config="": list(packs)
    module.calls = []

    def image_to_string(image, lang=""):
        module.calls.append(lang)
        index = len(module.calls) - 1
        return texts[index] if index < len(texts) else ""

    module.image_to_string = image_to_string
    monkeypatch.setitem(sys.modules, "pytesseract", module)
    return module


def fake_langid(monkeypatch, scores):
    """Install a fake langid whose rank() returns realistic negative log-probs.

    `scores` maps exact OCR text to either `(code, score)` or a full ranking
    list. In the short form the other supported languages sit 250 and 350 nats
    below the winner, which gives a clear margin on the fixture pages.
    """
    module = types.ModuleType("langid")

    def rank(text):
        value = scores[text]
        if isinstance(value, list):
            return value
        code, score = value
        others = [c for c in ("en", "pt", "de") if c != code]
        ranking = [(code, score)]
        ranking += [(c, score - 250 - 100 * i) for i, c in enumerate(others)]
        ranking.append(("fr", score - 900))
        return ranking

    module.rank = rank
    monkeypatch.setitem(sys.modules, "langid", module)
    return module


def fixture_confidence(code: str) -> float:
    """Confidence the margin formula gives for a clear fixture page."""
    letters = {"en": 255, "pt": 246, "de": 281}[code]
    return min(1.0, round(250 / letters, 2))


@pytest.fixture
def no_ocr(monkeypatch):
    """Make any OCR attempt fail loudly, proving detection was skipped."""

    def boom(*args, **kwargs):
        raise AssertionError("OCR must not run")

    monkeypatch.setattr(detect_language, "_ensure_tesseract", boom)
    monkeypatch.setattr(detect_language, "_ocr_page", boom)


def test_majority_vote_accepts_the_winner(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [PT] * 5)
    fake_langid(monkeypatch, {PT: ("pt", -512.65)})

    result = detect_language.detect_language(cbz)

    assert result == {
        "language": "pt-BR",
        "confidence": fixture_confidence("pt"),
        "pages": [3, 4, 5, 6, 7],
        "source": "tesseract",
        "needs_review": False,
    }


@pytest.mark.parametrize("text,code,tag", [
    (EN, "en", "en-US"), (PT, "pt", "pt-BR"), (DE, "de", "de-DE"),
])
def test_iso_639_1_maps_to_bcp47(tmp_path, monkeypatch, text, code, tag):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [text] * 5)
    fake_langid(monkeypatch, {text: (code, -500.0)})

    result = detect_language.detect_language(cbz)

    assert result["language"] == tag
    assert result["confidence"] >= 0.80
    assert result["needs_review"] is False


def test_majority_is_three_of_five(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [EN, EN, EN, PT, DE])
    fake_langid(monkeypatch, {EN: ("en", -878.25), PT: ("pt", -512.65),
                              DE: ("de", -793.47)})

    result = detect_language.detect_language(cbz)

    assert result["language"] == "en-US"
    assert result["confidence"] == fixture_confidence("en")
    assert result["needs_review"] is False


def test_low_confidence_keeps_the_best_guess_for_review(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [PT] * 5)
    fake_langid(monkeypatch, {PT: [("pt", -512.65), ("en", -532.65),
                                   ("de", -600.0), ("fr", -900.0)]})

    result = detect_language.detect_language(cbz)

    assert result["language"] == "pt-BR"
    assert result["confidence"] < 0.80
    assert result["source"] == "tesseract"
    assert result["needs_review"] is True


def test_unsupported_top_language_does_not_vote(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [EN] * 5)
    fake_langid(monkeypatch, {EN: [("fr", -400.0), ("en", -700.0),
                                   ("pt", -900.0), ("de", -950.0)]})

    result = detect_language.detect_language(cbz)

    assert result["language"] == ""
    assert result["source"] == "default"
    assert result["needs_review"] is True


def test_too_few_pages_is_inconclusive(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [PT, PT, "", "", ""])
    fake_langid(monkeypatch, {PT: ("pt", -512.65)})

    result = detect_language.detect_language(cbz)

    assert result["language"] == "pt-BR"
    assert result["source"] == "tesseract"
    assert result["needs_review"] is True
    assert result["pages"] == [3, 4]


def test_tie_returns_an_empty_language(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    fake_pytesseract(monkeypatch, [EN, EN, PT, PT, ""])
    fake_langid(monkeypatch, {EN: ("en", -878.25), PT: ("pt", -512.65)})

    result = detect_language.detect_language(cbz)

    assert result["language"] == ""
    assert result["confidence"] == 0.0
    assert result["needs_review"] is True


def test_no_usable_text_returns_the_default(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    ads = ["EXPEDIENTE\nTodos os direitos reservados.", "Ok.", "PUBLICIDADE", "", "Anúncio"]
    fake_pytesseract(monkeypatch, ads)
    fake_langid(monkeypatch, {})

    result = detect_language.detect_language(cbz)

    assert result == {
        "language": "",
        "confidence": 0.0,
        "pages": [],
        "source": "default",
        "needs_review": True,
    }


def test_override_skips_detection_and_ocr(tmp_path, monkeypatch, no_ocr):
    result = detect_language.detect_language(str(tmp_path / "missing.cbz"), override="de-DE")

    assert result == {
        "language": "de-DE",
        "confidence": 1.0,
        "pages": [],
        "source": "override",
        "needs_review": False,
    }


def test_unsupported_override_is_rejected():
    with pytest.raises(detect_language.LanguageDetectionError) as excinfo:
        detect_language.detect_language("x.cbz", override="pt")

    message = str(excinfo.value)
    assert "unsupported language" in message
    assert "pt-BR" in message and "docs/adding-a-language.md" in message


def test_missing_language_pack_fails_with_install_instructions(tmp_path, monkeypatch):
    fake_pytesseract(monkeypatch, [], packs=("por",))

    with pytest.raises(detect_language.LanguageDetectionError) as excinfo:
        detect_language.detect_language(make_cbz(tmp_path / "issue.cbz"))

    message = str(excinfo.value)
    assert "tesseract-data-eng" in message and "tesseract-data-deu" in message


def test_ocr_uses_every_supported_pack(tmp_path, monkeypatch):
    cbz = make_cbz(tmp_path / "issue.cbz")
    module = fake_pytesseract(monkeypatch, [PT] * 5)
    fake_langid(monkeypatch, {PT: ("pt", 0.94)})

    detect_language.detect_language(cbz)

    assert module.calls and set(module.calls) == {"deu+eng+por"}


def test_skip_markers_are_read_from_every_pack():
    markers = detect_language.locales.all_skip_markers(("en-US", "pt-BR", "de-DE"))
    assert "impressum" in markers          # de-DE
    assert "expediente" in markers         # pt-BR
    assert "credits" in markers            # en-US
    assert not detect_language._usable_text(
        "IMPRESSUM\nAlle Rechte vorbehalten.", markers)
    # The same page is usable when the German pack is not active.
    assert detect_language._usable_text(
        "IMPRESSUM\nAlle Rechte vorbehalten.", ("expediente",))


def test_tesseract_and_langid_maps_come_from_the_packs():
    assert detect_language.locales.tesseract_map() == {
        "en-US": "eng", "pt-BR": "por", "de-DE": "deu",
    }
    lm = detect_language.locales.langid_map()
    assert lm.get("en") == "en-US"
    assert lm.get("pt") == "pt-BR"
    assert lm.get("de") == "de-DE"
    # langid may return "br" for pt-BR text
    assert lm.get("br") == "pt-BR"


def test_detection_never_imports_a_vision_model():
    with open(detect_language.__file__, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert not any("vision" in name for name in imported)


def test_probe_round_trip_keeps_only_the_four_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(tmp_path / "languages"))
    result = {"language": "pt-BR", "confidence": 0.9, "pages": [3, 4], "source": "tesseract",
              "needs_review": False}

    path = detect_language.write_probe("nightwing_079", result)

    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    assert payload == {"language": "pt-BR", "confidence": 0.9, "pages": [3, 4],
                       "source": "tesseract"}
    assert detect_language.load_probe("nightwing_079") == payload
    assert detect_language.load_probe("missing") is None


def test_load_probe_rejects_a_default_or_low_confidence_guess(tmp_path, monkeypatch):
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(tmp_path / "languages"))

    detect_language.write_probe("default", {
        "language": "", "confidence": 0.0, "pages": [], "source": "default",
    })
    detect_language.write_probe("low", {
        "language": "pt-BR", "confidence": 0.55, "pages": [3], "source": "tesseract",
    })

    assert detect_language.load_probe("default") is None
    assert detect_language.load_probe("low") is None


def _prepare_one(tmp_path, monkeypatch, result, lote_id):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    raw = input_dir / "Nightwing #079 (2021).cbz"
    raw.write_bytes(b"PK\x03\x04")
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"not an image")
    lotes = tmp_path / "lotes"
    monkeypatch.setattr(batch, "LOTES_DIR", str(lotes))
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(tmp_path / "languages"))

    import scripts.extract_cover as extract_cover
    monkeypatch.setattr(extract_cover, "extract_cover", lambda path: str(cover))
    monkeypatch.setattr(detect_language, "detect_language",
                        lambda path, pages=5, override=None: result)

    args = types.SimpleNamespace(
        files=[str(raw)], wiki_prefix="", wiki_title=[], collection=[], series="",
        no_montage=True, id=lote_id, language="",
    )
    assert batch.cmd_prepare(args) == 0
    return lotes


def test_prepare_keeps_a_low_confidence_guess_out_of_the_probe(
        tmp_path, fake_config, monkeypatch, capsys):
    lotes = _prepare_one(tmp_path, monkeypatch, {
        "language": "pt-BR", "confidence": 0.55, "pages": [3, 4, 5],
        "source": "tesseract", "needs_review": True,
    }, "lote-test")

    out = capsys.readouterr().out
    assert "LOW_CONFIDENCE 01 Nightwing #079 (2021).cbz" in out
    assert "lang=pt-BR" in out

    manifest = json.loads((lotes / "lote-test" / "manifest.json").read_text())
    assert manifest["files"][0]["language"]["language"] == "pt-BR"
    assert manifest["timing"]["detection_s"] >= 0

    brief = (lotes / "lote-test" / "brief_01.md").read_text()
    assert "## Detected language — LOW CONFIDENCE" in brief
    assert "Do NOT copy this guess" in brief
    assert not (tmp_path / "languages" / "nightwing_079_2021.json").exists()


def test_prepare_persists_an_accepted_language(
        tmp_path, fake_config, monkeypatch, capsys):
    lotes = _prepare_one(tmp_path, monkeypatch, {
        "language": "pt-BR", "confidence": 0.92, "pages": [3, 4, 5],
        "source": "tesseract", "needs_review": False,
    }, "lote-ok")

    out = capsys.readouterr().out
    assert "LOW_CONFIDENCE 01" not in out

    brief = (lotes / "lote-ok" / "brief_01.md").read_text()
    assert "## Detected language (copy verbatim into metadata)" in brief
    assert (tmp_path / "languages" / "nightwing_079_2021.json").exists()


def test_prepare_rejects_an_unsupported_language(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(batch, "LOTES_DIR", str(tmp_path / "lotes"))
    args = types.SimpleNamespace(
        files=[], wiki_prefix="", wiki_title=[], collection=[], series="",
        no_montage=True, id="lote-test", language="pt",
    )
    assert batch.cmd_prepare(args) == 1
    assert "unsupported language" in capsys.readouterr().out


def test_create_copies_the_language_probe(tmp_path, monkeypatch):
    cache = tmp_path / "cache" / "research"
    cache.mkdir(parents=True)
    monkeypatch.setattr(config_compat, "cache_research", lambda: str(cache))
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(cache.parent / "languages"))
    detect_language.write_probe("nightwing_079", {
        "language": "de-DE", "confidence": 0.91, "pages": [3, 5], "source": "tesseract",
    })

    args = types.SimpleNamespace(file="/input/Nightwing #079.cbz", formato=None, language="")
    research.cmd_create(args)

    with open(cache / "nightwing_079.json", encoding="utf-8") as fh:
        meta = json.load(fh)["metadata"]
    assert meta["language"] == "de-DE"
    assert meta["language_confidence"] == 0.91
    assert meta["language_pages"] == [3, 5]
    assert meta["language_source"] == "tesseract"


def test_create_language_override_wins_over_the_probe(tmp_path, monkeypatch):
    cache = tmp_path / "cache" / "research"
    cache.mkdir(parents=True)
    monkeypatch.setattr(config_compat, "cache_research", lambda: str(cache))
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(cache.parent / "languages"))
    detect_language.write_probe("nightwing_079", {
        "language": "pt-BR", "confidence": 0.95, "pages": [3], "source": "tesseract",
    })

    args = types.SimpleNamespace(
        file="/input/Nightwing #079.cbz", formato=None, language="de-DE")
    research.cmd_create(args)

    with open(cache / "nightwing_079.json", encoding="utf-8") as fh:
        meta = json.load(fh)["metadata"]
    assert meta["language"] == "de-DE"
    assert meta["language_confidence"] == 1.0
    assert meta["language_pages"] == []
    assert meta["language_source"] == "override"


def test_set_language_writes_the_confirmed_result(tmp_path, fake_config):
    path = tmp_path / "issue.json"
    path.write_text(json.dumps({
        "metadata": {"language": "", "language_source": "", "custom": "kept"},
        "unknown_root": True,
    }), encoding="utf-8")

    rc = research.cmd_set_language(types.SimpleNamespace(
        json=str(path), lang="de-DE", source="vision"))

    assert rc == 0
    data = json.loads(path.read_text())
    assert data["metadata"]["language"] == "de-DE"
    assert data["metadata"]["language_confidence"] == 1.0
    assert data["metadata"]["language_source"] == "vision"
    assert data["metadata"]["custom"] == "kept"
    assert data["unknown_root"] is True


def test_set_language_rejects_unsupported_and_library_paths(tmp_path, fake_config):
    path = tmp_path / "issue.json"
    path.write_text(json.dumps({"metadata": {"language": ""}}), encoding="utf-8")
    assert research.cmd_set_language(types.SimpleNamespace(
        json=str(path), lang="pt", source="override")) == 1

    library_file = os.path.join(fake_config.LIBRARY_DIR, "issue.json")
    os.makedirs(os.path.dirname(library_file), exist_ok=True)
    with open(library_file, "w", encoding="utf-8") as fh:
        json.dump({"metadata": {"language": ""}}, fh)
    assert research.cmd_set_language(types.SimpleNamespace(
        json=library_file, lang="de-DE", source="vision")) == 1
    with open(library_file, encoding="utf-8") as fh:
        assert json.load(fh)["metadata"]["language"] == ""


def test_load_research_copies_the_probe_in_memory(tmp_path, monkeypatch):
    cache = tmp_path / "cache" / "research"
    cache.mkdir(parents=True)
    monkeypatch.setattr(config_compat, "cache_research", lambda: str(cache))
    monkeypatch.setattr(config_compat, "cache_languages", lambda: str(cache.parent / "languages"))
    detect_language.write_probe("nightwing_079", {
        "language": "en-US", "confidence": 0.88, "pages": [3, 6], "source": "tesseract",
    })
    path = cache / "nightwing_079.json"
    path.write_text(json.dumps({"file": "Nightwing #079.cbz", "metadata": {"language": ""}}),
                    encoding="utf-8")

    meta = research.load_research(str(path))["metadata"]

    assert meta["language"] == "en-US"
    assert meta["language_confidence"] == 0.88
    assert meta["language_pages"] == [3, 6]
    assert meta["language_source"] == "tesseract"
    assert json.loads(path.read_text())["metadata"]["language"] == ""


def test_validate_language_override_is_memory_only(tmp_path, capsys):
    path = tmp_path / "issue.json"
    path.write_text(json.dumps({"metadata": {"language": ""}}), encoding="utf-8")

    with pytest.raises(SystemExit):
        research.cmd_validate(types.SimpleNamespace(json=[str(path)], language="de-DE"))

    out = capsys.readouterr()
    assert "--language de-DE applied in memory only" in out.err
    assert json.loads(path.read_text())["metadata"]["language"] == ""
