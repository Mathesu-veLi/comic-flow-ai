"""Tests for scripts/cloudflare.py challenge detection (no browser, no network)."""

import os
import sys

from scripts import cloudflare


class FakeLocator:
    def __init__(self, count=0):
        self._count = count

    def count(self):
        return self._count


class FakePage:
    def __init__(self, title="", selectors=None, body=""):
        self._title = title
        self._selectors = selectors or {}
        self._body = body

    def title(self):
        return self._title

    def locator(self, sel):
        return FakeLocator(self._selectors.get(sel, 0))

    def inner_text(self, _sel):
        return self._body


def test_is_challenge_true_by_title():
    page = FakePage(title="Um momento…")
    is_ch, reason = cloudflare.CloudflareBrowser._is_challenge(None, page)
    assert is_ch is True
    assert "title" in reason


def test_is_challenge_true_by_selector():
    page = FakePage(title="", selectors={"#cf-challenge-running": 1})
    is_ch, reason = cloudflare.CloudflareBrowser._is_challenge(None, page)
    assert is_ch is True


def test_is_challenge_false_on_normal_page():
    page = FakePage(title="Batman #1", body="Batman #1 - Panini")
    is_ch, _ = cloudflare.CloudflareBrowser._is_challenge(None, page)
    assert is_ch is False


def test_is_challenge_false_when_body_has_cloudflare_but_long():
    # a normal long page may mention Cloudflare but is not a challenge
    page = FakePage(title="Batman #1", body="Cloudflare " * 100)
    is_ch, _ = cloudflare.CloudflareBrowser._is_challenge(None, page)
    assert is_ch is False


def test_click_turnstile_returns_false_without_frames():
    page = FakePage(title="x")
    # no frames attribute -> should not raise
    page.frames = []
    assert cloudflare.CloudflareBrowser._click_turnstile(None, page) is False


def test_result_defaults():
    r = cloudflare.GetResult()
    assert r.ok is False
    assert r.html == ""
    assert r.cookies == []
