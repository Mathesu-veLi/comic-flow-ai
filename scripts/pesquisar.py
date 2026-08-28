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

# ---------------------------------------------------------------------------
# Closed lists
# ---------------------------------------------------------------------------

VALID_PUBLISHERS = {"DC Comics", "Panini Comics", "Eaglemoss Collections"}

VALID_FORMATS = {
    "Single Issue", "TPB", "Annual", "Omnibus",
    "Absolute", "One-Shot", "Graphic Novel",
}

VALID_SERIES_GROUPS = {
    "Pré-Crise", "Pós-Crise", "Os Novos 52", "Renascimento",
    "Fronteira Infinita", "Dawn of DC", "DC All In",
    "DC All In, Absolute Universe", "Elseworlds / Black Label",
    "",  # empty is allowed
}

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
# JSON template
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


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_modelo(_args):
    """Print the JSON template to stdout."""
    print(json.dumps(TEMPLATE, ensure_ascii=False, indent=2))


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

    # Required non-empty fields
    for field in ("title", "year", "publisher", "format", "summary"):
        val = meta.get(field, "").strip()
        if not val:
            errors.append(f"Campo obrigatório vazio: metadados.{field}")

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
            # Not an error — router will create the folder. Just a warning.
            pass  # new nucleus — router handles creation automatically

    return errors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Research JSON management.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("modelo", help="Print JSON template").set_defaults(func=cmd_modelo)

    p_criar = sub.add_parser("criar", help="Create blank JSON for a raw file")
    p_criar.add_argument("file", help="Path to the raw file")
    p_criar.set_defaults(func=cmd_criar)

    p_val = sub.add_parser("validar", help="Validate a research JSON")
    p_val.add_argument("json", help="Path to the JSON file")
    p_val.set_defaults(func=cmd_validar)

    p_ver = sub.add_parser("verificar", help="Check if CBZ already exists on disk")
    p_ver.add_argument("file", help="Path to the original raw file")
    p_ver.set_defaults(func=cmd_verificar)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
