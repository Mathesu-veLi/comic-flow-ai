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
