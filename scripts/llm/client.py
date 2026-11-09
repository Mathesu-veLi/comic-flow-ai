"""
client.py — minimal OpenAI-compatible chat client (stdlib only).

The pipeline scripts used to reach the model through OpenCode's own tools; this
module is the replacement: one `chat()` call against any OpenAI-compatible
endpoint (Kilo Gateway by default, see `.env.example`).

Usage:
    from scripts.llm.client import chat, content_of, extract_json

    resp = chat([{"role": "system", "content": "…"},
                 {"role": "user", "content": "…"}])
    text = content_of(resp)

    resp = chat(messages, tools=[{…function schema…}])   # input of a tool loop
    calls = tool_calls_of(resp)

Behaviour:
  * retries 429/5xx and network errors with exponential backoff (LLM_MAX_RETRIES);
  * raises LLMError with the provider body on anything else (400, 401, …);
  * never prints — the callers own their output format.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.llm import settings as settings_mod  # noqa: E402
from scripts.logger import get_logger as _get_logger  # noqa: E402

RETRYABLE = {429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """The provider rejected or failed the request after all retries."""

    def __init__(self, message: str, status: int | None = None, body: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body


def _post(payload: dict, timeout: int, cfg=None, api_key: str | None = None) -> dict:
    cfg = cfg or settings_mod.settings()
    key = cfg.api_key if api_key is None else api_key
    if not key:
        raise LLMError(
            "LLM_API_KEY is empty — copy .env.example to .env and fill it in "
            "(LLM_API_KEY_1, LLM_API_KEY_2, … or LLM_API_KEY; numbered "
            "LLM_VISION_API_KEY_N for vision)."
        )
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        cfg.base_url + "/chat/completions",
        data=body,
        headers=cfg._auth_headers(key, cfg.auth_header),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


# A rejected/revoked key or a key at its quota/rate limit: rotate immediately.
ROTATE_ON = {401, 402, 403}


def _complete(cfg, payload: dict, timeout: int | None = None) -> dict:
    keys = list(cfg.api_keys) or ([cfg.api_key] if cfg.api_key else [])
    if not keys:
        _post(payload, timeout or cfg.timeout, cfg)  # raises the empty-key error
    attempts = max(1, cfg.retries)
    last: LLMError | None = None
    clog = _get_logger("llm_client")
    clog.step(f"LLM request model={payload.get('model')} messages={len(payload.get('messages') or [])}",
              console=False)
    for index, key in enumerate(keys):
        has_next = index < len(keys) - 1
        for attempt in range(attempts):
            try:
                resp = _post(payload, timeout or cfg.timeout, cfg, api_key=key)
                clog.ok(f"LLM response ok (key #{index + 1}, attempt {attempt + 1})",
                        console=False)
                return resp
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:500]
                last = LLMError(f"HTTP {exc.code}: {detail}", exc.code, detail)
                clog.warn(f"LLM HTTP {exc.code} (key #{index + 1}, attempt {attempt + 1})",
                          console=False)
                if exc.code in ROTATE_ON or (exc.code == 429 and has_next):
                    break
                if exc.code in RETRYABLE and attempt < attempts - 1:
                    _sleep(attempt, exc.headers.get("Retry-After"))
                    continue
                if exc.code in RETRYABLE:
                    break
                raise last from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last = LLMError(f"network error: {exc}")
                clog.warn(f"LLM network error (key #{index + 1}, attempt {attempt + 1}): {exc}",
                          console=False)
                if attempt < attempts - 1:
                    _sleep(attempt, None)
                    continue
                break
    clog.error(f"LLM request failed: {last}", console=False)
    raise last or LLMError(f"exhausted retries: {last}")


def chat(
    messages: list,
    model: str | None = None,
    tools: list | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
    timeout: int | None = None,
    extra: dict | None = None,
) -> dict:
    """One chat completion. Returns the parsed provider response."""
    cfg = settings_mod.settings()
    payload: dict = {
        "model": model or cfg.model,
        "messages": messages,
        "max_tokens": max_tokens or cfg.max_tokens,
    }
    if tools:
        payload["tools"] = tools
    if temperature is not None:
        payload["temperature"] = temperature
    if extra:
        payload.update(extra)

    return _complete(cfg, payload, timeout)


def _sleep(attempt: int, retry_after: str | None) -> None:
    if retry_after:
        try:
            time.sleep(min(float(retry_after), 60.0))
            return
        except ValueError:
            pass
    time.sleep(min(2 ** attempt + random.uniform(0, 1), 30.0))


# ---------------------------------------------------------------- helpers ----

def first_choice(resp: dict) -> dict:
    choices = resp.get("choices") or [{}]
    return choices[0]


def message_of(resp: dict) -> dict:
    return first_choice(resp).get("message") or {}


def content_of(resp: dict) -> str:
    """The assistant text (reasoning-only turns come back as '')."""
    content = message_of(resp).get("content")
    return content or ""


def tool_calls_of(resp: dict) -> list:
    return message_of(resp).get("tool_calls") or []


def finish_reason(resp: dict) -> str:
    return first_choice(resp).get("finish_reason") or ""


def extract_json(text: str):
    """The first JSON object/array in `text`, tolerating fences and prose.

    Raises ValueError when nothing parseable is found — callers decide whether
    to retry the model or to fail the item.
    """
    if not text:
        raise ValueError("empty response")
    candidates = []
    fenced = re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    candidates.extend(fenced)
    candidates.append(text)
    for chunk in candidates:
        start = min(
            [i for i in (chunk.find("{"), chunk.find("[")) if i >= 0], default=-1
        )
        if start < 0:
            continue
        decoder = json.JSONDecoder()
        try:
            obj, _ = decoder.raw_decode(chunk[start:])
            return obj
        except ValueError:
            continue
    # last resort: balanced braces scan
    for opener, closer in (("{", "}"), ("[", "]")):
        first, last = text.find(opener), text.rfind(closer)
        if 0 <= first < last:
            try:
                return json.loads(text[first:last + 1])
            except ValueError:
                continue
    raise ValueError(f"no JSON found in response: {text[:200]!r}")


def image_part(path: str, media_type: str = "image/jpeg") -> dict:
    """A content part carrying a local image as a data URL (for vision calls)."""
    import base64

    with open(path, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode("ascii")
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{media_type};base64,{b64}"},
    }


def vision(
    prompt: str,
    images: list[str],
    model: str | None = None,
    max_tokens: int | None = None,
) -> str:
    """One vision call: `prompt` plus local image paths. Returns the text."""
    cfg = settings_mod.settings()
    vcfg = cfg.vision_settings()
    _get_logger("llm_client").step(
        f"vision request model={model or cfg.vision_model} images={len(images)}",
        console=False)
    content: list = [{"type": "text", "text": prompt}]
    for path in images:
        media = "image/png" if path.lower().endswith(".png") else "image/jpeg"
        content.append(image_part(path, media))
    payload = {
        "model": model or cfg.vision_model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens or vcfg.max_tokens,
    }
    resp = _complete(vcfg, payload)
    return content_of(resp)
