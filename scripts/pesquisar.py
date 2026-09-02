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
    Status,
)

# ---------------------------------------------------------------------------
# Closed lists
# ---------------------------------------------------------------------------

# Pattern that indicates the agent forgot to research the title
_SERIES_NUMBER_PATTERN = re.compile(r"^.+\s#\d+$")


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
    "single-issue": {
        "metadados": {
            "format": "Single Issue",
            "publisher": "DC Comics",
            "oneshot": False,
        }
    },
    "annual": {
        "metadados": {
            "format": "Annual",
            "publisher": "DC Comics",
            "oneshot": False,
        }
    },
    "one-shot": {
        "metadados": {
            "format": "One-Shot",
            "publisher": "DC Comics",
            "oneshot": True,
        }
    },
    "tpb": {
        "metadados": {
            "format": "Trade Paperback",
            "publisher": "Panini Comics",
            "oneshot": False,
        }
    },
    "hardcover": {
        "metadados": {
            "format": "Hardcover",
            "publisher": "Panini Comics",
            "oneshot": False,
        }
    },
    "absolute": {
        "metadados": {
            "format": "Absolute Edition",
            "publisher": "Panini Comics",
            "oneshot": False,
        }
    },
    "omnibus": {
        "metadados": {
            "format": "Omnibus",
            "publisher": "DC Comics",
            "oneshot": False,
        }
    },
    "graphic-novel": {
        "metadados": {
            "format": "Graphic Novel",
            "publisher": "DC Comics",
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


def cmd_criar(args):
    """Create a blank research JSON for the given raw file."""
    original = args.file
    dest = json_path_for(original)
    os.makedirs(os.path.dirname(dest), exist_ok=True)

    if os.path.exists(dest):
        print(f"EXISTENTE: {dest}", file=sys.stderr)
        sys.exit(1)

    data = json.loads(json.dumps(TEMPLATE))  # deep copy
    data["arquivo"] = os.path.basename(original)
    data["metadados"]["filename"] = os.path.splitext(os.path.basename(original))[0]

    # Apply format preset if provided
    fmt = getattr(args, "formato", None)
    if fmt:
        data = _apply_preset(data, fmt)

    with open(dest, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(dest)


def cmd_validar(args):
    """Validate a research JSON. Exits with code 1 on failure."""
    path = args.json
    try:
        with open(path) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        sys.exit(1)

    errors = _validate(data)
    if errors:
        for e in errors:
            print(f"ERRO: {e}", file=sys.stderr)
        sys.exit(1)

    print("OK")


def cmd_validar_batch(args):
    """
    Validate all research JSONs in a directory.

    Prints a summary of OK / ERRO per file.
    Exits with code 1 if any JSON fails validation, 0 if all pass.
    """
    import glob
    pattern = os.path.join(args.dir, "*.json")
    files = sorted(glob.glob(pattern))

    if not files:
        print(f"Nenhum JSON encontrado em: {args.dir}", file=sys.stderr)
        sys.exit(1)

    all_ok = True
    for path in files:
        try:
            with open(path) as f:
                data = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"ERRO [{os.path.basename(path)}]: {e}")
            all_ok = False
            continue

        errors = _validate(data)
        if errors:
            print(f"ERRO [{os.path.basename(path)}]:")
            for e in errors:
                print(f"  - {e}")
            all_ok = False
        else:
            print(f"OK   [{os.path.basename(path)}]")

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

def _validate(data: dict) -> list[str]:
    errors = []
    meta = data.get("metadados", {})
    fontes = data.get("fontes", {})
    arquivo = data.get("arquivo", "")

    # Required non-empty fields
    for field in ("title", "year", "publisher", "format", "summary", "filename"):
        val = meta.get(field, "").strip()
        if not val:
            errors.append(f"Campo obrigatório vazio: metadados.{field}")

    # filename must not be a copy of the original raw filename
    filename = meta.get("filename", "").strip()
    arquivo_stem = os.path.splitext(arquivo)[0] if arquivo else ""
    if filename and arquivo_stem and filename == arquivo_stem:
        errors.append(
            f"metadados.filename é igual ao nome do arquivo original: '{filename}'. "
            "Deve ser o nome padronizado da edição (ex: 'Lanterna Verde - Amanhecer Esmeralda #004'), "
            "nunca uma cópia do nome bruto."
        )

    # filename must not contain scan group markers or parenthetical year+group patterns
    _SCAN_GROUP_PATTERNS = re.compile(
        r"\(.*?(ZonaFantasma|HQsOnline|DarkseidClub|Darkseid|Circulo|SQ|"
        r"zona.?fantasma|hqsonline|darkseid|circulo)\b.*?\)",
        re.IGNORECASE,
    )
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
    serie = meta.get("serie", "").strip()
    for pattern, suggestion in _ENGLISH_SERIE_PATTERNS:
        if pattern.search(serie):
            errors.append(
                f"metadados.serie parece estar em inglês: '{serie}'. "
                f"Use o título em português (ex: contém '{suggestion}'). "
                "Verifique em guiadosquadrinhos.com o título brasileiro oficial."
            )
            break

    # title must not be "Series #N" pattern
    title = meta.get("title", "").strip()
    if _SERIES_NUMBER_PATTERN.match(title):
        errors.append(
            f"metadados.title parece não pesquisado: '{title}'. "
            "Deve ser o título individual da edição, não 'Serie #N'."
        )

    # Closed list: publisher
    publisher = meta.get("publisher", "")
    if publisher and publisher not in VALID_PUBLISHERS:
        errors.append(
            f"metadados.publisher inválido: '{publisher}'. "
            f"Valores aceitos: {sorted(VALID_PUBLISHERS)}"
        )

    # Closed list: format
    fmt = meta.get("format", "")
    if fmt and fmt not in VALID_FORMATS:
        errors.append(
            f"metadados.format inválido: '{fmt}'. "
            f"Valores aceitos: {sorted(VALID_FORMATS)}"
        )

    # Closed list: status
    status = meta.get("status", "")
    if status and status not in VALID_STATUS:
        errors.append(
            f"metadados.status inválido: '{status}'. "
            f"Valores aceitos: {sorted(VALID_STATUS)}"
        )

    # Closed list: seriesgroup (empty string is valid)
    sg = meta.get("seriesgroup", "")
    if sg not in VALID_SERIES_GROUPS:
        errors.append(
            f"metadados.seriesgroup inválido: '{sg}'. "
            f"Valores aceitos: {sorted(v for v in VALID_SERIES_GROUPS if v)}"
        )

    # Summary length
    summary = meta.get("summary", "").strip()
    if summary and len(summary) < 30:
        errors.append(
            f"metadados.summary muito curta ({len(summary)} chars). Mínimo: 30."
        )

    # tags must include all characters from characters field
    characters = meta.get("characters", "").strip()
    tags = meta.get("tags", "").strip()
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

    # At least one source URL
    all_urls = (
        fontes.get("creditos", [])
        + fontes.get("sinopse", [])
        + fontes.get("personagens", [])
    )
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
    p_val.add_argument("json", help="Path to the JSON file")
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
