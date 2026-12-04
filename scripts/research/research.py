"""
research.py — Research JSON management for comic-flow-ai.

Backward-compatible facade: all logic lives in the split sub-modules under
scripts/research/ (gtin, slug, template, cache, validation, migration, cli).
This module re-exports every public name so existing imports keep working.

Usage:
    python3 scripts/research.py model
    python3 scripts/research.py create <original_file> [--language pt-BR]
    python3 scripts/research.py validate <file.json> [--language pt-BR]
    python3 scripts/research.py verify <original_file> [--language pt-BR]
    python3 scripts/research.py set-language <file.json> <lang> --source vision|override
    python3 scripts/research.py migrate [--dry-run|--apply]
"""

# Re-export everything from the split sub-modules for backward compatibility.
from scripts.research import (
    # gtin
    gtin_check_digit_ok,
    gtin_accept,
    gtin_error,
    # slug
    slugify,
    slug_for,
    json_path_for,
    # template
    TEMPLATE,
    FORMAT_PRESETS,
    apply_preset,
    is_pristine_template,
    # cache
    cache_dir,
    cache_key,
    cache_get,
    cache_set,
    # validation
    LANGUAGE_FIELDS,
    _s,
    _norm_key,
    _schema_warning,
    canonicalize_publisher,
    apply_language_result,
    _mojibake_errors,
    expected_metadata_language,
    free_text_language,
    _locale_for,
    _vocabulary_errors,
    _is_http_url,
    _story_arc_errors,
    _arc_index_with_overlay,
    _sources_tags_errors,
    validate,
    run_validate,
    _input_basenames,
    _cross_file_checks,
    report_cross_checks,
    _is_scan,
    # cli
    main,
)

# Aliases used by older code paths that imported these names directly.
load_research = None  # set below for lazy import
_PROBE_FIELDS_BY_SLUG = None  # placeholder, not part of public API


def _lazy_load_research():
    """Lazy import of load_research from cli to avoid circular imports."""
    from scripts.research.cli import _load_research as _lr
    return _lr


def load_research(path, warn=_schema_warning):
    """Load a research artifact, normalizing legacy Portuguese keys."""
    return _lazy_load_research()(path, warn=warn)
