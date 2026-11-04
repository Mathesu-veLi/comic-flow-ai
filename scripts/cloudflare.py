"""
cloudflare.py — Cloudflare Turnstile resolver for dc-comics-ai.

Modeled on ps4-games-downloader/turnstile_solver.py (Patchright + headed Chrome
inside a virtual display): plain HTTP gets a "Just a moment…" / "Um momento…"
challenge, so this module opens a real (headed) Chromium, lets the page's own
Turnstile widget validate, and — if it does not solve itself — clicks the box
with a real mouse movement (the iframe is cross-origin; clicking its DOM is not
possible). It then returns the solved HTML.

Key rules (learned from the ps4 project):
- headed, never headless: headless/automation signals are what Turnstile uses
  to refuse; a real window under Xvfb is invisible but indistinguishable.
- no extra Chromium args, no fixed viewport, no custom User-Agent: each is an
  automation signal. Persistent profile (`cf_clearance`) is reused.
- Xvfb started with `-displayfd 1` (free display) and `-nolisten tcp`; DISPLAY,
  XDG_SESSION_TYPE=x11 and no WAYLAND_DISPLAY for the browser process.
- waits ~4s passively, then clicks the box every ~6s (max 6 clicks) with mouse
  movement + click at the iframe's coordinates; checks the hidden
  cf-turnstile-response token before clicking.
- non-deterministic: sometimes it solves in ~15s, sometimes never. Callers
  should retry with a fresh instance on failure.

Usage:
    from scripts.cloudflare import CloudflareBrowser
    browser = CloudflareBrowser()
    try:
        r = browser.get("https://www.guiadosquadrinhos.com/")
        if r.ok: html = r.html
    finally:
        browser.close()
"""

from __future__ import annotations

import logging
import os
import random
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

log = logging.getLogger("dc-comics-ai.cloudflare")

# Titles / strings that indicate we are still on the challenge screen.
CHALLENGE_TITLES = (
    "just a moment…",
    "just a moment...",
    "um momento…",
    "um momento...",
    "attention required! | cloudflare",
    "ddos-guard",
    "restricted",
)
CHALLENGE_SELECTORS = (
    "#cf-challenge-running",
    ".ray_id",
    ".attack-box",
    "#cf-please-wait",
    "#challenge-spinner",
    "#trk_jschal_js",
    "#turnstile-wrapper",
    ".lds-ring",
    "#challenge-stage",
)
CHALLENGE_BODY_HINTS = (
    "verificando",
    "verificação de segurança",
    "checking your browser",
    "cloudflare",
)
IFRAME_SELECTOR = "iframe[src*='challenges.cloudflare.com']"
TOKEN_READY_JS = """
() => Array.from(document.querySelectorAll('[name="cf-turnstile-response"]'))
    .some(input => input.value)
"""

DEFAULT_TIMEOUT_SEC = 60
DEFAULT_MAX_ATTEMPTS = 6
AUTO_SOLVE_GRACE = 4.0     # non-interactive widget usually resolves itself
CLICK_INTERVAL = 6.0
POLL_INTERVAL = 1.0

DEFAULT_PROFILE_DIR = ".data/cache/cf-profile"


@dataclass
class GetResult:
    ok: bool = False
    html: str = ""
    url: str = ""
    title: str = ""
    cookies: list = field(default_factory=list)
    error: str = ""
    challenge_solved: bool = False


class _VirtualDisplay:
    """Start Xvfb on a free display; nothing appears on the user's screen."""

    def __init__(self):
        self._process: Optional[subprocess.Popen] = None
        self.name: Optional[str] = None

    def start(self) -> Optional[str]:
        if not sys.platform.startswith("linux") or not shutil.which("Xvfb"):
            return None
        self._process = subprocess.Popen(
            ["Xvfb", "-displayfd", "1", "-screen", "0", "1366x768x24", "-nolisten", "tcp"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        try:
            line = self._process.stdout.readline() if self._process.stdout else b""
        except Exception:
            line = b""
        number = line.decode(errors="replace").strip()
        if not number.isdigit():
            self.stop()
            return None
        self.name = f":{number}"
        return self.name

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is None or process.returncode is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except Exception:
            process.kill()


class CloudflareBrowser:
    """Long-lived headed browser (persistent profile) that solves Turnstile."""

    def __init__(
        self,
        headless: bool = False,
        user_data_dir: Optional[str] = None,
        timeout_sec: int = DEFAULT_TIMEOUT_SEC,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        virtual_display: bool = True,
        locale: str = "pt-BR",
        executable_path: Optional[str] = None,
    ):
        self.headless = headless
        self.user_data_dir = Path(user_data_dir) if user_data_dir else Path(DEFAULT_PROFILE_DIR)
        self.timeout_sec = timeout_sec
        self.max_attempts = max_attempts
        self.virtual_display = virtual_display
        self.locale = locale
        self.executable_path = executable_path or "/usr/sbin/chromium"
        self._playwright = None
        self._browser = None
        self._display: Optional[_VirtualDisplay] = None
        self._current_page = None
        self._current_context = None

    # ------------------------------------------------------------------ start

    @property
    def page(self):
        """Expose the underlying Patchright page for site-specific scripts."""
        return self._current_page

    def ensure_started(self) -> None:
        """Start Playwright + persistent browser (reused across get() calls)."""
        if self._playwright is not None:
            return
        from patchright.sync_api import sync_playwright  # imported lazily

        # Run headed under a virtual display when we are on Linux and asked to:
        # nothing appears on screen, but the browser has a real window/fingerprint.
        display_name = None
        if self.virtual_display and not self.headless and sys.platform.startswith("linux"):
            self._display = _VirtualDisplay()
            display_name = self._display.start()
            if display_name is None:
                log.warning("Xvfb not found: browser may open a visible window")

        env = dict(os.environ)
        if display_name:
            env["DISPLAY"] = display_name
            env["XDG_SESSION_TYPE"] = "x11"
            env.pop("WAYLAND_DISPLAY", None)

        self._playwright = sync_playwright().start()
        # No extra args, no fixed viewport, no custom UA: each is an automation
        # signal Turnstile looks for. The persistent profile keeps cf_clearance.
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        options = {
            "user_data_dir": str(self.user_data_dir),
            "headless": self.headless,
            "no_viewport": True,
            "env": env,
        }
        if self.executable_path and Path(self.executable_path).exists():
            options["executable_path"] = self.executable_path

        last_error = None
        for channel in ("chromium", None):
            try:
                self._browser = self._playwright.chromium.launch_persistent_context(
                    channel=channel, **options
                )
                break
            except Exception as exc:
                last_error = exc
                log.warning("Could not open browser (channel=%s): %s",
                            channel or "patchright-chromium", exc)
        else:
            self._playwright.stop()
            self._playwright = None
            raise RuntimeError(
                "Could not open browser. Run: patchright install chrome "
                f"(or patchright install chromium). Last error: {last_error}"
            )

    def _new_page(self):
        # Always open a fresh tab: a persistent context may have a stale page
        # left on the challenge screen from a previous get().
        self._current_page = self._browser.new_page()
        self._current_context = self._browser
        return self._current_page

    def new_page(self):
        """Start the browser if needed and return a fresh page."""
        self.ensure_started()
        return self._new_page()

    def _close_page(self, page) -> None:
        try:
            page.close()
        except Exception:
            pass
        try:
            if not self.user_data_dir.exists():
                pass
        except Exception:
            pass

    # ----------------------------------------------------------------- challenge

    def _is_challenge(self, page) -> tuple[bool, str]:
        """Return (is_challenge, reason) for the given page."""
        try:
            title = (page.title() or "").strip().lower()
            if any(t in title for t in CHALLENGE_TITLES):
                return True, "title:" + title
            for sel in CHALLENGE_SELECTORS:
                if page.locator(sel).count() > 0:
                    return True, "sel:" + sel
            body = (page.inner_text("body") or "").lower()
            if any(h in body for h in CHALLENGE_BODY_HINTS) and len(body.strip()) < 400:
                return True, "body"
        except Exception as exc:  # page may have closed mid-poll
            return False, "err:" + type(exc).__name__
        return False, ""

    def _token_ready(self, page) -> bool:
        try:
            return bool(page.evaluate(TOKEN_READY_JS))
        except Exception:
            return False

    def _click_turnstile(self, page) -> bool:
        """Click the Turnstile box with real mouse movement (cross-origin iframe)."""
        try:
            frame = page.query_selector(IFRAME_SELECTOR)
            if frame is None:
                return False
            try:
                frame.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
            box = frame.bounding_box()
            if not box or box["width"] < 20 or box["height"] < 20:
                return False
            # box is near the left edge of the widget
            x = box["x"] + min(30.0, box["width"] / 4) + random.uniform(-3, 3)
            y = box["y"] + box["height"] / 2 + random.uniform(-3, 3)
            page.mouse.move(x - random.uniform(80, 160),
                            y + random.uniform(-60, 60),
                            steps=random.randint(6, 10))
            page.mouse.move(x, y, steps=random.randint(10, 18))
            time.sleep(random.uniform(0.15, 0.4))
            page.mouse.click(x, y)
            log.info("clicked Turnstile box at (%.0f, %.0f)", x, y)
            return True
        except Exception as exc:
            log.debug("Turnstile click failed: %s", exc)
            return False

    def wait_solved(self, page) -> tuple[bool, str]:
        """Public wait: resolve any challenge on `page` (with mouse clicks)."""
        return self._wait_solved(page)

    def _wait_solved(self, page) -> tuple[bool, str]:
        """Poll until the challenge disappears or timeout; click the box late."""
        t0 = time.time()
        last_reason = ""
        next_click = t0 + AUTO_SOLVE_GRACE
        clicks = 0
        while time.time() - t0 < self.timeout_sec:
            is_ch, reason = self._is_challenge(page)
            if not is_ch:
                return True, reason
            last_reason = reason
            if clicks < self.max_attempts and time.time() >= next_click and not self._token_ready(page):
                if self._click_turnstile(page):
                    clicks += 1
                    log.info("clicked Turnstile box (%d/%d)", clicks, self.max_attempts)
                next_click = time.time() + CLICK_INTERVAL
            time.sleep(POLL_INTERVAL)
        return False, last_reason

    # ------------------------------------------------------------------ get

    def get(self, url: str) -> GetResult:
        """Fetch `url`, solving any Cloudflare challenge, return GetResult."""
        result = GetResult(url=url)
        page = None
        try:
            self.ensure_started()
            page = self._new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_sec * 1000)
            solved, reason = self._wait_solved(page)
            result.challenge_solved = solved
            if not solved:
                result.error = (
                    f"Cloudflare challenge not solved ({reason}) after "
                    f"{self.timeout_sec}s"
                )
                return result
            result.html = page.content() or ""
            result.url = page.url
            result.title = page.title() or ""
            try:
                result.cookies = self._browser.cookies()
            except Exception:
                result.cookies = []
            result.ok = bool(result.html)
            if not result.ok:
                result.error = "empty page after solving challenge"
        except Exception as exc:  # noqa: BLE001
            result.error = f"get failed: {exc}"
            log.exception(result.error)
        finally:
            if page is not None:
                self._close_page(page)
        return result

    def close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright is not None:
                self._playwright.stop()
        except Exception:
            pass
        if self._display is not None:
            self._display.stop()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()


def quick_get(url: str, **kwargs) -> GetResult:
    """Convenience one-shot: get `url` and close the browser."""
    with CloudflareBrowser(**kwargs) as browser:
        return browser.get(url)
