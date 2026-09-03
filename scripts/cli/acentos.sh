#!/usr/bin/env bash
# acentos.sh — normalizar a acentuação dos ComicInfo.xml da biblioteca.
#
# spylls/hunspell é CORRETOR, não tradutor: ele sugere trocas que mudam o
# significado. Regra de ouro aplicada aqui (e nada além dela):
#
#   só proponho uma forma acentuada quando
#     (1) a forma sem acento é RECONHECIDA COMO ERRO  (lookup == False), e
#     (2) a forma acentuada EXISTE NO DICIONÁRIO      (lookup == True), e
#     (3) as duas formas têm EXATAMENTE as mesmas letras (só diferem em
#         diacríticos — nunca troco uma palavra por outra), e
#     (4) o candidato é ÚNICO; havendo mais de um, desempato pelo dicionário
#         (raiz léxica) e, na falta dele, pelo menor número de diacríticos;
#         ainda empatando, POUPO o caso e reporto como ambíguo.
#
# Caixa alta: hunspell ignora maiúsculas, então a consulta é sempre em
# minúsculas e o padrão de caixa original é devolvido no resultado.
# Pontuação, travessão, espaços e quebras de linha nunca são tocados — só os
# intervalos de palavra mudam.
#
# Nada é gravado aqui: --dry-run só reporta, --manifesto escreve um manifesto
# em docs/migracoes/ para ser aplicado por reparar_cbz.sh (que faz build,
# verificação completa e substituição atômica).
#
# Uso:
#   ./scripts/cli/acentos.sh --baseline  [path]
#       Conta ascii / acentuado / vazio por tag em todos os CBZ (somente
#       leitura). Também inventaria as tags presentes, as Series distintas e
#       anomalias de escrita (espaço nas bordas, entidades XML).
#
#   ./scripts/cli/acentos.sh --dry-run   [path] [tsv]
#       Proposta completa: arquivo | tag | valor_atual | valor_proposto |
#       confiança. Lista integral em /tmp/opencode/acentos-dry-run.tsv,
#       casos poupados em /tmp/opencode/acentos-poupados.tsv. Somente leitura.
#       O TSV é sem perda: tab, quebra de linha, CR e barra invertida dos
#       valores viram \t \n \r \\ (um Summary multilinha continua sendo UMA
#       linha do arquivo) e a coluna confiança traz as confianças daquela
#       tag separadas por "+" (ex.: alta+baixa).
#
#   ./scripts/cli/acentos.sh --manifesto-tsv <in.tsv> <out.json> [regras.txt]
#       Monta o manifesto a partir do TSV do dry-run — sem reanalisar a
#       biblioteca (mesmos dados, ~1 min em vez de ~25 min). Use o TSV gerado
#       com ACENTOS_REGRAS apontando para a regra aprovada.
#       regras.txt é só registro (vai no campo "regras" do documento).
#
#   ./scripts/cli/acentos.sh --manifesto <out.json> [regras.txt] [path]
#       Gera o manifesto reanalisando a biblioteca (equivalente lento de
#       --manifesto-tsv; mantido como fallback caso o TSV se perca).
#       regras.txt (opcional) — decisão do usuário, uma regra por linha:
#           # comentário
#           -palavra           → nunca alterar esta palavra
#           palavra corrigida  → forçar (validado: mesmas letras + destino
#                                no dicionário; necessária quando o hunspell
#                                aceita a forma sem acento ou há 2 candidatos)
#
# Formato do manifesto (reparar_cbz.sh --dry-run / --aplicar):
#   {"items": [{"cbz": "<rel>",
#               "substituir": {"Title": [["valor antigo", "valor novo"]]}}]}
# "substituir" dá a pré-condição: se o valor antigo não estiver mais lá,
# reparar_cbz.sh recusa em vez de sobrescrever no escuro.
#
# Exit codes: 0 = ok / sem propostas; 1 = erro de uso; 2 = achados (dry-run).

set -euo pipefail
export PYTHONUNBUFFERED=1
source .venv/bin/activate 2>/dev/null || true

MODE="${1:-}"
case "$MODE" in
    --baseline|--dry-run|--manifesto|--manifesto-tsv) shift ;;
    *)
        sed -n '2,62p' "$0" | sed 's/^# \{0,1\}//'
        exit 1 ;;
esac

python3 - "$MODE" "$@" << 'PYEOF'
import json
import os
import random
import re
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

sys.path.insert(0, os.getcwd())
import config
from scripts.cli.progress import log, beat

MODE = sys.argv[1]
ARGS = sys.argv[2:]

LIBRARY = os.path.realpath(config.LIBRARY_DIR)
REPORT_TAGS = ["Title", "Summary", "Series", "Characters", "Tags", "Writer"]
DRY_TSV = "/tmp/opencode/acentos-dry-run.tsv"
POUP_TSV = "/tmp/opencode/acentos-poupados.tsv"
HUNSPELL_DIC = "/usr/share/hunspell/pt_BR.dic"

# Palavras poupadas por decisão gramatical — nunca mudar o sentido de uma
# frase: "esta" pode ser demonstrativo, "ha"/"há" e "so"/"só" são ambíguos.
REGRA2 = {"esta", "ha", "so"}

# Diacríticos que posso acrescentar (só isso — as letras nunca mudam).
ACC_MAP = {
    "a": "àáâã", "e": "èéêë", "i": "ìíîï",
    "o": "òóôõ", "u": "ùúûü", "c": "ç",
}
WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

# ---------------------------------------------------------------- helpers ---

_acc_cache = {}


def is_accented_char(ch):
    v = _acc_cache.get(ch)
    if v is None:
        v = any(unicodedata.combining(c)
                for c in unicodedata.normalize("NFD", ch))
        _acc_cache[ch] = v
    return v


def has_accent(s):
    return any(is_accented_char(c) for c in s)


def strip_acc(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if not unicodedata.combining(c))


def n_accents(s):
    return sum(1 for c in s if is_accented_char(c))


def restore_case(orig, new):
    """Devolve o padrão de caixa do original ('A GUERRA' -> 'A GUERRA')."""
    if orig.isupper():
        return new.upper()
    if orig[:1].isupper():
        return new[:1].upper() + new[1:]
    return new


def esc(v):
    return v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# O TSV do dry-run tem de ser linha-orientado E sem perda: um Summary com
# quebra de linha não pode partir o arquivo em pedaços. Escape de 4 chars.
_TSV_MAP = {"\\": "\\\\", "\t": "\\t", "\r": "\\r", "\n": "\\n"}


def tsv_esc(v):
    return re.sub(r"[\\\t\r\n]", lambda m: _TSV_MAP[m.group()], v)


def tsv_unesc(v):
    out, i = [], 0
    while i < len(v):
        if v[i] == "\\" and i + 1 < len(v):
            n = v[i + 1]
            out.append({"\\": "\\", "t": "\t", "r": "\r",
                        "n": "\n"}.get(n, "\\" + n))
            i += 2
        else:
            out.append(v[i])
            i += 1
    return "".join(out)


def collect(target):
    """-> lista ordenada de .cbz sob LIBRARY_DIR (mesma regra de reparar_cbz)."""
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
        return [target]
    found = []
    for root, dirs, files in os.walk(target):
        dirs.sort()
        for f in sorted(files):
            if f.lower().endswith(".cbz"):
                found.append(os.path.join(root, f))
    return found


def load(cbz):
    """-> (dict tag->texto, raw_bytes) | (None, None) em caso de problema."""
    try:
        with zipfile.ZipFile(cbz) as z:
            if "ComicInfo.xml" not in z.namelist():
                return None, None
            raw = z.read("ComicInfo.xml")
    except (zipfile.BadZipFile, OSError):
        return None, None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None, raw
    vals = {}
    for el in root:
        vals[el.tag.split("}")[-1]] = el.text or ""
    return vals, raw


def load_rules(path):
    """-> (ignore:set, forcar:{origem: destino})"""
    ignore, forcar = set(), {}
    if not path:
        return ignore, forcar
    if not os.path.isfile(path):
        print(f"[ERRO] regras não encontrado: {path}", file=sys.stderr)
        sys.exit(1)
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("-"):
            w = s[1:].strip().lower()
            if w:
                ignore.add(w)
            continue
        parts = s.split()
        if len(parts) != 2:
            print(f"[ERRO] regras:{n}: espere 'origem destino' ou '-palavra'",
                  file=sys.stderr)
            sys.exit(1)
        origem, destino = parts[0].lower(), parts[1].lower()
        if strip_acc(origem) != strip_acc(destino):
            print(f"[ERRO] regras:{n}: {origem} e {destino} não têm as "
                  f"mesmas letras", file=sys.stderr)
            sys.exit(1)
        forcar[origem] = destino
    return ignore, forcar


# --------------------------------------------------------------- baseline ---

def classify(v):
    """ascii / acentuado / vazio — acentuado = qualquer caractere >= U+0080
    (inclui ç, diacríticos E traços/apóstrofos tipográficos)."""
    if v == "":
        return "vazio"
    if any(ord(c) >= 128 for c in v):
        return "acentuado"
    return "ascii"


def baseline(cbzs):
    stats = {t: Counter() for t in REPORT_TAGS}
    outros = defaultdict(Counter)
    series_set, title_set = set(), set()
    n_ws = n_ent = n_nfc = n_err = 0

    log(f"[-->] baseline: {len(cbzs)} CBZ")
    for i, cbz in enumerate(cbzs, 1):
        beat(i, len(cbzs), "cbz", every=50)
        vals, raw = load(cbz)
        if vals is None:
            n_err += 1
            print(f"[ERRO]      {os.path.relpath(cbz, LIBRARY)} | "
                  "ComicInfo ilegível")
            continue
        for tag in REPORT_TAGS:
            stats[tag][classify(vals.get(tag, ""))] += 1
        for tag, v in vals.items():
            if tag not in REPORT_TAGS:
                outros[tag][classify(v)] += 1
        for tag, v in vals.items():
            if v and v != v.strip():
                n_ws += 1
            if v and unicodedata.normalize("NFC", v) != v:
                n_nfc += 1
            if tag == "Series" and v:
                series_set.add(v)
            elif tag == "Title" and v:
                title_set.add(v)
        if raw is not None:
            text = raw.decode("utf-8", "replace")
            for tag in REPORT_TAGS:
                m = re.search(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", text, re.S)
                if m and m.group(1) != esc(vals.get(tag, "")):
                    n_ent += 1

    log()
    log("=== baseline (acentuação por tag) ===")
    print(f"{'tag':<12}{'ascii':>8}{'acentuado':>12}{'vazio':>8}")
    for tag in REPORT_TAGS:
        c = stats[tag]
        print(f"{tag:<12}{c['ascii']:>8}{c['acentuado']:>12}{c['vazio']:>8}")
    log()
    log(f"cbz:                     {len(cbzs)}")
    log(f"ComicInfo ilegível:      {n_err}")
    log(f"Series distintas:        {len(series_set)}")
    log(f"Title distintos:         {len(title_set)}")
    log(f"outras tags:           {len(outros)}")
    log("   (ascii/acentuado — fora da escopo atual, reportadas para "
        "decisão de escopo)")
    for t, c in sorted(outros.items()):
        log(f"   - {t:<22} ascii={c['ascii']:<5} acentuado={c['acentuado']:<5} "
            f"vazio={c['vazio']}")
    log(f"valores com espaço nas bordas: {n_ws}")
    log(f"valores com entidade XML fora do escape simples: {n_ent}")
    log(f"valores fora de NFC:     {n_nfc}")
    os.makedirs("/tmp/opencode", exist_ok=True)
    with open("/tmp/opencode/acentos-series.txt", "w", encoding="utf-8") as fh:
        for s in sorted(series_set):
            fh.write(s + "\n")
    log("[ OK] Series distintas -> /tmp/opencode/acentos-series.txt")
    sys.exit(0 if n_err == 0 else 2)


# --------------------------------------------------------------- análise ----

class Motor:
    def __init__(self, ignore, forcar):
        from spylls.hunspell import Dictionary
        log("[-->] carregando dicionário pt_BR (spylls/hunspell)…")
        self.dic = Dictionary.from_system("pt_BR")
        roots = set()
        with open(HUNSPELL_DIC, "rb") as fh:
            data = fh.read().decode("latin-1").splitlines()
        for ln in data[1:]:
            w = ln.split("/")[0].strip()
            if w:
                roots.add(w.lower())
        self.roots = roots
        self.ignore = ignore
        self.forcar = forcar
        self.memo = {}
        for origem, destino in forcar.items():
            if not self.dic.lookup(destino):
                print(f"[ERRO] regra força '{origem} -> {destino}': destino "
                      "não existe no dicionário", file=sys.stderr)
                sys.exit(1)
        log(f"[ OK] dicionário pronto ({len(roots)} radicais, "
            f"{len(forcar)} forçadas, {len(ignore)} poupadas)")

    def candidatos(self, wl):
        """Formas que só diferem em diacríticos e que o hunspell ACEITA."""
        if wl in self.memo:
            return self.memo[wl]
        pos = [(i, ACC_MAP[ch]) for i, ch in enumerate(wl) if ch in ACC_MAP]
        out = set()
        for i, vs in pos:                      # 1 letra alterada
            for v in vs:
                c = wl[:i] + v + wl[i + 1:]
                if self.dic.lookup(c):
                    out.add(c)
        for a in range(len(pos)):              # 2 letras alteradas
            i, vi = pos[a]
            for b in range(a + 1, len(pos)):
                j, vj = pos[b]
                for x in vi:
                    for y in vj:
                        c = wl[:i] + x + wl[i + 1:j] + y + wl[j + 1:]
                        if self.dic.lookup(c):
                            out.add(c)
        out = sorted(out)
        self.memo[wl] = out
        return out

    def escolher(self, wl, cands):
        """-> (candidato, confiança) | (None, motivo_de_poupa)"""
        if wl in self.forcar:
            return self.forcar[wl], "forçada"
        if wl in REGRA2:
            return None, "regra-2 (ambiguidade gramatical)"
        if not cands:
            return None, "sem variante acentuada no dicionário"
        if len(cands) == 1:
            c = cands[0]
            return c, ("alta" if c in self.roots else "media")
        raizes = [c for c in cands if c in self.roots]
        if len(raizes) == 1:
            return raizes[0], "alta"
        if len(raizes) > 1:
            return None, f"ambíguo (radicais: {', '.join(cands)})"
        m = min(n_accents(c) for c in cands)
        win = [c for c in cands if n_accents(c) == m]
        if len(win) == 1:
            return win[0], "baixa"
        return None, f"ambíguo ({', '.join(cands)})"

    def palavra(self, w):
        """-> (nova_palavra, confiança, None) | (None, None, motivo_poupa)"""
        if has_accent(w):
            return None, None, None                  # já acentuada: intocável
        lw = w.lower()
        if len(lw) < 3:
            return None, None, None                  # < 3 letras: intocável
        if lw in self.ignore:
            return None, None, f"regra do usuário (-{lw})"
        if lw in self.forcar:
            novo, conf = self.forcar[lw], "forçada"
            return restore_case(w, novo), conf, None
        cands = self.candidatos(lw)
        if self.dic.lookup(lw):
            # Regra de ouro: o hunspell NÃO trata a forma sem acento como
            # erro — poupado (aqui ficam "esta", "ha", "amanha"…).
            if cands:
                aceite = "" if lw in self.roots else " · aceito só por regra " \
                                                     "de flexão (não é raiz)"
                return None, None, (f"hunspell aceita '{lw}'{aceite} "
                                    f"(variantes: {', '.join(cands)})")
            return None, None, None
        novo, conf = self.escolher(lw, cands)
        if novo is None:
            return None, None, conf                  # conf é o motivo de poupa
        return restore_case(w, novo), conf, None


def analyze_value(v, motor, props, spares, ctx):
    """-> valor proposto; registra trocas em props e poupados em spares."""
    if not v.strip():
        return v
    parts, last, changed = [], 0, False
    for m in WORD_RE.finditer(v):
        w = m.group()
        nova, conf, motivo = motor.palavra(w)
        if nova is not None and nova != w:
            props.append((ctx[0], ctx[1], w, nova, conf))
            parts.append(v[last:m.start()])
            parts.append(nova)
            last = m.end()
            changed = True
        elif motivo:
            spares.append((ctx[0], ctx[1], w, motivo))
    if not changed:
        return v
    parts.append(v[last:])
    return "".join(parts)


def run_analysis(cbzs, motor, tags=REPORT_TAGS):
    plans, props, spares, erros = [], [], [], []
    log(f"[-->] análise: {len(cbzs)} CBZ · tags: {', '.join(tags)}")
    for i, cbz in enumerate(cbzs, 1):
        beat(i, len(cbzs), "cbz", every=50)
        vals, _ = load(cbz)
        rel = os.path.relpath(cbz, LIBRARY)
        if vals is None:
            erros.append(f"[ERRO]      {rel} | ComicInfo ilegível")
            continue
        novo = {}
        for tag in tags:
            v = vals.get(tag, "")
            if not v:
                continue
            nv = analyze_value(v, motor, props, spares, (rel, tag))
            if nv != v:
                novo[tag] = (v, nv)
        if novo:
            plans.append((rel, novo))
    return plans, props, spares, erros


# ---------------------------------------------------------------- dry-run ---

def dry_run(cbzs, motor, out_tsv):
    plans, props, spares, erros = run_analysis(cbzs, motor)
    # confiança de cada troca, agrupada por (arquivo, tag) para a coluna 5
    conf_de = defaultdict(set)
    for rel, tag, w, n, c in props:
        conf_de[(rel, tag)].add(c)
    os.makedirs(os.path.dirname(out_tsv), exist_ok=True)
    with open(out_tsv, "w", encoding="utf-8") as fh:
        fh.write("arquivo\ttag\tvalor_atual\tvalor_proposto\tconfianca\n")
        for rel, novo in sorted(plans):
            for tag, (old, new) in sorted(novo.items()):
                conf = "+".join(sorted(conf_de.get((rel, tag), set())) or {"-"})
                fh.write("\t".join([tsv_esc(rel), tsv_esc(tag), tsv_esc(old),
                                    tsv_esc(new), conf]) + "\n")
    with open(POUP_TSV, "w", encoding="utf-8") as fh:
        fh.write("arquivo\ttag\tpalavra\tmotivo\n")
        for rel, tag, w, motivo in spares:
            fh.write(f"{rel}\t{tag}\t{w}\t{motivo}\n")

    log()
    log("=== acentos (dry-run) ===")
    log(f"CBZ analisados:       {len(cbzs)}")
    log(f"CBZ com proposta:     {len(plans)}")
    log(f"tags com proposta:    {sum(len(n) for _, n in plans)}")
    log(f"trocas de palavra:    {len(props)}")
    for e in erros:
        print(e)
    log(f"casos poupados:       {len(spares)} -> {POUP_TSV}")
    log(f"lista integral:       {out_tsv}")
    log("por confiança:        " + ", ".join(
        f"{k}={v}" for k, v in sorted(Counter(p[4] for p in props).items())))
    log("por tag:              " + ", ".join(
        f"{k}={v}" for k, v in Counter(p[1] for p in props).most_common()))

    log()
    log("--- palavras distintas que mudariam (base da whitelist) ---")
    pw = Counter((p[2], p[3]) for p in props)
    for (w, n), q in pw.most_common():
        confs = Counter(p[4] for p in props if p[2] == w)
        log(f"  {w:<26} -> {n:<26} {q:>4}x  "
            f"({', '.join(f'{k}:{v}' for k, v in sorted(confs.items()))})")

    log()
    log("--- DECISÃO PENDENTE A: hunspell acha a forma sem acento um ERRO, "
        "mas há 2+ candidatos ---")
    ambA, exA = Counter(), {}
    for rel, tag, w, motivo in spares:
        if motivo.startswith("ambíguo"):
            ambA[(w, motivo)] += 1
            exA.setdefault((w, motivo), f"{rel} | {tag}")
    if not ambA:
        log("  (nenhum)")
    for (w, motivo), q in ambA.most_common():
        log(f"  {w:<18} {q:>4}x  {motivo}   ex: {exA[(w, motivo)]}")

    log()
    log("--- DECISÃO PENDENTE B: hunspell ACEITA a forma sem acento "
        "(regra de ouro: poupa) ---")
    ambB, exB = Counter(), {}
    for rel, tag, w, motivo in spares:
        if motivo.startswith("hunspell aceita"):
            ambB[(w, motivo)] += 1
            exB.setdefault((w, motivo), f"{rel} | {tag}")
    if not ambB:
        log("  (nenhum)")
    for (w, motivo), q in ambB.most_common():
        log(f"  {w:<18} {q:>4}x  {motivo}   ex: {exB[(w, motivo)]}")

    log()
    log("--- DECISÃO PENDENTE C: regra-2 (ambiguidade gramatical, sempre "
        "poupada) ---")
    ambC = Counter(w for _, _, w, motivo in spares
                   if motivo.startswith("regra-2"))
    if not ambC:
        log("  (nenhum)")
    for w, q in ambC.most_common():
        log(f"  {w:<18} {q:>4}x")

    log()
    rnd = random.Random(20260926)
    sample = sorted(props if len(props) <= 20 else rnd.sample(props, 20))
    log("--- 20 exemplos aleatórios (arquivo | tag | atual -> proposto | conf) ---")
    for rel, tag, w, n, c in sample:
        log(f"  {rel} | {tag} | {w} -> {n} | {c}")
    sys.exit(0 if not props else 2)


# ------------------------------------------------------------- manifesto ----

def manifesto(cbzs, motor, out_json, regras_path):
    plans, props, spares, erros = run_analysis(cbzs, motor)
    for e in erros:
        print(e)
    items = [{"cbz": rel,
              "tags": {t: new for t, (old, new) in sorted(novo.items())}}
             for rel, novo in sorted(plans)]
    doc = {
        "motivo": ("Normalização de acentuação dos ComicInfo.xml "
                   "(spylls/hunspell pt_BR): só formas que o hunspell aceita "
                   "como palavra e cuja forma sem acento é erro; as letras "
                   "nunca mudam, apenas diacríticos, caixa e pontuação "
                   "preservados."),
        "data": "2026-09-26",
        "regras": regras_path or None,
        "items": items,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    log()
    log("=== acentos (manifesto) ===")
    log(f"CBZ analisados:      {len(cbzs)}")
    log(f"itens no manifesto:  {len(items)}")
    log(f"tags com proposta:   {sum(len(i['tags']) for i in items)}")
    log(f"trocas de palavra:   {len(props)}")
    log("por confiança:       " + ", ".join(
        f"{k}={v}" for k, v in sorted(Counter(p[4] for p in props).items())))
    log(f"poupados:            {len(spares)}")
    if erros:
        log(f"[AVISO] {len(erros)} CBZ ilegíveis (não entram no manifesto)")
    log(f"[ OK] manifesto -> {out_json}")
    log("[-->] próximo passo: ./scripts/cli/reparar_cbz.sh --dry-run "
        f"{out_json}   (e depois --aplicar)")
    sys.exit(1 if erros else 0)


# --------------------------------------------------- manifesto a partir TSV ---

def manifesto_tsv(tsv_path, out_json, regras_path):
    """Monta o manifesto a partir do TSV do dry-run — sem reanalisar nada.

    Cada vira "substituir": {tag: [[valor_antigo_no_XML, valor_novo]]}, o que
    dá a pré-condição no reparar_cbz.sh: se o valor antigo não estiver mais lá
    (alguém mexeu no CBZ depois do dry-run), ele recusa em vez de reescrever.
    """
    log(f"[-->] manifesto-tsv: lendo {tsv_path}")
    if not os.path.isfile(tsv_path):
        print(f"[ERRO] TSV não encontrado: {tsv_path}", file=sys.stderr)
        sys.exit(1)
    tags_de = {}                       # rel -> {tag: [old, new]}
    n_lin = n_conf = 0
    confs = Counter()
    with open(tsv_path, encoding="utf-8") as fh:
        cab = fh.readline().rstrip("\n").split("\t")
        if cab[:4] != ["arquivo", "tag", "valor_atual", "valor_proposto"]:
            print(f"[ERRO] cabeçalho inesperado no TSV: {cab}", file=sys.stderr)
            sys.exit(1)
        for num, linha in enumerate(fh, 2):
            linha = linha.rstrip("\n")
            if not linha:
                continue
            campos = linha.split("\t")
            if len(campos) != 5:
                print(f"[ERRO] {tsv_path}:{num}: esperado 5 campos, "
                      f"achei {len(campos)} (TSV corrompido?)", file=sys.stderr)
                sys.exit(1)
            rel, tag, old, new, conf = (tsv_unesc(c) for c in campos)
            if old == new:
                continue
            tags_de.setdefault(rel, {})[tag] = [old, new]
            n_lin += 1
            for c in conf.split("+"):
                confs[c] += 1
            if n_lin % 500 == 0:
                log(f"[-->] linha {n_lin}")
    if not tags_de:
        log("[ OK] TSV sem propostas — nada a manifestar")
        sys.exit(0)

    log(f"[-->] manifesto-tsv: agrupando {n_lin} trocas em "
        f"{len(tags_de)} CBZ")
    items, faltando = [], []
    for i, rel in enumerate(sorted(tags_de), 1):
        beat(i, len(tags_de), "cbz", every=100)
        if not os.path.isfile(os.path.join(LIBRARY, rel)):
            faltando.append(rel)
            continue
        subs = {}
        for tag, (old, new) in sorted(tags_de[rel].items()):
            # `old` casa contra o TEXTO XML BRUTO (por isso já escapado);
            # `new` é escapado pelo próprio reparar_cbz.sh na escrita.
            subs[tag] = [[esc(old), new]]
        items.append({"cbz": rel, "substituir": subs})

    doc = {
        "motivo": ("Normalização de acentuação dos ComicInfo.xml "
                   "(spylls/hunspell pt_BR): só letras idênticas com "
                   "diacríticos corrigidos; caixa, pontuação e espaços "
                   "preservados. Modo 'substituir' — se o valor antigo não "
                   "estiver mais no CBZ, reparar_cbz.sh recusa."),
        "data": "2026-09-26",
        "regras": regras_path or None,
        "fonte": os.path.realpath(tsv_path),
        "items": items,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    log()
    log("=== acentos (manifesto via TSV) ===")
    log(f"linhas do TSV:        {n_lin}")
    log(f"itens no manifesto:   {len(items)}")
    log(f"tags com proposta:    {sum(len(i['substituir']) for i in items)}")
    log("por confiança:        " + ", ".join(
        f"{k}={v}" for k, v in sorted(confs.items())))
    for rel in faltando:
        print(f"[AVISO]      {rel} | não existe mais sob LIBRARY_DIR "
              "(fora do manifesto)")
    if faltando:
        log(f"[AVISO] {len(faltando)} CBZ não encontrados")
    log(f"[ OK] manifesto -> {out_json}")
    log("[-->] próximo passo: ./scripts/cli/reparar_cbz.sh --dry-run "
        f"{out_json}   (e depois --aplicar)")
    sys.exit(1 if faltando else 0)


# ------------------------------------------------------------------- main ---

if MODE == "--baseline":
    baseline(collect(ARGS[0] if ARGS else ""))
elif MODE == "--dry-run":
    motor = Motor(*load_rules(os.environ.get("ACENTOS_REGRAS", "")))
    dry_run(collect(ARGS[0] if ARGS else ""),
            motor, ARGS[1] if len(ARGS) > 1 else DRY_TSV)
elif MODE == "--manifesto-tsv":
    if len(ARGS) < 2:
        print("[ERRO] --manifesto-tsv exige <in.tsv> <out.json>",
              file=sys.stderr)
        sys.exit(1)
    manifesto_tsv(ARGS[0], ARGS[1], ARGS[2] if len(ARGS) > 2 else "")
elif MODE == "--manifesto":
    out_json = ARGS[0] if ARGS else ""
    if not out_json:
        print("[ERRO] --manifesto exige <out.json>", file=sys.stderr)
        sys.exit(1)
    regras = ARGS[1] if len(ARGS) > 1 else ""
    motor = Motor(*load_rules(regras))
    manifesto(collect(ARGS[2] if len(ARGS) > 2 else ""),
              motor, out_json, regras)
PYEOF
