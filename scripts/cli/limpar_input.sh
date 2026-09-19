#!/usr/bin/env bash
# limpar_input.sh — Batch Phase 2: verify processed raws and delete them.
#
# For every raw file under INPUT_DIR:
#   1. Its pesquisa.json exists AND router says the destination CBZ exists
#      (same check as verificar.sh exit 2 — JA PROCESSADO)
#   2. verificar_cbz.sh passes on that CBZ (its full check — one source of
#      truth; stricter than the old inline copy, so more raws are kept)
#   3. Only then the raw is deleted (refuses paths outside INPUT_DIR)
#
# Files that are not yet processed, have no JSON, or fail CBZ verification
# are left in place and reported.
#
# Usage:
#   ./scripts/cli/limpar_input.sh           # delete verified raws
#   ./scripts/cli/limpar_input.sh --dry-run # report only, delete nothing
#
# Output: one line per file, then a summary block.
# Exit codes:
#   0 — completed (even if some files were kept)
#   1 — usage / fatal error

set -euo pipefail

DRY_RUN=0
if [ "${1:-}" = "--dry-run" ]; then
    DRY_RUN=1
elif [ $# -gt 0 ]; then
    echo "Usage: $0 [--dry-run]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$DRY_RUN" "$0" << 'PYEOF'
import os
import subprocess
import sys

sys.path.insert(0, os.getcwd())
import config
import scripts.router as router

VERIFICAR = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), "verificar_cbz.sh")

DRY_RUN = sys.argv[1] == "1"
INPUT_DIR = os.path.realpath(config.INPUT_DIR)
PROCESSABLE = {".cbz", ".cbr", ".zip", ".rar", ".pdf"}


def json_path_for(raw: str) -> str:
    import scripts.pesquisar as pesquisar
    return pesquisar.json_path_for(raw)


def verify_cbz(path: str) -> list[str]:
    """Run the real verificar_cbz.sh — single source of truth.

    The previous inline copy mirrored only its weak checks (integrity,
    ComicInfo, Summary/Title/Publisher/Format), so a raw could be deleted
    while its CBZ still failed the stricter checks (Title "Series #N",
    Volume, Year, Writer roles, Tags vs Characters, PageCount surplus).
    """
    proc = subprocess.run([VERIFICAR, path], capture_output=True, text=True)
    if proc.returncode == 0:
        return []
    linhas = [l.strip() for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
    erros = [l[2:] if l.startswith("- ") else l for l in linhas[1:]]
    return erros or ["verification failed"]


raws = []
for root_dir, _dirs, files in os.walk(INPUT_DIR):
    for name in sorted(files):
        if os.path.splitext(name)[1].lower() in PROCESSABLE:
            raws.append(os.path.join(root_dir, name))
raws.sort()

deleted = kept = errors_n = 0
lines = []

for raw in raws:
    real_raw = os.path.realpath(raw)
    if not real_raw.startswith(INPUT_DIR + os.sep):
        lines.append(f"KEEP  {os.path.basename(raw)} | outside INPUT_DIR")
        kept += 1
        continue

    jpath = json_path_for(raw)
    if not os.path.exists(jpath):
        lines.append(f"KEEP  {os.path.basename(raw)} | SEM REGISTRO (no pesquisa.json)")
        kept += 1
        continue

    import json as jsonlib
    try:
        with open(jpath) as f:
            pesquisa = jsonlib.load(f)
    except (jsonlib.JSONDecodeError, OSError) as e:
        lines.append(f"KEEP  {os.path.basename(raw)} | invalid JSON: {e}")
        errors_n += 1
        continue

    result = router.resolve(pesquisa)
    if result.get("erro") != "reprocessamento":
        lines.append(f"KEEP  {os.path.basename(raw)} | NAO PROCESSADO (CBZ not at destination)")
        kept += 1
        continue

    destino = result["destino"]
    if not os.path.isfile(destino):
        lines.append(f"KEEP  {os.path.basename(raw)} | destination missing: {destino}")
        errors_n += 1
        continue

    cbz_errors = verify_cbz(destino)
    if cbz_errors:
        lines.append(f"KEEP  {os.path.basename(raw)} | CBZ verify FAILED: {'; '.join(cbz_errors)}")
        errors_n += 1
        continue

    if DRY_RUN:
        lines.append(f"DRY   {os.path.basename(raw)} | would delete (CBZ OK: {destino})")
        deleted += 1
    else:
        try:
            os.remove(raw)
            lines.append(f"DELETED {os.path.basename(raw)} | CBZ OK: {destino}")
            deleted += 1
        except OSError as e:
            lines.append(f"ERROR {os.path.basename(raw)} | delete failed: {e}")
            errors_n += 1

for line in lines:
    print(line)

print()
print("=== limpar_input summary ===")
print(f"mode:       {'dry-run' if DRY_RUN else 'delete'}")
print(f"raws found: {len(raws)}")
print(f"deleted:    {deleted}")
print(f"kept:       {kept}")
print(f"errors:     {errors_n}")
remaining = len(raws) - deleted if not DRY_RUN else len(raws)
print(f"remaining:  {remaining if not DRY_RUN else len(raws)} (re-run check)")
PYEOF
