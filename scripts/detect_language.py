"""
detect_language.py — Tesseract-based edition-language detection.

Usage:
    from scripts.detect_language import detect_language
    result = detect_language("/input/Asa Noturna #079.cbz")

    python3 scripts/detect_language.py <raw_file> [--pages 5] [--language pt-BR]

The result carries the fields fixed by docs/architecture/language-and-schema.md
(section 3): `language`, `confidence`, `pages` and `source`. The extra
`needs_review` flag is in-memory only; `prepare` lists those files at the end of
the batch.

Detection is Tesseract-only. This module never imports or calls a vision model:
the vision fallback runs only after an explicit user consent and is recorded by
`research.py set-language --source vision`.
"""

import argparse
import json
import os
import re
import statistics
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import config_compat # noqa: E402
from scripts import extract_page, locales # noqa: E402
from scripts.logger import get_logger  # noqa: E402

SAMPLE_PERCENTS = (20, 35, 50, 65, 80)
MIN_LETTERS = 20
MIN_PAGES = 3
# Minimum normalized log-likelihood margin between the top two supported
# languages. langid scores are negative log-probabilities that grow with text
# length, so the raw margin is divided by the number of letters on the page.
MIN_SCORE = 0.80

_LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)


class LanguageDetectionError(RuntimeError):
    """Detection cannot run or the requested language is unsupported."""


def _supported() -> tuple:
    return tuple(config_compat.supported_languages())


def normalize_language_tag(value: str, supported=None) -> str | None:
    """Canonical BCP 47 tag for `value`, or None when it is unsupported.

    Case is normalized (`pt-br` -> `pt-BR`); a missing region (`pt`, `de`) is
    never guessed and therefore never matches.
    """
    text = str(value or "").strip()
    if not text:
        return None
    for tag in supported or _supported():
        if text.casefold() == tag.casefold():
            return tag
    return None


def require_language(value: str) -> str:
    """Return the canonical tag or raise with the supported list and the guide."""
    tag = normalize_language_tag(value)
    if tag:
        return tag
    supported = ", ".join(_supported())
    raise LanguageDetectionError(
        f"unsupported language {value!r}. Supported: {supported}. "
        "See docs/adding-a-language.md."
    )


def _ensure_tesseract(supported) -> None:
    """Fail loudly when the binary or one of the language packs is missing."""
    try:
        import pytesseract
    except ImportError as exc:
        raise LanguageDetectionError(
            "pytesseract is not installed — activate the venv and run "
            "`pip install -r requirements.txt`."
        ) from exc
    try:
        pytesseract.get_tesseract_version()
    except Exception as exc: # noqa: BLE001
        raise LanguageDetectionError(
            "Tesseract is not installed or not on PATH. Install the binary and the "
            "language packs: sudo pacman -S tesseract tesseract-data-eng "
            "tesseract-data-por tesseract-data-deu (Debian/Ubuntu: tesseract-ocr "
            "tesseract-ocr-eng tesseract-ocr-por tesseract-ocr-deu). "
            f"({type(exc).__name__}: {exc})"
        ) from exc
    try:
        installed = set(pytesseract.get_languages(config=""))
    except Exception as exc: # noqa: BLE001
        raise LanguageDetectionError(
            "Tesseract is installed but its language packs could not be listed. "
            f"Reinstall tesseract-data-eng, tesseract-data-por and tesseract-data-deu. "
            f"({type(exc).__name__}: {exc})"
        ) from exc
    packs = set(locales.tesseract_map(supported).values())
    missing = sorted(packs - installed)
    if missing:
        packages = " ".join(f"tesseract-data-{code}" for code in missing)
        raise LanguageDetectionError(
            f"Tesseract language pack(s) missing: {', '.join(missing)}. Install them with: "
            f"sudo pacman -S {packages} (Debian/Ubuntu: "
            f"{' '.join('tesseract-ocr-' + code for code in missing)})."
        )


def _sample_pages(total: int, pages: int) -> list[int]:
    """Up to `pages` deterministic interior pages at 20/35/50/65/80%.

    The first page (cover) and the last page (back cover/ads) are excluded; the
    remaining range is sampled at evenly spaced percentages of its length.
    """
    interior = list(range(2, total))
    if not interior:
        return []
    count = max(1, min(int(pages), len(interior)))
    percents = SAMPLE_PERCENTS if count == len(SAMPLE_PERCENTS) else [
        20 + (60 * i / (count - 1)) if count > 1 else 50 for i in range(count)
    ]
    picked: list[int] = []
    used: set[int] = set()
    for percent in percents:
        index = min(len(interior) - 1, int(len(interior) * percent / 100))
        while index in used and index + 1 < len(interior):
            index += 1
        while index in used and index > 0:
            index -= 1
        if index in used:
            continue
        used.add(index)
        picked.append(interior[index])
    return sorted(picked)


def _usable_text(text: str, markers=()) -> bool:
    """False for credits/ads/splash pages and pages with too few letters."""
    value = text or ""
    if len(_LETTER_RE.findall(value)) < MIN_LETTERS:
        return False
    folded = value.casefold()
    return not any(re.search(rf"\b{re.escape(marker)}\b", folded) for marker in markers)


def _ocr_page(image_path: str, ocr_langs: str) -> str:
    """Render one image page to text with Tesseract."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise LanguageDetectionError(
            "pytesseract/Pillow are not installed — activate the venv and run "
            "`pip install -r requirements.txt`."
        ) from exc
    with Image.open(image_path) as img:
        return pytesseract.image_to_string(img.convert("L"), lang=ocr_langs) or ""


def _letter_count(text: str) -> int:
    return len(_LETTER_RE.findall(text or ""))


def _margin_confidence(text: str, ranking, candidates: dict) -> tuple[str | None, float]:
    """Best supported language and a confidence in [0, 1].

    `langid.rank` returns negative log-likelihoods (higher is better) that grow
    with the text length. The confidence is the margin between the top two
    supported languages divided by the page's letter count, clamped to [0, 1].

    A page whose global top language is not supported returns `(None, 0.0)`:
    it must not vote for the best of the supported languages (LANG-07).
    """
    if not ranking:
        return None, 0.0
    if ranking[0][0] not in candidates:
        return None, 0.0
    scores = {code: float(score) for code, score in ranking}
    supported_scores = sorted(
        ((code, scores[code]) for code in candidates if code in scores),
        key=lambda item: item[1],
        reverse=True,
    )
    if not supported_scores:
        return None, 0.0
    best_code, best_score = supported_scores[0]
    if len(supported_scores) == 1:
        confidence = 1.0
    else:
        margin = best_score - supported_scores[1][1]
        confidence = margin / max(1, _letter_count(text))
    return candidates[best_code], min(1.0, max(0.0, confidence))


def _identify(text: str, supported) -> tuple[str | None, float]:
    """Best supported language for `text`: (BCP 47 tag, confidence)."""
    try:
        import langid
    except ImportError as exc:
        raise LanguageDetectionError(
            "langid is not installed — activate the venv and run "
            "`pip install -r requirements.txt`."
        ) from exc
    candidates = {
        code: tag for code, tag in locales.langid_map(supported).items()
    }
    try:
        ranking = langid.rank(text)
    except Exception: # noqa: BLE001
        return None, 0.0
    return _margin_confidence(text, ranking, candidates)


def _default_outcome(pages: list[int] | None = None) -> dict:
    return {
        "language": "",
        "confidence": 0.0,
        "pages": pages or [],
        "source": "default",
        "needs_review": True,
    }


def detect_language(cbz_path: str, pages: int = 5, override: str | None = None) -> dict:
    """Detect the edition language of one raw comic file.

    Returns `language`, `confidence`, `pages` (1-based, interior), `source`
    (`tesseract`, `default` or `override`) and the in-memory `needs_review` flag.
    An inconclusive result never raises: it returns an empty language when no
    page is usable, or the best guess with `needs_review=True`. A guess is
    diagnostic only; callers must not write it as the edition language.
    """
    log = get_logger()
    if override is not None:
        tag = require_language(override)
        log.step(f"language override: {tag} ({os.path.basename(cbz_path)})", console=False)
        return {
            "language": tag,
            "confidence": 1.0,
            "pages": [],
            "source": "override",
            "needs_review": False,
        }

    log.step(f"detect_language start: {os.path.basename(cbz_path)} "
             f"pages={pages}", console=False)
    supported = _supported()
    _ensure_tesseract(supported)
    ocr_langs = "+".join(sorted(locales.tesseract_map(supported).values()))
    markers = locales.all_skip_markers(supported)

    try:
        total = extract_page.page_count(cbz_path)
    except Exception: # noqa: BLE001
        total = 0

    usable: list[int] = []
    votes: dict[str, int] = {}
    scores: dict[str, list[float]] = {}
    log.note(f"sampling {pages} of {total} page(s) for OCR")
    with tempfile.TemporaryDirectory(prefix="dc-lang-") as out_dir:
        for page_no in _sample_pages(total, pages):
            try:
                image_path = extract_page.extract_page(cbz_path, page_no, out_dir)
                text = _ocr_page(image_path, ocr_langs)
            except LanguageDetectionError:
                raise
            except Exception: # noqa: BLE001
                continue
            if not _usable_text(text, markers):
                log.note(f"page {page_no}: no usable text")
                continue
            tag, score = _identify(text, supported)
            if not tag:
                log.note(f"page {page_no}: language not identified")
                continue
            usable.append(page_no)
            votes[tag] = votes.get(tag, 0) + 1
            scores.setdefault(tag, []).append(score)
            log.note(f"page {page_no}: candidate={tag} score={score:.2f}")

    if not usable:
        log.warn("language detection inconclusive: no usable page", console=False)
        return _default_outcome()

    order = {tag: index for index, tag in enumerate(supported)}
    ranked = sorted(votes.items(), key=lambda item: (-item[1], order.get(item[0], 99)))
    best_tag, best_votes = ranked[0]
    tied = len(ranked) > 1 and ranked[1][1] == best_votes
    if tied:
        log.warn(f"language detection tied: {dict(ranked)}", console=False)
        return {
            "language": "",
            "confidence": 0.0,
            "pages": usable,
            "source": "tesseract",
            "needs_review": True,
        }

    confidence = round(statistics.mean(scores[best_tag]), 2)
    required = 3 if len(usable) >= 5 else len(usable) // 2 + 1
    accepted = len(usable) >= MIN_PAGES and best_votes >= required and confidence >= MIN_SCORE
    log.ok(f"language detection: {best_tag} confidence={confidence} "
           f"accepted={accepted} pages={usable}", console=False)
    return {
        "language": best_tag,
        "confidence": confidence,
        "pages": usable,
        "source": "tesseract",
        "needs_review": not accepted,
    }


def probe_path(slug: str) -> str:
    """Path of the untracked language probe for one raw filename slug."""
    return os.path.join(config_compat.cache_languages(), f"{slug}.json")


def write_probe(slug: str, result: dict) -> str:
    """Persist the four durable detection fields; returns the probe path."""
    path = probe_path(slug)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {
        "language": result.get("language", ""),
        "confidence": result.get("confidence", 0.0),
        "pages": list(result.get("pages") or []),
        "source": result.get("source", ""),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    return path


def _probe_is_accepted(data: dict) -> bool:
    """True when a probe may become the edition language.

    `default` probes and low-confidence Tesseract guesses are diagnostics, not
    facts. Override and vision results were confirmed by a human and are always
    accepted.
    """
    if not data.get("language"):
        return False
    source = str(data.get("source") or "")
    if source in ("override", "vision"):
        return True
    if source != "tesseract":
        return False
    try:
        return float(data.get("confidence") or 0.0) >= MIN_SCORE
    except (TypeError, ValueError):
        return False


def load_probe(slug: str) -> dict | None:
    """Read an accepted language probe, or None when missing/malformed/unaccepted."""
    path = probe_path(slug)
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not _probe_is_accepted(data):
        return None
    return {
        "language": data.get("language", ""),
        "confidence": data.get("confidence", 0.0),
        "pages": list(data.get("pages") or []),
        "source": data.get("source", ""),
    }


def main() -> None:
    log = get_logger()
    parser = argparse.ArgumentParser(description="Detect the edition language of a raw comic.")
    parser.add_argument("file", help="Path to the raw comic file")
    parser.add_argument("--pages", type=int, default=5, help="Pages to sample (default 5)")
    parser.add_argument("--language", default="", help="Supported BCP 47 override")
    args = parser.parse_args()
    log.step(f"detect_language CLI: file={args.file} pages={args.pages} "
             f"override={args.language or '-'}", console=False)
    try:
        result = detect_language(args.file, pages=args.pages, override=args.language or None)
    except LanguageDetectionError as exc:
        log.error(str(exc), console=False)
        print(f"ERRO: {exc}", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
