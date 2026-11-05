"""
settings.py — LLM settings, read from the environment (`.env` at the project root).

Why `.env` and not `config.py`: the gateway key is a secret, `config.py` is never
committed, and the two concerns (library paths vs. model credentials) belong to
different files. `config.py` stays untouched — a value there would still win if
the owner prefers to set `LLM_*` attributes in it.

Key fallback: numbered `LLM_API_KEY_1`, `_2`, … are tried in order and the
legacy `LLM_API_KEY` last; vision uses `LLM_VISION_API_KEY_N` with
`LLM_API_KEY_N` as the fallback for an empty slot.

Precedence: real environment variable > `.env` file > default below.

Stdout contract of `settings()`: a plain object; nothing is printed, so the
callers keep their own output format.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_PATH = os.path.join(ROOT, ".env")

DEFAULT_BASE_URL = "https://ai-gateway.kilo.ai/api/v1"
DEFAULT_AUTH_HEADER = "x-api-key"
DEFAULT_MODEL = "kilo-auto/free"
DEFAULT_VISION_MODEL = "nvidia/nemotron-3.5-super-vl:free"

_loaded = False


def load_env(path: str = ENV_PATH) -> None:
    """Parse a `KEY=VALUE` file into os.environ without overwriting real vars."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def get(name: str, default: str = "") -> str:
    load_env()
    return os.environ.get(name) or default


def _int(name: str, default: int) -> int:
    raw = get(name)
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _numbered(prefix: str) -> dict[int, str]:
    """`PREFIX_1`, `PREFIX_2`, … from the environment, keyed by number."""
    load_env()
    pattern = re.compile(rf"^{re.escape(prefix)}_(\d+)$")
    found: dict[int, str] = {}
    for name, value in os.environ.items():
        match = pattern.match(name)
        if match and value and value.strip():
            found[int(match.group(1))] = value.strip()
    return found


def _dedupe(values) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        value = (value or "").strip()
        if value and value not in seen:
            seen.add(value)
            out.append(value)
    return tuple(out)


def _provider_key(base_url: str) -> str:
    """Convenience env var for known hosted endpoints (empty when unknown)."""
    if "openrouter.ai" in base_url:
        return get("OPENROUTER_API_KEY")
    if "generativelanguage.googleapis.com" in base_url:
        return get("GOOGLE_GENERATIVE_AI_API_KEY")
    if "api.groq.com" in base_url:
        return get("GROQ_API_KEY")
    return ""


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str
    auth_header: str
    model: str
    vision_model: str
    timeout: int
    retries: int
    max_tokens: int
    vision_base_url: str = ""
    vision_api_key: str = ""
    vision_auth_header: str = ""
    api_keys: tuple[str, ...] = ()
    vision_api_keys: tuple[str, ...] = ()

    @staticmethod
    def _auth_headers(key: str, header: str) -> dict:
        # A real User-Agent is required: Groq's Cloudflare edge rejects
        # urllib's default "Python-urllib/x.y" with HTTP 403 (error 1010).
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "dc-comics-ai/1.0",
        }
        if header.lower() == "authorization":
            headers["Authorization"] = f"Bearer {key}"
        else:
            headers[header] = key
        return headers

    @property
    def auth_value(self) -> str:
        """The header value: `Bearer <key>` for `authorization`, raw key otherwise."""
        if self.auth_header.lower() == "authorization":
            return f"Bearer {self.api_key}"
        return self.api_key

    @property
    def headers(self) -> dict:
        return self._auth_headers(self.api_key, self.auth_header)

    @property
    def vision_headers(self) -> dict:
        return self._auth_headers(self.vision_api_key, self.vision_auth_header)

    def vision_settings(self) -> "Settings":
        """A copy pointing at the vision endpoint/key (falls back to the main one)."""
        keys = tuple(self.vision_api_keys) or self.api_keys
        return replace(
            self,
            base_url=self.vision_base_url or self.base_url,
            api_key=self.vision_api_key or self.api_key,
            auth_header=self.vision_auth_header or self.auth_header,
            api_keys=keys,
        )


def settings() -> Settings:
    base_url = get("LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    auth_header = get("LLM_AUTH_HEADER", DEFAULT_AUTH_HEADER)

    # Numbered keys rotate on 401/403/429/5xx: LLM_API_KEY_1, _2, … and the
    # legacy unnumbered LLM_API_KEY as the last fallback.
    text_numbered = _numbered("LLM_API_KEY")
    vision_numbered = _numbered("LLM_VISION_API_KEY")
    legacy_text = get("LLM_API_KEY")
    legacy_vision = get("LLM_VISION_API_KEY")

    api_keys = _dedupe(
        [text_numbered[i] for i in sorted(text_numbered)] + [legacy_text]
    )
    api_key = api_keys[0] if api_keys else ""

    # Optional separate endpoint for vision calls (e.g. OpenRouter free vision
    # models while text stays on the main gateway). Without these overrides it
    # falls back to LLM_BASE_URL / LLM_API_KEY / LLM_AUTH_HEADER.
    vision_base_url = (get("LLM_VISION_BASE_URL") or base_url).rstrip("/")

    # Per number, LLM_VISION_API_KEY_N wins; if it is empty, LLM_API_KEY_N is
    # used at that same position. Legacy/provider-specific keys come after.
    vision_keys: list[str] = []
    for index in sorted(set(vision_numbered) | set(text_numbered)):
        vision_keys.append(
            vision_numbered.get(index) or text_numbered.get(index, "")
        )
    vision_keys.extend([
        legacy_vision,
        _provider_key(vision_base_url),
        legacy_text,
    ])
    vision_api_keys = _dedupe(vision_keys)
    vision_api_key = vision_api_keys[0] if vision_api_keys else ""

    if get("LLM_VISION_AUTH_HEADER"):
        vision_auth_header = get("LLM_VISION_AUTH_HEADER")
    elif vision_base_url == base_url:
        vision_auth_header = auth_header
    elif ("openrouter.ai" in vision_base_url
          or "generativelanguage.googleapis.com" in vision_base_url
          or "api.groq.com" in vision_base_url):
        vision_auth_header = "authorization"
    else:
        vision_auth_header = auth_header

    return Settings(
        base_url=base_url,
        api_key=api_key,
        auth_header=auth_header,
        model=get("LLM_MODEL", DEFAULT_MODEL),
        vision_model=get("LLM_VISION_MODEL", DEFAULT_VISION_MODEL),
        timeout=_int("LLM_TIMEOUT", 120),
        retries=_int("LLM_MAX_RETRIES", 4),
        max_tokens=_int("LLM_MAX_TOKENS", 8192),
        vision_base_url=vision_base_url,
        vision_api_key=vision_api_key,
        vision_auth_header=vision_auth_header,
        api_keys=api_keys,
        vision_api_keys=vision_api_keys,
    )


def update_env(updates: dict, path: str = ENV_PATH) -> list[str]:
    """Set `KEY=VALUE` lines in the `.env` file (creating it); returns changed keys."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        lines = []
    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.partition("=")[0].strip()
            if key in updates and key not in done:
                out.append(f"{key}={updates[key]}\n")
                done.add(key)
                continue
        out.append(line if line.endswith("\n") else line + "\n")
    for key, value in updates.items():
        if key not in done:
            out.append(f"{key}={value}\n")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.writelines(out)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return list(updates)


def configured() -> bool:
    """True when a key is available (`.env` or environment)."""
    return bool(settings().api_key)
