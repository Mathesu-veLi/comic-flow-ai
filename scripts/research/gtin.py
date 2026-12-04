"""gtin.py — GTIN (EAN-13 / UPC-A) validation for research artifacts.

Pure validation helpers with no external dependencies beyond the standard
library. Used by `validation.py` when checking `metadata.gtin`.
"""

import re

_GTIN_EAN13 = re.compile(r"\d{13}")
_GTIN_UPCA = re.compile(r"\d{12}")


def gtin_check_digit_ok(value: str) -> bool:
    """Verify the check digit of an EAN-13 (13) or UPC-A (12) code."""
    digits = [int(c) for c in value]
    if len(digits) == 13:
        total = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits[:12]))
        return (10 - total % 10) % 10 == digits[12]
    if len(digits) == 12:
        total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits[:11]))
        return (10 - total % 10) % 10 == digits[11]
    return False


def gtin_accept(language: str | None) -> tuple:
    """Accepted code types for the locale, defaulting to the library language.

    Returns a tuple of accepted type names, e.g. ("ean13", "upca").
    """
    from scripts.locales import locales
    from scripts.util import config_compat

    try:
        return locales.gtin_accept(language or config_compat.library_language())
    except locales.LocaleError:
        return ("ean13", "upca")


def gtin_error(value: str, language: str | None = None) -> str | None:
    """Return an English error message when the GTIN is unusable, else None."""
    accepted = gtin_accept(language)
    matches = (
        ("ean13", bool(_GTIN_EAN13.fullmatch(value))),
        ("upca", bool(_GTIN_UPCA.fullmatch(value))),
    )
    if not any(kind in accepted and ok for kind, ok in matches):
        return (
            f"metadata.gtin invalid: '{value}'. Use EAN-13 (13 digits) or "
            "UPC-A (12 digits) — no leading zeros, ISBN-10 is not accepted."
        )
    if not gtin_check_digit_ok(value):
        return (
            f"metadata.gtin has an invalid check digit: '{value}'. "
            "Re-check the digits printed with the edition's barcode."
        )
    return None
