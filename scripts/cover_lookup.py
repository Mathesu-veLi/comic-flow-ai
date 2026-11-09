"""
cover_lookup.py — Reverse cover image search for dc-comics-ai.

Usage:
    python3 scripts/cover_lookup.py <cover_image_path> [--scan-group]

Stdout: JSON object with keys:
    source_used    — "serpapi" | "stealth" | "ocr" | "none"
    source_urls    — list of relevant URLs (filtered to allowed domains)
    raw_ocr        — text extracted from image or null
    confidence     — "high" | "low" | "none"
    scan_group_logo — bool

The --scan-group flag signals that Mimo already detected a scan group logo.
In that case, publisher must NOT be inferred from the cover.

Fallback hierarchy:
    1. SerpApi Google Lens (requires SERPAPI_KEY in config.py)
    2. google-lens-scraper Stealth (Patchright headless)
    3. google-lens-scraper OCR (fast, no browser)
    4. Graceful degradation (source_used: "none")
"""

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from scripts.logger import get_logger  # noqa: E402


ALLOWED_DOMAINS = {
    "dc.fandom.com",
    "guiadosquadrinhos.com",
    "dc.com",
    "amazon.com.br",
    "panini.com.br",
    "wikipedia.org",
    "comicbookherald.com",
}

DARKSEID_OCR_MARKERS = [
    "darkseid club", "darkseid-club", "hqsonline", "darkseid",
]
DARKSEID_URL_MARKERS = [
    "darkseid-club", "darkseidclub", "darkseid.club", "hqsonline",
]



def _is_allowed_url(url: str) -> bool:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
        host = host.removeprefix("www.")
        return any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)
    except Exception:
        return False


def _filter_urls(urls: list[str]) -> list[str]:
    return [u for u in urls if _is_allowed_url(u)]


def _detect_scan_group_in_urls(urls: list[str]) -> bool:
    for url in urls:
        url_lower = url.lower()
        if any(m in url_lower for m in DARKSEID_URL_MARKERS):
            return True
    return False


def _detect_scan_group_in_ocr(text: str) -> bool:
    if not text:
        return False
    text_lower = text.lower()
    return any(m in text_lower for m in DARKSEID_OCR_MARKERS)



def _upload_to_catbox(image_path: str) -> str | None:
    """Upload image to catbox.moe and return the public URL, or None on failure."""
    try:
        with open(image_path, "rb") as f:
            image_data = f.read()

        filename = os.path.basename(image_path)
        boundary = b"----WebKitFormBoundary7MA4YWxkTrZu0gW"

        body = (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="reqtype"\r\n\r\nfileupload\r\n'
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="userhash"\r\n\r\n\r\n'
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="fileToUpload"; filename="'
            + filename.encode() + b'"\r\n'
            b"Content-Type: image/jpeg\r\n\r\n"
            + image_data + b"\r\n"
            b"--" + boundary + b"--\r\n"
        )

        req = urllib.request.Request(
            "https://catbox.moe/user/api.php",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary.decode()}"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            url = resp.read().decode().strip()
            if url.startswith("https://"):
                return url
            print(f"cover_lookup: catbox upload rejected: {url}", file=sys.stderr)
    except Exception as exc:
        print(f"cover_lookup: catbox upload failed: {exc}", file=sys.stderr)
    return None



def _try_serpapi(image_path: str, scan_group: bool) -> dict | None:
    if not getattr(config, "SERPAPI_KEY", ""):
        return None

    try:
        public_url = _upload_to_catbox(image_path)
        if not public_url:
            return None

        params = urllib.parse.urlencode({
            "engine": "google_lens",
            "url": public_url,
            "api_key": config.SERPAPI_KEY,
        })
        req = urllib.request.Request(
            f"https://serpapi.com/search?{params}",
            headers={"User-Agent": "dc-comics-ai/1.0"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())

        if data.get("error"):
            print(f"cover_lookup: serpapi error: {data['error']}", file=sys.stderr)
            return None

        visual_matches = data.get("visual_matches", [])
        raw_urls = [m.get("link", "") for m in visual_matches if m.get("link")]
        filtered_urls = _filter_urls(raw_urls)

        text_results = data.get("text_results", [])
        raw_ocr = " ".join(r.get("text", "") for r in text_results).strip() or None

        detected = scan_group or _detect_scan_group_in_ocr(raw_ocr or "") or _detect_scan_group_in_urls(raw_urls)
        confidence = _assess_confidence(filtered_urls, raw_ocr)

        return {
            "source_used": "serpapi",
            "source_urls": filtered_urls,
            "raw_ocr": raw_ocr,
            "confidence": confidence,
            "scan_group_logo": detected,
        }
    except Exception as exc:
        print(f"cover_lookup: serpapi failed: {exc}", file=sys.stderr)
        return None



def _try_stealth(image_path: str, scan_group: bool) -> dict | None:
    try:
        result = _run_google_lens_scraper(image_path, mode="stealth")
        if result is None:
            return None

        raw_urls = result.get("urls", [])
        filtered_urls = _filter_urls(raw_urls)
        raw_ocr = result.get("ocr") or None

        detected = scan_group or _detect_scan_group_in_ocr(raw_ocr or "") or _detect_scan_group_in_urls(raw_urls)
        confidence = _assess_confidence(filtered_urls, raw_ocr)

        return {
            "source_used": "stealth",
            "source_urls": filtered_urls,
            "raw_ocr": raw_ocr,
            "confidence": confidence,
            "scan_group_logo": detected,
        }
    except Exception:
        return None



def _try_ocr(image_path: str, scan_group: bool) -> dict | None:
    try:
        result = _run_google_lens_scraper(image_path, mode="ocr")
        if result is None:
            return None

        raw_ocr = result.get("ocr") or None
        detected = scan_group or _detect_scan_group_in_ocr(raw_ocr or "")

        return {
            "source_used": "ocr",
            "source_urls": [],
            "raw_ocr": raw_ocr,
            "confidence": "low" if raw_ocr else "none",
            "scan_group_logo": detected,
        }
    except Exception:
        return None


def _run_google_lens_scraper(image_path: str, mode: str) -> dict | None:
    """
    Run google-lens-scraper CLI and return parsed output.
    Expected output: JSON with keys "urls" and/or "ocr".
    """
    import subprocess
    cmd = ["google-lens-scraper", f"--mode={mode}", image_path]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            return None
        return json.loads(result.stdout.strip())
    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        return None



def _assess_confidence(urls: list[str], ocr: str | None) -> str:
    if urls:
        return "high"
    if ocr:
        return "low"
    return "none"



def preflight() -> dict:
    """
    Check which lookup strategies are available without running them.

    Returns a dict with keys:
        serpapi  — True if SERPAPI_KEY is configured
        scraper  — True if google-lens-scraper CLI is on PATH
        any      — True if at least one strategy is available

    Call this once at the start of a batch. If `any` is False,
    skip cover_lookup entirely for all files — every call would
    return source_used: "none" and waste tokens on fallback attempts.
    """
    import shutil

    has_serpapi = bool(getattr(config, "SERPAPI_KEY", ""))
    has_scraper = shutil.which("google-lens-scraper") is not None

    return {
        "serpapi": has_serpapi,
        "scraper": has_scraper,
        "any": has_serpapi or has_scraper,
    }


def lookup(image_path: str, scan_group: bool = False) -> dict:
    """
    Run the fallback chain and return the best result available.
    Never raises — always returns a dict with all required keys.

    Before calling this in a batch loop, run preflight() once.
    If preflight()["any"] is False, skip this call entirely.
    """
    log = get_logger()
    log.step(f"cover_lookup start: image={os.path.basename(image_path)} "
             f"scan_group={scan_group}", console=False)
    for name, strategy in (("serpapi", _try_serpapi), ("stealth", _try_stealth),
                           ("ocr", _try_ocr)):
        log.step(f"trying strategy: {name}", console=False)
        result = strategy(image_path, scan_group)
        if result is not None:
            log.ok(f"strategy {name} succeeded (confidence={result.get('confidence')})",
                   console=False)
            return result
        log.note(f"strategy {name} unavailable/failed")

    log.warn("all cover lookup strategies failed; returning none", console=False)
    return {
        "source_used": "none",
        "source_urls": [],
        "raw_ocr": None,
        "confidence": "none",
        "scan_group_logo": scan_group,
    }



def main():
    argv = sys.argv[1:]
    known_first = {"preflight", "lookup", "-h", "--help"}
    if argv and argv[0] not in known_first and not argv[0].startswith("-"):
        argv = ["lookup"] + argv

    parser = argparse.ArgumentParser(description="Reverse cover image search.")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("preflight", help="Check which strategies are available (no image needed).")

    lookup_parser = subparsers.add_parser("lookup", help="Run reverse image search.")
    lookup_parser.add_argument("image", help="Path to the cover image")
    lookup_parser.add_argument("--scan-group", action="store_true")

    args = parser.parse_args(argv)

    log = get_logger()
    log.step(f"cover_lookup command={args.command}", console=False)
    if args.command == "preflight":
        result = preflight()
        log.ok(f"preflight: any={result['any']} serpapi={result['serpapi']} "
               f"scraper={result['scraper']}", console=False)
        print(json.dumps(result, ensure_ascii=False))
        return

    image_path = getattr(args, "image", None)
    if not image_path:
        parser.print_help()
        sys.exit(1)

    if not os.path.exists(image_path):
        log.warn(f"cover image not found: {image_path}", console=False)
        print(json.dumps({"source_used": "none", "source_urls": [], "raw_ocr": None,
                          "confidence": "none", "scan_group_logo": False}))
        sys.exit(0)

    result = lookup(image_path, scan_group=args.scan_group)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
