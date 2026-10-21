"""Shared fixtures. A fake `config` module is installed BEFORE any project import so the
tests never read the real config.py (API keys) and never touch the real library."""

import copy
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _install_fake_config(base: str) -> types.ModuleType:
    cfg = types.ModuleType("config")
    paths = {
        "LIBRARY_DIR": "library", "INPUT_DIR": "input", "DATA_DIR": ".data",
        "CACHE_DIR": ".data/cache", "CACHE_COVERS": ".data/cache/covers",
        "CACHE_RESEARCH": ".data/cache/research", "LOGS_DIR": ".data/logs",
    }
    for key, rel in paths.items():
        full = os.path.join(base, rel)
        os.makedirs(full, exist_ok=True)
        setattr(cfg, key, full)
    cfg.LIBRARY_LANGUAGE = "pt-BR"
    cfg.METADATA_MODE = "library"
    cfg.SUPPORTED_LANGUAGES = ("en-US", "pt-BR", "de-DE")
    cfg.SERPAPI_KEY = cfg.KOMGA_API_KEY = cfg.KOMGA_BASE_URL = cfg.KOMGA_LIBRARY_ID = ""
    sys.modules["config"] = cfg
    return cfg


import tempfile # noqa: E402

_FAKE_BASE = tempfile.mkdtemp(prefix="dc-comics-ai-tests-")
_install_fake_config(_FAKE_BASE)


@pytest.fixture(scope="session", autouse=True)
def fake_config():
    assert sys.modules["config"].LIBRARY_DIR.startswith(_FAKE_BASE), "tests must never use the real config"
    return sys.modules["config"]


def gtin13(first12: str) -> str:
    """Build a valid EAN-13 from 12 digits."""
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12))
    return first12 + str((10 - s % 10) % 10)


@pytest.fixture
def valid():
    """A research JSON that passes `_validate` with zero errors (Single Issue, PT-BR)."""
    return copy.deepcopy({
        "file": "Asa Noturna #079 (2021).cbz",
        "sources": {"credits": ["https://dc.fandom.com/wiki/Nightwing_Vol_4_79"],
                    "synopsis": [], "characters": [],
                    "tags": [{"tag": "Bludhaven",
                              "url": "https://dc.fandom.com/wiki/Bludhaven"}]},
        "metadata": {
            "nucleus": "Batman", "character": "Dick Grayson", "series": "Asa Noturna",
            "one_shot": False, "crossover": False, "filename": "Asa Noturna #079",
            "title": "Um Dia Ruim", "number": "79", "volume": "2016", "year_end": "",
            "year": "2021", "month": "9", "publisher": "Panini Comics", "format": "Single Issue",
            "status": "Continuing", "series_group": "", "series_group_id": "",
            "alternate_series": "", "alternate_number": "",
            "story_arc": "", "story_arc_id": "", "story_arc_number": "",
            "story_arc_source": "",
            "summary": "Dick Grayson enfrenta um velho inimigo nas ruas de Bludhaven.",
            "writer": "Tom Taylor", "penciller": "Bruno Redondo", "inker": "Bruno Redondo",
            "colorist": "Adriano Lucas", "letterer": "Wes Abbott",
            "characters": "Dick Grayson, Barbara Gordon",
            "tags": "Dick Grayson, Barbara Gordon, Bludhaven",
            "mainchar": "Asa Noturna", "gtin": "",
            "language": "pt-BR", "language_confidence": 0.94, "language_pages": [3, 4],
            "language_source": "tesseract",
        },
        "notes": "",
    })


@pytest.fixture
def legacy(valid):
    """The same research JSON in the legacy Portuguese spelling."""
    return {
        "arquivo": valid["file"],
        "fontes": {
            "creditos": list(valid["sources"]["credits"]),
            "sinopse": [],
            "personagens": [],
            "tags": [dict(item) for item in valid["sources"]["tags"]],
        },
        "metadados": {
            "nucleo": "Batman", "personagem": "Dick Grayson", "serie": "Asa Noturna",
            "oneshot": False, "crossover": False, "filename": "Asa Noturna #079",
            "title": "Um Dia Ruim", "number": "79", "volume": "2016", "year_end": "",
            "year": "2021", "month": "9", "publisher": "Panini Comics", "format": "Single Issue",
            "status": "Continuing", "seriesgroup": "", "seriesgroupid": "",
            "alternateseries": "", "alternatenumber": "",
            "storyarc": "", "storyarcid": "", "storyarcnumber": "",
            "storyarcsource": "",
            "summary": "Dick Grayson enfrenta um velho inimigo nas ruas de Bludhaven.",
            "writer": "Tom Taylor", "penciller": "Bruno Redondo", "inker": "Bruno Redondo",
            "colorist": "Adriano Lucas", "letterer": "Wes Abbott",
            "characters": "Dick Grayson, Barbara Gordon",
            "tags": "Dick Grayson, Barbara Gordon, Bludhaven",
            "mainchar": "Asa Noturna", "gtin": "",
            "language": "pt-BR", "language_confidence": 0.94,
            "language_pages": [3, 4], "language_source": "tesseract",
        },
        "notas": "",
    }


@pytest.fixture
def edition_mode(monkeypatch):
    """Run the validator with METADATA_MODE=edition (free text in the edition language)."""
    import config
    monkeypatch.setattr(config, "METADATA_MODE", "edition")
    return config


@pytest.fixture
def errors():
    from scripts.research import _validate
    return _validate
