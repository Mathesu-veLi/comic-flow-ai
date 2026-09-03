#!/usr/bin/env bash
# restaurar_cbz.sh — Rebuild a bloated/corrupt CBZ from a sibling backup file.
#
# A common accident: a CBZ that is really "the good archive plus a pile of
# foreign images" (a temp extraction that got zipped in), often stored
# uncompressed and an order of magnitude larger than its siblings. The original
# good archive is frequently still sitting next to it as `<name>.bak`.
#
# This script rebuilds <cbz> using:
#   * every entry of <backup>, in backup order, with the backup's own
#     compression method and timestamps (so images are never recompressed);
#   * <cbz>'s ComicInfo.xml, preferred because the in-library file is the one
#     the pipeline validated — falling back to <backup>'s if the CBZ has none.
#
# ComicInfo.xml is always written as the FIRST entry, which is what
# verificar_cbz.sh and reparar_cbz.sh require.
#
# The backup is NEVER deleted here unless --apagar-backup is given together
# with --fix, and only after the rebuilt CBZ has passed verification.
#
# Usage:
#   ./scripts/cli/restaurar_cbz.sh --audit <cbz> <backup>
#       Report what a fix would do (sizes, entry counts, ComicInfo source).
#       Read-only. Exit 0 if restorable, 2 if not.
#
#   ./scripts/cli/restaurar_cbz.sh --fix <cbz> <backup> [--apagar-backup]
#       Rebuild <cbz>, verify it, and only then optionally delete <backup>.
#
# Both paths must be regular files inside LIBRARY_DIR.
#
# Output: one line per check ([OK] / [PLANO] / [ERRO]), then a summary.
# Exit codes:
#   0 — clean / restored
#   1 — usage or fatal error
#   2 — not restorable / verification failed

set -euo pipefail

MODE=""
CBZ=""
BACKUP=""
APAGAR=0

while [ $# -gt 0 ]; do
    case "$1" in
        --audit)          MODE="audit" ;;
        --fix)            MODE="fix" ;;
        --apagar-backup)  APAGAR=1 ;;
        -*)               echo "Opção desconhecida: $1" >&2; exit 1 ;;
        *)
            if [ -z "$CBZ" ]; then CBZ="$1"
            elif [ -z "$BACKUP" ]; then BACKUP="$1"
            else echo "Demais argumentos: $1" >&2; exit 1
            fi ;;
    esac
    shift
done

if [ -z "$MODE" ] || [ -z "$CBZ" ] || [ -z "$BACKUP" ]; then
    echo "Usage: $0 --audit <cbz> <backup> | --fix <cbz> <backup> [--apagar-backup]" >&2
    exit 1
fi

if [ "$APAGAR" -eq 1 ] && [ "$MODE" != "fix" ]; then
    echo "ERRO: --apagar-backup só pode ser usado com --fix" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$MODE" "$CBZ" "$BACKUP" "$APAGAR" << 'PYEOF'
import hashlib
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.getcwd())
import config

MODE, CBZ, BACKUP, APAGAR = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
LIBRARY = os.path.realpath(config.LIBRARY_DIR)

lines = []
errors = []


def fail(msg):
    print(f"[ERRO]       {msg}")
    print(f"\n=== restaurar_cbz ({MODE}) ===")
    print("restaurado:  não")
    print(f"erros:       1")
    sys.exit(2)


def under_library(path):
    """Accept absolute, CWD-relative or LIBRARY_DIR-relative paths."""
    p = os.path.realpath(path)
    if not os.path.exists(p):
        alt = os.path.realpath(os.path.join(LIBRARY, path))
        if os.path.exists(alt):
            p = alt
    if not os.path.isfile(p):
        fail(f"arquivo não encontrado: {path}")
    if p != LIBRARY and not p.startswith(LIBRARY + os.sep):
        fail(f"fora de LIBRARY_DIR: {p}")
    return p


cbz = under_library(CBZ)
bak = under_library(BACKUP)
if cbz == bak:
    fail("<cbz> e <backup> são o mesmo arquivo")

infos = []
for label, path in (("<cbz>", cbz), ("<backup>", bak)):
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            imgs = [n for n in names if n.lower().endswith((".jpg", ".jpeg", ".png"))]
    except zipfile.BadZipFile as e:
        fail(f"{label} não é um zip válido: {e}")
    infos.append((names, imgs))
    lines.append(f"[OK]         {label} {os.path.basename(path)}: "
                 f"{len(names)} entradas, {len(imgs)} imagens, "
                 f"{os.path.getsize(path) / 2**20:.1f} MiB")

(names_cbz, imgs_cbz), (names_bak, imgs_bak) = infos

if not imgs_bak:
    fail("<backup> não tem imagens — nada para restaurar")

# ComicInfo source: prefer the CBZ's own (that is what the pipeline validated).
xml_src, xml_origin = None, ""
for label, path in (("<cbz>", cbz), ("<backup>", bak)):
    try:
        with zipfile.ZipFile(path) as z:
            data = z.read("ComicInfo.xml")
        ET.fromstring(data)
    except KeyError:
        continue
    except ET.ParseError as e:
        fail(f"ComicInfo.xml de {label} não parseável: {e}")
    xml_src, xml_origin = path, label
    break
if xml_src is None:
    fail("nenhum dos arquivos tem ComicInfo.xml utilizável")

lines.append(f"[OK]         ComicInfo.xml vindo de {xml_origin}")

if MODE == "audit":
    lines.append(f"[PLANO]      manter {len(imgs_bak)} imagens do backup "
                 f"(descartar {len(imgs_cbz) - len(set(imgs_cbz) & set(imgs_bak))} sobras do cbz atual)")
    lines.append(f"[PLANO]      ComicInfo.xml na 1ª entrada; compressão/timestamps preservados do backup")
    for line in lines:
        print(line)
    print(f"\n=== restaurar_cbz (audit) ===")
    print(f"cbz:         {os.path.relpath(cbz, LIBRARY)}")
    print(f"backup:      {os.path.relpath(bak, LIBRARY)}")
    print(f"restauravel: sim")
    print("erros:       0")
    sys.exit(0)

# ------------------------------------------------------------------ fix ----
tmp = cbz + ".restaurar.tmp"

with zipfile.ZipFile(bak) as src, zipfile.ZipFile(xml_src) as xsrc:
    xml_bytes = xsrc.read("ComicInfo.xml")
    entries = [i for i in src.infolist() if i.filename != "ComicInfo.xml"]
    with zipfile.ZipFile(tmp, "w", allowZip64=True) as dst:
        zi = zipfile.ZipInfo("ComicInfo.xml", date_time=(1980, 1, 1, 0, 0, 0))
        zi.compress_type = zipfile.ZIP_DEFLATED
        dst.writestr(zi, xml_bytes)
        for info in entries:
            new = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new.compress_type = info.compress_type
            new.external_attr = info.external_attr
            new.internal_attr = info.internal_attr
            new.create_system = info.create_system
            new.comment = info.comment
            dst.writestr(new, src.read(info.filename))

# verify before replacing anything
problems = []
try:
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        if not names or names[0] != "ComicInfo.xml":
            problems.append(f"ComicInfo.xml não é a 1ª entrada ({names[:1]})")
        bad = z.testzip()
        if bad:
            problems.append(f"entrada corrompida: {bad}")
        try:
            ET.fromstring(z.read("ComicInfo.xml"))
        except ET.ParseError as e:
            problems.append(f"ComicInfo.xml ilegível: {e}")
        new_imgs = [n for n in names if n.lower().endswith((".jpg", ".jpeg", ".png"))]
        if len(new_imgs) != len(imgs_bak):
            problems.append(f"{len(new_imgs)} imagens restauradas, esperadas {len(imgs_bak)}")
        if set(new_imgs) != set(imgs_bak):
            problems.append("conjunto de imagens difere do backup")
except zipfile.BadZipFile as e:
    problems.append(f"zip inválido: {e}")

if problems:
    if os.path.exists(tmp):
        os.unlink(tmp)
    fail("pós-verificação: " + "; ".join(problems))

os.replace(tmp, cbz)
lines.append(f"[OK]         restaurado: {len(imgs_bak)} imagens, "
             f"{os.path.getsize(cbz) / 2**20:.1f} MiB")

if APAGAR:
    os.unlink(bak)
    lines.append(f"[OK]         backup apagado: {os.path.relpath(bak, LIBRARY)}")
else:
    lines.append(f"[AVISO]      backup preservado: {os.path.relpath(bak, LIBRARY)} "
                 f"(use --apagar-backup para removê-lo após a verificação)")

for line in lines:
    print(line)
for line in errors:
    print(line)

print(f"\n=== restaurar_cbz (fix) ===")
print(f"cbz:         {os.path.relpath(cbz, LIBRARY)}")
print(f"backup:      {os.path.relpath(bak, LIBRARY)}")
print("restaurado:  sim")
print(f"erros:       {len(errors)}")
sys.exit(0)
PYEOF
