#!/usr/bin/env bash
# migrate_folders.sh — Rename series folders and keep series.json in sync.
#
# Use it when research retroactively fixes a series' end year (year_end) or
# status: folder names must follow the "Year suffix rules" in
# docs/folder-structure.md and series.json must agree with them.
#
# Usage:
#   ./scripts/cli/migrate_folders.sh --audit
#       Scan every folder that has a series.json under LIBRARY_DIR and report
#       folders whose name does not match metadata.status /
#       metadata.publication_run / metadata.volume. Never writes.
#
#   ./scripts/cli/migrate_folders.sh --dry-run <manifest.json>
#   ./scripts/cli/migrate_folders.sh --apply   <manifest.json>
#       Plan / perform the renames and metadata updates listed in the manifest.
#
# Manifest format (JSON):
#   {
#     "items": [
#       {
#         "path":            "Lanternas/Lanterna Verde (1990)",
#         "new_folder":      "Lanterna Verde (1990-2004)",   // optional
#         "volume":          "1990",                          // optional
#         "publication_run": "1990-2004",                      // optional
#         "status":          "Ended",                          // optional
#         "name":            "Lanterna Verde"                  // optional
#       }
#     ]
#   }
#   "path" is relative to LIBRARY_DIR. All other keys are optional and are
#   only written when they differ from the current value.
#
#   "name" corrects series.json metadata.name — the editorial series name,
#   which may legitimately differ from the folder (folders replace ":" with
#   " - ", so `Batman - Silencio (2015)` carries name `Batman: Silêncio`).
#   generate_series_json.sh only creates series.json and explicitly defers field
#   corrections to this script.
#
#   "new_folder" renames within the current parent directory.
#   "new_path"   (alternative, mutually exclusive with new_folder) moves the
#                folder to a full path relative to LIBRARY_DIR — use it when
#                the router would place a series somewhere else entirely,
#                e.g. move a stray root-level series folder into its
#                character folder. Missing parent directories are created.
#
# Safety:
#   - refuses paths that resolve outside LIBRARY_DIR
#   - refuses to overwrite an existing folder
#   - --dry-run writes nothing
#
# Output: one line per item ([RENOMEAR] / [SERIES] / [OK] / [ERRO]), summary.
# Exit codes:
#   0 — success (audit clean / migration applied)
#   1 — usage or fatal error
#   2 — completed with per-item errors (or audit found mismatches)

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

MODE = sys.argv[1]
MANIFEST = sys.argv[2]
LIBRARY = os.path.realpath(config.LIBRARY_DIR)
APPLY = MODE == "apply"

# "(1990)" / "(2019-)" / "(2019-2024)"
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


# ---------------------------------------------------------------------------
# audit
# ---------------------------------------------------------------------------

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
            lines.append(f"[ERRO]      {rel} | series.json ilegível: {e}")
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

# ---------------------------------------------------------------------------
# manifest load
# ---------------------------------------------------------------------------

if not MANIFEST or not os.path.isfile(MANIFEST):
    print(f"[ERRO] manifest não encontrado: {MANIFEST}", file=sys.stderr)
    sys.exit(1)

try:
    manifest = load_json(MANIFEST)
except (json.JSONDecodeError, OSError) as e:
    print(f"[ERRO] manifest inválido: {e}", file=sys.stderr)
    sys.exit(1)

items = manifest.get("items")
if not isinstance(items, list) or not items:
    print("[ERRO] manifest sem lista 'items'", file=sys.stderr)
    sys.exit(1)

ALLOWED_KEYS = ("path", "new_folder", "new_path") + END_KEYS

for i, it in enumerate(items):
    if not isinstance(it, dict) or not str(it.get("path", "")).strip():
        print(f"[ERRO] item {i} sem 'path' válido", file=sys.stderr)
        sys.exit(1)
    for key in it:
        if key not in ALLOWED_KEYS:
            print(f"[ERRO] item {i} chave desconhecida: {key}", file=sys.stderr)
            sys.exit(1)
    if str(it.get("new_folder") or "").strip() and str(it.get("new_path") or "").strip():
        print(f"[ERRO] item {i}: new_folder e new_path são mutuamente exclusivos",
              file=sys.stderr)
        sys.exit(1)

# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------

plan = []          # dicts: src, dst, rel, newrel, meta_updates, has_series, rename
errors = []

for i, it in enumerate(items):
    rel = str(it["path"]).strip().strip("/")
    src = safe_path(rel)
    if src is None:
        errors.append(f"[ERRO]      {rel} | caminho fora de LIBRARY_DIR")
        continue
    if not os.path.isdir(src):
        errors.append(f"[ERRO]      {rel} | pasta não existe")
        continue

    new_folder = str(it.get("new_folder") or "").strip()
    new_path = str(it.get("new_path") or "").strip()
    if new_folder and ("/" in new_folder or "\\" in new_folder or new_folder in (".", "..")):
        errors.append(f"[ERRO]      {rel} | new_folder inválido: {new_folder!r}")
        continue

    if new_path:
        dst = safe_path(new_path)
        if dst is None:
            errors.append(f"[ERRO]      {rel} | new_path fora de LIBRARY_DIR")
            continue
        if not os.path.basename(dst) or os.path.basename(dst) in (".", ".."):
            errors.append(f"[ERRO]      {rel} | new_path inválido: {new_path!r}")
            continue
        parent = os.path.dirname(dst)
        if os.path.exists(parent) and not os.path.isdir(parent):
            errors.append(f"[ERRO]      {rel} | novo diretório pai é um arquivo: {os.path.relpath(parent, LIBRARY)}")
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
            errors.append(f"[ERRO]      {rel} | series.json ilegível: {e}")
            continue

    updates = {}
    bad_value = False
    for key in END_KEYS:
        if key in it and it[key] is not None:
            new = str(it[key])
            if key == "name" and not new.strip():
                errors.append(f"[ERRO]      {rel} | 'name' vazio")
                bad_value = True
                break
            old = str(meta.get(key) or "")
            if new != old:
                updates[key] = new
    if bad_value:
        continue

    # series.json `year` mirrors `volume` — process_cbz writes both from the
    # same value, so correcting `volume` must not leave a stale `year` behind.
    # Derived, never researched, so it is not a manifest key.
    if "volume" in updates and "year" in meta and meta.get("year") is not None:
        new_year = updates["volume"]
        new_year = int(new_year) if str(new_year).isdigit() else new_year
        if str(meta.get("year")) != str(new_year):
            updates["year"] = new_year

    if updates and not has_series:
        errors.append(
            f"[ERRO]      {rel} | quer gravar {', '.join(sorted(updates))} "
            "mas não há series.json"
        )
        continue

    if rename and os.path.exists(dst):
        errors.append(f"[ERRO]      {rel} | destino já existe: {os.path.basename(dst)}")
        continue

    # metadata must agree with the folder we are about to produce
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
                    f"[ERRO]      {rel} | pasta {want!r} não bate com "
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

# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

n_rename = n_series = n_same = 0
out = []

for p in plan:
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
                out[-1] = f"[ERRO]      {p['rel']} | rename falhou: {e}"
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
            out.append(f"[ERRO]      {p['newrel']} | series.json ilegível: {e}")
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
                out.append(f"[ERRO]      {p['newrel']} | escrita falhou: {e}")
                errors.append(out[-1])
                n_series -= 1
                continue
        out.append(f"[SERIES]    {p['newrel']} | {changes}")

    if not p["rename"] and not p["updates"]:
        n_same += 1
        out.append(f"[OK]        {p['rel']} | sem alterações")

    if p["rename"] and not p["has_series"]:
        out.append(f"[AVISO]     {p['newrel']} | sem series.json (nada para gravar)")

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
