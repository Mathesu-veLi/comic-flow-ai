"""
config_compat.py — read config values through their schema-compatibility names.

The cache paths were renamed in docs/architecture/language-and-schema.md:
CACHE_RESEARCH replaces CACHE_PESQUISAS and CACHE_COVERS replaces CACHE_CAPAS.
A config.py written before the rename keeps working here.

LIBRARY_LANGUAGE is required. A configuration that omits it is read as pt-BR
(the library language today) with a warning; METADATA_MODE defaults to
"library". Both defaults are the ones fixed by the contract.
"""

import os
import sys

DEFAULT_LIBRARY_LANGUAGE = "pt-BR"
DEFAULT_METADATA_MODE = "library"
DEFAULT_SUPPORTED_LANGUAGES = ("en-US", "pt-BR", "de-DE")

_warned: set = set()


def _cfg():
    import config
    return config


def _warn_once(key: str, message: str) -> None:
    if key in _warned:
        return
    _warned.add(key)
    print(f"[AVISO] {message}", file=sys.stderr)


def cache_research() -> str:
    """Research artifact directory: CACHE_RESEARCH, or legacy CACHE_PESQUISAS."""
    cfg = _cfg()
    value = getattr(cfg, "CACHE_RESEARCH", "") or getattr(cfg, "CACHE_PESQUISAS", "")
    if not value:
        raise AttributeError(
            "config.py must define CACHE_RESEARCH (or the legacy CACHE_PESQUISAS)."
        )
    return value


def cache_covers() -> str:
    """Cover cache directory: CACHE_COVERS, or legacy CACHE_CAPAS."""
    cfg = _cfg()
    value = getattr(cfg, "CACHE_COVERS", "") or getattr(cfg, "CACHE_CAPAS", "")
    if not value:
        raise AttributeError(
            "config.py must define CACHE_COVERS (or the legacy CACHE_CAPAS)."
        )
    return value


def library_language() -> str:
    """Canonical library language; pt-BR when the config predates the key."""
    value = getattr(_cfg(), "LIBRARY_LANGUAGE", "")
    if value:
        return value
    _warn_once(
        "library_language",
        f"LIBRARY_LANGUAGE is not set in config.py — reading it as {DEFAULT_LIBRARY_LANGUAGE}.",
    )
    return DEFAULT_LIBRARY_LANGUAGE


def metadata_mode() -> str:
    """Metadata language mode: "library" (default) or "edition"."""
    value = getattr(_cfg(), "METADATA_MODE", "")
    if value:
        return value
    _warn_once(
        "metadata_mode",
        f"METADATA_MODE is not set in config.py — reading it as {DEFAULT_METADATA_MODE!r}.",
    )
    return DEFAULT_METADATA_MODE


def cache_languages() -> str:
    """Language probe directory: sibling `languages/` of CACHE_RESEARCH."""
    return os.path.join(os.path.dirname(cache_research()), "languages")


def supported_languages() -> tuple:
    """Languages with a complete locale pack; the contract defaults to three."""
    value = getattr(_cfg(), "SUPPORTED_LANGUAGES", ())
    if value:
        return tuple(value)
    _warn_once(
        "supported_languages",
        f"SUPPORTED_LANGUAGES is not set in config.py — reading it as "
        f"{DEFAULT_SUPPORTED_LANGUAGES}.",
    )
    return DEFAULT_SUPPORTED_LANGUAGES
