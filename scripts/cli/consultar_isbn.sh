#!/usr/bin/env bash
# consultar_isbn.sh — Resolve um ISBN brasileiro para título/editora/ano/autor.
#
# Uso na fase de pesquisa: o código de barras da quarta capa dá o ISBN, este
# script diz qual livro/edição ele realmente identifica (para bater com a
# pasta/arquivo). Fonte primária: busca EXATA por ISBN no Estante Virtual.
#
# Usage:
#   ./scripts/cli/consultar_isbn.sh 9788583680635
#   ./scripts/cli/consultar_isbn.sh --tsv 9788583680635 9788573516340
#   ./scripts/cli/consultar_isbn.sh --json out.json 9788583680635
#
# Output (default): one block per ISBN with `[ OK]`/`[ERRO]` lines.
#   --tsv  → `ISBN <TAB> titulo <TAB> autor <TAB> ano <TAB> preco`
#   --json → {"978...": {...}, ...}
#
# Logging: every step is printed (fetch, parse, emit) — a silent script looks
# hung and gets killed by the shell timeout. See "Logging" in README.md.
#
# Exit: 0 all ISBNs resolved, 2 some unresolved, 1 error.

set -euo pipefail
export PYTHONUNBUFFERED=1

MODE="human"
OUT=""
ISBNS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tsv)  MODE="tsv"; shift ;;
        --json) MODE="json"; OUT="${2:?--json needs a path}"; shift 2 ;;
        -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) echo "Usage: $0 [--tsv|--json FILE] <isbn> [isbn...]" >&2; exit 1 ;;
        *)  ISBNS+=("$1"); shift ;;
    esac
done
if [ ${#ISBNS[@]} -eq 0 ]; then
    echo "Usage: $0 [--tsv|--json FILE] <isbn> [isbn...]" >&2
    exit 1
fi

source .venv/bin/activate 2>/dev/null || true

python3 - "${MODE}" "${OUT}" "${ISBNS[@]}" << 'PYEOF'
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.getcwd())
from scripts.cli.progress import beat, log

MODE = sys.argv[1]
OUT = sys.argv[2]
ISBNS = sys.argv[3:]

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
EV = "https://www.estantevirtual.com.br/busca?q={q}"


def ean_ok(code: str) -> bool:
    if not (code.isdigit() and len(code) == 13):
        return False
    s = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(code[:12]))
    return (10 - s % 10) % 10 == int(code[12])


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    if data[:2] == b"\x1f\x8b":
        import gzip
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def parse(page: str, query: str) -> dict:
    out = {}
    # Product facets carry the authoritative pair for THIS search:
    #   {"name":"isbn","value":"978..."} , {"name":"year","value":"2015"}
    m = re.search(r'"name":"isbn","value":"([0-9Xx]+)"', page)
    if m and m.group(1) != query:
        # The catalog returned an unrelated product → ISBN not in stock here.
        return out
    if m:
        out["isbn"] = m.group(1)
        y = re.search(r'"name":"year","value":"(\d{4})"', page)
        if y:
            out["ano"] = y.group(1)
    # Title / author / price come from the dataLayer impression of that product.
    m = re.search(r'"ecommerce":\{"currencyCode":"[^"]*","impressions":\[(.*?)\]\}',
                  page, re.S)
    if m:
        blk = m.group(1)
        for key, rx in (("titulo", r'"name":"([^"]+)"'),
                        ("autor", r'"brand":"([^"]*)"'),
                        ("preco", r'"price":([0-9.]+)')):
            g = re.search(rx, blk)
            if g:
                out[key] = g.group(1)
    for ed in sorted(set(re.findall(r'editora-([a-z0-9-]+)', page))):
        out.setdefault("editoras", []).append(ed)
    if not out.get("titulo") or not out.get("isbn"):
        out.pop("titulo", None)
    return out


log(f"[-->] consultando {len(ISBNS)} ISBN no Estante Virtual")
results = {}
resolved = 0
for i, isbn in enumerate(ISBNS, 1):
    beat(i, len(ISBNS), "isbn", every=1, prefix="[-->]")
    if not ean_ok(isbn):
        log(f"[AVISO] {isbn}: dígito verificador inválido — consultando mesmo assim")
    try:
        page = fetch(EV.format(q=urllib.parse.quote(isbn)))
        got = parse(page, isbn)
    except Exception as exc:  # noqa: BLE001
        got = {}
        log(f"[ERRO] {isbn}: fetch falhou ({exc})")
    got["isbn"] = isbn
    got["ean_valido"] = ean_ok(isbn)
    got["encontrado"] = bool(got.get("titulo"))
    results[isbn] = got
    if got["encontrado"]:
        resolved += 1
        if MODE == "human":
            log(f"[ OK] {isbn} → {got['titulo']} | autor={got.get('autor', '-')} "
                f"| ano={got.get('ano', '-')} | "
                f"editora={','.join(got.get('editoras', [])) or '-'}")
    else:
        if MODE == "human":
            log(f"[ERRO] {isbn}: sem resultado")

if MODE == "json":
    os.makedirs(os.path.dirname(os.path.abspath(OUT)) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    log(f"[ OK] JSON gravado: {OUT}")
elif MODE == "tsv":
    for isbn in ISBNS:
        g = results[isbn]
        print("\t".join([isbn, g.get("titulo", ""), g.get("autor", ""),
                         g.get("ano", ""),
                         str(g.get("preco", ""))]), flush=True)

log(f"[ OK] {resolved}/{len(ISBNS)} ISBNs resolvidos")
sys.exit(0 if resolved == len(ISBNS) else 2)
PYEOF
