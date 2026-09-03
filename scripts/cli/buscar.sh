#!/usr/bin/env bash
# buscar.sh — Web search for the research phase (no subagents, no ad-hoc curl).
#
# Prints title / URL / snippet for each hit so a research question can be
# answered from the terminal. Logs every phase (fetch, parse, emit) because a
# silent script gets killed by the shell timeout — see "Logging" in README.md.
#
# Usage:
#   ./scripts/cli/buscar.sh "consulta com aspas"
#   ./scripts/cli/buscar.sh -n 15 "consulta"
#
# Engines (tried in order until one returns results):
#   google, brave, startpage
#
# Exit: 0 results found, 2 no results, 1 error.

set -euo pipefail
export PYTHONUNBUFFERED=1

QUERY=""
MAX=10
while [ $# -gt 0 ]; do
    case "$1" in
        -n) MAX="${2:-10}"; shift 2 ;;
        -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) echo "Usage: $0 [-n N] \"consulta\"" >&2; exit 1 ;;
        *) QUERY="$1"; shift ;;
    esac
done
if [ -z "$QUERY" ]; then
    echo "Usage: $0 [-n N] \"consulta\"" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$QUERY" "$MAX" << 'PYEOF'
import gzip
import html as htmlmod
import io
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import os
sys.path.insert(0, os.getcwd())

from scripts.cli.progress import log

QUERY = sys.argv[1]
MAX = int(sys.argv[2])

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

ENGINES = [
    ("brave",    "https://search.brave.com/search?q={q}"),
    ("bing",     "https://www.bing.com/search?setlang=pt-br&count=30&q={q}"),
    ("bing-rss", "https://www.bing.com/search?format=rss&setlang=pt-br&q={q}"),
]

SKIP_DOMAINS = ("google.", "gstatic.", "youtube.com", "startpage.com",
                "brave.com", "w3.org", "schema.org", "mojeek.com",
                "seznam.cz", "marginalia.nu", "doubleclick.",
                "googlesyndication.", "bing.com", "microsoft.com")


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip",
    })
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
    return raw.decode("utf-8", "replace")


def clean(fragment):
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = htmlmod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def unwrap(url):
    """Bing wraps results in /ck/a?...&u=a1<base64url> — decode the target."""
    if "/ck/a" not in url:
        return url
    m = re.search(r"[?&]u=([^&]+)", url)
    if not m:
        return url
    payload = m.group(1)
    if payload.startswith("a1"):
        payload = payload[2:]
    payload += "=" * (-len(payload) % 4)
    try:
        import base64
        return base64.urlsafe_b64decode(payload).decode("utf-8", "replace")
    except Exception:
        return url


def parse_bing(page):
    hits = []
    for block in re.finditer(r"<li class=\"b_algo\".*?</li>", page, flags=re.S):
        b = block.group(0)
        a = re.search(r"<h2[^>]*><a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
                      b, flags=re.S)
        if not a:
            continue
        url = unwrap(htmlmod.unescape(a.group(1)))
        title = clean(a.group(2))[:180]
        body = re.split(r"</h2>", b, maxsplit=1)
        snippet = clean(body[1])[:350] if len(body) > 1 else ""
        if title and not any(d in url for d in SKIP_DOMAINS):
            hits.append((title, url, snippet))
    return hits


def parse_brave(page):
    hits, seen = [], set()
    for m in re.finditer(r"<a\b[^>]*href=[\"'](https?://[^\"']+)[\"'][^>]*>(.*?)</a>",
                         page, flags=re.S | re.I):
        url = htmlmod.unescape(m.group(1))
        if any(d in url for d in SKIP_DOMAINS):
            continue
        title = clean(m.group(2))[:180]
        if not title or len(title) < 4 or url in seen:
            continue
        seen.add(url)
        snippet = clean(page[m.end():m.end() + 900])[:350]
        hits.append((title, url, snippet))
    return hits


def parse_rss(page):
    hits = []
    for item in re.finditer(r"<item>(.*?)</item>", page, flags=re.S):
        b = item.group(1)
        t = re.search(r"<title>(.*?)</title>", b, flags=re.S)
        l = re.search(r"<link>(.*?)</link>", b, flags=re.S)
        d = re.search(r"<description>(.*?)</description>", b, flags=re.S)
        if not (t and l):
            continue
        url = clean(l.group(1))
        if any(d_ in url for d_ in SKIP_DOMAINS):
            continue
        hits.append((clean(t.group(1))[:180], url,
                     clean(d.group(1))[:350] if d else ""))
    return hits


def parse(page, engine):
    page = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", page, flags=re.S | re.I)
    if engine == "bing":
        hits = parse_bing(page)
    elif engine == "brave":
        hits = parse_brave(page)
    else:
        hits = parse_rss(page)
    if not hits and engine == "bing":      # markup changed → generic anchors
        hits = parse_brave(page)
    return hits


import time
log(f"[-->] buscando: {QUERY!r}")
for name, tpl in ENGINES:
    url = tpl.format(q=urllib.parse.quote_plus(QUERY))
    log(f"[-->] engine: {name}")
    page = None
    for attempt in (1, 2, 3):
        try:
            page = fetch(url)
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                wait = 20 * attempt
                log(f"[AVISO] {name} 429 (rate limit), aguardando {wait}s "
                    f"(tentativa {attempt}/3)…")
                time.sleep(wait)
                continue
            log(f"[AVISO] {name} falhou: HTTP {e.code}")
            break
        except (urllib.error.URLError, OSError) as e:
            log(f"[AVISO] {name} falhou: {type(e).__name__}: {e}")
            break
    if page is None:
        time.sleep(5)
        continue
    hits = parse(page, name)
    if hits:
        log(f"[-->] {name}: {len(hits)} links, exibindo {min(MAX, len(hits))}")
        print(flush=True)
        for i, (title, link, snippet) in enumerate(hits[:MAX], 1):
            print(f"[{i}] {title}", flush=True)
            print(f"    {link}", flush=True)
            if snippet:
                print(f"    {snippet}", flush=True)
            print(flush=True)
        print(f"[ OK] {min(MAX, len(hits))} resultados via {name}", flush=True)
        sys.exit(0)
    log(f"[AVISO] {name}: nenhum resultado aproveitável")
    time.sleep(2)

print("[ERRO] nenhum motor retornou resultados", file=sys.stderr, flush=True)
sys.exit(2)
PYEOF
