#!/usr/bin/env bash
# limpar_orfaos.sh — remove leftover junk from LIBRARY_DIR.
#
# The repair/restore scripts write a temporary file next to the target CBZ and
# only `os.replace()` it into place on success. If a run is interrupted (power
# loss, Ctrl-C, full disk) the temporary stays behind. Over time the library
# accumulates several kinds of debris that no other CLI touches:
#
#   TMP    <name>.cbz.tmp / <name>.cbz.tmp2 / <name>.cbz.corrupted
#          Abandoned partial rewrites. Deleted ONLY after the sibling
#          <name>.cbz exists and passes verificar_cbz.sh — the junk is never
#          the last copy of anything.
#   TEMP   random unnamed files such as `zigmX0sr` (no extension, no dot).
#          mkstemp leftovers; there is no sibling to check.
#   XML    a loose ComicInfo.xml file sitting next to the CBZs. The real one
#          lives inside every CBZ; a loose copy is an extraction accident.
#   DIR    empty directories (e.g. a character folder left behind after its
#          only series moved away).
#   BAK    <name>.cbz.bak — the pre-rewrite copy kept by reparar_cbz /
#          restaurar_cbz. These ARE meaningful rollback points and are skipped
#          unless you pass --com-backup.
#   OUTRO  a file whose extension the pipeline does not recognize at all.
#          Reported, never deleted, unless you pass --com-desconhecidos.
#
# Deliberately never touched: .cbz / .cbr / .zip / .rar / .pdf, .json,
# .log, series.json — and anything outside LIBRARY_DIR.
#
# Usage:
#   ./scripts/cli/limpar_orfaos.sh                  # dry-run (default)
#   ./scripts/cli/limpar_orfaos.sh --aplicar        # delete TMP/TEMP/XML/DIR
#   ./scripts/cli/limpar_orfaos.sh --aplicar --com-backup
#                                                   # also delete *.cbz.bak
#   ./scripts/cli/limpar_orfaos.sh --aplicar --com-desconhecidos
#                                                   # also delete OUTRO files
#
# Output: one line per candidate (`[ACHOU]` in dry-run, `[REMOVIDO]` when
# applied, `[MANTIDO]` when a safety check refused), then a summary.
# Exit codes:
#   0 — completed
#   1 — usage / fatal error

set -euo pipefail

MODE="dry"
COM_BAK=0
COM_DESC=0
for arg in "$@"; do
    case "$arg" in
        --aplicar)            MODE="apply" ;;
        --dry-run)            MODE="dry" ;;
        --com-backup)         COM_BAK=1 ;;
        --com-desconhecidos)  COM_DESC=1 ;;
        -h|--help)            sed -n '2,41p' "$0"; exit 0 ;;
        *) echo "uso: $0 [--aplicar] [--dry-run] [--com-backup] [--com-desconhecidos]" >&2; exit 1 ;;
    esac
done

cd "$(dirname "$0")/../.."

source .venv/bin/activate 2>/dev/null || true

python3 - "$MODE" "$COM_BAK" "$COM_DESC" << 'PYEOF'
import os
import re
import subprocess
import sys

sys.path.insert(0, os.getcwd())
import config

MODE = sys.argv[1]
COM_BAK = sys.argv[2] == "1"
COM_DESC = sys.argv[3] == "1"
APPLY = MODE == "apply"
LIBRARY = os.path.realpath(config.LIBRARY_DIR)
VERIFY = os.path.join(os.getcwd(), "scripts", "cli", "verificar_cbz.sh")

RANDOM_TMP = re.compile(r"^zi[A-Za-z0-9]{6}$")
# .cbz.tmp / .cbz.tmp2 / .cbz.corrupted (abandoned partial rewrites) and
# .cbz.reparar.tmp (reparar_cbz.sh's own candidate file, if a run died).
PARTIAL = re.compile(r"\.(?:cbz\.(?:tmp2?|corrupted)|reparar\.tmp)$")
KEEP_EXT = (".cbz", ".cbr", ".zip", ".rar", ".pdf", ".json", ".log")


def human(n):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TiB"


def under_library(p):
    return p == LIBRARY or p.startswith(LIBRARY + os.sep)


def cbz_passes(cbz_path):
    """True only when the sibling CBZ exists and verificar_cbz.sh accepts it."""
    if not os.path.isfile(cbz_path):
        return False, "sem .cbz herdeiro"
    try:
        r = subprocess.run([VERIFY, cbz_path], capture_output=True, text=True)
    except Exception as exc:                                   # pragma: no cover
        return False, f"verificar_cbz falhou: {exc}"
    if r.returncode != 0:
        first = next((l for l in r.stdout.splitlines() if l.strip()), "")
        return False, f"herdeiro reprovado: {first[:70]}"
    return True, ""


files = []          # (path, category)
dirs = []
for root, _dirs, names in os.walk(LIBRARY):
    for n in names:
        p = os.path.join(root, n)
        if not under_library(p):
            continue
        if n.endswith(".cbz.bak"):
            files.append((p, "BAK"))
        elif PARTIAL.search(n):
            files.append((p, "TMP"))
        elif RANDOM_TMP.match(n):
            files.append((p, "TEMP"))
        elif n == "ComicInfo.xml":
            files.append((p, "XML"))
        elif n.lower().endswith(KEEP_EXT):
            continue
        else:
            files.append((p, "OUTRO"))     # reported, never deleted
    dirs.append(root)
dirs.sort(key=lambda d: -d.count(os.sep))

removed = kept = found = 0
total_bytes = 0.0

for path, cat in sorted(files, key=lambda x: (x[1], x[0])):
    if cat == "OUTRO" and not COM_DESC:
        print(f"[MANTIDO] OUTRO {os.path.relpath(path, LIBRARY)} "
              "| extensão desconhecida — não toco em nada que não reconheço "
              "(use --com-desconhecidos)")
        continue
    if cat == "BAK" and not COM_BAK:
        continue
    found += 1
    size = os.path.getsize(path)
    rel = os.path.relpath(path, LIBRARY)
    where = "ACHOU   " if not APPLY else ""

    if cat in ("TMP", "BAK"):
        # refuse to touch the junk unless a healthy CBZ already covers it
        if cat == "BAK":
            target = path[: -len(".bak")]
        elif path.endswith(".reparar.tmp"):
            target = path[: -len(".reparar.tmp")]
        else:
            target = re.sub(r"\.cbz\.(?:tmp2?|corrupted)$", ".cbz", path)
        ok, why = cbz_passes(target)
        if not ok:
            print(f"[MANTIDO] {cat} {rel} ({human(size)}) | {why}")
            kept += 1
            continue

    if APPLY:
        try:
            os.remove(path)
        except OSError as exc:
            print(f"[MANTIDO] {cat} {rel} | falhou: {exc}")
            kept += 1
            continue
        removed += 1
        total_bytes += size
        print(f"[REMOVIDO] {cat} {rel} ({human(size)})")
    else:
        print(f"[{where}] {cat} {rel} ({human(size)})")

if APPLY:
    for d in dirs:
        if d == LIBRARY or not under_library(d) or not os.path.isdir(d):
            continue
        try:
            if not os.listdir(d):
                os.rmdir(d)
                removed += 1
                print(f"[REMOVIDO] DIR {os.path.relpath(d, LIBRARY)}/ (vazio)")
        except OSError as exc:
            print(f"[MANTIDO] DIR {os.path.relpath(d, LIBRARY)}/ | {exc}")
            kept += 1
else:
    for d in dirs:
        if d != LIBRARY and under_library(d) and not os.listdir(d):
            found += 1
            print(f"[ACHOU   ] DIR {os.path.relpath(d, LIBRARY)}/ (vazio)")

print()
print("=== limpar_orfaos ===")
print(f"modo:       {'aplicar' if APPLY else 'dry-run (nada foi apagado)'}")
print(f"candidatos: {found}")
print(f"removidos:  {removed}")
print(f"mantidos:   {kept}")
if APPLY:
    print(f"espaço:     {human(total_bytes)} liberado")
print(f"backups .bak: {'incluídos (--com-backup)' if COM_BAK else 'NÃO tocados (padrão)'}")
print(f"desconhecidos: {'incluídos (--com-desconhecidos)' if COM_DESC else 'NÃO tocados (padrão)'}")
sys.exit(0)
PYEOF
