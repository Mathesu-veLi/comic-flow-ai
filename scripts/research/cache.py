"""cache.py — Per-issue web research cache.

Stores per-issue research results (credits, synopsis, characters, URLs) so the
same issue is never re-fetched across batches. Keys are derived from
(series, number). Lives in a sibling directory of CACHE_RESEARCH to avoid
colliding with the <slug>.json artifacts.
"""

import json
import os

from scripts.util import config_compat
from scripts.research.slug import slugify


def cache_dir() -> str:
    """Per-series web-research cache, a sibling of the research artifacts.

    It is not CACHE_RESEARCH: that directory holds the <slug>.json artifacts
    (and validate-batch globs every *.json there), so the fetched series_info
    data lives in a sibling directory instead of colliding with them.
    """
    return os.path.join(os.path.dirname(config_compat.cache_research()), "series")


def cache_key(series: str, number: str) -> str:
    """Stable filesystem key for a (series, number) pair."""
    slug = slugify(f"{series}_{number}")
    return slug


def cache_get(series: str, number: str) -> dict | None:
    """Return cached web research data for (series, number), or None if not found.

    Cache stores per-issue research results so the same issue is never
    re-fetched across batches. Keys: series + issue number.
    """
    key = cache_key(series, number)
    path = os.path.join(cache_dir(), key + ".json")
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def cache_set(series: str, number: str, data: dict) -> None:
    """Store web research data for (series, number) to disk cache.

    `data` is a free-form dict — store whatever the research script fetched
    (credits, synopsis, characters, URLs). The research script merges this
    into the research artifact when filling fields.
    """
    cache_path = cache_dir()
    os.makedirs(cache_path, exist_ok=True)
    key = cache_key(series, number)
    path = os.path.join(cache_path, key + ".json")
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
