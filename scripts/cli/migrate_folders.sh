#!/usr/bin/env bash

source "$(dirname "${BASH_SOURCE[0]}")/log.sh" "$(basename "${BASH_SOURCE[0]}" .sh)"
log_note "invoked: $0 $*"
set -euo pipefail

MODE=""
MANIFEST=""
case "${1:-}" in
    --audit)    MODE="audit" ;;
    --dry-run)  MODE="dry-run"; MANIFEST="${2:-}" ;;
    --apply)    MODE="apply";   MANIFEST="${2:-}" ;;
    *)          MODE=""; ;;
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
from scripts.cli.progress import log, beat

MODE = sys.argv[1]
MANIFEST = sys.argv[2]
LIBRARY = os.path.realpath(config.LIBRARY_DIR)
APPLY = MODE == "apply"

SUFFIX = re.compile(r"^(?P<base>.*?)\s*\((?P<y>\d{4})(?P<a>-(?P<end>\d{4})?)?\)$")

END_KEYS = ("volume", "publication_run", "status", "name")


def split_folder(name):
    """-> (base, suffix) where suffix is '' or '(1990)' / '(2019-)' / '(2019-2024)'."""
    m = SUFFIX.match(name)
    if not m:
        return name, ""
    return m.group("base"), f"({m.group('y')}{m.group('a') or ''})"


def expected_suffix(volume, year_end, status):
    """Year suffix rules from docs/folder-structure.md."""
    if not volume:
        return None
    if status == "Continuing":
        return f"({volume}-)"
    if status == "Ended":
        if year_end and str(year_end) != str(volume):
            return f"({volume}-{year_end})"
        return f"({volume})"
    return None


def year_end_of(meta):
    """End year from publication_run ('2019-2024' -> '2024'); '' when unknown."""
    pr = str(meta.get("publication_run") or "").strip()
    if "-" in pr:
        end = pr.split("-", 1)[1].strip()
        if end.isdigit():
            return end
    return ""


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
    """Resolve rel against LIBRARY and refuse anything outside it."""
    full = os.path.realpath(os.path.join(LIBRARY, rel))
    if full != LIBRARY and not full.startswith(LIBRARY + os.sep):
        return None
    return full



log(f"[-->] migrar_pastas ({MODE}): library={LIBRARY}")
if MODE == "audit":
    checked = mismatches = 0
    lines = []
    for root, dirs, files in os.walk(LIBRARY):
        dirs.sort()
        if "series.json" not in files:
            continue
        rel = os.path.relpath(root, LIBRARY)
        checked += 1
        try:
            meta = load_json(os.path.join(root, "series.json")).get("metadata", {})
        except (json.JSONDecodeError, OSError) as e:
            lines.append(f"[ERROR]      {rel} | series.json ilegível: {e}")
            mismatches += 1
            continue

        volume = str(meta.get("volume") or "").strip()
        status = str(meta.get("status") or "").strip()
        pub = str(meta.get("publication_run") or "").strip()
        base, suffix = split_folder(os.path.basename(root))

        if status not in ("Continuing", "Ended"):
            lines.append(f"[AUDIT]     {rel} | status inválido: {status!r}")
            mismatches += 1
            continue
        if not volume:
            lines.append(f"[AUDIT]     {rel} | volume ausente")
            mismatches += 1
            continue

        expected = expected_suffix(volume, year_end_of(meta), status)
        actual = suffix
        if expected != actual:
            lines.append(
                f"[AUDIT]     {rel} | status={status} volume={volume} "
                f"publication_run={pub or '-'} suffix={actual or '-'} esperado={expected}"
            )
            mismatches += 1

    log(f"[-->] migrar_pastas audit: {checked} pasta(s) verificada(s), {mismatches} divergente(s)")
    for line in lines:
        print(line)
    if not lines:
        print("[OK]        todas as pastas com series.json conferem")
    print()
    print("=== migrar_pastas (audit) ===")
    print(f"library:    {LIBRARY}")
    print(f"verificadas:{checked}")
    print(f"divergentes:{mismatches}")
    sys.exit(0 if mismatches == 0 else 2)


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

ALLOWED_KEYS = ("path", "new_folder", "new_path") + END_KEYS

for i, it in enumerate(items):
    if not isinstance(it, dict) or not str(it.get("path", "")).strip():
        print(f"[ERROR] item {i} sem 'path' válido", file=sys.stderr)
        sys.exit(1)
    for key in it:
        if key not in ALLOWED_KEYS:
            print(f"[ERROR] item {i} chave desconhecida: {key}", file=sys.stderr)
            sys.exit(1)
    if str(it.get("new_folder") or "").strip() and str(it.get("new_path") or "").strip():
        print(f"[ERROR] item {i}: new_folder e new_path são mutuamente exclusivos",
              file=sys.stderr)
        sys.exit(1)


plan = []          # dicts: src, dst, rel, newrel, meta_updates, has_series, rename
errors = []

for i, it in enumerate(items):
    rel = str(it["path"]).strip().strip("/")
    src = safe_path(rel)
    if src is None:
        errors.append(f"[ERROR]      {rel} | caminho fora de LIBRARY_DIR")
        continue
    if not os.path.isdir(src):
        errors.append(f"[ERROR]      {rel} | pasta não existe")
        continue

    new_folder = str(it.get("new_folder") or "").strip()
    new_path = str(it.get("new_path") or "").strip()
    if new_folder and ("/" in new_folder or "\\" in new_folder or new_folder in (".", "..")):
        errors.append(f"[ERROR]      {rel} | new_folder inválido: {new_folder!r}")
        continue

    if new_path:
        dst = safe_path(new_path)
        if dst is None:
            errors.append(f"[ERROR]      {rel} | new_path fora de LIBRARY_DIR")
            continue
        if not os.path.basename(dst) or os.path.basename(dst) in (".", ".."):
            errors.append(f"[ERROR]      {rel} | new_path inválido: {new_path!r}")
            continue
        parent = os.path.dirname(dst)
        if os.path.exists(parent) and not os.path.isdir(parent):
            errors.append(f"[ERROR]      {rel} | novo diretório pai é um arquivo: {os.path.relpath(parent, LIBRARY)}")
            continue
    else:
        dst = os.path.join(os.path.dirname(src), new_folder) if new_folder else src

    rename = dst != src

    sj = os.path.join(src, "series.json")
    has_series = os.path.isfile(sj)
    meta = {}
    if has_series:
        try:
            meta = load_json(sj).get("metadata", {})
        except (json.JSONDecodeError, OSError) as e:
            errors.append(f"[ERROR]      {rel} | series.json ilegível: {e}")
            continue

    updates = {}
    bad_value = False
    for key in END_KEYS:
        if key in it and it[key] is not None:
            new = str(it[key])
            if key == "name" and not new.strip():
                errors.append(f"[ERROR]      {rel} | 'name' vazio")
                bad_value = True
                break
            old = str(meta.get(key) or "")
            if new != old:
                updates[key] = new
    if bad_value:
        continue

    if "volume" in updates and "year" in meta and meta.get("year") is not None:
        new_year = updates["volume"]
        new_year = int(new_year) if str(new_year).isdigit() else new_year
        if str(meta.get("year")) != str(new_year):
            updates["year"] = new_year

    if updates and not has_series:
        errors.append(
            f"[ERROR]      {rel} | quer gravar {', '.join(sorted(updates))} "
            "mas não há series.json"
        )
        continue

    if rename and os.path.exists(dst):
        errors.append(f"[ERROR]      {rel} | destino já existe: {os.path.basename(dst)}")
        continue

    merged = dict(meta)
    merged.update(updates)
    if has_series:
        exp = expected_suffix(
            str(merged.get("volume") or "").strip(),
            year_end_of(merged),
            str(merged.get("status") or "").strip(),
        )
        want = os.path.basename(dst)
        if exp is not None:
            _, suffix = split_folder(want)
            if suffix != exp:
                errors.append(
                    f"[ERROR]      {rel} | pasta {want!r} não bate com "
                    f"volume={merged.get('volume')} publication_run={merged.get('publication_run')} "
                    f"status={merged.get('status')} (esperado {exp})"
                )
                continue

    plan.append(
        {
            "src": src,
            "dst": dst,
            "rel": rel,
            "newrel": os.path.relpath(dst, LIBRARY),
            "rename": rename,
            "updates": updates,
            "has_series": has_series,
        }
    )


n_rename = n_series = n_same = 0
out = []

for pi, p in enumerate(plan, 1):
    beat(pi, len(plan), "item")
    if p["rename"]:
        n_rename += 1
        out.append(f"[RENOMEAR]  {p['rel']} -> {p['newrel']}")
        if APPLY:
            try:
                parent = os.path.dirname(p["dst"])
                if parent and not os.path.isdir(parent):
                    os.makedirs(parent, exist_ok=True)
                os.rename(p["src"], p["dst"])
            except OSError as e:
                out[-1] = f"[ERROR]      {p['rel']} | rename falhou: {e}"
                errors.append(out[-1])
                n_rename -= 1
                continue
            p["src"] = p["dst"]

    if p["updates"]:
        n_series += 1
        sj = os.path.join(p["src"], "series.json")
        try:
            data = load_json(sj)
        except (json.JSONDecodeError, OSError) as e:
            out.append(f"[ERROR]      {p['newrel']} | series.json ilegível: {e}")
            errors.append(out[-1])
            n_series -= 1
            continue
        changes = ", ".join(
            f"{k}: {data.get('metadata', {}).get(k) or '-'} -> {v}"
            for k, v in sorted(p["updates"].items())
        )
        data.setdefault("metadata", {}).update(p["updates"])
        if APPLY:
            try:
                dump_json(sj, data)
            except OSError as e:
                out.append(f"[ERROR]      {p['newrel']} | escrita falhou: {e}")
                errors.append(out[-1])
                n_series -= 1
                continue
        out.append(f"[SERIES]    {p['newrel']} | {changes}")

    if not p["rename"] and not p["updates"]:
        n_same += 1
        out.append(f"[OK]        {p['rel']} | sem alterações")

    if p["rename"] and not p["has_series"]:
        out.append(f"[WARN]     {p['newrel']} | sem series.json (nada para gravar)")

log(f"[ OK] migrar_pastas: renames={n_rename} series={n_series} sem_mudanca={n_same} erros={len(errors)}")
for line in out:
    print(line)
for line in errors:
    print(line)

print()
print("=== migrar_pastas summary ===")
print(f"mode:       {'apply' if APPLY else 'dry-run'}")
print(f"manifest:   {MANIFEST}")
print(f"library:    {LIBRARY}")
print(f"itens:      {len(plan) + len(errors)}")
print(f"renames:    {n_rename}")
print(f"series.json:{n_series}")
print(f"sem mudanca:{n_same}")
print(f"erros:      {len(errors)}")
sys.exit(0 if not errors else 2)
PYEOF
