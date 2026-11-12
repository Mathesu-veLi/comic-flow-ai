"""
sources.py — external metadata sources for dc-comics-ai.

Priority is language-aware (configurable with `provider`/`language`):
    en-US (or any English edition): 1. DC Fandom wiki (scan/English first),
                                   2. ComicVine API (original credits),
                                   3. League of Comic Geeks (UPC/variants),
                                   4. Guia dos Quadrinhos (Brazilian editions)
    pt-BR (or unknown / scan-free Brazilian): 1. Guia dos Quadrinhos
                                               2. DC Fandom wiki (fallback)
                                               3. ComicVine API
                                               4. League of Comic Geeks
    A scan-group rip (Darkseid Club, Zona Fantasma, …) always uses the
    English-variant order because scans are English-language originals.

ComicVine needs `COMICVINE_API_KEY` in `.env` (or the environment); without it
that provider is skipped silently. Every provider returns a list of candidate
dicts with provenance and URL. Failures are silent (logged, never raise) so the
research pipeline keeps working; the pipeline falls back to websearch when
everything is empty.

Design:
- `fetch_html` tries plain HTTP first (fast, no browser). If the response is
  403/a Cloudflare challenge, it falls back to `cloudflare.CloudflareBrowser`
  (headed under Xvfb, persistent profile, optional mouse click on Turnstile).
  Challenge pages are never cached.
- ComicVine calls the JSON API directly (no browser) and caches search/detail
  responses for 7 days.
- DC Fandom queries the MediaWiki search API directly (no browser, no key).
- Guia dos Quadrinhos and League need a browser for Cloudflare Turnstile.
- Results are cached on disk under `.data/cache/sources/<sha1>.json` for a
  configurable TTL, so a failed re-run doesn't burn another browser session.
- Parsers are best-effort: each provider returns a dict with whatever it could
  extract and the raw page URL, so the LLM still has to judge.

CLI (scripts/cli/lookup.sh):
    ./scripts/cli/lookup.sh query "Batman" [--language en-US]
    ./scripts/cli/lookup.sh lookup "Batman #1" [--language en-US]
    ./scripts/cli/lookup.sh page <url>              # extract metadata from one page
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

log = logging.getLogger("dc-comics-ai.sources")

from scripts.logger import get_logger as _get_logger  # noqa: E402
from scripts import web  # noqa: E402


def _plog():
    return _get_logger("sources")

GQ_BASE = "https://www.guiadosquadrinhos.com"
LOG_BASE = "https://leagueofcomicgeeks.com"
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         ".data", "cache", "sources")
CACHE_TTL_SEC = 7 * 24 * 3600  # 7 days

CV_API_BASE = "https://comicvine.gamespot.com/api"
CV_KEY_ENV = "COMICVINE_API_KEY"
CV_MIN_INTERVAL_SEC = 1.0       # be polite to the API; it is not free
CV_LAST_CALL = 0.0
PROVIDERS = ("guia_dos_quadrinhos", "comicvine", "league_of_comic_geeks",
             "fandom")


@dataclass
class SourceResult:
    title: str = ""
    issue_number: str = ""
    publisher: str = ""
    cover_date: str = ""
    creators: dict = field(default_factory=dict)
    gtin: str = ""
    url: str = ""
    source: str = ""
    raw_title: str = ""
    notes: str = ""
    issues: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "title": self.title,
            "issue_number": self.issue_number,
            "publisher": self.publisher,
            "cover_date": self.cover_date,
            "creators": self.creators,
            "gtin": self.gtin,
            "url": self.url,
            "source": self.source,
            "raw_title": self.raw_title,
            "notes": self.notes,
            "issues": self.issues,
        }


# --------------------------------------------------------------------- utils


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _slug_to_number(slug: str) -> str:
    """Extract the issue number from a URL slug like 'batman-001' or 'akane-banashi-235'."""
    # 1-3 digit runs that are not part of a longer digit sequence (so a year
    # like 1939 doesn't match), take the last one (issues usually at the end).
    matches = re.findall(r"(?<!\d)(\d{1,3})(?!\d)", slug or "")
    return matches[-1] if matches else ""


def _split_lines(html: str) -> list[str]:
    """Return cleaned lines from HTML, one per block (p/div/h1/h2/li)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    lines = []
    for el in soup.find_all(["p", "h1", "h2", "h3", "li", "dt", "dd", "tr", "td"]):
        txt = _clean(el.get_text(" ", strip=True))
        if txt:
            lines.append(txt)
    # also include the whole page text split by newlines as a fallback
    if not lines:
        lines = [_clean(soup.get_text("\n", strip=True))]
    return lines


def _field_from_lines(lines: list[str], patterns: list[str], stop_words: list[str] | None = None) -> str:
    """Search for `patterns` in lines; capture up to the end of the line or a stop word."""
    stop_words = stop_words or []
    for line in lines:
        low = line.lower()
        for pat in patterns:
            m = re.search(pat + r"\s*[:\-]?\s*([^|]{2,80})", line, re.I)
            if not m:
                continue
            value = m.group(1).strip()
            # cut at the next known field on the same line
            for sw in stop_words:
                idx = value.lower().find(sw.lower())
                if idx > 1:
                    value = value[:idx].strip()
            if value:
                return _clean(value)
    return ""


def _cache_path(url: str, part: str = "") -> str:
    h = hashlib.sha1((url + "|" + part).encode()).hexdigest()
    return os.path.join(CACHE_DIR, h + ".json")


def _cache_get(url: str, part: str = ""):
    path = _cache_path(url, part)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if time.time() - data.get("_ts", 0) < CACHE_TTL_SEC:
            return data.get("value")
    except Exception:
        return None
    return None


def _cache_put(url: str, value, part: str = "") -> None:
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(url, part), "w", encoding="utf-8") as fh:
            json.dump({"_ts": time.time(), "value": value}, fh, ensure_ascii=False)
    except Exception:
        pass


# --------------------------------------------------------------- html fetching


def _looks_challenge(html: str) -> bool:
    if not html:
        return False
    low = html[:20000].lower()
    return any(t in low for t in ("just a moment", "um momento", "attention required",
                                 "access denied", "verificando", "verificação de segurança"))


def _http_get(url: str, timeout: int = 25) -> Optional[str]:
    """Plain HTTP GET via scripts.web (no browser). Returns None on challenge/403."""
    try:
        from scripts.web import fetch_text

        text = fetch_text(url)
        if _looks_challenge(text):
            log.info("HTTP got a Cloudflare challenge for %s; will use browser", url)
            return None
        return text
    except Exception as exc:
        log.info("HTTP GET failed for %s: %s", url, exc)
        return None


def _browser_profile_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        ".data", "cache", "cf-profile")


def fetch_html(url: str, use_browser: bool = True, browser=None,
               attempts: int = 2) -> Optional[str]:
    """Return the real page HTML/text, or None if it cannot be obtained.

    Tries plain HTTP first, then the headed browser (Cloudflare bypass). The
    challenge is non-deterministic, so the caller should reuse a single browser
    instance (lookup() does) instead of spawning several per request.
    """
    slog = _plog()
    cached = _cache_get(url)
    if cached is not None and not _looks_challenge(cached):
        log.info("source cache hit for %s", url)
        slog.note(f"fetch cache hit: {url}")
        return cached
    slog.note(f"fetch plain HTTP: {url}")
    html = _http_get(url)
    if html and not _looks_challenge(html):
        _cache_put(url, html)
        slog.note(f"fetch plain HTTP ok: {url}")
        return html
    if not use_browser:
        return None
    own_browser = browser is None
    if browser is None:
        try:
            from scripts.cloudflare import CloudflareBrowser

            browser = CloudflareBrowser(user_data_dir=_browser_profile_dir(),
                                       timeout_sec=90, max_attempts=6)
        except Exception as exc:
            log.warning("cannot create browser (patchright missing?): %s", exc)
            return None
    try:
        for attempt in range(max(1, attempts)):
            slog.note(f"fetch browser attempt {attempt + 1}: {url}")
            r = browser.get(url)
            if r.ok and r.html and not _looks_challenge(r.html):
                _cache_put(url, r.html)
                slog.note(f"fetch browser ok: {url}")
                return r.html
            log.warning("browser fetch attempt %d failed for %s: %s",
                        attempt + 1, url, r.error)
    except Exception as exc:
        log.warning("browser fetch error for %s: %s", url, exc)
    finally:
        if own_browser:
            try:
                browser.close()
            except Exception:
                pass
    return None


# ------------------------------------------------------------------ parsers


def _text_lines(html: str) -> list[str]:
    """Return page text split per line, with labels and values separated."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    lines = [_clean(line) for line in soup.get_text("\n", strip=True).splitlines()]
    lines = [line for line in lines if line]
    if len(lines) < 5:
        # very small fragment: fall back to block elements
        seen, uniq = set(), []
        for el in soup.find_all(["p", "h1", "h2", "h3", "h4", "li", "dt", "dd",
                                "tr", "td", "div", "span"]):
            txt = _clean(el.get_text(" ", strip=True))
            if txt and txt not in seen:
                seen.add(txt)
                uniq.append(txt)
        lines = uniq
    return lines


def _next_line_value(lines: list[str], index: int, max_skip: int = 3) -> str:
    for j in range(index + 1, min(index + 1 + max_skip, len(lines))):
        cand = lines[j].strip()
        if cand and not cand.endswith(":"):
            return cand
    return ""


def _label_value(lines: list[str], labels: list[str], max_skip: int = 3) -> str:
    """Find `label:` (value on the same or next line) and return its value."""
    labels_l = [lab.lower().rstrip(":") for lab in labels]
    for i, line in enumerate(lines):
        low = line.lower().strip().rstrip(":").strip()
        for lab in labels_l:
            if low == lab and line.rstrip().endswith(":"):
                value = _next_line_value(lines, i, max_skip)
                if value:
                    return value
                break
            if low.startswith(lab + ":"):
                value = line.split(":", 1)[1].strip()
                if value:
                    return value
                value = _next_line_value(lines, i, max_skip)
                if value:
                    return value
    return ""


def _content_lines(lines: list[str]) -> list[str]:
    """Trim navigation noise, keeping the page's metadata/content block."""
    markers = ("licenciador:", "publicado em:", "editora:", "número de páginas:",
               "data de capa:", "número da edição:")
    for i, line in enumerate(lines):
        low = line.lower()
        if any(low.startswith(marker) for marker in markers):
            return lines[i:i + 400]
    return lines[:400]


def _notes_from_lines(lines: list[str], labels: list[str]) -> str:
    parts = []
    for label in labels:
        value = _label_value(lines, [label])
        if value:
            parts.append(f"{label}: {value}")
    return " · ".join(parts)


def _extract_issue_number(text: str) -> str:
    """Extract the issue number from a title like 'Batman #1' or 'n° 1'."""
    text = text or ""
    m = re.search(r"n°\s*(\d+)", text, re.I)
    if m:
        return m.group(1)
    m = re.search(r"#\s*(\d+)", text)
    if m:
        return m.group(1)
    m = re.search(r"\b(?:issue|edição|edicao|no\.?)\s*#?\s*(\d+)", text, re.I)
    return m.group(1) if m else ""


def _split_query(query: str) -> tuple[str, str]:
    """Split 'Batman #1' into ('Batman', '1'); 'Batman' stays unchanged."""
    query = (query or "").strip()
    m = re.search(r"#+\s*([0-9]+[ivxlcdmIVXLCDM]*)\s*$", query, re.I)
    if m:
        return query[:m.start()].strip(" -"), m.group(1)
    m = re.search(r"\b(?:n°|no\.?)\s*(\d+)\s*$", query, re.I)
    if m:
        return query[:m.start()].strip(" -"), m.group(1)
    return query, ""


def _parse_gq_editions(html: str, base_url: str = GQ_BASE + "/") -> list[dict]:
    """Parse the GQ title search table (/titulos/<query>).

    Each row is an edition/capa: title, publisher, licensor, cover date and
    number of editions. The row link points to /capas/<slug>/<id>.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for tr in soup.find_all("tr"):
        onclick = (tr.get("onclick") or "") + " " + str(tr)
        m = re.search(r"location\.href=['\"]([^'\"]*capas/[^'\"]*)['\"]", onclick)
        if not m:
            continue
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue
        title = _clean(tds[0].get_text(" "))
        if not title:
            continue
        href = m.group(1).strip()
        if href in seen:
            continue
        seen.add(href)
        licensor = _clean(tds[2].get_text(" "))
        editions_text = _clean(tds[4].get_text(" "))
        try:
            editions_count = int(re.sub(r"\D", "", editions_text) or 0)
        except ValueError:
            editions_count = 0
        notes = []
        if licensor and licensor.lower() not in ("sem licenciador", "nenhum"):
            notes.append(f"Licenciador: {licensor}")
        if editions_count:
            notes.append(f"{editions_count} edições")
        out.append({
            "title": title,
            "issue_number": "",
            "publisher": _clean(tds[1].get_text(" ")),
            "cover_date": _clean(tds[3].get_text(" ")),
            "creators": {},
            "gtin": "",
            "url": urllib.parse.urljoin(base_url, href),
            "source": "guia_dos_quadrinhos",
            "raw_title": "",
            "notes": " · ".join(notes),
            "kind": "edition",
        })
    return out


def _parse_gq_capa(html: str, url: str) -> SourceResult:
    """Parse a /capas/<slug>/<id> page (an edition with its issue list)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _clean(h1.get_text(" ")) if h1 else (
        _clean(soup.title.get_text(" ")) if soup.title else "")
    lines = _text_lines(html)
    content = _content_lines(lines)
    result = SourceResult(
        source="guia_dos_quadrinhos",
        url=url,
        title=title,
        publisher=_label_value(content, ["Editora"]),
        cover_date=_label_value(content, ["Publicado em"]),
        raw_title=" ".join(content)[:2000],
        notes=_notes_from_lines(content, [
            "Licenciador", "Categoria", "Gênero", "Status",
            "Número de páginas", "Formato", "Preço de capa",
        ]),
    )
    m = re.search(r"n°\s*(\d+)", title, re.I)
    if m:
        result.issue_number = m.group(1)
    for li in soup.select("ul#products li"):
        a = li.find("a", href=True)
        if not a or "/edicao/" not in a["href"]:
            continue
        text_node = li.find("span", string=re.compile(r"n°\s*\d+", re.I))
        text = _clean(text_node.get_text(" ")) if text_node else _clean(li.get_text(" "))
        im = re.search(r"n°\s*(\d+)", text, re.I)
        issue_number = im.group(1) if im else ""
        date = re.sub(r"^\s*n°\s*\d+\s*", "", text, flags=re.I).strip(" -")
        result.issues.append({
            "title": _clean(a.get("title") or title),
            "issue_number": issue_number,
            "publisher": result.publisher,
            "cover_date": date,
            "url": urllib.parse.urljoin(url, a["href"]),
            "source": "guia_dos_quadrinhos",
            "notes": "",
        })
    return result


def _parse_gq_issue(html: str, url: str) -> SourceResult:
    """Parse a /edicao/<slug>/<edition_id>/<issue_id> page (one issue)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _clean(h1.get_text(" ")) if h1 else (
        _clean(soup.title.get_text(" ")) if soup.title else "")
    lines = _text_lines(html)
    content = _content_lines(lines)
    result = SourceResult(
        source="guia_dos_quadrinhos",
        url=url,
        title=title,
        issue_number=_extract_issue_number(title),
        publisher=_label_value(content, ["Editora"]),
        cover_date=_label_value(content, ["Publicado em"]),
        raw_title=" ".join(content)[:2000],
        notes=_notes_from_lines(content, [
            "Licenciador", "Categoria", "Gênero", "Status",
            "Número de páginas", "Formato", "Preço de capa",
        ]),
    )
    creators = {}
    for key, label in (
        ("writer", "Roteiro"),
        ("artist", "Arte"),
        ("color", "Cores"),
        ("letterer", "Letrista"),
        ("translator", "Tradutor"),
    ):
        value = _label_value(content, [label])
        if value:
            creators[key] = value
    result.creators = creators
    return result


def _parse_gq_title(html: str) -> SourceResult:
    """Best-effort extraction from a GQ page (title/edition/issue)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    lines = _text_lines(html)
    content = _content_lines(lines)
    result = SourceResult(
        source="guia_dos_quadrinhos",
        url="",
        title=title,
        issue_number=_extract_issue_number(title),
        publisher=_label_value(content, ["Editora"]),
        cover_date=_label_value(content, ["Data de capa", "Publicado em", "Data"]),
        raw_title=" ".join(content)[:2000],
        notes=_notes_from_lines(content, [
            "Licenciador", "Categoria", "Gênero", "Status",
            "Número de páginas", "Formato", "Preço de capa",
        ]),
    )
    if not result.issue_number:
        result.issue_number = _label_value(
            content, ["Número da edição", "Edição"])
    text = " ".join(content)
    m = re.search(r"\b(\d{12,13})\b", text)
    if m and re.fullmatch(r"\d{12,13}", m.group(1)):
        result.gtin = m.group(1)
    return result


def _parse_log_search(html: str) -> list[dict]:
    """Parse League of Comic Geeks search results (links /comic/<id>-<slug>)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        m = re.search(r"/comic/(\d+)/([^/?#]+)", href)
        if not m:
            continue
        slug = m.group(2)
        title = _clean(a.get_text(" "))
        if not title:
            continue
        if href in seen:
            continue
        seen.add(href)
        out.append({
            "title": title,
            "issue_number": _slug_to_number(slug),
            "url": urllib.parse.urljoin(LOG_BASE + "/", href),
            "source": "league_of_comic_geeks",
        })
    return out


def _parse_log_comic(html: str) -> SourceResult:
    """Best-effort extraction from a League of Comic Geeks comic page."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    lines = _split_lines(html)
    text = " ".join(lines)
    result = SourceResult(source="league_of_comic_geeks", url="", title=title,
                         raw_title=text[:2000])
    m = re.search(r"(?:issue number|#\s*)(\d{1,4})", text, re.I)
    if m:
        result.issue_number = m.group(1)
    m = re.search(r"UPC[:\s]*(\d{12,13})", text, re.I)
    if m:
        result.gtin = m.group(1)
    result.publisher = _field_from_lines(
        lines,
        [r"publisher", r"editora"],
        stop_words=["upc", "gtin", "issue", "número", "data"],
    )
    return result


# ---------------------------------------------------------------- Comic Vine

def _comicvine_key() -> str:
    """Read COMICVINE_API_KEY / CV_API_KEY from .env or the environment."""
    try:
        from scripts.llm.settings import get as _env_get

        return (_env_get(CV_KEY_ENV) or _env_get("CV_API_KEY") or "").strip()
    except Exception:
        return (os.environ.get(CV_KEY_ENV) or os.environ.get("CV_API_KEY") or "").strip()


def _cv_cache_get(key: str):
    return _cache_get(f"comicvine:{key}", "json")


def _cv_cache_put(key: str, value) -> None:
    _cache_put(f"comicvine:{key}", value, "json")


def _cv_get(endpoint: str, params: dict | None = None, timeout: int = 25):
    """GET a Comic Vine API endpoint, rate-limited and never raising."""
    global CV_LAST_CALL
    key = _comicvine_key()
    if not key:
        log.info("ComicVine skipped: %s not set", CV_KEY_ENV)
        return None
    elapsed = time.time() - CV_LAST_CALL
    if elapsed < CV_MIN_INTERVAL_SEC:
        time.sleep(CV_MIN_INTERVAL_SEC - elapsed)
    CV_LAST_CALL = time.time()
    query = {"api_key": key, "format": "json"}
    query.update(params or {})
    url = f"{CV_API_BASE}/{endpoint.lstrip('/')}?{urllib.parse.urlencode(query)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "dc-comics-ai/1.0",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        log.warning("ComicVine HTTP %s on %s", exc.code, endpoint)
    except Exception as exc:
        log.warning("ComicVine request failed on %s: %s", endpoint, exc)
    return None


def _cv_name(value) -> str:
    if isinstance(value, dict):
        return _clean(value.get("name") or "")
    return _clean(value or "")


def _cv_issue_number(item: dict) -> str:
    raw = item.get("issue_number")
    if raw is not None and str(raw).strip() not in ("", "-", "0"):
        return str(raw).strip().lstrip("#")
    m = re.search(r"#\s*(\d+)", _clean(item.get("name") or ""))
    return m.group(1) if m else ""


def _cv_role_key(role: str) -> str:
    role = (role or "").lower()
    if "writer" in role or "scripter" in role or role == "script":
        return "writer"
    if "penciler" in role or "artist" in role or "artist/" in role:
        return "artist"
    if "colorist" in role or role == "color":
        return "color"
    if "letterer" in role or role == "letter":
        return "letterer"
    if "translator" in role or "adaptation" in role:
        return "translator"
    if "editor" in role:
        return "editor"
    return ""


def _comicvine_candidate(item: dict) -> dict | None:
    iid = str(item.get("id") or "").strip()
    if not iid:
        return None
    page_url = _clean(item.get("site_detail_url") or "")
    return {
        "title": _clean(item.get("name") or ""),
        "issue_number": _cv_issue_number(item),
        "publisher": _cv_name(item.get("publisher")),
        "cover_date": _clean(item.get("cover_date") or ""),
        "creators": {},
        "gtin": "",
        "url": page_url or f"https://comicvine.gamespot.com/api/issue/{iid}/",
        "page_url": page_url,
        "source": "comicvine",
        "raw_title": "",
        "notes": "Comic Vine",
        "kind": "issue",
        "comicvine_id": iid,
    }


def _comicvine_search(query: str, limit: int = 10) -> list[dict]:
    """Search Comic Vine issues; returns candidates (cached for 7 days)."""
    cache_key = f"search:{query.strip().lower()}:{limit}"
    cached = _cv_cache_get(cache_key)
    if cached is not None:
        return cached
    data = _cv_get("search/", {"query": query, "resources": "issue", "limit": limit})
    if not data:
        return []
    out, seen = [], set()
    for item in data.get("results") or []:
        cand = _comicvine_candidate(item or {})
        if not cand or cand["url"] in seen:
            continue
        seen.add(cand["url"])
        out.append(cand)
    _cv_cache_put(cache_key, out)
    return out


def _comicvine_details(comicvine_id: str) -> Optional[SourceResult]:
    """Fetch one Comic Vine issue and map it to SourceResult."""
    cid = str(comicvine_id or "").strip()
    if not cid:
        return None
    cache_key = f"issue:{cid}"
    cached = _cv_cache_get(cache_key)
    if cached is not None:
        return SourceResult(**cached) if isinstance(cached, dict) else cached
    data = _cv_get(f"issue/{cid}/", {})
    if not data:
        return None
    issue = data.get("results") or {}
    if not isinstance(issue, dict) or not issue.get("id"):
        return None
    creators: dict[str, str] = {}
    for creator in issue.get("creators") or []:
        if not isinstance(creator, dict):
            continue
        key = _cv_role_key(creator.get("role") or "")
        name = _clean(creator.get("name") or "")
        if not key or not name:
            continue
        creators[key] = f"{creators[key]} / {name}" if key in creators else name
    volume = issue.get("volume") if isinstance(issue.get("volume"), dict) else {}
    publisher = _cv_name(issue.get("publisher"))
    title = _clean(issue.get("name") or "")
    number = _cv_issue_number(issue)
    date = _clean(issue.get("cover_date") or "")
    page_url = _clean(issue.get("site_detail_url") or "")
    original_language = _clean(
        issue.get("original_language") or volume.get("original_language") or ""
    )
    notes = []
    if volume.get("name"):
        notes.append(f"Série: {_clean(volume.get('name'))}")
    if original_language:
        notes.append(f"Idioma original: {original_language}")
    notes.append("Comic Vine")
    result = SourceResult(
        title=title,
        issue_number=number,
        publisher=publisher,
        cover_date=date,
        creators=creators,
        gtin="",
        url=page_url or f"https://comicvine.gamespot.com/api/issue/{cid}/",
        source="comicvine",
        raw_title=_clean(issue.get("description") or issue.get("synopsis") or "")[:2000],
        notes=" · ".join(notes),
    )
    _cv_cache_put(cache_key, result.as_dict())
    return result


# ---------------------------------------------------------------- public api


def _wait_for_url(page, predicate, timeout_ms: int = 30000) -> bool:
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        try:
            if predicate(page.url):
                return True
        except Exception:
            pass
        page.wait_for_timeout(500)
    return False


def _gq_search_results(browser, query: str) -> tuple[str, str]:
    """Run the GQ ASP.NET search and return (html, url) of the title results."""
    page = browser.new_page()
    try:
        page.goto(GQ_BASE + "/", wait_until="domcontentloaded", timeout=60000)
        solved, reason = browser.wait_solved(page)
        if not solved:
            raise RuntimeError(f"Cloudflare challenge not solved ({reason})")

        inp = page.locator('input[name="ctl00$TextBusca"]')
        if inp.count() == 0:
            raise RuntimeError("GQ search input not found")
        inp.fill(query)
        try:
            page.locator('input[name="ctl00$busca"]').click(timeout=10000)
        except Exception:
            inp.press("Enter")

        if not _wait_for_url(page, lambda u: "resultado-todo-site" in u, 30000):
            page.wait_for_timeout(5000)
        solved, reason = browser.wait_solved(page)
        if not solved:
            raise RuntimeError(f"Cloudflare challenge after search ({reason})")

        # The landing page has one row per category; "Título" is the useful one.
        # Navigate with a plain GET (the anchor href) instead of clicking:
        # the click can hang waiting for an ASP.NET postback.
        link = page.locator("#label_titulo a")
        target = None
        if link.count() > 0:
            href = link.first.get_attribute("href")
            if href:
                target = urllib.parse.urljoin(page.url, href)
        if not target:
            target = GQ_BASE + "/titulos/" + urllib.parse.quote(query, safe="")
        page.goto(target, wait_until="domcontentloaded", timeout=60000)
        _wait_for_url(page, lambda u: "/titulos/" in u and "resultado-" not in u,
                      30000)
        solved, reason = browser.wait_solved(page)
        if not solved:
            raise RuntimeError(f"Cloudflare challenge after title filter ({reason})")
        html = page.content() or ""
        if not html:
            raise RuntimeError("empty GQ results page")
        return html, page.url
    finally:
        try:
            page.close()
        except Exception:
            pass


# ------------------------------------------------------------- provider order


def provider_order(provider: str = "auto",
                   language: str | None = None,
                   is_scan: bool = False) -> list[str]:
    """Provider names in priority order for a query.

    `en-US` (or any English variant) **and** scan-group rips prefer DC Fandom
    first because scans are English-language originals and the wiki carries
    the canonical titles/creators. Brazilian non-scan editions prefer Guia dos
    Quadrinhos first, then fall through to Fandom, ComicVine and League.
    An explicit `provider` restricts the search to that one provider
    (aliases `gq`, `guia`, `log`, `league`, `fandom` are accepted).
    """
    if provider and provider != "auto":
        aliases = {
            "gq": "guia_dos_quadrinhos",
            "guia": "guia_dos_quadrinhos",
            "guia_dos_quadrinhos": "guia_dos_quadrinhos",
            "comicvine": "comicvine",
            "cv": "comicvine",
            "log": "league_of_comic_geeks",
            "league": "league_of_comic_geeks",
            "league_of_comic_geeks": "league_of_comic_geeks",
            "fandom": "fandom",
        }
        key = provider.strip().lower()
        return [aliases.get(key, key)]

    lang = (language or "").lower().replace("_", "-")
    if lang.startswith("en") or is_scan:
        # Scans and English-language editions: Fandom is the authoritative
        # source for DC titles/creators; ComicVine and League add variants.
        return ["fandom", "guia_dos_quadrinhos", "comicvine",
                "league_of_comic_geeks"]
    # pt-BR / unknown: Guia dos Quadrinhos first (Brazilian editions/GTIN),
    # then Fandom as a fallback for titles GQ does not index.
    return ["guia_dos_quadrinhos", "fandom", "comicvine",
            "league_of_comic_geeks"]


def _provider_candidates(name: str, query: str, browser=None,
                         use_browser: bool = True) -> list[dict]:
    """Candidates from one provider; never raises and returns [] on failure."""
    if name == "comicvine":
        return _comicvine_search(query, limit=10)
    if name == "league_of_comic_geeks":
        html = fetch_html(f"{LOG_BASE}/search?keyword={urllib.parse.quote(query)}",
                          use_browser=use_browser, browser=browser)
        return _parse_log_search(html) if html else []
    if name == "guia_dos_quadrinhos":
        if browser is None:
            log.info("GQ search needs a browser (POST form); skipping")
            return []
        try:
            gq_query, _ = _split_query(query)
            html, url = _gq_search_results(browser, gq_query)
            return _parse_gq_editions(html, url)
        except Exception as exc:
            log.warning("GQ search failed for %r: %s", query, exc)
            return []
    if name == "fandom":
        # Fandom needs no browser and no API key — direct MediaWiki search.
        try:
            hits = web.fandom_search(query, limit=10)
            return [{"title": h.get("title", ""), "issue_number": "",
                     "url": h.get("url", ""), "source": "fandom",
                     "snippet": h.get("snippet", "")} for h in hits]
        except Exception as exc:
            log.warning("Fandom search failed for %r: %s", query, exc)
            return []
    log.warning("unknown provider %r", name)
    return []


def _dedupe(candidates: list[dict]) -> list[dict]:
    """Dedupe by URL (or ComicVine id/title), keeping the first occurrence."""
    seen: set[str] = set()
    out: list[dict] = []
    for cand in candidates:
        key = (cand.get("url") or cand.get("comicvine_id")
               or cand.get("title") or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(cand)
    return out


def _contains_issue(details: "SourceResult", wanted: str) -> bool:
    """True when `details` is the requested issue (or a page without a number)."""
    if not wanted:
        return True
    if (details.issue_number or "") == wanted:
        return True
    return any(str(i.get("issue_number")) == wanted for i in details.issues)


def _resolve_browser(browser=None, use_browser: bool = True):
    """Return a browser if needed, or None for HTTP-only."""
    if not use_browser:
        return None
    if browser is not None:
        return browser
    try:
        from scripts.cloudflare import CloudflareBrowser

        return CloudflareBrowser(
            user_data_dir=_browser_profile_dir(),
            timeout_sec=90,
            max_attempts=6,
        )
    except Exception as exc:
        log.warning("cannot create browser (patchright missing?): %s", exc)
        return None


def search(query: str, use_browser: bool = True, provider: str = "auto",
           browser=None, language: str | None = None,
           is_scan: bool = False) -> list[dict]:
    """Search providers in priority order and return the first non-empty list.

    `language` drives the default order: en-US or scan tries Fandom first,
    pt-BR/unknown tries Guia dos Quadrinhos first. An explicit `provider`
    restricts the search to that provider. Returns deduplicated candidate dicts.
    """
    slog = _plog()
    order = provider_order(provider, language, is_scan=is_scan)
    slog.step(f"sources search query={query!r} providers={order}", console=False)
    results: list[dict] = []
    own_browser = browser is None
    b = _resolve_browser(browser, use_browser) if use_browser else None
    try:
        for name in order:
            if name == "comicvine" and not _comicvine_key():
                log.info("ComicVine skipped: %s not set", CV_KEY_ENV)
                continue
            slog.note(f"provider {name}: searching {query!r}")
            parsed = _provider_candidates(name, query, b, use_browser)
            if parsed:
                results = parsed
                slog.ok(f"provider {name}: {len(parsed)} candidate(s)",
                        console=False)
                break
            log.info("provider %s returned no candidates for %r", name, query)
    finally:
        if own_browser and b is not None:
            try:
                b.close()
            except Exception:
                pass
    if not results:
        slog.warn(f"search failed for {query!r} (language={language}, "
                  f"providers={order}, is_scan={is_scan})", console=False)
        log.warning("search failed for %r (language=%s, providers=%s)",
                    query, language, order)
    return _dedupe(results)


def get_details(url: str, use_browser: bool = True, browser=None) -> Optional[SourceResult]:
    """Extract metadata from a single GQ/League page or a ComicVine API URL."""
    if "comicvine.gamespot.com/api/issue/" in url:
        m = re.search(r"/api/issue/(\d+)", url)
        if m:
            return _comicvine_details(m.group(1))
        return None
    html = fetch_html(url, use_browser=use_browser, browser=browser)
    if not html:
        return None
    if "guiadosquadrinhos" in url:
        if "/edicao/" in url:
            return _parse_gq_issue(html, url)
        if "/capas/" in url:
            return _parse_gq_capa(html, url)
        if "/titulos/" in url:
            editions = _parse_gq_editions(html, url)
            if editions:
                first = editions[0]
                return SourceResult(
                    title=first["title"],
                    publisher=first["publisher"],
                    cover_date=first["cover_date"],
                    url=first["url"],
                    source="guia_dos_quadrinhos",
                    notes=first["notes"],
                )
        return _parse_gq_title(html)
    return _parse_log_comic(html)


def _note_value(notes: str, label: str) -> str:
    m = re.search(re.escape(label) + r":\s*([^·]+)", notes or "")
    return m.group(1).strip() if m else ""


def _edition_score(candidate: dict, details: "SourceResult",
                   title_query: str, wanted: str) -> int:
    """Rank GQ editions so the main periodical beats variants/graphic novels."""
    score = 0
    title = (details.title or candidate.get("title", "")).lower()
    q = title_query.lower().strip()
    if q:
        if title == q:
            score += 100
        elif title.startswith(q + " "):
            score += 60
        elif q in title:
            score += 20
    category = _note_value(details.notes, "Categoria").lower()
    if "periódica" in category or "periodica" in category:
        score += 40
    if any(k in category for k in ("álbum", "album", "graphic novel", "coleção", "colecao")):
        score -= 30
    if wanted:
        if any(i.get("issue_number") == wanted for i in details.issues):
            score += 80
        else:
            score -= 100
    return score


def _candidate_rank(title: str, title_query: str) -> int:
    t = (title or "").lower()
    q = (title_query or "").lower().strip()
    if not q:
        return 0
    if t == q:
        return 0
    if t.startswith(q + " "):
        return 1
    if q in t:
        return 2
    return 3


def _comicvine_details_for(candidates: list[dict], wanted: str,
                           title_query: str, browser=None,
                           use_browser: bool = True):
    """Best ComicVine issue for the query; returns (candidate, details)."""
    pool = list(candidates)
    if wanted:
        matching = [c for c in pool if (c.get("issue_number") or "") == wanted]
        if matching:
            pool = matching
    if not pool:
        return None, None
    pool = sorted(pool, key=lambda c: _candidate_rank(c.get("title", ""),
                                                      title_query))
    for cand in pool[:3]:
        details = _comicvine_details(cand.get("comicvine_id"))
        if details is not None:
            return cand, details
    return None, None


def _gq_details_for(candidates: list[dict], wanted: str, title_query: str,
                    browser=None, use_browser: bool = True):
    """Best GQ edition/issue for the query (title + periodical + issue score)."""
    order = sorted(range(len(candidates)),
                   key=lambda i: (_candidate_rank(candidates[i].get("title", ""),
                                                  title_query), i))
    candidates = [candidates[i] for i in order]
    scored = []
    for cand in candidates[:8]:
        if cand.get("source") != "guia_dos_quadrinhos":
            continue
        url = cand.get("url", "")
        if "/capas/" not in url:
            continue
        details = get_details(url, use_browser=use_browser, browser=browser)
        if details is None:
            continue
        scored.append((_edition_score(cand, details, title_query, wanted),
                       cand, details))
    if not scored:
        return None, None

    if wanted:
        matching = [item for item in scored
                    if any(i.get("issue_number") == wanted
                           for i in item[2].issues)]
        pool = matching or scored
    else:
        pool = scored
    _, cand, details = max(pool, key=lambda item: item[0])

    if wanted:
        for issue in details.issues:
            if issue.get("issue_number") == wanted:
                issue_details = get_details(issue["url"],
                                            use_browser=use_browser,
                                            browser=browser)
                if issue_details is not None:
                    details = issue_details
                break
    if details is not None:
        details.title = details.title or cand.get("title", "")
    return cand, details


def _league_details_for(candidates: list[dict], wanted: str, title_query: str,
                        browser=None, use_browser: bool = True):
    """Best League comic page; League candidates carry the issue in the slug."""
    pool = list(candidates)
    if wanted:
        matching = [c for c in pool if (c.get("issue_number") or "") == wanted]
        if not matching:
            return None, None
        pool = matching
    pool = sorted(pool, key=lambda c: _candidate_rank(c.get("title", ""),
                                                      title_query))
    fallback = (None, None)
    for cand in pool[:3]:
        details = get_details(cand.get("url", ""), use_browser=use_browser,
                              browser=browser)
        if details is None:
            continue
        if _contains_issue(details, wanted):
            return cand, details
        if fallback == (None, None):
            fallback = (cand, details)
    return fallback


def _fandom_details_for(candidates: list[dict], wanted: str,
                        title_query: str) -> tuple[dict | None,
                                                   Optional[SourceResult]]:
    """Best Fandom wiki page for the query.

    Fandom search returns title pages (e.g. "Absolute Batman: Ark M Vol 1 1")
    with no separate issue field, so the issue number is taken from `wanted`
    when present and the title is used as-is. Returns (candidate, details).
    """
    pool = list(candidates)
    if wanted:
        matching = [c for c in pool if wanted in (c.get("title") or "")]
        if matching:
            pool = matching
    if not pool:
        return None, None
    pool = sorted(pool, key=lambda c: _candidate_rank(c.get("title", ""),
                                                      title_query))
    cand = pool[0]
    details = SourceResult(
        source="fandom",
        title=cand.get("title", ""),
        issue_number=wanted or "",
        url=cand.get("url", ""),
        raw_title=cand.get("snippet", "")[:2000],
        notes="DC Fandom wiki",
    )
    return cand, details


def lookup(query: str, provider: str = "auto", use_browser: bool = True,
           language: str | None = None, is_scan: bool = False):
    """Search then fetch details for the best candidate, language-aware.

    en-US queries try DC Fandom first (scan/English authoritative source),
    then ComicVine, League, GQ. pt-BR/unknown queries try Guia dos Quadrinhos
    first, then Fandom as fallback, then ComicVine and League.
    When the query contains an issue number (e.g. "Batman #1"), a provider that
    cannot supply that issue is skipped so the next source can answer.
    Returns (candidates, details_or_none).
    """
    slog = _plog()
    slog.step(f"sources lookup query={query!r} provider={provider} "
              f"language={language} is_scan={is_scan}", console=False)
    browser = _resolve_browser(None, use_browser) if use_browser else None
    try:
        title_query, wanted = _split_query(query)
        fallback_cands: list[dict] = []
        fallback_details: Optional[SourceResult] = None
        for name in provider_order(provider, language, is_scan=is_scan):
            if name == "comicvine" and not _comicvine_key():
                log.info("ComicVine skipped: %s not set", CV_KEY_ENV)
                continue
            candidates = _dedupe(_provider_candidates(
                name, title_query, browser, use_browser))
            if not candidates:
                log.info("provider %s returned no candidates for %r",
                         name, title_query)
                continue
            if name == "comicvine":
                cand, details = _comicvine_details_for(
                    candidates, wanted, title_query, browser, use_browser)
            elif name == "guia_dos_quadrinhos":
                cand, details = _gq_details_for(
                    candidates, wanted, title_query, browser, use_browser)
            elif name == "fandom":
                cand, details = _fandom_details_for(
                    candidates, wanted, title_query)
            else:
                cand, details = _league_details_for(
                    candidates, wanted, title_query, browser, use_browser)
            if details is None:
                continue
            if _contains_issue(details, wanted):
                slog.ok(f"lookup matched issue in {name}", console=False)
                return candidates, details
            if fallback_details is None:
                fallback_cands, fallback_details = candidates, details
        if fallback_details is None:
            slog.warn(f"lookup found no details for {query!r}", console=False)
        return fallback_cands, fallback_details
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="external metadata sources")
    sub = parser.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("query", help="search providers for a title")
    q.add_argument("query")
    q.add_argument("--no-browser", action="store_true")
    q.add_argument("--language", default=None,
                   help="edition language (e.g. en-US picks Fandom first)")
    q.add_argument("--provider", default="auto",
                   help="auto (default), gq, comicvine, log/league, fandom")
    q.add_argument("--scan", action="store_true",
                   help="treat as a scan-group rip (English/Fandom first)")
    l = sub.add_parser("lookup", help="search and fetch details for the best match")
    l.add_argument("query")
    l.add_argument("--no-browser", action="store_true")
    l.add_argument("--language", default=None,
                   help="edition language (e.g. en-US picks Fandom first)")
    l.add_argument("--provider", default="auto",
                   help="auto (default), gq, comicvine, log/league, fandom")
    l.add_argument("--scan", action="store_true",
                   help="treat as a scan-group rip (English/Fandom first)")
    page = sub.add_parser("page", help="extract metadata from one page")
    page.add_argument("url")
    page.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    slog = _plog()
    slog.step(f"sources CLI command={args.cmd}", console=False)

    if args.cmd == "query":
        cands = search(args.query, use_browser=not args.no_browser,
                       provider=args.provider, language=args.language,
                       is_scan=args.scan)
        print(json.dumps(cands, ensure_ascii=False, indent=2))
    elif args.cmd == "lookup":
        cands, details = lookup(args.query, use_browser=not args.no_browser,
                                provider=args.provider, language=args.language,
                                is_scan=args.scan)
        print(json.dumps({
            "candidates": cands,
            "details": details.as_dict() if details else None,
        }, ensure_ascii=False, indent=2))
    else:
        d = get_details(args.url, use_browser=not args.no_browser)
        print(json.dumps(d.as_dict() if d else None, ensure_ascii=False, indent=2))
    slog.ok(f"sources CLI {args.cmd} finished", console=False)
