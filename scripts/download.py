"""
download.py — download comics from a link straight into INPUT_DIR (the pipeline processes them next).

Usage:
    python3 scripts/download.py <fonte> [--serie "Nome"] [--volume AAAA] [--dry-run] [--refazer]
                                      [--ids 1-12,15] [--dir /pasta/na/share] [--verbose]

<fonte>: saved forum page (.html, "Salvar página como…" — recommended), the topic URL, or a TeraBox share link.
Each edition becomes `<Série> #NNN (<Ano>).cbr|cbz|pdf` (extension from the file's magic bytes);
TeraBox files keep their own name. Already-downloaded and already-in-library issues are skipped
(`--refazer` ignores both). Re-running the same source resumes: the disk is the truth, only links,
attempts and failure reasons live in <DATA_DIR>/downloads/<id>.json.

Output: one line per file ([ OK] / [AVISO] / [ERRO]); then DOWNLOAD_ID=<id> and
RESUMO: ok N · pulados N · falhas N. Exit 0 ok · 1 usage/fatal · 2 some downloads failed ·
3 needs an answer (a `PERGUNTA:` line was printed).
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import dl_4shared, dl_common as K, dl_source as F, dl_mediafire, dl_mega, dl_terabox # noqa: E402
from scripts.cli.progress import log  # noqa: E402

HOSTS = {"mediafire": dl_mediafire, "mega": dl_mega, "4shared": dl_4shared, "terabox": dl_terabox}
PERGUNTA_PAGINA = ("não consegui ler a página do fórum (ou ela não tem blocos de edição). Salve-a com "
                   "'Salvar página como…' (Método A, docs/download.md) e informe o caminho do .html")


class Pergunta(Exception):
    pass


def _cfg():
    import config
    return config


# ---------------------------------------------------------------- planning
def plan_page(text: str, args) -> tuple:
    """-> (dl_id, state_meta, rows). Raises Pergunta when the series cannot be determined."""
    fonte = F.parse_page(text, args.serie or "", args.volume or "")
    if not fonte.itens and not fonte.ignorados:
        raise Pergunta(PERGUNTA_PAGINA)
    if not fonte.serie:
        raise Pergunta("qual é o nome da série (ex.: \"Asa Noturna\")? Reexecute com --serie \"Nome\" [--volume AAAA]")
    if args.ids:
        F.apply_ids(fonte, args.ids)
    for lab in fonte.duplicados:
        log(f"[AVISO] rótulo duplicado na página: {lab} (só o primeiro será usado)")
    for lab, url, why in fonte.ignorados:
        log(f"[AVISO] {why} em bloco de edição: {lab} → {K.sanitize(url.split('/')[2] if '//' in url else url)}")
    indir = K.input_dir()
    index = [] if args.refazer else F.library_index(_cfg().LIBRARY_DIR)
    rows = []
    for it in fonte.itens:
        row = {"label": it.label, "host": it.host, "nome": it.nome, "url": it.url, "tamanho": 0,
               "acao": "baixar", "motivo": ""}
        if not args.refazer:
            if K.find_valid(indir, it.nome):
                row.update(acao="pular", motivo="já em input")
            elif F.in_library(it, fonte.serie, fonte.volume, index):
                row.update(acao="pular", motivo="já na biblioteca")
        rows.append(row)
    key = "|".join([fonte.serie, fonte.volume] + sorted(r["url"] for r in rows))
    meta = {"tipo": "html", "serie": fonte.serie, "volume": fonte.volume, "anomalias": len(fonte.duplicados)
            + len(fonte.ignorados)}
    return K.download_id(key), meta, rows


def plan_terabox(url: str, args) -> tuple:
    share = dl_terabox.open_file(url, args.dir or "")
    indir = K.input_dir()
    rows = []
    for r in share.remotes:
        row = {"label": r.name, "host": "terabox", "nome": r.stem, "url": "", "tamanho": r.size,
               "acao": "baixar", "motivo": "", "remote": r}
        have = K.find_valid(indir, r.stem) if not args.refazer else None
        if have and r.size and os.path.getsize(have) == r.size:
            row.update(acao="pular", motivo="já em input")
        rows.append(row)
    for name, why in share.skipped:
        rows.append({"label": name, "host": "terabox", "nome": K.sanitize(K.stem_of(name)), "url": "",
                     "tamanho": 0, "acao": "pular", "motivo": why})
    return K.download_id("terabox:" + share.surl), {"tipo": "terabox", "surl": share.surl}, rows, share


def print_table(rows: list) -> None:
    log(f"[-->] plano: {len(rows)} item(ns)")
    for n, r in enumerate(rows, 1):
        act = "baixar" if r["acao"] == "baixar" else f"pular ({r['motivo']})"
        log(f"  {n:>3}  {r['label'][:28]:<28} {r['host']:<9} {r['nome']}  → {act}")


# ---------------------------------------------------------------- execution
def _fetch_page(url: str) -> str:
    r = K.cf_get(url, timeout=60, allow_redirects=True)
    if r.status_code != 200:
        raise Pergunta(PERGUNTA_PAGINA)
    return r.text


def _download_one(row: dict, share, indir: str, verbose: bool) -> str:
    part = os.path.join(indir, row["nome"] + ".part")
    host, url, label = row["host"], row["url"], row["nome"]

    def attempt():
        if host == "mediafire":
            dl_mediafire.download(url, part, label, verbose=verbose)
        elif host == "4shared":
            dl_4shared.download(url, part, label, verbose=verbose)
        elif host == "mega":
            dl_mega.download(url, part, label, verbose=verbose)
        elif host == "terabox":
            dl_terabox.download(share, row["remote"], part, label, verbose=verbose)
        else:
            raise K.DownloadError(f"host sem suporte: {host}", retry=False)
        try:
            return K.finalize(part, row["nome"], indir)
        except K.DownloadError:
            for p in (part, part + ".aria2"):
                if os.path.exists(p):
                    os.remove(p)
            raise

    return K.with_retries(attempt, label, verbose)


def _drop_stale(indir: str, nome: str, keep: str) -> None:
    """--refazer: remove other-extension leftovers with the same stem."""
    from scripts.download_queue import EXTS
    for ext in EXTS:
        p = os.path.join(indir, nome + ext)
        if os.path.isfile(p) and os.path.abspath(p) != os.path.abspath(keep):
            os.remove(p)


def run(rows: list, dl_id: str, meta: dict, share, args) -> int:
    indir = K.input_dir()
    todo = [r for r in rows if r["acao"] == "baixar"]
    state = K.load_state(dl_id)
    state.update(meta)
    state["fonte"] = args.fonte
    items = state.setdefault("itens", {})
    for r in rows:
        e = items.setdefault(r["nome"], {"tentativas": 0})
        e.update(host=r["host"], label=r["label"])
        if r["url"]:
            e["url"] = r["url"]
        if r.get("remote"):
            e["fs_id"] = r["remote"].fs_id
    ok = skipped = failed = 0
    missing = {}
    for host in {r["host"] for r in todo}:
        hint = HOSTS[host].requires()
        if hint:
            missing[host] = hint
            log(f"[ERRO] {hint}")
    try:
        K.check_space(indir, sum(r["tamanho"] for r in todo))
    except K.DownloadError as exc:
        log(f"[ERRO] {exc.reason}")
        return 1
    if "4shared" in {r["host"] for r in todo}:
        log("[AVISO] 4shared é melhor esforço (não validado)")
    for r in rows:
        if r["acao"] == "pular":
            skipped += 1
            items[r["nome"]].update(estado="pulado", motivo=r["motivo"])
    for i, r in enumerate(todo, 1):
        e = items[r["nome"]]
        if r["host"] in missing:
            failed += 1
            e.update(estado="falha", motivo=missing[r["host"]])
            log(f"[ERRO] {r['nome']}: {missing[r['host']]}")
            continue
        if args.verbose:
            log(f"[-->] {i}/{len(todo)} {r['nome']} ({r['host']})")
        e["tentativas"] = e.get("tentativas", 0) + 1
        t0 = time.time()
        try:
            final = _download_one(r, share, indir, args.verbose)
            if args.refazer:
                _drop_stale(indir, r["nome"], final)
            ok += 1
            e.update(estado="ok", motivo="", arquivo=os.path.basename(final))
            log(f"[ OK] {os.path.basename(final)} ({os.path.getsize(final) / 1024 / 1024:.1f} MB, {time.time() - t0:.0f}s)")
        except K.DownloadError as exc:
            failed += 1
            why = K.redact(exc.reason, K_secret())
            e.update(estado="falha", motivo=why)
            log(f"[ERRO] {r['nome']}: {why}")
        K.save_state(dl_id, state)
        if i < len(todo):
            K.pause_between_items()
    K.save_state(dl_id, state)
    log(f"DOWNLOAD_ID={dl_id}")
    log(f"RESUMO: ok {ok} · pulados {skipped} · falhas {failed}")
    return 2 if failed else 0


def K_secret() -> str:
    try:
        return dl_terabox.ndus()
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- cli
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="download.sh", description="Baixa HQs de um link para INPUT_DIR.")
    p.add_argument("fonte", help=".html salvo do fórum, URL do tópico ou link de pasta do TeraBox")
    p.add_argument("--serie", default="", help="nome da série (quando o título da página não serve)")
    p.add_argument("--volume", default="", help="ano de início do volume (AAAA)")
    p.add_argument("--dry-run", action="store_true", help="só mostra o plano")
    p.add_argument("--refazer", action="store_true", help="ignora o que já existe em input/ e na biblioteca")
    p.add_argument("--ids", default="", help="só estas edições numeradas, ex.: 1-12,15 (fontes HTML)")
    p.add_argument("--dir", default="", help="TeraBox: pasta dentro da share (override da raiz descoberta)")
    p.add_argument("--verbose", action="store_true", help="mostra cada passo de cada arquivo")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        src = os.path.expanduser(args.fonte)
        share = None
        if os.path.isfile(src):
            dl_id, meta, rows = plan_page(F.read_source(src), args)
        elif args.fonte.lower().startswith(("http://", "https://")):
            if F.host_of(args.fonte) == "terabox":
                if args.ids:
                    log("[AVISO] --ids só vale para páginas do fórum; ignorado no TeraBox")
                dl_id, meta, rows, share = plan_terabox(args.fonte, args)
            else:
                dl_id, meta, rows = plan_page(_fetch_page(args.fonte), args)
        else:
            log(f"[ERRO] fonte não encontrada: {args.fonte}")
            return 1
    except Pergunta as q:
        log(f"PERGUNTA: {q}")
        return 3
    except K.DownloadError as exc:
        log(f"[ERRO] {K.redact(exc.reason, K_secret())}")
        return 1
    except Exception as exc:  # noqa: BLE001
        log(f"[ERRO] {type(exc).__name__}: {K.redact(str(exc)[:200], K_secret())}")
        return 1
    if not rows:
        log("[ERRO] nenhum item para baixar na fonte")
        return 1
    print_table(rows)
    if args.dry_run:
        log(f"DOWNLOAD_ID={dl_id}")
        log(f"DRY-RUN: baixar {sum(r['acao'] == 'baixar' for r in rows)} · "
            f"pular {sum(r['acao'] == 'pular' for r in rows)}")
        return 0
    return run(rows, dl_id, meta, share, args)


if __name__ == "__main__":
    sys.exit(main())
