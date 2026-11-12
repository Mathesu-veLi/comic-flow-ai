"""
web.py — deterministic web access used by the scripts (no agent tools).

`fetch`/`fetch_text` fetch one URL and strip HTML to readable text; `search`
runs the Brave → Bing → Bing RSS chain and returns structured hits; `fandom_search`
queries the dc.fandom.com MediaWiki API.

Usage:
    python3 scripts/web.py <url> [--max-bytes 200000] [--raw]
    python3 scripts/web.py search [-n N] "<query>"

Exit codes: 0 ok · 2 fetch/search failed (reason on stderr).
"""

from __future__ import annotations

import base64
import gzip
import html as htmlmod
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.logger import get_logger  # noqa: E402

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_MAX_BYTES = 400_000
FANDOM_API = "https://dc.fandom.com/api.php"
FANDOM_WIKI = "https://dc.fandom.com/wiki/"

ENGINES = [
    ("brave",    "https://search.brave.com/search?q={q}"),
    ("bing",     "https://www.bing.com/search?setlang=pt-br&count=30&q={q}"),
    ("bing-rss", "https://www.bing.com/search?format=rss&setlang=pt-br&q={q}"),
]

SKIP_DOMAINS = ("google.", "gstatic.", "youtube.com", "startpage.com",
                "brave.com", "w3.org", "schema.org", "mojeek.com",
                "seznam.cz", "marginalia.nu", "doubleclick.",
                "googlesyndication.", "bing.com", "microsoft.com")


def _raw_get(url: str, timeout: int = 25, max_bytes: int | None = None) -> bytes:
    """GET `url`, decode gzip when needed, return the raw bytes."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read() if max_bytes is None else resp.read(max_bytes)
        if resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
            except OSError:
                pass
    return raw


def fetch(url: str, timeout: int = 25, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """GET `url` and decode the body as text (gzip-aware)."""
    log = get_logger()
    log.step(f"web fetch: {url}", console=False)
    raw = _raw_get(url, timeout=timeout, max_bytes=max_bytes)
    log.note(f"HTTP {len(raw)} byte(s)")
    log.ok(f"web fetch decoded: {len(raw)} byte(s)", console=False)
    return raw.decode("utf-8", "replace")


def html_to_text(page: str) -> str:
    """Strip markup to readable text (same rules as scripts/cli/search.sh)."""
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<br\s*/?>|</p>|</div>|</h[1-6]>|</li>|</tr>", "\n", page,
                  flags=re.I)
    page = re.sub(r"<[^>]+>", " ", page)
    page = htmlmod.unescape(page)
    page = re.sub(r"[ \t]+", " ", page)
    page = re.sub(r"\n\s*\n+", "\n\n", page)
    return page.strip()


def fetch_text(url: str, max_bytes: int = DEFAULT_MAX_BYTES, limit: int = 20000) -> str:
    """Fetch `url` and return text, truncated to `limit` characters."""
    text = html_to_text(fetch(url, max_bytes=max_bytes))
    if len(text) > limit:
        text = text[:limit] + "\n\n[... truncated]"
    return text


# ------------------------------------------------------------------ search ----

def _clean(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = htmlmod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _unwrap(url: str) -> str:
    """Bing wraps results in /ck/a?...&u=a1<base64url> — decode the target."""
    if "/ck/a" not in url:
        return url
    match = re.search(r"[?&]u=([^&]+)", url)
    if not match:
        return url
    payload = match.group(1)
    if payload.startswith("a1"):
        payload = payload[2:]
    payload += "=" * (-len(payload) % 4)
    try:
        return base64.urlsafe_b64decode(payload).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - keep the wrapped URL on any decode issue
        return url


def _parse_bing(page: str) -> list[tuple[str, str, str]]:
    hits = []
    for block in re.finditer(r"<li class=\"b_algo\".*?</li>", page, flags=re.S):
        body = block.group(0)
        link = re.search(r"<h2[^>]*><a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
                         body, flags=re.S)
        if not link:
            continue
        url = _unwrap(htmlmod.unescape(link.group(1)))
        title = _clean(link.group(2))[:180]
        parts = re.split(r"</h2>", body, maxsplit=1)
        snippet = _clean(parts[1])[:350] if len(parts) > 1 else ""
        if title and not any(domain in url for domain in SKIP_DOMAINS):
            hits.append((title, url, snippet))
    return hits


def _parse_brave(page: str) -> list[tuple[str, str, str]]:
    hits, seen = [], set()
    for match in re.finditer(r"<a\b[^>]*href=[\"'](https?://[^\"']+)[\"'][^>]*>(.*?)</a>",
                             page, flags=re.S | re.I):
        url = htmlmod.unescape(match.group(1))
        if any(domain in url for domain in SKIP_DOMAINS):
            continue
        title = _clean(match.group(2))[:180]
        if not title or len(title) < 4 or url in seen:
            continue
        seen.add(url)
        snippet = _clean(page[match.end():match.end() + 900])[:350]
        hits.append((title, url, snippet))
    return hits


def _parse_rss(page: str) -> list[tuple[str, str, str]]:
    hits = []
    for item in re.finditer(r"<item>(.*?)</item>", page, flags=re.S):
        body = item.group(1)
        title = re.search(r"<title>(.*?)</title>", body, flags=re.S)
        link = re.search(r"<link>(.*?)</link>", body, flags=re.S)
        desc = re.search(r"<description>(.*?)</description>", body, flags=re.S)
        if not (title and link):
            continue
        url = _clean(link.group(1))
        if any(domain in url for domain in SKIP_DOMAINS):
            continue
        hits.append((_clean(title.group(1))[:180], url,
                     _clean(desc.group(1))[:350] if desc else ""))
    return hits


def _parse_search_page(page: str, engine: str) -> list[tuple[str, str, str]]:
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    if engine == "bing":
        hits = _parse_bing(page)
    elif engine == "brave":
        hits = _parse_brave(page)
    else:
        hits = _parse_rss(page)
    if not hits and engine == "bing":
        hits = _parse_brave(page)
    return hits


def search(query: str, limit: int = 10, log_fn=None) -> list[dict]:
    """Web search (Brave → Bing → Bing RSS). Returns [] when nothing works."""
    log = log_fn
    if log is None:
        from scripts.cli.progress import log as progress_log
        log = progress_log
    log(f"[-->] buscando: {query!r}")
    for name, template in ENGINES:
        url = template.format(q=urllib.parse.quote_plus(query))
        log(f"[-->] engine: {name}")
        try:
            page = _raw_get(url).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                log(f"[WARN] {name} 429 (rate limit) — tentando o próximo motor")
            else:
                log(f"[WARN] {name} falhou: HTTP {exc.code}")
            continue
        except (urllib.error.URLError, OSError) as exc:
            log(f"[WARN] {name} falhou: {type(exc).__name__}: {exc}")
            continue
        hits = _parse_search_page(page, name)
        if not hits:
            log(f"[WARN] {name}: nenhum resultado aproveitável")
            continue
        log(f"[-->] {name}: {len(hits)} links, exibindo {min(limit, len(hits))}")
        return [
            {"title": title, "url": url, "snippet": snippet, "engine": name}
            for title, url, snippet in hits[:limit]
        ]
    return []


def format_search(results: list[dict]) -> str:
    """Render search hits in the historical CLI format."""
    lines = []
    for index, hit in enumerate(results, 1):
        lines.append(f"[{index}] {hit['title']}")
        lines.append(f"    {hit['url']}")
        if hit.get("snippet"):
            lines.append(f"    {hit['snippet']}")
        lines.append("")
    engine = results[0].get("engine", "?") if results else "?"
    lines.append(f"[ OK] {len(results)} resultados via {engine}")
    return "\n".join(lines)


# ------------------------------------------------------------------ fandom ----

def fandom_url(page: str) -> str:
    return FANDOM_WIKI + urllib.parse.quote(page.replace(" ", "_"), safe="/()':,.-_")


def fandom_search(query: str, limit: int = 10) -> list[dict]:
    """Query the dc.fandom.com search API. Returns [{title, snippet, url}]."""
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srnamespace": "0",
        "srlimit": str(max(1, min(int(limit), 50))),
        "format": "json",
    }
    url = f"{FANDOM_API}?{urllib.parse.urlencode(params)}"
    try:
        data = json.loads(_raw_get(url, timeout=25).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    hits = []
    for item in (data.get("query") or {}).get("search") or []:
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        snippet = html_to_text(str(item.get("snippet") or ""))
        hits.append({"title": title, "snippet": snippet, "url": fandom_url(title)})
    return hits


def main(argv: list[str]) -> int:
    log = get_logger()
    if argv and argv[0] == "search":
        args = argv[1:]
        limit = 10
        query_parts = []
        index = 0
        while index < len(args):
            if args[index] == "-n" and index + 1 < len(args):
                try:
                    limit = int(args[index + 1])
                except ValueError:
                    limit = 10
                index += 2
            else:
                query_parts.append(args[index])
                index += 1
        query = " ".join(query_parts).strip()
        if not query:
            print('Usage: web.py search [-n N] "<query>"', file=sys.stderr)
            return 1
        log.step(f"web.py search: {query!r}", console=False)
        results = search(query, limit, log_fn=log.step)
        if not results:
            log.error(f"no results for {query!r}", console=False)
            print("[ERROR] nenhum motor retornou resultados", file=sys.stderr)
            return 2
        print(format_search(results))
        log.ok(f"search finished: {len(results)} result(s)", console=False)
        return 0

    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print("Usage: web.py <url> [--max-bytes N] [--raw]", file=sys.stderr)
        return 1
    url = args[0]
    raw = "--raw" in argv
    max_bytes = DEFAULT_MAX_BYTES
    if "--max-bytes" in argv:
        try:
            max_bytes = int(argv[argv.index("--max-bytes") + 1])
        except (IndexError, ValueError):
            pass
    log.step(f"web.py start: url={url} raw={raw} max_bytes={max_bytes}", console=False)
    try:
        body = fetch(url, max_bytes=max_bytes)
        text = body if raw else html_to_text(body)
        log.ok(f"web.py done: {len(text)} char(s) output", console=False)
        print(text)
        return 0
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        log.error(f"{url}: {exc}", console=False)
        print(f"[ERROR] {url}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
