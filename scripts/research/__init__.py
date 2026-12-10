"""research package — Research JSON management for comic-flow-ai.

Public facade re-exporting the split sub-modules:

- scripts.research.gtin          — GTIN (EAN-13 / UPC-A) validation
- scripts.research.slug          — Slug generation + artifact path
- scripts.research.template      — Blank template + format presets
- scripts.research.cache         — Per-issue web research cache
- scripts.research.validation    — All validation rules
- scripts.research.migration     — Legacy key migration
- scripts.research.cli           — Command-line interface (main)
"""

from scripts.research.gtin import gtin_check_digit_ok, gtin_accept, gtin_error
from scripts.research.slug import slugify, slug_for, json_path_for
from scripts.research.template import (
    TEMPLATE, FORMAT_PRESETS, apply_preset, is_pristine_template,
)
from scripts.research.cache import cache_dir, cache_key, cache_get, cache_set
from scripts.research.validation import (
    LANGUAGE_FIELDS,
    _s, _norm_key, _schema_warning,
    canonicalize_publisher, apply_language_result,
    _mojibake_errors, expected_metadata_language, free_text_language,
    _locale_for, _vocabulary_errors, _is_http_url, _story_arc_errors,
    _arc_index_with_overlay, _sources_tags_errors,
    validate, run_validate, _validate,
    _input_basenames, _cross_file_checks, report_cross_checks,
    _is_scan,
)
from scripts.research.cli import main

__all__ = [
    # gtin
    "gtin_check_digit_ok", "gtin_accept", "gtin_error",
    # slug
    "slugify", "slug_for", "json_path_for",
    # template
    "TEMPLATE", "FORMAT_PRESETS", "apply_preset", "is_pristine_template",
    # cache
    "cache_dir", "cache_key", "cache_get", "cache_set",
    # validation
    "LANGUAGE_FIELDS",
    "_s", "_norm_key", "_schema_warning",
    "canonicalize_publisher", "apply_language_result",
    "_mojibake_errors", "expected_metadata_language", "free_text_language",
    "_locale_for", "_vocabulary_errors", "_is_http_url", "_story_arc_errors",
    "_arc_index_with_overlay", "_sources_tags_errors",
    "validate", "run_validate", "_validate",
    "_input_basenames", "_cross_file_checks", "report_cross_checks",
    "_is_scan",
    # cli
    "main",
]
