#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail
export PYTHONUNBUFFERED=1

MODE=""
MANIFEST=""
case "${1:-}" in
    --audit)   MODE="audit" ;;
    --dry-run) MODE="dry-run"; MANIFEST="${2:-}" ;;
    --apply)   MODE="apply";   MANIFEST="${2:-}" ;;
    *)         MODE=""; ;;
esac

if [ -z "$MODE" ] || { [ "$MODE" != "audit" ] && [ -z "$MANIFEST" ]; }; then
    echo "Usage: $0 --audit | --dry-run <manifest.json> | --apply <manifest.json>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$MODE" "$MANIFEST" << 'PYEOF'
import json
import os
import re
import sys

sys.path.insert(0, os.getcwd())
import config
from scripts.util.logger import get_logger
from scripts.cli.progress import log, beat
from scripts.conversion.process_cbz import ensure_series_json

MODE = sys.argv[1]
MANIFEST = sys.argv[2]
LIBRARY = os.path.realpath(config.LIBRARY_DIR)
APPLY = MODE == "apply"
AUDIT = MODE == "audit"

SUFFIX = re.compile(r"^(?P<base>.*?)\s*\((?P<y>\d{4})(?P<a>-(?P<end>\d{4})?)?\)$")

DEFAULTS = {
    "name": None,          # -> folder base name
    "publisher": "DC Comics",
    "volume": None,        # -> folder suffix year
    "status": None,        # -> folder suffix shape
    "year_end": None,      # -> folder suffix end year
    "booktype": "Print",
    "total_issues": None,
    "character": None,
    "nucleus": None,
    "description": "",
}
ALLOWED_KEYS = ("path",) + tuple(DEFAULTS)


def split_folder(name):
    """-> (base, suffix) where suffix is '' or '(1990)' / '(2019-)' / '(2019-2024)'."""
    m = SUFFIX.match(name)
    if not m:
        return name, ""
    return m.group("base"), f"({m.group('y')}{m.group('a') or ''})"


def parse_suffix(name):
    """volume/status/year_end implied by a folder name (docs/folder-structure.md)."""
    m = SUFFIX.match(name)
    if not m:
        return None
    volume = m.group("y")
    if m.group("end"):
        return {"volume": volume, "status": "Ended", "year_end": m.group("end")}
    if m.group("a"):                       # "(2019-)" open run
        return {"volume": volume, "status": "Continuing", "year_end": ""}
    return {"volume": volume, "status": "Ended", "year_end": ""}   # "(2019)"


def expected_suffix(volume, year_end, status):
    if not volume:
        return None
    if status == "Continuing":
        return f"({volume}-)"
    if status == "Ended":
        if year_end and str(year_end) != str(volume):
            return f"({volume}-{year_end})"
        return f"({volume})"
    return None


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def dump_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def safe_path(rel):
    full = os.path.realpath(os.path.join(LIBRARY, rel))
    if full != LIBRARY and not full.startswith(LIBRARY + os.sep):
        return None
    return full


def has_cbz(folder):
    try:
        return any(f.lower().endswith(".cbz") for f in os.listdir(folder))
    except OSError:
        return False



if AUDIT:
    lines = []
    checked = 0
    targets = []
    for root, dirs, files in os.walk(LIBRARY):
        if "series.json" in files:
            continue
        if os.path.basename(root) == "_oneshots":
            continue
        if not has_cbz(root):
            continue
        targets.append(root)
    log(f"[-->] gerar_series_json (audit): {len(targets)} pastas candidatas em {LIBRARY}")
    for root in targets:
        checked += 1
        beat(checked, len(targets), "pasta")
        lines.append(f"[FALTA]     {os.path.relpath(root, LIBRARY)}")
    for line in lines:
        print(line, flush=True)
    if not lines:
        print("[OK]        todas as pastas com CBZ têm series.json")
    print()
    print("=== gerar_series_json (audit) ===")
    print(f"library:    {LIBRARY}")
    print(f"verificadas:{checked}")
    print(f"sem arquivo:{len(lines)}")
    sys.exit(0 if not lines else 2)


if not MANIFEST or not os.path.isfile(MANIFEST):
    print(f"[ERROR] manifest não encontrado: {MANIFEST}", file=sys.stderr)
    sys.exit(1)

try:
    manifest = load_json(MANIFEST)
except (json.JSONDecodeError, OSError) as e:
    print(f"[ERROR] manifest inválido: {e}", file=sys.stderr)
    sys.exit(1)

items = manifest.get("items")
if not isinstance(items, list) or not items:
    print("[ERROR] manifest sem lista 'items'", file=sys.stderr)
    sys.exit(1)

for i, it in enumerate(items):
    if not isinstance(it, dict) or not str(it.get("path", "")).strip():
        print(f"[ERROR] item {i} sem 'path' válido", file=sys.stderr)
        sys.exit(1)
    for key in it:
        if key not in ALLOWED_KEYS:
            print(f"[ERROR] item {i} chave desconhecida: {key}", file=sys.stderr)
            sys.exit(1)


plan = []
errors = []

for i, it in enumerate(items):
    rel = str(it["path"]).strip().strip("/")
    folder = safe_path(rel)
    if folder is None:
        errors.append(f"[ERROR]      {rel} | caminho fora de LIBRARY_DIR")
        continue
    if not os.path.isdir(folder):
        errors.append(f"[ERROR]      {rel} | pasta não existe")
        continue
    if not has_cbz(folder):
        errors.append(f"[ERROR]      {rel} | sem arquivos .cbz (não é uma pasta de série)")
        continue

    sj = os.path.join(folder, "series.json")
    if os.path.exists(sj):
        plan.append({"rel": rel, "skip": True, "reason": "existe"})
        continue

    fname = os.path.basename(folder)
    base, folder_suffix = split_folder(fname)
    implied = parse_suffix(fname)
    if implied is None:
        errors.append(
            f"[ERROR]      {rel} | nome sem sufixo de ano '(1990)' / '(2019-)' / '(2019-2024)' "
            "— informe volume/status/year_end explicitamente"
        )
        continue

    merged = dict(DEFAULTS)
    merged.update(implied)
    for k in DEFAULTS:
        if it.get(k) is not None:
            merged[k] = it[k]
    if merged["name"] is None:
        merged["name"] = base

    volume = str(merged["volume"]).strip()
    status = str(merged["status"]).strip()
    year_end = str(merged["year_end"] or "").strip()

    if not volume.isdigit():
        errors.append(f"[ERROR]      {rel} | volume inválido: {volume!r}")
        continue
    if status not in ("Continuing", "Ended"):
        errors.append(f"[ERROR]      {rel} | status inválido: {status!r} (Continuing|Ended)")
        continue
    if not str(merged["name"]).strip():
        errors.append(f"[ERROR]      {rel} | name vazio")
        continue
    ti = merged["total_issues"]
    if ti is not None and not (isinstance(ti, int) and not isinstance(ti, bool) and ti >= 0):
        errors.append(f"[ERROR]      {rel} | total_issues inválido: {ti!r}")
        continue

    exp = expected_suffix(volume, year_end, status)
    if exp is not None and exp != folder_suffix:
        errors.append(
            f"[ERROR]      {rel} | volume={volume} status={status} year_end={year_end or '-'} "
            f"implica sufixo {exp} mas a pasta tem {folder_suffix or '-'} "
            "(renomeie com migrate_folders.sh ou corrija o manifest)"
        )
        continue

    plan.append({
        "rel": rel,
        "folder": folder,
        "skip": False,
        "values": {
            "series": str(merged["name"]).strip(),
            "publisher": str(merged["publisher"]).strip() or "DC Comics",
            "volume": volume,
            "status": status,
            "year_end": year_end if status == "Ended" else "",
            "format": str(merged["booktype"]).strip() or "Print",
            "summary": str(merged["description"] or ""),
            "character": merged["character"],
            "nucleus": merged["nucleus"],
            "total_issues": merged["total_issues"],
        },
        "publication_run": expected_suffix(volume, year_end, status)[1:-1],
    })


log = get_logger("gerar_series_json")
n_created = n_existing = 0
out = []

print(f"[-->] plano: {len(plan)} itens ({'apply' if APPLY else 'dry-run'})", flush=True)
for pi, p in enumerate(plan, 1):
    beat(pi, len(plan), "item")
    if p["skip"]:
        n_existing += 1
        out.append(f"[EXISTS]    {p['rel']} | já tem series.json (use migrate_folders.sh)")
        continue

    v = p["values"]
    if APPLY:
        try:
            ensure_series_json(p["folder"], v, log)
            sj = os.path.join(p["folder"], "series.json")
            data = load_json(sj)
            if v["total_issues"] is not None:
                data["metadata"]["total_issues"] = v["total_issues"]
                dump_json(sj, data)
        except OSError as e:
            out.append(f"[ERROR]      {p['rel']} | escrita falhou: {e}")
            errors.append(out[-1])
            continue
    n_created += 1
    out.append(
        f"[CRIAR]     {p['rel']} | name={v['series']!r} volume={v['volume']} "
        f"status={v['status']} run={p['publication_run']} "
        f"issues={v['total_issues']} "
        f"character={v['character']!r} nucleus={v['nucleus']!r}"
    )

for line in out:
    print(line)
for line in errors:
    print(line)

print()
print("=== gerar_series_json summary ===")
print(f"mode:       {'apply' if APPLY else 'dry-run'}")
print(f"manifest:   {MANIFEST}")
print(f"library:    {LIBRARY}")
print(f"itens:      {len(plan) + len(errors)}")
print(f"criados:    {n_created}")
print(f"existentes: {n_existing}")
print(f"erros:      {len(errors)}")
sys.exit(0 if not errors else 2)
PYEOF
