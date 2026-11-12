"""Tests for scripts/sources.py (parsers and cache; no network, no browser)."""

import json
import os
import sys

from scripts import sources


def test_clean_and_slug_number():
    assert sources._clean("  Batman   \n Bat 001  ") == "Batman Bat 001"
    assert sources._slug_to_number("batman-001") == "001"
    assert sources._slug_to_number("batman_001_pb") == "001"
    assert sources._slug_to_number("no-number") == ""


def test_looks_challenge():
    assert sources._looks_challenge("<html>Just a moment... verifying you are human</html>")
    assert sources._looks_challenge("<html>Executando verificação de segurança</html>")
    assert not sources._looks_challenge("<html><h1>Batman #1</h1></html>")


def test_parse_gq_editions():
    html = """
    <table>
      <tr onclick="location.href='../capas/absolute-batman/ab011101'">
        <td>Absolute Batman</td><td>Panini</td><td>DC Comics</td><td>2025-</td><td>12</td>
      </tr>
      <tr onclick="location.href='../capas/album-juvenil-serie-b/al5021aj'">
        <td>Álbum Juvenil - Série B</td><td>Gibizada</td><td>sem licenciador</td><td>1986-2013</td><td>30</td>
      </tr>
    </table>
    """
    res = sources._parse_gq_editions(html, sources.GQ_BASE + "/titulos/batman")
    assert len(res) == 2
    assert res[0]["title"] == "Absolute Batman"
    assert res[0]["publisher"] == "Panini"
    assert res[0]["cover_date"] == "2025-"
    assert res[0]["url"] == "https://www.guiadosquadrinhos.com/capas/absolute-batman/ab011101"
    assert res[0]["source"] == "guia_dos_quadrinhos"
    assert "12 edições" in res[0]["notes"]
    assert res[1]["url"].endswith("/capas/album-juvenil-serie-b/al5021aj")


def test_parse_gq_capa_and_issue():
    capa_html = """
    <html><body>
      <h1>Absolute Batman /Panini</h1>
      <div>Licenciador:<br>DC Comics</div>
      <div>Editora:<br>Panini</div>
      <div>Publicado em:<br>dezembro de 2025</div>
      <ul id="products">
        <li><a href="../../edicao/absolute-batman-n-1/ab011101/187196"
              title="Absolute Batman n° 1 - Panini">x</a>
          <span>n° 1 dezembro de 2025</span></li>
        <li><a href="../../edicao/absolute-batman-n-2/ab011101/186784"
              title="Absolute Batman n° 2 - Panini">x</a>
          <span>n° 2 novembro de 2025</span></li>
      </ul>
    </body></html>
    """
    r = sources._parse_gq_capa(capa_html, "https://www.guiadosquadrinhos.com/capas/absolute-batman/ab011101")
    assert r.title == "Absolute Batman /Panini"
    assert r.publisher == "Panini"
    assert r.cover_date == "dezembro de 2025"
    assert len(r.issues) == 2
    assert r.issues[0]["issue_number"] == "1"
    assert r.issues[0]["cover_date"] == "dezembro de 2025"
    assert r.issues[0]["url"] == "https://www.guiadosquadrinhos.com/edicao/absolute-batman-n-1/ab011101/187196"

    issue_html = """
    <html><body>
      <h1>Absolute Batman n° 1</h1>
      <div>Publicado em:<br>dezembro de 2025</div>
      <div>Editora:<br>Panini</div>
      <div>Roteiro:<br>Scott Snyder</div>
      <div>Arte:<br>Nick Dragotta</div>
    </body></html>
    """
    issue = sources._parse_gq_issue(issue_html, "https://www.guiadosquadrinhos.com/edicao/absolute-batman-n-1/ab011101/187196")
    assert issue.issue_number == "1"
    assert issue.publisher == "Panini"
    assert issue.cover_date == "dezembro de 2025"
    assert issue.creators["writer"] == "Scott Snyder"
    assert issue.creators["artist"] == "Nick Dragotta"


def test_label_value_and_issue_number():
    assert sources._label_value(["Editora: Panini"], ["Editora"]) == "Panini"
    assert sources._label_value(["Editora:", "Panini"], ["Editora"]) == "Panini"
    assert sources._extract_issue_number("Batman #1") == "1"
    assert sources._extract_issue_number("Absolute Batman n° 12") == "12"
    assert sources._extract_issue_number("Batman") == ""


def test_split_query():
    assert sources._split_query("Batman #1") == ("Batman", "1")
    assert sources._split_query("Batman n° 3") == ("Batman", "3")
    assert sources._split_query("Batman") == ("Batman", "")
    assert sources._split_query("Batman #1 of 12") == ("Batman #1 of 12", "")


def test_parse_log_search():
    html = """
    <html><body>
      <a href="/comic/9189677/akane-banashi-235">Akane Banashi #235</a>
      <a href="/comic/9446733/9">Gotham #9</a>
      <a href="/retailers">Retailers</a>
    </body></html>
    """
    res = sources._parse_log_search(html)
    assert len(res) == 2
    assert res[0]["title"] == "Akane Banashi #235"
    assert res[0]["issue_number"] == "235"
    assert res[0]["source"] == "league_of_comic_geeks"


def test_parse_gq_title_fields():
    html = """
    <html><head><title>Batman #1 - Panini | Guia dos Quadrinhos</title></head>
    <body>
      <h1>Batman #1</h1>
      <p>Editora: Panini</p>
      <p>Data de capa: 2021-09-15</p>
      <p>Número da edição: 1</p>
      <p>GTIN: 9788544000000</p>
    </body></html>
    """
    r = sources._parse_gq_title(html)
    assert "Batman #1" in r.title
    assert r.issue_number == "1"
    assert r.publisher == "Panini"
    assert r.cover_date.startswith("2021")
    assert r.gtin == "9788544000000"
    assert r.source == "guia_dos_quadrinhos"


def test_parse_log_comic_upc():
    html = """
    <html><head><title>Batman #1 - League of Comic Geeks</title></head>
    <body>
      <h1>Batman #1</h1>
      <p>Publisher: DC Comics</p>
      <p>UPC: 0123456789012</p>
    </body></html>
    """
    r = sources._parse_log_comic(html)
    assert "Batman #1" in r.title
    assert r.issue_number == "1"
    assert r.publisher == "DC Comics"
    assert r.gtin == "0123456789012"
    assert r.source == "league_of_comic_geeks"


def test_get_details_uses_parser(monkeypatch):
    fake_html = "<html><head><title>Batman #1</title></head><body><p>GTIN: 9788544000000</p></body></html>"
    monkeypatch.setattr(sources, "fetch_html", lambda url, **kw: fake_html)
    r = sources.get_details("https://www.guiadosquadrinhos.com/titulos/1/x")
    assert r is not None and r.gtin == "9788544000000"


def test_get_details_none_when_fetch_fails(monkeypatch):
    monkeypatch.setattr(sources, "fetch_html", lambda url, **kw: None)
    assert sources.get_details("https://example.com/x") is None


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "CACHE_DIR", str(tmp_path))
    sources._cache_put("https://example.com/a", {"x": 1})
    got = sources._cache_get("https://example.com/a")
    assert got == {"x": 1}
    # missing url -> None
    assert sources._cache_get("https://example.com/b") is None


def test_search_gq_without_browser_returns_empty(monkeypatch):
    # GQ search is POST-only, so without browser it should not crash and
    # should produce no candidates (HTTP search not supported for GQ).
    monkeypatch.setattr(sources, "fetch_html", lambda url, **kw: None)
    res = sources.search("Batman", use_browser=False, provider="gq")
    assert res == []


def test_fetch_html_does_not_cache_challenge(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "CACHE_DIR", str(tmp_path))
    url = "https://example.com/challenge"
    monkeypatch.setattr(
        sources, "_http_get",
        lambda u, timeout=25: "<html>Just a moment... verifying you are human</html>",
    )
    assert sources.fetch_html(url, use_browser=False) is None
    assert sources._cache_get(url) is None


def test_fetch_html_ignores_stale_challenge_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "CACHE_DIR", str(tmp_path))
    url = "https://example.com/page"
    sources._cache_put(url, "<html>Just a moment... verifying you are human</html>")
    monkeypatch.setattr(
        sources, "_http_get",
        lambda u, timeout=25: "<html><h1>Batman #1</h1></html>",
    )
    assert sources.fetch_html(url, use_browser=False) == "<html><h1>Batman #1</h1></html>"
    assert sources._cache_get(url) == "<html><h1>Batman #1</h1></html>"


# --------------------------------------------------------------- ComicVine

def test_provider_order_language_aware():
    # English / scan-first: DC Fandom is the authoritative source.
    assert sources.provider_order("auto", "en-US")[0] == "fandom"
    assert sources.provider_order("auto", "en")[0] == "fandom"
    # Scan rips use the English-variant order even without a language tag.
    assert sources.provider_order("auto", None, is_scan=True)[0] == "fandom"
    # pt-BR / unknown: Guia dos Quadrinhos first, Fandom as fallback.
    assert sources.provider_order("auto", "pt-BR")[0] == "guia_dos_quadrinhos"
    assert sources.provider_order("auto", None)[0] == "guia_dos_quadrinhos"
    # Fandom is second for pt-BR.
    assert sources.provider_order("auto", "pt-BR")[1] == "fandom"
    assert sources.provider_order("gq", "en-US") == ["guia_dos_quadrinhos"]
    assert sources.provider_order("league", "en-US") == ["league_of_comic_geeks"]
    assert sources.provider_order("cv", "pt-BR") == ["comicvine"]
    assert sources.provider_order("fandom", "pt-BR") == ["fandom"]


def test_dedupe_and_contains_issue():
    a = {"url": "u1", "title": "A"}
    b = {"url": "u1", "title": "A2"}
    c = {"url": "u2", "title": "B"}
    assert sources._dedupe([a, b, c]) == [a, c]
    details = sources.SourceResult(issue_number="1")
    assert sources._contains_issue(details, "1")
    assert not sources._contains_issue(details, "2")
    assert sources._contains_issue(details, "")
    assert sources._contains_issue(
        sources.SourceResult(issues=[{"issue_number": "2"}]), "2")


def test_comicvine_search_maps_issues(monkeypatch):
    monkeypatch.setattr(sources, "_cv_cache_get", lambda key: None)
    monkeypatch.setattr(sources, "_cv_cache_put", lambda key, value: None)
    monkeypatch.setattr(sources, "_cv_get", lambda endpoint, params=None, timeout=25: {
        "results": [
            {
                "id": 101,
                "name": "Batman #1",
                "issue_number": "1",
                "cover_date": "1984-07-11",
                "publisher": {"name": "DC Comics"},
                "site_detail_url": "https://comicvine.gamespot.com/batman-1/4000-123/",
            }
        ]
    })
    res = sources._comicvine_search("Batman #1")
    assert len(res) == 1
    assert res[0]["comicvine_id"] == "101"
    assert res[0]["issue_number"] == "1"
    assert res[0]["publisher"] == "DC Comics"
    assert res[0]["source"] == "comicvine"


def test_comicvine_details_maps_roles(monkeypatch):
    monkeypatch.setattr(sources, "_cv_cache_get", lambda key: None)
    monkeypatch.setattr(sources, "_cv_cache_put", lambda key, value: None)
    monkeypatch.setattr(sources, "_cv_get", lambda endpoint, params=None, timeout=25: {
        "results": {
            "id": 101,
            "name": "Batman #1",
            "issue_number": "1",
            "cover_date": "1984-07-11",
            "publisher": {"name": "DC Comics"},
            "site_detail_url": "https://comicvine.gamespot.com/batman-1/4000-123/",
            "volume": {"name": "Batman", "original_language": "English"},
            "creators": [
                {"role": "Writer", "name": "Denny O'Neil"},
                {"role": "Penciler", "name": "Neal Adams"},
                {"role": "Colorist", "name": "Troy Barenberg"},
                {"role": "Letterer", "name": "Jim Starlin"},
                {"role": "Translator", "name": "Someone"},
                {"role": "Editor", "name": "Julius Schwartz"},
            ],
        }
    })
    r = sources._comicvine_details("101")
    assert r is not None
    assert r.title == "Batman #1"
    assert r.issue_number == "1"
    assert r.publisher == "DC Comics"
    assert r.creators["writer"] == "Denny O'Neil"
    assert r.creators["artist"] == "Neal Adams"
    assert r.creators["color"] == "Troy Barenberg"
    assert r.creators["letterer"] == "Jim Starlin"
    assert r.creators["translator"] == "Someone"
    assert r.creators["editor"] == "Julius Schwartz"
    assert "Série: Batman" in r.notes
    assert "Comic Vine" in r.notes


def test_search_prefers_comicvine_for_en(monkeypatch):
    monkeypatch.setattr(sources, "_comicvine_key", lambda: "key")
    calls = []

    def fake(name, query, browser=None, use_browser=True):
        calls.append(name)
        if name == "comicvine":
            return [{"title": "Batman #1", "source": "comicvine",
                     "comicvine_id": "1"}]
        return []

    monkeypatch.setattr(sources, "_provider_candidates", fake)
    res = sources.search("Batman #1", use_browser=False, language="en-US")
    # en-US order: fandom → GQ → ComicVine → League; fandom/GQ return empty,
    # ComicVine answers.
    assert calls == ["fandom", "guia_dos_quadrinhos", "comicvine"]
    assert res[0]["title"] == "Batman #1"


def test_search_falls_through_without_comicvine_key(monkeypatch):
    monkeypatch.setattr(sources, "_comicvine_key", lambda: "")
    calls = []

    def fake(name, query, browser=None, use_browser=True):
        calls.append(name)
        if name == "guia_dos_quadrinhos":
            return [{"title": "Batman", "source": "guia_dos_quadrinhos",
                     "url": "u"}]
        return []

    monkeypatch.setattr(sources, "_provider_candidates", fake)
    res = sources.search("Batman", use_browser=False, language="en-US")
    # en-US order: fandom → GQ → (ComicVine skipped, no key) → League.
    # GQ answers first.
    assert calls == ["fandom", "guia_dos_quadrinhos"]
    assert res[0]["title"] == "Batman"


def test_lookup_uses_comicvine_for_en(monkeypatch):
    monkeypatch.setattr(sources, "_comicvine_key", lambda: "key")
    cands = [{"title": "Batman #1", "issue_number": "1",
              "source": "comicvine", "comicvine_id": "42",
              "url": "https://comicvine.gamespot.com/api/issue/42/"}]
    details = sources.SourceResult(title="Batman #1", issue_number="1",
                                   publisher="DC Comics", source="comicvine")

    monkeypatch.setattr(
        sources, "_provider_candidates",
        lambda name, query, browser=None, use_browser=True:
        cands if name == "comicvine" else [],
    )
    monkeypatch.setattr(sources, "_comicvine_details", lambda cid: details)
    got_cands, got_details = sources.lookup(
        "Batman #1", use_browser=False, language="en-US")
    assert got_cands == cands
    assert got_details is details


def test_lookup_falls_back_to_gq_when_comicvine_misses_issue(monkeypatch):
    monkeypatch.setattr(sources, "_comicvine_key", lambda: "key")
    cv = [{"title": "Batman", "issue_number": "", "source": "comicvine",
           "comicvine_id": "1"}]
    gq = [{"title": "Batman 1ª Série", "source": "guia_dos_quadrinhos",
           "url": "https://www.guiadosquadrinhos.com/capas/x/1"}]
    gq_details = sources.SourceResult(title="Batman 1ª Série - n° 1",
                                      issue_number="1",
                                      source="guia_dos_quadrinhos")

    def fake(name, query, browser=None, use_browser=True):
        if name == "comicvine":
            return cv
        if name == "guia_dos_quadrinhos":
            return gq
        return []

    monkeypatch.setattr(sources, "_provider_candidates", fake)
    monkeypatch.setattr(sources, "_comicvine_details", lambda cid: None)

    def fake_gq(cands, wanted, query, browser=None, use_browser=True):
        return gq[0], gq_details

    monkeypatch.setattr(sources, "_gq_details_for", fake_gq)
    got_cands, got_details = sources.lookup(
        "Batman #1", use_browser=False, language="en-US")
    assert got_cands == gq
    assert got_details is gq_details


def test_get_details_comicvine_api_url(monkeypatch):
    sentinel = sources.SourceResult(title="Batman #1")
    monkeypatch.setattr(sources, "_comicvine_details", lambda cid: sentinel)
    got = sources.get_details(
        "https://comicvine.gamespot.com/api/issue/42/", use_browser=False)
    assert got is sentinel
