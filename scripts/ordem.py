"""
ordem.py — Reading orders for characters and BIG events (graph in ordem/, disk is the truth for "what I own").

Usage:
    python3 scripts/ordem.py validar
    python3 scripts/ordem.py alvos
    python3 scripts/ordem.py comecar "Lanterna Verde" [--profundidade N] [--com-recomenda]
    python3 scripts/ordem.py baixar  "Crise nas Infinitas Terras"
    python3 scripts/ordem.py gerar [ALVO ...]            # md + mermaid + cbl + Obsidian vault in <DATA_DIR>/ordem
    python3 scripts/ordem.py sync-komga [ALVO ...] [--aplicar]
    python3 scripts/ordem.py novos CBZ [CBZ ...]         # suggestions for newly converted files
    python3 scripts/ordem.py aplicar PROPOSTA.json [--dry-run]
    python3 scripts/ordem.py aprovar ID [ID ...] | --todos

Common: --ordem-dir DIR (default <repo>/ordem), --lib DIR (default config.LIBRARY_DIR).
Exit: 0 ok; 1 validation/usage errors; 2 Komga errors.
"""

import argparse
import copy
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import biblioteca as bib  # noqa: E402
from scripts import ordem_disco as disco  # noqa: E402
from scripts import ordem_grafo as grafo  # noqa: E402
from scripts import ordem_komga as komga  # noqa: E402
from scripts import ordem_saidas as saidas  # noqa: E402

GRUPO_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


# ---------------------------------------------------------------- helpers
def _carregar_validado(args) -> dict | None:
    dados = grafo.carregar(args.ordem_dir)
    erros, avisos = grafo.validar(dados)
    for a in avisos:
        print(f"[AVISO] {a}", file=sys.stderr)
    if erros:
        for e in erros:
            print(f"[ERRO] {e}", file=sys.stderr)
        print(f"{len(erros)} erro(s) — corrija em ordem/ antes de consultar.", file=sys.stderr)
        return None
    return dados


def _resolver(indice):
    return lambda unit: disco.resolver_unidade(unit, indice)


def _alvos_pedidos(dados: dict, nomes: list) -> list | None:
    if not nomes:
        return list(dados["alvos"])
    ids = []
    for nome in nomes:
        aid = grafo.resolver_alvo(dados, nome)
        if aid is None:
            print(f"ERRO: alvo '{nome}' não existe. Rode 'ordem.py alvos'.", file=sys.stderr)
            return None
        ids.append(aid)
    return ids


def _consultas(args, dados: dict, ids: list) -> list:
    indice = disco.indexar(bib.library_root(args.lib))
    res = _resolver(indice)
    return [grafo.montar_consulta(dados, aid, res, getattr(args, "profundidade", None),
                                  getattr(args, "com_recomenda", False)) for aid in ids], res


# ---------------------------------------------------------------- commands
def cmd_validar(args) -> int:
    dados = grafo.carregar(args.ordem_dir)
    erros, avisos = grafo.validar(dados)
    for a in avisos:
        print(f"[AVISO] {a}")
    for e in erros:
        print(f"[ERRO] {e}")
    print(f"{len(dados['alvos'])} alvos · {len(dados['unidades'])} unidades · "
          f"{len(erros)} erro(s) · {len(avisos)} aviso(s)")
    return 1 if erros else 0


def cmd_alvos(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    indice = disco.indexar(bib.library_root(args.lib))
    res = _resolver(indice)
    for aid, alvo in dados["alvos"].items():
        c = grafo.montar_consulta(dados, aid, res)
        r = c["resumo"]
        print(f"{aid:<32} {alvo['tipo']:<10} {alvo['nome']}  "
              f"({r['total']} unidades: TEM {r['tem']} · PARCIAL {r['parcial']} · FALTA {r['falta']})")
    return 0


def _um_alvo(args):
    dados = _carregar_validado(args)
    if dados is None:
        return None, None
    aid = grafo.resolver_alvo(dados, args.alvo)
    if aid is None:
        print(f"ERRO: alvo '{args.alvo}' não existe. Rode 'ordem.py alvos'.", file=sys.stderr)
        return None, None
    return dados, aid


def cmd_comecar(args) -> int:
    dados, aid = _um_alvo(args)
    if dados is None:
        return 1
    consultas, _ = _consultas(args, dados, [aid])
    print(saidas.render_texto(consultas[0]))
    return 0


def cmd_baixar(args) -> int:
    dados, aid = _um_alvo(args)
    if dados is None:
        return 1
    consultas, _ = _consultas(args, dados, [aid])
    print(saidas.render_baixar(consultas[0]))
    return 0


def _saida_dir(args) -> str:
    if args.saida:
        return os.path.abspath(args.saida)
    import config
    return os.path.join(config.DATA_DIR, "ordem")


def cmd_gerar(args) -> int:
    dados = _carregar_validado(args)
    ids = _alvos_pedidos(dados, args.alvos) if dados else None
    if ids is None:
        return 1
    consultas, res = _consultas(args, dados, ids)
    destino = _saida_dir(args)
    for nome in saidas.gerar_tudo(dados, consultas, res, destino):
        print(f"OK {os.path.join(destino, nome)}")
    return 0


def cmd_sync_komga(args) -> int:
    dados = _carregar_validado(args)
    ids = _alvos_pedidos(dados, args.alvos) if dados else None
    if ids is None:
        return 1
    consultas, _ = _consultas(args, dados, ids)
    try:
        cliente, lib_id, nome_lib = komga.cliente_da_config()
        mapa = komga.mapear_livros(cliente, lib_id, nome_lib)
        for linha in komga.sincronizar(cliente, consultas, mapa, aplicar=args.aplicar):
            print(linha)
    except komga.KomgaErro as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2
    if not args.aplicar:
        print("Dry-run: nada foi gravado. Use --aplicar para criar/atualizar as listas.")
    return 0


def _vizinhos(dados: dict, entrada: dict, limite: int = 3) -> list:
    """Units that already track the same series, nearest number first (insertion hints)."""
    try:
        alvo_num = float(entrada["numero_key"].split(":")[1]) if entrada["numero_key"] else None
    except ValueError:
        alvo_num = None
    pontos = []
    for uid, u in dados["unidades"].items():
        for it in grafo.itens_da_unidade(u):
            if it["tipo"] == "issue" and grafo.norm(it["serie"]) in entrada["series"]:
                dist = abs(float(it["numero"]) - alvo_num) if alvo_num is not None else 0
                pontos.append((dist, uid))
    vistos, out = set(), []
    for _, uid in sorted(pontos):
        if uid not in vistos:
            vistos.add(uid)
            out.append(uid)
    return out[:limite]


def sugerir(dados: dict, entrada: dict) -> dict:
    """Deterministic suggestions: targets by character / big-event StoryArc, units already covering the file."""
    cobre = []
    for uid, u in dados["unidades"].items():
        if any(disco.Indice([entrada]).casar(it) for it in grafo.itens_da_unidade(u)):
            cobre.append(uid)
    chars = {grafo.norm(p) for p in entrada["personagens"]}
    arcs = {grafo.norm(a) for a in entrada["storyarc"]}
    sugestoes = []
    for aid, alvo in dados["alvos"].items():
        if alvo["tipo"] == "personagem":
            hit = [p for p in alvo["personagens"] if grafo.norm(p) in chars]
            if hit:
                sugestoes.append({"alvo": aid, "motivo": f"personagem {', '.join(hit)}"})
        elif grafo.norm(alvo["nome"]) in arcs or arcs & {grafo.norm(a) for a in alvo.get("aliases", [])}:
            sugestoes.append({"alvo": aid, "motivo": "StoryArc do evento"})
    return {"arquivo": entrada["rel"], "ja_em_unidades": cobre, "sugestoes": sugestoes,
            "vizinhos": _vizinhos(dados, entrada)}


def cmd_novos(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    raiz = bib.library_root(args.lib)
    resultados = []
    for caminho in args.cbz:
        ap = os.path.abspath(caminho)
        if not os.path.isfile(ap):
            print(f"ERRO: arquivo não encontrado: {caminho}", file=sys.stderr)
            return 1
        rel = os.path.relpath(ap, raiz)
        entrada = disco._entrada(ap, rel, os.path.dirname(rel))  # noqa: SLF001
        resultados.append(sugerir(dados, entrada))
    if args.json:
        print(json.dumps(resultados, indent=2, ensure_ascii=False))
        return 0
    for r in resultados:
        print(f"NOVO: {r['arquivo']}")
        print(f"  já nas unidades: {', '.join(r['ja_em_unidades']) or '—'}")
        print("  listas sugeridas: " + (", ".join(f"{s['alvo']} ({s['motivo']})" for s in r["sugestoes"]) or "—"))
        print(f"  vizinhos (mesma série): {', '.join(r['vizinhos']) or '—'}")
    return 0


def cmd_aplicar(args) -> int:
    dados = grafo.carregar(args.ordem_dir)
    if dados["erros"]:
        for e in dados["erros"]:
            print(f"[ERRO] {e}", file=sys.stderr)
        return 1
    try:
        with open(args.proposta, encoding="utf-8") as fh:
            prop = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"ERRO: proposta ilegível ({exc})", file=sys.stderr)
        return 1
    grupo = prop.get("destino", "")
    if not GRUPO_RE.match(grupo):
        print("ERRO: proposta precisa de \"destino\" (slug do arquivo em ordem/unidades/)", file=sys.stderr)
        return 1

    novo = copy.deepcopy(dados)
    adicionados, alvos_novos, ignorados, editados = [], [], [], []
    for alvo in prop.get("alvos", []):
        if alvo.get("id") in novo["alvos"]:
            ignorados.append(f"alvo {alvo.get('id')} (já existe)")
        else:
            novo["alvos"][alvo.get("id", "")] = alvo
            alvos_novos.append(alvo.get("id"))
    for unit in prop.get("unidades", []):
        unit = {**unit, "status": "proposto"}
        uid = unit.get("id", "")
        existente = novo["unidades"].get(uid)
        if existente is not None:
            igual = {k: v for k, v in existente.items() if not k.startswith("_")} == unit
            (ignorados if igual else novo["erros"]).append(
                f"unidade {uid} (idêntica, ignorada)" if igual else f"unidade '{uid}': id já existe — escolha outro id")
            continue
        unit["_arquivo"] = grupo
        novo["unidades"][uid] = unit
        adicionados.append(uid)

    # Edits to EXISTING units (e.g. a new unit must precede an old one): only additive, never rewrites a unit.
    for ed in prop.get("edicoes", []):
        uid = ed.get("id", "")
        unit_ed = novo["unidades"].get(uid)
        if unit_ed is None:
            novo["erros"].append(f"edição: unidade '{uid}' não existe")
            continue
        extra = set(ed) - {"id", "add_requer", "add_recomenda", "add_alvos", "motivo"}
        if extra:
            novo["erros"].append(f"edição '{uid}': campos não permitidos {sorted(extra)}")
            continue
        mudou = False
        for campo, chave in (("requer", "add_requer"), ("recomenda", "add_recomenda"), ("alvos", "add_alvos")):
            for valor in ed.get(chave, []):
                if valor not in unit_ed.setdefault(campo, []):
                    unit_ed[campo].append(valor)
                    mudou = True
        if ed.get("motivo") and ed["motivo"] not in unit_ed.get("motivo", ""):
            unit_ed["motivo"] = f"{unit_ed['motivo']}; {ed['motivo']}" if unit_ed.get("motivo") else ed["motivo"]
            mudou = True
        if mudou and uid not in editados:
            editados.append(uid)

    erros, avisos = grafo.validar(novo)
    for a in avisos:
        print(f"[AVISO] {a}", file=sys.stderr)
    if erros:
        for e in erros:
            print(f"[ERRO] {e}", file=sys.stderr)
        print("Nada foi gravado.", file=sys.stderr)
        return 1
    print(f"{len(adicionados)} unidade(s) nova(s), {len(editados)} editada(s), {len(alvos_novos)} alvo(s) novo(s)"
          + (f"; ignorado: {'; '.join(ignorados)}" if ignorados else ""))
    if args.dry_run or not (adicionados or alvos_novos or editados):
        print("Dry-run: nada gravado." if args.dry_run else "Nada a gravar.")
        return 0
    base = args.ordem_dir or grafo.ORDEM_DIR
    grupos = {novo["unidades"][u]["_arquivo"] for u in adicionados + editados}
    for g_ in sorted(grupos):
        grafo.gravar_json(os.path.join(base, "unidades", f"{g_}.json"),
                          {"unidades": grafo.unidades_do_arquivo(novo, g_)})
    if alvos_novos:
        grafo.gravar_json(os.path.join(base, "alvos.json"), {"alvos": list(novo["alvos"].values())})
    print("OK gravado (status: proposto). Aprove com: ordem.py aprovar <id> ...")
    return 0


def cmd_aprovar(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    ids = [u for u, v in dados["unidades"].items() if v["status"] == "proposto"] if args.todos else args.ids
    faltando = [i for i in ids if i not in dados["unidades"]]
    if faltando:
        print(f"ERRO: unidade(s) inexistente(s): {', '.join(faltando)}", file=sys.stderr)
        return 1
    grupos = set()
    for uid in ids:
        dados["unidades"][uid]["status"] = "aprovado"
        grupos.add(dados["unidades"][uid]["_arquivo"])
    base = args.ordem_dir or grafo.ORDEM_DIR
    for grupo in sorted(grupos):
        grafo.gravar_json(os.path.join(base, "unidades", f"{grupo}.json"),
                          {"unidades": grafo.unidades_do_arquivo(dados, grupo)})
    print(f"OK {len(ids)} unidade(s) aprovada(s)")
    return 0


# ---------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ordens de leitura (personagens e grandes eventos).")
    p.add_argument("--ordem-dir", default=None)
    p.add_argument("--lib", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validar").set_defaults(fn=cmd_validar)
    sub.add_parser("alvos").set_defaults(fn=cmd_alvos)
    for nome, fn in (("comecar", cmd_comecar), ("baixar", cmd_baixar)):
        s = sub.add_parser(nome)
        s.add_argument("alvo")
        s.add_argument("--profundidade", type=int, default=None)
        s.add_argument("--com-recomenda", action="store_true")
        s.set_defaults(fn=fn)
    s = sub.add_parser("gerar")
    s.add_argument("alvos", nargs="*")
    s.add_argument("--saida", default=None)
    s.set_defaults(fn=cmd_gerar)
    s = sub.add_parser("sync-komga")
    s.add_argument("alvos", nargs="*")
    s.add_argument("--aplicar", action="store_true")
    s.set_defaults(fn=cmd_sync_komga)
    s = sub.add_parser("novos")
    s.add_argument("cbz", nargs="+")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_novos)
    s = sub.add_parser("aplicar")
    s.add_argument("proposta")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_aplicar)
    s = sub.add_parser("aprovar")
    s.add_argument("ids", nargs="*")
    s.add_argument("--todos", action="store_true")
    s.set_defaults(fn=cmd_aprovar)
    return p


def main() -> None:
    args = build_parser().parse_args()
    if args.cmd == "aprovar" and not (args.ids or args.todos):
        print("ERRO: informe ids ou --todos", file=sys.stderr)
        sys.exit(1)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
