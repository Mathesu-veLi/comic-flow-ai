"""slug.py — Slug generation for research artifacts.

Converts raw filenames into cache slugs (`<slug>.json`) and resolves the
corresponding filesystem path under `CACHE_RESEARCH`.
"""

import os
import re
import unicodedata

from scripts.util import config_compat


def slugify(filename: str) -> str:
    """Convert a raw filename (without extension) to a cache slug."""
    name = os.path.splitext(os.path.basename(filename))[0]
    name = unicodedata.normalize("NFD", name)
    name = "".join(c for c in name if unicodedata.category(c) != "Mn")
    name = name.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    name = name.strip("_")
    return name[:80]


def slug_for(original_file: str) -> str:
    """Slug for a raw file (alias of slugify)."""
    return slugify(original_file)


def json_path_for(original_file: str) -> str:
    """Filesystem path of the research artifact for a raw file."""
    return os.path.join(
        config_compat.cache_research(), slug_for(original_file) + ".json"
    )
