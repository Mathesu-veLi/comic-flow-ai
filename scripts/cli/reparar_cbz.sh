#!/usr/bin/env bash
# reparar_cbz.sh — Fix structural problems inside library CBZs.
#
# Two classes of defect are repaired:
#
#   ORDEM  — ComicInfo.xml is not the first zip entry. Some readers (and
#            verificar_cbz.sh) expect it at position 0 so the metadata is
#            visible without scanning the whole archive.
#
#   VOLUME — <Volume> disagrees with the owning folder's series.json
#            `metadata.volume` (or is empty). <Volume> must be the year of the
#            series' issue #1, so it has to match the folder's `volume`.
#
# Findings that need research rather than a rewrite are reported but never
# touched:
#
#   TITLE      — <Title> is empty or is a "Series #N" placeholder.
#   XML        — ComicInfo.xml is missing, nested or unparseable.
#   SEM-SERIES — folder has no series.json, so <Volume> cannot be synced.
#
# Rewrites preserve the order of every other entry, each entry's compression
# method and timestamp, and the archive comment. ComicInfo.xml bytes are kept
# verbatim unless <Volume> actually changes, in which case only that tag is
# edited textually — the rest of the document is untouched.
#
# Usage:
#   ./scripts/cli/reparar_cbz.sh --audit [path]
#       Scan a directory (default: all of LIBRARY_DIR) or a single .cbz and
#       report every finding. Read-only and fast — reads only the zip central
#       directory plus ComicInfo.xml. Exit 2 if anything was found.
#
#   ./scripts/cli/reparar_cbz.sh --dry-run <path>
#       Same report, framed as the plan --fix would execute.
#
#   ./scripts/cli/reparar_cbz.sh --dry-run <manifest.json>
#       Preview an --aplicar manifest: builds and fully verifies every
#       candidate CBZ, then discards it instead of replacing the original,
#       and reports what would change. The file argument selects the mode —
#       a .json target is always treated as a manifest.
#
#   ./scripts/cli/reparar_cbz.sh --fix <path>
#       Rewrite only the CBZs that need it, then re-verify each one.
#       path is REQUIRED for --fix so a whole-library rewrite never happens
#       by accident.
#
#   ./scripts/cli/reparar_cbz.sh --aplicar <manifest.json>
#       Apply researched metadata and file renames from a manifest. This is
#       how a TITLE finding (and the empty <Year>/<PageCount> that sometimes
#       come with it) gets written back once the research is done.
#
#       Manifest format (JSON):
#         { "items": [
#             { "cbz":      "Titãs/.../Arquivo #004.cbz",
#               "renomear": "Arquivo #004.cbz",              // optional, same folder
#               "tags":     { "Title": "...", "Year": "2021" }, // optional
#               "substituir": { "Series": [["- ", ": "]] },    // optional
#               "apagar":   ["Inker"]                          // optional
#             }
#         ] }
#
#       "cbz" is relative to LIBRARY_DIR (or absolute / relative to the CWD).
#       Tags are patched textually — only the listed tags change, the rest of
#       ComicInfo.xml stays byte-identical — and ComicInfo.xml is rewritten as
#       the first zip entry. Empty/null values in "tags" are refused: "tags"
#       and "substituir" exist to FILL or correct metadata, never to blank it.
#       Blanking is a separate, explicit act — see "apagar" below. The rename
#       is refused if the destination already exists. Every item is verified
#       before it is reported as applied.
#
#       "substituir" corrects a value IN PLACE: { tag: [[old, new], ...] }.
#       Each pair is a plain string replace inside that one tag; old and new
#       must be non-empty and old must actually occur, otherwise the item is
#       reported as an error and the CBZ is left untouched. Use it for
#       spelling/accent fixes (Koriandr -> Koriand'r) where you do not want
#       to retype the whole tag, or for insertions — keep `old` inside `new`
#       (["Jim Corrigan", "Jim Corrigan, Billy Batson"] appends a list item).
#       "tags" runs first, then "substituir". An insertion is not idempotent:
#       applying the same manifest twice inserts twice.
#
#       "apagar" blanks values: { "apagar": ["Inker"] } — a list of tag names
#       whose researched value is wrong and has no correct replacement. Each
#       listed tag must exist and currently be non-empty, otherwise the item is
#       reported as an error and the CBZ is left untouched; on success it is
#       rewritten as <Tag></Tag>, so the element keeps its position but carries
#       no value. A tag named in both "tags" and "apagar" is a contradiction
#       and is rejected. Order: "tags", then "substituir", then "apagar".
#
# Output: one line per finding ([ORDEM] / [VOLUME] / [TITLE] / [XML] /
# [SEM-SERIES] / [CORRIGIDO] / [PENDENTE] / [ERRO] / [APLICADO]), then a summary.
# Exit codes:
#   0 — clean (nothing found / everything fixed)
#   1 — usage or fatal error
#   2 — findings remain (including report-only ones such as empty <Title>)

set -euo pipefail
export PYTHONUNBUFFERED=1

MODE=""
TARGET=""
case "${1:-}" in
    --audit)   MODE="audit";   TARGET="${2:-}" ;;
    --dry-run)
        TARGET="${2:-}"
        # A .json target means "preview this manifest"; anything else keeps
        # the original meaning of --dry-run (report findings for a path).
        case "$TARGET" in
            *.json) MODE="aplicar-dry" ;;
            *)      MODE="dry-run" ;;
        esac
        ;;
    --fix)     MODE="fix";     TARGET="${2:-}" ;;
    --aplicar) MODE="aplicar"; TARGET="${2:-}" ;;
    *)         MODE=""; ;;
esac

if [ -z "$MODE" ] || { { [ "$MODE" = "fix" ] || [ "$MODE" = "aplicar" ] || [ "$MODE" = "aplicar-dry" ]; } && [ -z "$TARGET" ]; }; then
    echo "Usage: $0 --audit [path] | --dry-run <path|manifest.json> | --fix <path> | --aplicar <manifest.json>" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "$MODE" "$TARGET" << 'PYEOF'
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.getcwd())
import config
from scripts.cli.progress import log, beat

MODE = sys.argv[1]
TARGET = sys.argv[2]
LIBRARY = os.path.realpath(config.LIBRARY_DIR)
FIX = MODE == "fix"

FIXABLE = ("ORDEM", "VOLUME")

VOLUME_TAG = re.compile(r"<Volume(?:\s[^>]*)?>(.*?)</Volume>", re.S)
VOLUME_SELF_CLOSE = re.compile(r"<Volume\s*/>")


def collect(target):
    """-> sorted list of .cbz paths, all guaranteed to live under LIBRARY_DIR.

    `target` may be absolute, relative to the current directory, or relative
    to LIBRARY_DIR (so `--audit "Vril Dox/L.E.G.I.O.N. '91 (1991)"` works
    without typing the library root).
    """
    if not target:
        target = LIBRARY
    elif not os.path.exists(target):
        alt = os.path.realpath(os.path.join(LIBRARY, target))
        if os.path.exists(alt):
            target = alt
    target = os.path.realpath(target)
    if not os.path.exists(target):
        print(f"[ERRO] caminho não encontrado: {target}", file=sys.stderr)
        sys.exit(1)
    if target != LIBRARY and not target.startswith(LIBRARY + os.sep):
        print(f"[ERRO] caminho fora de LIBRARY_DIR: {target}", file=sys.stderr)
        sys.exit(1)
    if os.path.isfile(target):
        if not target.lower().endswith(".cbz"):
            print(f"[ERRO] não é um .cbz: {target}", file=sys.stderr)
            sys.exit(1)
        return [target]
    found = []
    for root, dirs, files in os.walk(target):
        dirs.sort()
        for f in sorted(files):
            if f.lower().endswith(".cbz"):
                found.append(os.path.join(root, f))
    return found


def series_volume(folder):
    """metadata.volume from the folder's series.json, else None."""
    sj = os.path.join(folder, "series.json")
    if not os.path.isfile(sj):
        return None
    try:
        with open(sj, encoding="utf-8") as f:
            return str(json.load(f).get("metadata", {}).get("volume") or "").strip()
    except (json.JSONDecodeError, OSError):
        return None


def inspect(cbz, expected):
    """-> [(code, detail)] using only the central directory + ComicInfo.xml."""
    out = []
    try:
        with zipfile.ZipFile(cbz) as z:
            names = z.namelist()

            if "ComicInfo.xml" not in names:
                nested = [n for n in names if n.endswith("ComicInfo.xml")]
                out.append(("XML", f"ComicInfo.xml {'em ' + nested[0] if nested else 'ausente'}"))
                return out

            if names[0] != "ComicInfo.xml":
                out.append(("ORDEM",
                            f"ComicInfo.xml é a entrada {names.index('ComicInfo.xml') + 1} de {len(names)}"))

            try:
                root = ET.fromstring(z.read("ComicInfo.xml"))
            except ET.ParseError as e:
                out.append(("XML", f"ComicInfo.xml não parseável: {e}"))
                return out

            def get(tag):
                el = root.find(tag)
                return (el.text or "").strip() if el is not None else ""

            volume, title = get("Volume"), get("Title")

            if expected is None:
                # _oneshots folders never have a series.json (they are not
                # series folders), so "cannot sync Volume" is not a finding
                # there — only a genuinely missing series.json is.
                if os.path.basename(os.path.dirname(cbz)) != "_oneshots":
                    out.append(("SEM-SERIES", "sem series.json — <Volume> não pode ser sincronizado"))
            elif volume != expected:
                out.append(("VOLUME", f"<Volume>={volume or '(vazio)'} esperado={expected}"))

            if not title:
                out.append(("TITLE", "<Title> vazio — precisa de pesquisa"))
            elif re.match(r"^.+\s#\d+$", title):
                out.append(("TITLE", f"<Title> é 'Série #N': {title!r} — precisa de pesquisa"))

            return out
    except zipfile.BadZipFile as e:
        return [("XML", f"zip inválido: {e}")]


def rewrite(cbz, expected):
    """Put ComicInfo.xml first and patch <Volume> textually. -> [change strings]."""
    changes = []
    tmp = cbz + ".reparar.tmp"

    with zipfile.ZipFile(cbz) as src:
        infos = src.infolist()
        names = [i.filename for i in infos]
        xml_bytes = src.read("ComicInfo.xml")

        need_order = names[0] != "ComicInfo.xml"
        need_volume = False

        if expected is not None:
            text = xml_bytes.decode("utf-8")
            m = VOLUME_TAG.search(text)
            if not m or m.group(1).strip() != expected:
                need_volume = True
                if m:
                    text = text[:m.start()] + f"<Volume>{expected}</Volume>" + text[m.end():]
                elif VOLUME_SELF_CLOSE.search(text):
                    text = VOLUME_SELF_CLOSE.sub(f"<Volume>{expected}</Volume>", text, count=1)
                else:
                    text = text.replace("</ComicInfo>",
                                        f"  <Volume>{expected}</Volume>\n</ComicInfo>")
                xml_bytes = text.encode("utf-8")

        if not need_order and not need_volume:
            return changes

        xml_info = next(i for i in infos if i.filename == "ComicInfo.xml")
        ordered = [xml_info] + [i for i in infos if i.filename != "ComicInfo.xml"]

        with zipfile.ZipFile(tmp, "w", allowZip64=True) as dst:
            for info in ordered:
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                data = xml_bytes if info.filename == "ComicInfo.xml" else src.read(info.filename)
                dst.writestr(zi, data)
            dst.comment = src.comment

    os.replace(tmp, cbz)

    if need_order:
        changes.append("ordem: ComicInfo.xml agora é a 1ª entrada")
    if need_volume:
        changes.append(f"<Volume> -> {expected}")
    return changes


def verify(cbz, expected):
    """Re-open after a fix; -> list of remaining problems."""
    problems = []
    try:
        with zipfile.ZipFile(cbz) as z:
            names = z.namelist()
            if not names or names[0] != "ComicInfo.xml":
                problems.append(f"ComicInfo.xml ainda não é a 1ª entrada ({names[:1]})")
            try:
                root = ET.fromstring(z.read("ComicInfo.xml"))
            except ET.ParseError as e:
                problems.append(f"ComicInfo.xml ilegível: {e}")
            else:
                if expected is not None:
                    el = root.find("Volume")
                    got = (el.text or "").strip() if el is not None else ""
                    if got != expected:
                        problems.append(f"<Volume>={got!r} esperado={expected!r}")
    except zipfile.BadZipFile as e:
        problems.append(f"zip inválido após rewrite: {e}")
    return problems


# ---------------------------------------------------------------------------
# --aplicar <manifest.json>
# ---------------------------------------------------------------------------

if MODE in ("aplicar", "aplicar-dry"):
    DRY = MODE == "aplicar-dry"

    def resolve_cbz(ref):
        """absolute path under LIBRARY_DIR, else None."""
        p = os.path.realpath(ref)
        if not os.path.exists(p):
            alt = os.path.realpath(os.path.join(LIBRARY, ref))
            if os.path.exists(alt):
                p = alt
        if not os.path.isfile(p) or not p.lower().endswith(".cbz"):
            return None
        if p != LIBRARY and not p.startswith(LIBRARY + os.sep):
            return None
        return p

    if not TARGET or not os.path.isfile(TARGET):
        print(f"[ERRO]      manifest não encontrado: {TARGET}", file=sys.stderr)
        sys.exit(1)
    try:
        with open(TARGET, encoding="utf-8") as fh:
            man = json.load(fh)
    except (json.JSONDecodeError, OSError) as e:
        print(f"[ERRO]      manifest inválido: {e}", file=sys.stderr)
        sys.exit(1)

    items = man.get("items")
    if not isinstance(items, list) or not items:
        print("[ERRO]      manifest sem lista 'items'", file=sys.stderr)
        sys.exit(1)

    ALLOWED_KEYS_APP = {"cbz", "renomear", "tags", "substituir", "apagar"}
    out, errs = [], []
    n_ok = 0

    def patch_tags(xml_bytes, tags):
        """-> (bytes, [change strings]) or (None, error string)."""
        text = xml_bytes.decode("utf-8")
        changes = []
        for tag, val in tags.items():
            if not re.match(r"^[A-Za-z][A-Za-z0-9]*$", tag):
                return None, f"nome de tag inválido: {tag!r}"
            if val is None or str(val).strip() == "":
                return None, f"valor vazio recusado em <{tag}> (manifesto só preenche)"
            val = str(val).strip()
            # XML-escape: a raw "&"/"<"/">" in a value would produce a
            # malformed ComicInfo.xml and break every later reader.
            esc = (val.replace("&", "&amp;")
                      .replace("<", "&lt;")
                      .replace(">", "&gt;"))
            rx = re.compile(rf"<{tag}(?:\s[^>]*)?>.*?</{tag}>", re.S)
            m = rx.search(text)
            if m:
                if m.group(0) != f"<{tag}>{esc}</{tag}>":
                    text = text[:m.start()] + f"<{tag}>{esc}</{tag}>" + text[m.end():]
                    changes.append(f"<{tag}>={val}")
            else:
                sc = re.compile(rf"<{tag}\s*/>")
                if sc.search(text):
                    text = sc.sub(f"<{tag}>{esc}</{tag}>", text, count=1)
                    changes.append(f"<{tag}>={val}")
                elif "</ComicInfo>" in text:
                    text = text.replace("</ComicInfo>",
                                        f"  <{tag}>{esc}</{tag}>\n</ComicInfo>")
                    changes.append(f"<{tag}>={val}")
                else:
                    return None, f"sem </ComicInfo> para inserir <{tag}>"
        return text.encode("utf-8"), changes

    def patch_subs(xml_bytes, subs):
        """Correct values in place: {tag: [[old, new], ...]}.

        -> (bytes, [change strings]) or (None, error string)."""
        text = xml_bytes.decode("utf-8")
        changes = []
        for tag, pairs in subs.items():
            if not re.match(r"^[A-Za-z][A-Za-z0-9]*$", tag):
                return None, f"nome de tag inválido: {tag!r}"
            if not isinstance(pairs, list) or not pairs:
                return None, f"'substituir.{tag}' precisa ser lista de [antigo, novo]"
            rx = re.compile(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", re.S)
            m = rx.search(text)
            if not m:
                return None, f"<{tag}> ausente para substituição"
            inner, orig = m.group(1), m.group(1)
            for p in pairs:
                if not (isinstance(p, (list, tuple)) and len(p) == 2):
                    return None, f"'substituir.{tag}' item inválido: {p!r}"
                old, new = str(p[0]), str(p[1])
                if old == "" or new == "":
                    return None, f"'substituir.{tag}' com texto vazio: {p!r}"
                n = inner.count(old)
                if n == 0:
                    return None, f"'substituir.{tag}': não achou {old!r}"
                # `old` is matched against the RAW XML text (so it must already
                # be XML-escaped if it holds &/</>); `new` is escaped on write.
                newx = (new.replace("&", "&amp;")
                           .replace("<", "&lt;")
                           .replace(">", "&gt;"))
                inner = inner.replace(old, newx)
                changes.append(f"<{tag}> {old!r} -> {new!r} ({n}x)")
            if inner != orig:
                text = text[:m.start(1)] + inner + text[m.end(1):]
        return text.encode("utf-8"), changes

    def patch_blank(xml_bytes, blank):
        """Blank researched-but-wrong values: ["Inker", ...].

        -> (bytes, [change strings]) or (None, error string)."""
        text = xml_bytes.decode("utf-8")
        changes = []
        for tag in blank:
            if not re.match(r"^[A-Za-z][A-Za-z0-9]*$", tag):
                return None, f"nome de tag inválido em 'apagar': {tag!r}"
            rx = re.compile(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", re.S)
            m = rx.search(text)
            if m:
                if m.group(1).strip() == "":
                    return None, f"'apagar.{tag}': <{tag}> já está vazio"
                text = text[:m.start(1)] + text[m.end(1):]
                changes.append(f"<{tag}> apagado (era {m.group(1).strip()!r})")
                continue
            if re.search(rf"<{tag}\s*/>", text):
                return None, f"'apagar.{tag}': <{tag}> já está vazio"
            return None, f"'apagar.{tag}': <{tag}> ausente — nada para apagar"
        return text.encode("utf-8"), changes

    log(f"[-->] manifesto: {len(items)} itens ({'prévia' if DRY else 'aplicar'})")
    for i, it in enumerate(items):
        beat(i + 1, len(items), "item")
        if not isinstance(it, dict):
            errs.append(f"[ERRO]      item {i}: não é um objeto")
            continue
        unknown = set(it) - ALLOWED_KEYS_APP
        if unknown:
            errs.append(f"[ERRO]      item {i}: chave desconhecida {sorted(unknown)}")
            continue
        ref = str(it.get("cbz") or "").strip()
        if not ref:
            errs.append(f"[ERRO]      item {i}: sem 'cbz'")
            continue
        cbz = resolve_cbz(ref)
        if cbz is None:
            errs.append(f"[ERRO]      {ref} | cbz não encontrado ou fora de LIBRARY_DIR")
            continue
        rel = os.path.relpath(cbz, LIBRARY)

        tags = it.get("tags") or {}
        if not isinstance(tags, dict):
            errs.append(f"[ERRO]      {rel} | 'tags' precisa ser um objeto")
            continue
        subs = it.get("substituir") or {}
        if not isinstance(subs, dict):
            errs.append(f"[ERRO]      {rel} | 'substituir' precisa ser um objeto")
            continue
        blank = it.get("apagar") or []
        if not isinstance(blank, list):
            errs.append(f"[ERRO]      {rel} | 'apagar' precisa ser uma lista de nomes de tag")
            continue
        blank = [str(x).strip() for x in blank]
        if any(not x for x in blank):
            errs.append(f"[ERRO]      {rel} | 'apagar' com entrada vazia")
            continue
        # A tag cannot be filled/corrected and blanked by the same item.
        clash = sorted(set(blank) & (set(tags) | set(subs)))
        if clash:
            errs.append(f"[ERRO]      {rel} | tag em 'apagar' e também em "
                        f"'tags'/'substituir': {clash}")
            continue
        renomear = str(it.get("renomear") or "").strip()
        if not tags and not subs and not blank and not renomear:
            errs.append(f"[ERRO]      {rel} | item sem 'tags', 'substituir', "
                        f"'apagar' nem 'renomear'")
            continue
        if renomear and ("/" in renomear or "\\" in renomear or renomear in (".", "..")):
            errs.append(f"[ERRO]      {rel} | 'renomear' inválido: {renomear!r}")
            continue
        dest = os.path.join(os.path.dirname(cbz), renomear) if renomear else cbz
        if renomear and os.path.exists(dest):
            errs.append(f"[ERRO]      {rel} | destino já existe: {renomear}")
            continue

        changes = []
        tmp = None
        try:
            with zipfile.ZipFile(cbz) as src:
                infos = src.infolist()
                names = [x.filename for x in infos]
                if "ComicInfo.xml" not in names:
                    errs.append(f"[ERRO]      {rel} | ComicInfo.xml ausente")
                    continue
                xml_bytes = src.read("ComicInfo.xml")
                new_xml, res = (patch_tags(xml_bytes, tags) if tags
                                else (xml_bytes, []))
                if new_xml is None:
                    errs.append(f"[ERRO]      {rel} | {res}")
                    continue
                changes = list(res)
                if subs:
                    new_xml, res = patch_subs(new_xml, subs)
                    if new_xml is None:
                        errs.append(f"[ERRO]      {rel} | {res}")
                        continue
                    changes.extend(res)
                if blank:
                    new_xml, res = patch_blank(new_xml, blank)
                    if new_xml is None:
                        errs.append(f"[ERRO]      {rel} | {res}")
                        continue
                    changes.extend(res)

                need_order = names[0] != "ComicInfo.xml"
                if need_order:
                    changes.insert(0, "ordem: ComicInfo.xml é a 1ª entrada")
                if need_order or new_xml != xml_bytes:
                    tmp = cbz + ".reparar.tmp"
                    xml_info = next(x for x in infos if x.filename == "ComicInfo.xml")
                    ordered = [xml_info] + [x for x in infos if x.filename != "ComicInfo.xml"]
                    with zipfile.ZipFile(tmp, "w", allowZip64=True) as dst:
                        for info in ordered:
                            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                            zi.compress_type = info.compress_type
                            zi.external_attr = info.external_attr
                            zi.internal_attr = info.internal_attr
                            zi.create_system = info.create_system
                            zi.comment = info.comment
                            data = (new_xml if info.filename == "ComicInfo.xml"
                                    else src.read(info.filename))
                            dst.writestr(zi, data)
                        dst.comment = src.comment
        except (OSError, zipfile.BadZipFile) as e:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
            errs.append(f"[ERRO]      {rel} | rewrite falhou: {e}")
            continue

        # Verify the CANDIDATE before it is allowed to replace the real file:
        # a rewrite that does not hold up must never touch the original.
        problems = []
        try:
            with zipfile.ZipFile(tmp if tmp else cbz) as z:
                nn = z.namelist()
                if not nn or nn[0] != "ComicInfo.xml":
                    problems.append(f"ComicInfo.xml não é a 1ª entrada ({nn[:1]})")
                bad = z.testzip()
                if bad:
                    problems.append(f"entrada corrompida: {bad}")
                root = ET.fromstring(z.read("ComicInfo.xml"))
                for tag, val in tags.items():
                    el = root.find(tag)
                    got = (el.text or "").strip() if el is not None else ""
                    want = str(val).strip()
                    if got != want:
                        problems.append(f"<{tag}>={got!r} esperado {want!r}")
                for tag, pairs in subs.items():
                    el = root.find(tag)
                    txt = (el.text or "") if el is not None else ""
                    for p in pairs:
                        old, new = str(p[0]), str(p[1])
                        # An insertion keeps `old` inside `new`, so its absence
                        # cannot be the success criterion — only `new` can be.
                        if old not in new and old in txt:
                            problems.append(f"<{tag}> ainda contém {old!r}")
                        elif new not in txt:
                            problems.append(f"<{tag}> sem {new!r}")
                for tag in blank:
                    el = root.find(tag)
                    if el is None:
                        problems.append(f"<{tag}> ausente (esperado vazio)")
                    elif (el.text or "").strip():
                        problems.append(f"<{tag}> ainda com valor "
                                        f"{(el.text or '').strip()!r}")
        except (zipfile.BadZipFile, ET.ParseError) as e:
            problems.append(f"re-verificação: {e}")
        if problems:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
            errs.append(f"[ERRO]      {rel} | {'; '.join(problems)}")
            continue
        if tmp:
            if DRY:
                # Preview: the candidate was fully built and verified above,
                # so it is discarded instead of replacing the real file.
                try:
                    os.unlink(tmp)
                except OSError as e:
                    errs.append(f"[ERRO]      {rel} | não consegui apagar o tmp: {e}")
                    continue
                tmp = None
            else:
                try:
                    os.replace(tmp, cbz)
                except OSError as e:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                    errs.append(f"[ERRO]      {rel} | publicar tmp falhou: {e}")
                    continue

        if renomear:
            if DRY:
                changes.append(f"renomearia -> {renomear}")
            else:
                try:
                    os.rename(cbz, dest)
                except OSError as e:
                    errs.append(f"[ERRO]      {rel} | rename falhou: {e}")
                    continue
                changes.append(f"renomeado -> {renomear}")

        n_ok += 1
        tag = "[PREVIA]   " if DRY else "[APLICADO]  "
        out.append(f"{tag}{os.path.relpath(dest, LIBRARY)} | {', '.join(changes)}")

    for line in out:
        print(line)
    for line in errs:
        print(line)
    print()
    print(f"=== reparar_cbz ({'prévia' if DRY else 'aplicar'}) ===")
    print(f"manifest:    {TARGET}")
    print(f"itens:       {len(items)}")
    print(f"{'previstos' if DRY else 'aplicados'}:  {n_ok}")
    print(f"erros:       {len(errs)}")
    sys.exit(0 if not errs else 2)


cbzs = collect(TARGET)
label = {"fix": "fix", "dry-run": "dry-run", "audit": "audit"}[MODE]
log(f"[-->] reparar_cbz ({label}): {len(cbzs)} CBZ em {TARGET or LIBRARY}")

counts = {"ORDEM": 0, "VOLUME": 0, "TITLE": 0, "XML": 0, "SEM-SERIES": 0}
lines = []
errors = []
n_fixed = n_pending = n_clean = 0

for ci, cbz in enumerate(cbzs, 1):
    beat(ci, len(cbzs), "cbz", every=25)
    expected = series_volume(os.path.dirname(cbz))
    findings = inspect(cbz, expected)
    rel = os.path.relpath(cbz, LIBRARY)

    if not findings:
        n_clean += 1
        continue
    for code, detail in findings:
        counts[code] += 1

    if not FIX:
        for code, detail in findings:
            lines.append(f"[{code:<11}] {rel} | {detail}")
        continue

    fixable = [(c, d) for c, d in findings if c in FIXABLE
               and (c == "ORDEM" or expected is not None)]
    pending = [(c, d) for c, d in findings if (c, d) not in fixable]

    if fixable:
        try:
            changes = rewrite(cbz, expected)
        except (OSError, zipfile.BadZipFile) as e:
            errors.append(f"[ERRO]      {rel} | rewrite falhou: {e}")
        else:
            if not changes:
                errors.append(f"[ERRO]      {rel} | relatado como corrigível mas nada mudou")
            else:
                problems = verify(cbz, expected)
                if problems:
                    errors.append(f"[ERRO]      {rel} | pós-verificação: {'; '.join(problems)}")
                else:
                    n_fixed += 1
                    lines.append(f"[CORRIGIDO] {rel} | {'; '.join(changes)}")

    for code, detail in pending:
        n_pending += 1
        lines.append(f"[PENDENTE]  {rel} | {code}: {detail}")

for line in lines:
    print(line)
for line in errors:
    print(line)

found = sum(counts.values())
print()
print(f"=== reparar_cbz ({label}) ===")
print(f"path:        {TARGET or LIBRARY}")
print(f"cbz:         {len(cbzs)}")
print(f"sem problema:{n_clean}")
print(f"encontrados: {found}")
if FIX:
    print(f"corrigidos:  {n_fixed}")
    print(f"pendentes:   {n_pending} (TITLE/XML/SEM-SERIES precisam de pesquisa)")
else:
    for code in ("ORDEM", "VOLUME", "TITLE", "XML", "SEM-SERIES"):
        if counts[code]:
            print(f"  {code:<11}{counts[code]}")
print(f"erros:       {len(errors)}")

if errors:
    sys.exit(2)
if FIX:
    sys.exit(0 if n_pending == 0 else 2)
sys.exit(0 if found == 0 else 2)
PYEOF
