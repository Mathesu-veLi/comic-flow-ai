"""
pesquisar.py — Research JSON management for dc-comics-ai.

Usage:
    python3 scripts/pesquisar.py modelo
    python3 scripts/pesquisar.py criar <original_file>
    python3 scripts/pesquisar.py validar <file.json>
    python3 scripts/pesquisar.py verificar <original_file>
"""

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
import scripts.router as router
from scripts.constants import (
    VALID_PUBLISHERS, VALID_FORMATS, VALID_SERIES_GROUPS, VALID_STATUS,
    COLLECTED_FORMATS,
    Status, STORYARC_EVENTS, STORYARC_CANONICAL, STORYARC_ALIASES,
    EVENT_TAG_DENY, SERIESGROUP_TAG_DENY_SET,
)

# ---------------------------------------------------------------------------
# Closed lists
# ---------------------------------------------------------------------------

# Pattern that indicates the agent forgot to research the title
_SERIES_NUMBER_PATTERN = re.compile(r"^.+\s#\d+$")

# ---------------------------------------------------------------------------
# English-title heuristic — docs/comicinfo.md <Title> / research-workflow Step 2
# ---------------------------------------------------------------------------
# `title` must be PT-BR. The docs have always said so, but nothing enforced it,
# so untranslated dc.fandom titles sailed through validar_json.sh and landed in
# ComicInfo.xml (63 such issues found in Lanterna Verde 1990-2004).
#
# Two signals, both validated against 368 real titles (the 63 PT-BR titles of
# that run + the whole research cache): NONE of these words occurs in a PT-BR
# title, and the dictionary rule produced no false alarm on that sample.
_TITLE_EN_WORDS = frozenset("""
about adventure adventures after again all always are at back been before beginning
between but by can child children city could dark day dead down eight end evil first
five for found four from had has have heart her here heroes his home house how in into
is it its just last lost man men more must never next night nine not on one only our
out over quest re-entry seven should six so still ten than their then there these they
this those three times traveling two under up war was we were what when where who whose
why with woman women would yet you your part power to will that
""".split())

# Portuguese signals: a title carrying one of these is at least a PT/EN mix
# (`Robin War, Parte 1`, `Anarquia em Gotham City`) and neither rule fires.
# Only words that cannot occur in English qualify — `a`, `o`, `e`, `as`, `no`
# are English words too and must NOT silence the check (`A Beginning`,
# `Funeral for a Hero` are real untranslated titles).
_TITLE_PT_SIGNAL = frozenset("""
de da do das dos em por com sem para que nao não uma um na nas nos ao aos os entre
sobre ate até quem qual onde quando porque seu sua seus suas mais mas isso este esta
estes estas parte capitulos capítulo conclusao conclusão epilogo epílogo anual
""".split())

_PT_DICTIONARY = None       # lazy: spylls takes ~4s to load, once per process
_PT_DICTIONARY_TRIED = False


def _pt_dictionary():
    """pt_BR hunspell dictionary, or None when the system dict is unavailable.

    A missing dictionary must skip this one check, never fail validation —
    _run_validate turns an exception into a blocking error for every file.
    """
    global _PT_DICTIONARY, _PT_DICTIONARY_TRIED
    if not _PT_DICTIONARY_TRIED:
        _PT_DICTIONARY_TRIED = True
        try:
            from spylls.hunspell import Dictionary
            _PT_DICTIONARY = Dictionary.from_system("pt_BR")
        except Exception as e:  # missing spylls / pt_BR.aff / pt_BR.dic
            print(
                f"[AVISO] dicionario pt_BR indisponivel — teste de idioma do "
                f"title pulado: {type(e).__name__}: {e}",
                file=sys.stderr,
            )
            _PT_DICTIONARY = None
    return _PT_DICTIONARY


def _title_looks_english(title: str) -> str | None:
    """Return a reason when `title` looks like untranslated English, else None.

    Rule: >= 50% of the words are unknown to the pt_BR dictionary, OR the title
    carries English-only words while carrying no Portuguese signal at all.
    An explicit `Título em inglês mantido:` note in `notas` is the documented
    escape hatch for titles that really are English (proper nouns, brand names).
    """
    words = [w.casefold() for w in re.findall(r"[^\W\d_]+", title or "") if len(w) >= 2]
    if not words:
        return None
    if _TITLE_PT_SIGNAL & set(words):
        return None          # mixed PT/EN title: Portuguese wins, not a finding
    dic = _pt_dictionary()
    if dic is not None:
        unknown = sum(1 for w in words if not dic.lookup(w))
        if unknown / len(words) >= 0.5:
            return f"{unknown}/{len(words)} palavras fora do dicionario pt_BR"
    if _TITLE_EN_WORDS & set(words):
        hit = sorted(_TITLE_EN_WORDS & set(words))
        return f"palavras exclusivas do ingles: {', '.join(hit[:4])}"
    return None

# GTIN accepted in metadados.gtin:
#   13 digits -> EAN-13 / ISBN-13 (Brazilian editions, Panini/Eaglemoss books)
#   12 digits -> UPC-A (American single issues)
# ISBN-10 must be converted to ISBN-13 before filling the field.
_GTIN_EAN13 = re.compile(r"\d{13}")
_GTIN_UPCA = re.compile(r"\d{12}")


def _gtin_check_digit_ok(value: str) -> bool:
    """Verify the check digit of an EAN-13 (13) or UPC-A (12) code."""
    digits = [int(c) for c in value]
    if len(digits) == 13:
        total = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits[:12]))
        return (10 - total % 10) % 10 == digits[12]
    if len(digits) == 12:
        total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits[:11]))
        return (10 - total % 10) % 10 == digits[11]
    return False


def _gtin_error(value: str) -> str | None:
    """Return an error message when the GTIN is unusable, else None."""
    if not _GTIN_EAN13.fullmatch(value) and not _GTIN_UPCA.fullmatch(value):
        return (
            f"metadados.gtin inválido: '{value}'. "
            "Use EAN-13/ISBN-13 (13 dígitos) ou UPC-A (12 dígitos) — "
            "sem zeros à esquerda, sem ISBN-10."
        )
    if not _gtin_check_digit_ok(value):
        return (
            f"metadados.gtin com dígito verificador incorreto: '{value}'. "
            "Confira novamente os dígitos do código de barras da edição."
        )
    return None


# ---------------------------------------------------------------------------
# Slug generation
# ---------------------------------------------------------------------------

def _slugify(filename: str) -> str:
    """Convert a raw filename (without extension) to a cache slug."""
    name = os.path.splitext(os.path.basename(filename))[0]
    # Normalize unicode (remove accents)
    name = unicodedata.normalize("NFD", name)
    name = "".join(c for c in name if unicodedata.category(c) != "Mn")
    name = name.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    name = name.strip("_")
    return name[:80]


def slug_for(original_file: str) -> str:
    return _slugify(original_file)


def json_path_for(original_file: str) -> str:
    return os.path.join(config.CACHE_PESQUISAS, slug_for(original_file) + ".json")


# ---------------------------------------------------------------------------
# JSON template — base + per-format presets
# ---------------------------------------------------------------------------

TEMPLATE = {
    "arquivo": "",
    "fontes": {
        "creditos":    [],
        "sinopse":     [],
        "personagens": [],
    },
    "metadados": {
        "nucleo":     None,
        "personagem": None,
        "serie":      None,
        "oneshot":    False,
        "crossover":  False,
        "filename":   "",

        "title":            "",
        "number":           "",
        "volume":           "",
        "year_end":         "",
        "year":             "",
        "month":            "",
        "publisher":        "DC Comics",
        "format":           "Single Issue",
        "status":           Status.CONTINUING.value,
        "seriesgroup":      "",
        "alternateseries":  "",
        "alternatenumber":  "",
        "storyarc":         "",
        "storyarcnumber":   "",
        "summary":          "",
        "writer":           "",
        "penciller":        "",
        "inker":            "",
        "colorist":         "",
        "letterer":         "",
        "characters":       "",
        "tags":             "",
        "mainchar":         "",
        "gtin":             "",
    },
    "notas": "",
}

# Per-format presets: fields that are always the same for that format.
# These are merged on top of TEMPLATE when `criar --formato <fmt>` is used.
# The agent still fills every other field; these just skip obvious defaults.
FORMAT_PRESETS = {
    # Publisher is intentionally NOT set in any preset — it depends on the
    # specific edition (American original, Panini BR license, Eaglemoss, scan
    # group, etc.) and must always be researched individually.
    # Valid publishers: "DC Comics", "Panini Comics", "Eaglemoss Collections", "Editora Abril"
    "single-issue": {
        "metadados": {
            "format": "Single Issue",
            "oneshot": False,
        }
    },
    "annual": {
        "metadados": {
            "format": "Annual",
            "oneshot": False,
        }
    },
    "one-shot": {
        "metadados": {
            "format": "One-Shot",
            "oneshot": True,
        }
    },
    # Values MUST come from scripts.constants.Format — the presets, the research
    # validator and the post-conversion verifiers all share that single list.
    "tpb": {
        "metadados": {
            "format": "TPB",
            "oneshot": False,
        }
    },
    "hardcover": {
        "metadados": {
            "format": "Hardcover",
            "oneshot": False,
        }
    },
    "absolute": {
        "metadados": {
            "format": "Absolute",
            "oneshot": False,
        }
    },
    "omnibus": {
        "metadados": {
            "format": "Omnibus",
            "oneshot": False,
        }
    },
    "graphic-novel": {
        "metadados": {
            "format": "Graphic Novel",
            "oneshot": True,
        }
    },
}


def _apply_preset(data: dict, formato: str) -> dict:
    """Merge a format preset into a template dict (in-place). Returns data."""
    preset = FORMAT_PRESETS.get(formato)
    if not preset:
        return data
    for section, fields in preset.items():
        if section in data and isinstance(data[section], dict):
            data[section].update(fields)
    return data


# ---------------------------------------------------------------------------
# Research cache
# ---------------------------------------------------------------------------

def _cache_dir() -> str:
    return os.path.join(config.CACHE_DIR, "research") if hasattr(config, "CACHE_DIR") \
        else os.path.join(os.path.dirname(config.CACHE_PESQUISAS), "research")


def _cache_key(serie: str, number: str) -> str:
    """Stable filesystem key for a (serie, number) pair."""
    slug = _slugify(f"{serie}_{number}")
    return slug


def cache_get(serie: str, number: str) -> dict | None:
    """
    Return cached web research data for (serie, number), or None if not found.

    Cache stores per-issue research results so the same issue is never
    re-fetched across batches. Keys: serie + issue number.
    """
    key = _cache_key(serie, number)
    path = os.path.join(_cache_dir(), key + ".json")
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def cache_set(serie: str, number: str, data: dict) -> None:
    """
    Store web research data for (serie, number) to disk cache.

    `data` is a free-form dict — store whatever the agent fetched
    (credits, synopsis, characters, URLs). The agent merges this
    into the pesquisa.json when filling fields.
    """
    cache_path = _cache_dir()
    os.makedirs(cache_path, exist_ok=True)
    key = _cache_key(serie, number)
    path = os.path.join(cache_path, key + ".json")
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_modelo(args):
    """Print the JSON template to stdout, optionally with a format preset applied."""
    data = json.loads(json.dumps(TEMPLATE))
    fmt = getattr(args, "formato", None)
    if fmt:
        data = _apply_preset(data, fmt)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _is_pristine_template(data) -> bool:
    """True when an existing JSON is still the untouched blank template.

    Lets `criar` be re-runnable: a batch that created templates and then died
    does not turn every re-run into `EXISTENTE` (exit 1). Any filled field,
    fonte URL or nota disqualifies it — real research is never overwritten.
    """
    if not isinstance(data, dict):
        return False
    if data.get("notas"):
        return False
    fontes = data.get("fontes") or {}
    if not isinstance(fontes, dict) or any(
        fontes.get(k) for k in ("creditos", "sinopse", "personagens")
    ):
        return False
    meta = data.get("metadados")
    if not isinstance(meta, dict):
        return False
    expected = json.loads(json.dumps(TEMPLATE["metadados"]))
    expected["filename"] = meta.get("filename", "") or ""
    return meta == expected


def cmd_criar(args):
    """Create a blank research JSON for the given raw file."""
    original = args.file
    dest = json_path_for(original)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fmt = getattr(args, "formato", None)

    if os.path.exists(dest):
        try:
            with open(dest) as f:
                existing = json.load(f)
        except (OSError, json.JSONDecodeError):
            existing = None

        if _is_pristine_template(existing):
            # Untouched template → reusable (apply the requested preset)
            if fmt:
                existing = _apply_preset(existing, fmt)
                with open(dest, "w") as f:
                    json.dump(existing, f, ensure_ascii=False, indent=2)
            print(dest)
            sys.exit(0)

        print(f"EXISTENTE: {dest}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(json.dumps(TEMPLATE))  # deep copy
    data["arquivo"] = os.path.basename(original)
    data["metadados"]["filename"] = os.path.splitext(os.path.basename(original))[0]

    # Apply format preset if provided
    if fmt:
        data = _apply_preset(data, fmt)

    with open(dest, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(dest)


def _run_validate(data, path: str = "") -> list[str]:
    """Run _validate without letting a malformed JSON crash the CLI.

    Legacy cache files can hold `null` fields or non-dict roots; a validator
    that raises AttributeError aborts the whole batch run instead of
    reporting the offending file.
    """
    if not isinstance(data, dict):
        return [f"JSON raiz inválido em {path or '<json>'}: esperado objeto."]
    try:
        return _validate(data)
    except Exception as e:
        return [f"Validação falhou inesperadamente ({type(e).__name__}: {e})."]


def _norm_key(text: str) -> str:
    """Casefold + strip accents + collapse whitespace — pairs variants of a name."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().casefold()


def _input_basenames() -> set | None:
    """Basenames of the raws sitting in INPUT_DIR now; None when it's empty."""
    root = getattr(config, "INPUT_DIR", "")
    if not root or not os.path.isdir(root):
        return None
    names = set()
    for _dp, _dn, files in os.walk(root):
        names.update(files)
    return names or None


def _cross_file_checks(items: list) -> tuple[list, list]:
    """Assertions that need the whole batch — per-file validation cannot see them.

    `items` is [(path, data), …] for every JSON of the batch. Returns
    (errors, warnings); only errors make the command exit non-zero.
    """
    errors: list = []
    warnings: list = []
    if len(items) < 2:
        return errors, warnings

    def meta_of(data: dict) -> dict:
        m = data.get("metadados")
        return m if isinstance(m, dict) else {}

    # 1. `arquivo` must point at a raw that is really in INPUT_DIR
    indexed = _input_basenames()
    if indexed is None:
        warnings.append(
            "INPUT_DIR sem arquivos — checagem de 'arquivo' pulada "
            "(raws já removidos?)."
        )
    else:
        for path, data in items:
            arq = data.get("arquivo")
            name = os.path.basename(path)
            if not isinstance(arq, str) or not arq.strip():
                warnings.append(f"{name}: 'arquivo' vazio — o lote não identifica o raw a consumir.")
                continue
            base = os.path.basename(arq.strip())
            if base not in indexed:
                errors.append(
                    f"{name}: arquivo '{base}' não existe em INPUT_DIR "
                    "(raw errado, renomeado ou já convertido)."
                )

    # 2. storyarc left empty while the batch carries an event
    #    (exempt: one-shots and the event's own core miniseries — Step 7)
    events = sorted({
        _norm_key(_s(meta_of(d), "storyarc"))
        for _p, d in items
        if _s(meta_of(d), "storyarc")
    })
    if events:
        empties = []
        for path, data in items:
            meta = meta_of(data)
            if _s(meta, "storyarc") or meta.get("oneshot"):
                continue
            serie_n = _norm_key(_s(meta, "serie"))
            if any(ev and (ev in serie_n or serie_n in ev) for ev in events):
                continue
            empties.append(f"{os.path.basename(path)} ({_s(meta, 'serie')})")
        if empties:
            shown = ", ".join(empties[:15])
            if len(empties) > 15:
                shown += f" … e mais {len(empties) - 15}"
            warnings.append(
                f"{len(empties)} arquivo(s) com storyarc vazio num lote que já "
                f"tem evento ({', '.join(events)}): {shown}. Se não for "
                "minissérie central do evento, preencha com o valor byte-idêntico (Step 7)."
            )

    # 3. one series ⇒ one volume / year_end / status; and no duplicate filename
    series: dict = {}
    for path, data in items:
        meta = meta_of(data)
        key = tuple(_norm_key(_s(meta, f)) for f in ("nucleo", "personagem", "serie"))
        if not key[2]:
            continue
        slot = series.setdefault(
            key, {"fields": {f: {} for f in ("volume", "year_end", "status")}, "names": {}}
        )
        fname = os.path.basename(path)
        for field, values in slot["fields"].items():
            values.setdefault(_s(meta, field), []).append(fname)
        cbz = _s(meta, "filename")
        if cbz:
            slot["names"].setdefault(cbz.casefold(), []).append((fname, cbz))

    for key, slot in series.items():
        label = " / ".join(k or "-" for k in key)
        for field, values in slot["fields"].items():
            if len(values) > 1:
                detail = "; ".join(
                    f"{v or '(vazio)'} → {', '.join(fs)}" for v, fs in sorted(values.items())
                )
                errors.append(
                    f"Série [{label}] com {field} divergente entre arquivos do lote: "
                    f"{detail}. Isso dividiria a série em duas pastas."
                )
        for _cbz, entries in slot["names"].items():
            if len(entries) > 1:
                shown = ", ".join(f"{n} (filename '{f}')" for n, f in entries)
                errors.append(
                    f"Série [{label}] com filename duplicado: {shown} — "
                    "o segundo CBZ sobrescreveria o primeiro."
                )

    return errors, warnings


def _report_cross_checks(items: list) -> bool:
    """Print the batch-consistency section. Returns True when there is no error."""
    errors, warnings = _cross_file_checks(items)
    print(f"--- consistência do lote ({len(items)} arquivo(s)) ---")
    for line in errors[:20]:
        print(f"[ERRO]  {line}")
    if len(errors) > 20:
        print(f"[ERRO]  … e mais {len(errors) - 20} erro(s).")
    for line in warnings[:15]:
        print(f"[AVISO] {line}")
    if len(warnings) > 15:
        print(f"[AVISO] … e mais {len(warnings) - 15} aviso(s).")
    if not errors and not warnings:
        print("[OK]    arquivos coerentes entre si")
    return not errors


def cmd_validar(args):
    """Validate research JSON(s). Exits with code 1 on failure.

    One path: prints "OK" or "ERRO: …" lines (legacy behaviour).
    Several paths: prints a per-file OK / ERRO summary — validate exactly the
    JSONs of the current batch instead of `--batch <cache dir>`, whose legacy
    files (older filename/serie/tags problems) would block Phase D.
    """
    paths = list(args.json)

    if len(paths) == 1:
        path = paths[0]
        try:
            with open(path) as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            sys.exit(1)

        errors = _run_validate(data, path)
        if errors:
            for e in errors:
                print(f"ERRO: {e}", file=sys.stderr)
            sys.exit(1)

        print("OK")
        return

    all_ok = True
    items = []
    for path in paths:
        try:
            with open(path) as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        items.append((path, data))
        errors = _run_validate(data, path)
        if errors:
            print(f"ERRO [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    # Cross-file assertions (arquivo/storyarc/series coherence) — the errors
    # per-file validation structurally cannot see.
    if len(paths) > 1 and items and not _report_cross_checks(items):
        all_ok = False

    sys.exit(0 if all_ok else 1)


def cmd_validar_batch(args):
    """
    Validate all research JSONs in a directory.

    Prints a summary of OK / ERRO per file, then the batch-consistency
    section (arquivo vs INPUT_DIR, storyarc vs event, series coherence).
    Exits with code 1 if any JSON fails validation or the batch is
    internally inconsistent, 0 if all pass.
    """
    import glob
    pattern = os.path.join(args.dir, "*.json")
    files = sorted(glob.glob(pattern))

    if not files:
        print(f"Nenhum JSON encontrado em: {args.dir}", file=sys.stderr)
        sys.exit(1)

    all_ok = True
    items = []
    for path in files:
        try:
            with open(path) as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        items.append((path, data))
        errors = _run_validate(data, path)
        if errors:
            print(f"ERRO [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

    if items and not _report_cross_checks(items):
        all_ok = False

    sys.exit(0 if all_ok else 1)


def cmd_cache(args):
    """
    Manage the per-issue research cache.

    pesquisar.py cache get <serie> <number>   — print cached data or "NAO_ENCONTRADO"
    pesquisar.py cache set <serie> <number>   — read JSON from stdin and store it
    pesquisar.py cache list                   — list all cached (serie, number) keys
    """
    subcmd = args.subcmd

    if subcmd == "get":
        data = cache_get(args.serie, args.number)
        if data is None:
            print("NAO_ENCONTRADO")
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))

    elif subcmd == "set":
        try:
            data = json.load(sys.stdin)
        except json.JSONDecodeError as e:
            print(f"ERRO: JSON inválido no stdin: {e}", file=sys.stderr)
            sys.exit(1)
        cache_set(args.serie, args.number, data)
        print(f"CACHE: {_cache_key(args.serie, args.number)}")

    elif subcmd == "list":
        import glob
        cache_path = _cache_dir()
        files = sorted(glob.glob(os.path.join(cache_path, "*.json")))
        if not files:
            print("(cache vazio)")
        for f in files:
            print(os.path.basename(f).replace(".json", ""))


def cmd_verificar(args):
    """
    Check if the CBZ for a raw file already exists on disk.
    Exit 0: not yet processed (or no research JSON).
    Exit 2: already processed (file exists at destination).
    """
    original = args.file
    json_path = json_path_for(original)

    if not os.path.exists(json_path):
        print("SEM REGISTRO")
        sys.exit(0)

    try:
        with open(json_path) as f:
            pesquisa = json.load(f)
    except json.JSONDecodeError as e:
        print(f"ERRO: JSON inválido em {json_path}: {e}", file=sys.stderr)
        sys.exit(1)

    result = router.resolve(pesquisa)

    if result.get("erro") == "reprocessamento":
        print(f"JA PROCESSADO: {result['destino']}")
        sys.exit(2)

    print("NAO PROCESSADO")
    sys.exit(0)


# ---------------------------------------------------------------------------
# Validation logic
# ---------------------------------------------------------------------------

def _s(meta: dict, field: str) -> str:
    """Read a string field defensively: null/absent/non-str → ''.

    Legacy JSONs in the cache contain `"campo": null` — without this, .strip()
    crashes the whole `validar-batch` run with AttributeError.
    """
    v = meta.get(field, "")
    if v is None:
        return ""
    if isinstance(v, bool):
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v.strip()
    return ""


# Non-Latin / mojibake guard: CJK ideographs and punctuation, kana, Hangul,
# fullwidth forms, CJK ext. B and U+FFFD. A stray '蝙蝠侠' (= "Batman") once
# shipped inside a PT <Summary> of a CBZ — per-file validation is the only
# gate that can stop it before conversion.
_NON_LATIN_RE = re.compile(
    r"[\u1100-\u11FF\u2E80-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF"
    r"\uFF00-\uFFEF\uFFFD\U00020000-\U0003134F]"
)

# Fields whose value is reader-visible prose and must stay in PT-BR/Latin.
_TEXT_FIELDS = (
    "title", "summary", "serie", "filename", "tags", "characters",
    "mainchar", "storyarc", "seriesgroup", "writer", "penciller", "inker",
    "colorist", "letterer", "editor", "format",
)

# Scan-group markers between parentheses inside the RAW filename (the raw keeps
# them; metadados.filename must strip them — checked separately below). Covers
# the groups seen in the cover sidecars (Darkseid Club, Os Impossíveis/GibiHQ,
# MultiversoHQ, Tropa BR, SoQuadrinhos/EpistarSeis…) plus the classic ones.
# Parentheses are required so a legitimate "(Darkseid War…)" edition name never
# reads as a scan.
_SCAN_GROUP_PATTERNS = re.compile(
    r"\(.*?(?:ZonaFantasma|HQsOnline|DarkseidClub|Darkseid|Circulo|SQ|"
    r"GibiHQ|Imposs[ií]veis|MultiversoHQ|Tropa\s*BR|SoQuadrinhos|EpistarSeis|"
    r"zona.?fantasma|hqsonline|darkseid|circulo)\b.*?\)",
    re.IGNORECASE,
)


def _is_scan(arquivo: str) -> bool:
    """True when the raw file is a scan-group rip.

    Precedence: cover sidecar `scan_group` (authoritative — written after the
    mandatory cover read) → scan-group marker in the raw filename → not a scan.
    """
    if not arquivo:
        return False
    sidecar_path = os.path.join(config.CACHE_CAPAS, _slugify(arquivo) + ".meta.json")
    if os.path.exists(sidecar_path):
        try:
            with open(sidecar_path) as fh:
                sidecar = json.load(fh)
            return bool(sidecar.get("scan_group"))
        except (OSError, ValueError):
            pass  # sidecar ilegível — cai para o nome bruto
    return bool(_SCAN_GROUP_PATTERNS.search(arquivo))


def _mojibake_errors(meta: dict, data: dict) -> list[str]:
    """Flag non-Latin script inside reader-visible text fields."""
    errors = []
    for field in _TEXT_FIELDS:
        text = _s(meta, field)
        if not text:
            continue
        bad = sorted(set(_NON_LATIN_RE.findall(text)))
        if bad:
            errors.append(
                f"metadados.{field} contém caracteres não-latinos/mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinto(s)). "
                "Escreva o texto em PT-BR (ex.: '蝙蝠侠' → 'Batman')."
            )
    notas = data.get("notas")
    if isinstance(notas, str) and notas.strip():
        bad = sorted(set(_NON_LATIN_RE.findall(notas)))
        if bad:
            errors.append(
                f"notas contém caracteres não-latinos/mojibake: "
                f"'{''.join(bad[:8])}' ({len(bad)} distinto(s))."
            )
    return errors


def _validate(data: dict) -> list[str]:
    errors = []
    meta = data.get("metadados") or {}
    fontes = data.get("fontes") or {}
    arquivo = data.get("arquivo") or ""
    if not isinstance(meta, dict):
        meta = {}
    if not isinstance(fontes, dict):
        fontes = {}
    if not isinstance(arquivo, str):
        arquivo = ""

    # Required non-empty fields
    for field in ("title", "year", "publisher", "format", "summary", "filename"):
        val = _s(meta, field)
        if not val:
            errors.append(f"Campo obrigatório vazio: metadados.{field}")

    # Non-Latin script / mojibake inside reader-visible prose
    errors.extend(_mojibake_errors(meta, data))

    # filename must not be a copy of the original raw filename
    filename = _s(meta, "filename")
    arquivo_stem = os.path.splitext(arquivo)[0] if arquivo else ""
    if filename and arquivo_stem and filename == arquivo_stem:
        errors.append(
            f"metadados.filename é igual ao nome do arquivo original: '{filename}'. "
            "Deve ser o nome padronizado da edição (ex: 'Lanterna Verde - Amanhecer Esmeralda #004'), "
            "nunca uma cópia do nome bruto."
        )

    # filename must not contain scan group markers or parenthetical year+group patterns
    if filename and _SCAN_GROUP_PATTERNS.search(filename):
        errors.append(
            f"metadados.filename contém nome de grupo de scan: '{filename}'. "
            "Remova qualquer referência ao grupo de scan do filename."
        )

    # filename issue number must be zero-padded to 3 digits
    _UNPADDED_NUMBER = re.compile(r"#(\d{1,2})$")
    m = _UNPADDED_NUMBER.search(filename)
    if m:
        n = int(m.group(1))
        errors.append(
            f"metadados.filename com número sem zero-padding: '#{n}'. "
            f"Use '#{n:03d}' (3 dígitos)."
        )

    # serie must not be in English when a PT-BR title exists
    # Heuristic: flag well-known English series names that have PT-BR equivalents
    _ENGLISH_SERIE_PATTERNS = [
        (re.compile(r"\bGreen Lantern\b", re.IGNORECASE), "Lanterna Verde"),
        (re.compile(r"\bNightwing\b", re.IGNORECASE), "Asa Noturna"),
        (re.compile(r"\bBatman\b.*\bRobin\b.*\bYear One\b", re.IGNORECASE), "Batman e Robin - Ano Um"),
        (re.compile(r"\bEmerald Dawn\b", re.IGNORECASE), "Amanhecer Esmeralda"),
        (re.compile(r"\bSuperman\b.*\bYear One\b", re.IGNORECASE), "Superman - Ano Um"),
        (re.compile(r"\bWonder Woman\b", re.IGNORECASE), "Mulher Maravilha"),
    ]
    serie = _s(meta, "serie")
    for pattern, suggestion in _ENGLISH_SERIE_PATTERNS:
        if pattern.search(serie):
            errors.append(
                f"metadados.serie parece estar em inglês: '{serie}'. "
                f"Use o título em português (ex: contém '{suggestion}'). "
                "Verifique em guiadosquadrinhos.com o título brasileiro oficial."
            )
            break

    # title must not be "Series #N" pattern
    title = _s(meta, "title")
    if _SERIES_NUMBER_PATTERN.match(title):
        errors.append(
            f"metadados.title parece não pesquisado: '{title}'. "
            "Deve ser o título individual da edição, não 'Serie #N'."
        )

    # title must be PT-BR, not the untranslated English original
    if title:
        notas = data.get("notas")
        notas = notas if isinstance(notas, str) else ""
        mantido = "título em inglês mantido" in notas.casefold()
        reason = None if mantido else _title_looks_english(title)
        if reason:
            errors.append(
                f"metadados.title parece estar em inglês: '{title}' ({reason}). "
                "Traduza para PT-BR: prefira o título impresso na capa/página de "
                "título da edição, depois guiadosquadrinhos.com, e só então a "
                "tradução fiel do original (docs/research-workflow.md, Step 2). "
                "Registre o original em notas: \"Título original: '…'\". "
                "Se o título for realmente inglês (nome próprio/marca), registre "
                "em notas: \"Título em inglês mantido: '<motivo>'\"."
            )

    # Closed list: publisher
    publisher = _s(meta, "publisher")
    if publisher and publisher not in VALID_PUBLISHERS:
        errors.append(
            f"metadados.publisher inválido: '{publisher}'. "
            f"Valores aceitos: {sorted(VALID_PUBLISHERS)}"
        )

    # Closed list: format
    fmt = _s(meta, "format")
    if fmt and fmt not in VALID_FORMATS:
        errors.append(
            f"metadados.format inválido: '{fmt}'. "
            f"Valores aceitos: {sorted(VALID_FORMATS)}"
        )

    # storyarc — registro fechado de eventos MULTI-SÉRIE (≥2 séries).
    # O valor vira lista de leitura no Komga e precisa ser byte-idêntico em
    # todas as séries do evento (join key). Ver STORYARC_EVENTS em
    # scripts/constants.py e docs/research-workflow.md Step 7.
    storyarc = _s(meta, "storyarc")
    if storyarc:
        sf = storyarc.casefold()
        if sf in STORYARC_CANONICAL:
            if STORYARC_CANONICAL[sf] != storyarc:
                errors.append(
                    f"metadados.storyarc fora da grafia canônica: {storyarc!r}. "
                    f"Use byte-idêntico: {STORYARC_CANONICAL[sf]!r}."
                )
        elif sf in STORYARC_ALIASES:
            errors.append(
                f"metadados.storyarc é um alias, não o canônico: {storyarc!r} "
                f"→ use {STORYARC_ALIASES[sf]!r} (join key precisa ser "
                "byte-idêntica entre as séries do evento)."
            )
        else:
            errors.append(
                f"metadados.storyarc fora do registro STORYARC_EVENTS "
                f"(scripts/constants.py): {storyarc!r}. Só eventos que "
                "abrangem ≥2 séries podem ser preenchidos: se este for um "
                "evento legítimo, adicione o canônico ao registro; se for "
                "arco de uma única série ou você não tem certeza, deixe "
                "storyarc vazio e registre o arco em notas."
            )

    # GTIN: EAN-13/ISBN-13 (13) or UPC-A (12), check digit required
    gtin = _s(meta, "gtin")
    if gtin:
        gtin_err = _gtin_error(gtin)
        if gtin_err:
            errors.append(gtin_err)

    # Closed list: status
    status = _s(meta, "status")
    if status and status not in VALID_STATUS:
        errors.append(
            f"metadados.status inválido: '{status}'. "
            f"Valores aceitos: {sorted(VALID_STATUS)}"
        )

    # year_end — year the series ended; drives the '<Serie> (YYYY-YYYY)' folder name
    year_end = _s(meta, "year_end")
    volume   = _s(meta, "volume")
    oneshot  = bool(meta.get("oneshot", False))
    if year_end:
        if not re.fullmatch(r"\d{4}", year_end):
            errors.append(
                f"metadados.year_end inválido: '{year_end}'. Use 4 dígitos (ex: '2019')."
            )
        elif volume.isdigit() and int(year_end) < int(volume):
            errors.append(
                f"metadados.year_end ({year_end}) anterior a metadados.volume ({volume}) — "
                "volume é o ano do 1º número da série."
            )
    if status == Status.ENDED.value and not oneshot and not year_end:
        errors.append(
            "metadados.year_end vazio: obrigatório quando status é 'Ended' (preencha o ano "
            "em que a série terminou, ex: '2019'). É ele que gera a pasta "
            "'<Série> (YYYY-YYYY)'. Séries de um ano só usam o mesmo ano nos dois lados."
        )
    if status == Status.CONTINUING.value and year_end:
        errors.append(
            f"metadados.year_end preenchido ({year_end}) mas status é 'Continuing' — "
            "série em curso não tem ano final. Corrija o status ou limpe year_end."
        )

    # Closed list: seriesgroup (empty string is valid)
    sg = _s(meta, "seriesgroup")
    if sg not in VALID_SERIES_GROUPS:
        errors.append(
            f"metadados.seriesgroup inválido: '{sg}'. "
            f"Valores aceitos: {sorted(v for v in VALID_SERIES_GROUPS if v)}"
        )

    # Summary length
    summary = _s(meta, "summary")
    if summary and len(summary) < 30:
        errors.append(
            f"metadados.summary muito curta ({len(summary)} chars). Mínimo: 30."
        )

    # Linha final 'Coleta:' — formatos colecionáveis (coletam >1 issue) devem
    # terminar a sinopse dizendo o que a HQ coleta, salvo scan ou escape
    # documentado. Regra: docs/comicinfo.md <Summary> + research-workflow Step 3.
    if summary and fmt in COLLECTED_FORMATS and not _is_scan(arquivo):
        coleta_lines = [ln for ln in summary.splitlines() if ln.strip()]
        last_line = coleta_lines[-1].strip() if coleta_lines else ""
        content_ok = (
            last_line.startswith("Coleta:")
            and len(last_line[len("Coleta:"):].strip()) >= 10
        )
        # exige linha em branco entre a sinopse e 'Coleta:' (formato dos docs)
        sep_ok = re.search(r"\n[ \t]*\n[ \t]*Coleta:[ \t]*\S", summary) is not None
        notas_val = data.get("notas")
        notas_str = notas_val if isinstance(notas_val, str) else ""
        escape_ok = re.search(
            r"Coleta\s+n[aã]o\s+confirmada\s*:\s*\S", notas_str, re.IGNORECASE
        )
        if not (content_ok and sep_ok) and not escape_ok:
            errors.append(
                f"metadados.summary sem a linha final 'Coleta:' — formato "
                f"'{fmt}' coleta mais de uma issue e este arquivo não é scan. "
                "Pesquise o conteúdo exato (guiadosquadrinhos, página editorial, "
                "sinopse da Amazon) e anexe, após linha em branco, como ÚLTIMA "
                "linha: 'Coleta: <Série> (ano) #N1-#N2' (múltiplas séries "
                "separadas por vírgula). Se o conteúdo não puder ser confirmado, "
                "registre em notas: 'Coleta não confirmada: <motivo>'. "
                "Scans (sidecar scan_group ou marcador de grupo no nome bruto) "
                "são isentos desta linha."
            )

    # tags must include all characters from characters field
    characters = _s(meta, "characters")
    tags = _s(meta, "tags")
    if characters and tags:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        tags_lower = tags.lower()
        missing = [c for c in char_list if c not in tags_lower]
        if missing:
            errors.append(
                f"metadados.tags não inclui todos os personagens de characters. "
                f"Faltando (aproximado): {missing}. "
                "Tags deve conter todos os personagens de Characters mais locais e conceitos."
            )

    # Tags nunca carregam nomes de EVENTO/HISTÓRIA (PT, EN ou alias) — só
    # entidades pesquisáveis. Evento vai em storyarc (registro STORYARC_EVENTS),
    # história em title. Ver EVENT_TAG_DENY em scripts/constants.py.
    if tags:
        def _tnorm(s: str) -> str:
            return " ".join(str(s).replace("&", "and").split()).casefold()
        bad_event_tags = [
            t.strip() for t in tags.split(",")
            if t.strip() and _tnorm(t.strip()) in EVENT_TAG_DENY
        ]
        if bad_event_tags:
            errors.append(
                f"metadados.tags contém nome de evento/história: "
                f"{bad_event_tags}. Eventos vão em metadados.storyarc (registro "
                "STORYARC_EVENTS) e histórias em metadados.title — tags só "
                "entidades pesquisáveis (personagens, equipes, locais, "
                "organizações, conceitos; nunca eras: era é seriesgroup)."
            )
        # Eras: o nome de era é o SeriesGroup do volume — redundante em Tags
        # (traduções/alternatas também: 'Alvorecer DC' = 'Dawn of DC' …).
        def _eranorm(s: str) -> str:
            return " ".join(str(s).replace("-", " ").split()).casefold()
        bad_era_tags = [
            t.strip() for t in tags.split(",")
            if t.strip() and _eranorm(t.strip()) in SERIESGROUP_TAG_DENY_SET
        ]
        if bad_era_tags:
            errors.append(
                f"metadados.tags contém nome de era (SeriesGroup): "
                f"{bad_era_tags}. A era já vive em metadados.seriesgroup — "
                "remova a(s) tag(s); eras não são entidades de busca em Tags."
            )

    # Characters must not contain obvious codenames
    _KNOWN_CODENAMES = {
        "batman", "superman", "super-boy", "superboy", "supergirl",
        "flash", "kid flash", "reverse-flash", "reverse flash",
        "green lantern", "lanterna verde", "lanterna verde alfa",
        "wonder woman", "mulher-maravilha", "mulher maravilha",
        "green arrow", "arqueiro verde", "black canary", "canario negro",
        "aquaman", "aquaman", "martian manhunter", "caçador de marte",
        "cyborg", "martian manhunter", "hawkman", "gavião negro",
        "hawkgirl", "hawkwoman", "zatanna", "firestorm",
        "nightwing", "asa noturna", "red hood", "capuz vermelho",
        "robin", "batgirl", "batwoman", "green arrow", "arqueiro verde",
        "black lightning", "black fire", "fire", "ice",
        "captain atom", "capitão átomo", "deadman", "homem morto",
        "dr. fate", "doutor destino", "spectre", "espectro",
        "question", "a pergunta", "hawk", "dove",
        "catwoman", "mulher-gato", "penguin", "pinguim",
        "riddler", "charada", "scarecrow", "espantalho",
        "poison ivy", "hera venenosa", "mr. freeze", "senhor frio",
        "killer croc", "crocodilo", "bane", "deathstroke", "exterminador",
        "ra's al ghul", "ras al ghul", "harley quinn", "arlequina",
        "joker", "coringa", "two-face", "duas-caras",
        "sinestro", "larfleeze", "atrocitus", "dex-starr",
    }
    if characters:
        char_list = [c.strip().lower() for c in characters.split(",") if c.strip()]
        found_codenames = [c for c in char_list if c in _KNOWN_CODENAMES]
        if found_codenames:
            errors.append(
                f"metadados.characters contém codinomes: {found_codenames}. "
                "Use nomes reais (ex: 'Bruce Wayne', não 'Batman'). "
                "Codinomes vão em MainCharacterOrTeam."
            )

    # Tags are searchable entities (people, places, organizations, concepts) —
    # never the issue's own title or its story-arc name.
    if title and tags:
        title_cf = title.strip().casefold()
        title_root = re.split(r"\s+-\s+", title.strip(), maxsplit=1)[0]
        title_root = re.sub(r"[!.:…]+$", "", title_root).strip().casefold()
        serie_cf = _s(meta, "serie").strip().casefold()
        mainchar_cf = _s(meta, "mainchar").strip().casefold()
        part_re = re.compile(
            r"(?i)\b(parte|cap[ií]tulo|chapter|part)\s+"
            r"(\d+|[ivx]+|um|dois|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|"
            r"final|conclus[aã]o|ep[ií]logo)\b"
        )
        for ent in (e.strip() for e in tags.split(",") if e.strip()):
            ent_cf = ent.casefold()
            if len(ent_cf) < 5 or ent_cf in (serie_cf, mainchar_cf):
                continue  # series/mainchar legitimately repeat inside `title`
            words = len(ent.split())
            is_title = (
                ent_cf == title_cf
                or title_cf in ent_cf
                or bool(part_re.search(ent))
                or (ent_cf == title_root and words >= 2)
                or (ent_cf in title_cf and words >= 3)
            )
            if is_title:
                errors.append(
                    f"metadados.tags contém o título da edição/arco: '{ent}'. "
                    "Tags são entidades pesquisáveis (personagens, locais, organizações, "
                    "conceitos) — nunca títulos nem eras (era é seriesgroup). "
                    "O título vai em metadados.title "
                    "(o original, em notas)."
                )
                break

    # At least one source URL
    all_urls = [
        u for key in ("creditos", "sinopse", "personagens")
        for u in (fontes.get(key) or [])
        if isinstance(u, str)
    ]
    if not any(u.strip() for u in all_urls):
        errors.append("fontes: pelo menos uma URL é obrigatória.")

    # nucleo must be intentionally null or a known nucleus
    nucleo = meta.get("nucleo")
    if nucleo is not None:
        from scripts.router import _discover_nuclei
        known = _discover_nuclei()
        if known and nucleo not in known:
            pass  # new nucleus — router handles creation automatically

    return errors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    FORMATS = sorted(FORMAT_PRESETS.keys())

    parser = argparse.ArgumentParser(description="Research JSON management.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_modelo = sub.add_parser("modelo", help="Print JSON template (optionally with format preset)")
    p_modelo.add_argument("--formato", choices=FORMATS, help="Apply a format preset to the template")
    p_modelo.set_defaults(func=cmd_modelo)

    p_criar = sub.add_parser("criar", help="Create blank JSON for a raw file")
    p_criar.add_argument("file", help="Path to the raw file")
    p_criar.add_argument(
        "--formato", choices=FORMATS,
        help="Apply a format preset (single-issue, annual, one-shot, tpb, hardcover, absolute, omnibus, graphic-novel)"
    )
    p_criar.set_defaults(func=cmd_criar)

    p_val = sub.add_parser("validar", help="Validate a single research JSON")
    p_val.add_argument("json", nargs="+", help="Path(s) to the JSON file(s)")
    p_val.set_defaults(func=cmd_validar)

    p_batch = sub.add_parser("validar-batch", help="Validate all JSONs in a directory at once")
    p_batch.add_argument("dir", help="Directory containing *.json files")
    p_batch.set_defaults(func=cmd_validar_batch)

    p_ver = sub.add_parser("verificar", help="Check if CBZ already exists on disk")
    p_ver.add_argument("file", help="Path to the original raw file")
    p_ver.set_defaults(func=cmd_verificar)

    p_cache = sub.add_parser("cache", help="Manage per-issue research cache")
    cache_sub = p_cache.add_subparsers(dest="subcmd", required=True)
    p_cache_get = cache_sub.add_parser("get", help="Get cached research for (serie, number)")
    p_cache_get.add_argument("serie")
    p_cache_get.add_argument("number")
    p_cache_set = cache_sub.add_parser("set", help="Store research from stdin for (serie, number)")
    p_cache_set.add_argument("serie")
    p_cache_set.add_argument("number")
    cache_sub.add_parser("list", help="List all cached keys")
    p_cache.set_defaults(func=cmd_cache)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
