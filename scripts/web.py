"""
web.py — fetch one URL and return readable text (the `webfetch` of the pipeline).

OpenCode used to provide `webfetch` to its agents; the scripts now do it
themselves. HTML is stripped to text with the same rules as `search.sh`
(scripts/styles removed, entities unescaped, whitespace collapsed), so the
model sees a plain, compact page.

Usage:
    python3 scripts/web.py <url> [--max-bytes 200000] [--raw]

Exit codes: 0 ok · 2 fetch failed (reason on stderr).
"""

from __future__ import annotations

import gzip
import html as htmlmod
import io
import re
import sys
import urllib.error
import urllib.request

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_MAX_BYTES = 400_000


def fetch(url: str, timeout: int = 25, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
    """GET `url` and decode the body as text (gzip-aware)."""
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
        raw = resp.read(max_bytes)
        if resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
            except OSError:
                pass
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


def main(argv: list[str]) -> int:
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
    try:
        body = fetch(url, max_bytes=max_bytes)
        print(body if raw else html_to_text(body))
        return 0
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        print(f"[ERROR] {url}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
