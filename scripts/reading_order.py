"""
reading_order.py — Reading orders for characters and BIG events (tracks in ordem/, disk is the truth for "what I own").

Usage:
    python3 scripts/reading_order.py validar
    python3 scripts/reading_order.py alvos
    python3 scripts/reading_order.py comecar "Lanterna Verde" [--solo] [--desde UNIDADE] [--ate UNIDADE] [--com-opcionais] [--motivos]
    python3 scripts/reading_order.py baixar  "Crise nas Infinitas Terras" [mesmas opções]
    python3 scripts/reading_order.py ate UNIDADE [--motivos]     # tudo que precisa ser lido até chegar nessa unidade
    python3 scripts/reading_order.py gerar [ALVO ...]            # md + cbl + index.html (visual) in <DATA_DIR>/ordem
    python3 scripts/reading_order.py sync-komga [ALVO ...] [--aplicar]
    python3 scripts/reading_order.py novos CBZ [CBZ ...] [--json]
    python3 scripts/reading_order.py aplicar PROPOSTA.json [--dry-run]
    python3 scripts/reading_order.py aprovar ID [ID ...] | --todos [--forcar]
    python3 scripts/reading_order.py completa ALVO [--desmarcar]
    python3 scripts/reading_order.py lacunas                      # o que ainda não está confiável/completo
    python3 scripts/reading_order.py cobertura ALVO               # livros do personagem na biblioteca fora de qualquer unidade
    python3 scripts/reading_order.py era [ALVO ...] [--json]      # trilhas de personagem x era atual (All In): onde parou, o que falta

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

from scripts import library as bib # noqa: E402
from scripts import order_disk as disco # noqa: E402
from scripts import order_era as era_mod # noqa: E402
from scripts import order_graph as grafo # noqa: E402
from scripts import order_komga as komga # noqa: E402
from scripts import order_outputs as saidas # noqa: E402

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
            print(f"ERRO: alvo '{nome}' não existe. Rode 'reading_order.py alvos'.", file=sys.stderr)
            return None
        ids.append(aid)
    return ids


def _opts(args) -> dict:
    return {"opcional": getattr(args, "com_opcionais", False), "desde": getattr(args, "desde", None),
            "ate": getattr(args, "ate", None)}


def _consulta(dados, aid, res, completa=True, **kw):
    return grafo.montar_consulta(dados, aid, res, completa=completa, **kw)


def _pares(dados: dict, ids: list, res) -> list:
    """[(completa, solo)] per target — the shape every view/sync consumes."""
    return [(_consulta(dados, aid, res, True, opcional=True), _consulta(dados, aid, res, False)) for aid in ids]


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
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    for aid, alvo in dados["alvos"].items():
        r = _consulta(dados, aid, res, False)["resumo"]
        rc = _consulta(dados, aid, res, True)["resumo"]
        marca = "completa" if alvo.get("completa") else "incompleta"
        sit = grafo.situacao_era(dados, aid) if alvo["tipo"] == "personagem" else None
        if sit is not None:
            marca += " · " + ("na era" if sit["alcanca"] else f"para em {sit['ultima_data'] or '?'}")
        print(f"{aid:<28} {alvo['tipo']:<10} {alvo['nome']}  [{marca}]  "
              f"({r['total']} unidades: TEM {r['tem']} · PARCIAL {r['parcial']} · FALTA {r['falta']}"
              f"; +{rc['externas']} de outras trilhas)")
    return 0


def _um_alvo(args):
    dados = _carregar_validado(args)
    if dados is None:
        return None, None
    aid = grafo.resolver_alvo(dados, args.alvo)
    if aid is None:
        print(f"ERRO: alvo '{args.alvo}' não existe. Rode 'reading_order.py alvos'.", file=sys.stderr)
        return None, None
    return dados, aid


def _consulta_do_pedido(args):
    dados, aid = _um_alvo(args)
    if dados is None:
        return None
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    try:
        return _consulta(dados, aid, res, completa=not args.solo, **_opts(args))
    except ValueError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return None


def cmd_comecar(args) -> int:
    c = _consulta_do_pedido(args)
    if c is None:
        return 1
    print(saidas.render_texto(c, motivos=args.motivos))
    return 0


def cmd_baixar(args) -> int:
    c = _consulta_do_pedido(args)
    if c is None:
        return 1
    print(saidas.render_baixar(c))
    return 0


def cmd_ate(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    if args.unidade not in dados["unidades"]:
        print(f"ERRO: unidade '{args.unidade}' não existe.", file=sys.stderr)
        return 1
    trilhas = grafo.trilhas_da_unidade(dados, args.unidade)
    if not trilhas:
        print(f"ERRO: unidade '{args.unidade}' não está em nenhuma trilha.", file=sys.stderr)
        return 1
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    base = grafo.expandir_unidade(dados, args.unidade, opcional=args.com_opcionais)
    c = grafo.montar_consulta(dados, trilhas[0], res, linhas_base=base)
    print(saidas.render_texto(c, motivos=args.motivos))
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
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    destino = _saida_dir(args)
    # The HTML page always carries every target (cross-track links need them), regardless of the filter.
    todos = list(dados["alvos"])
    pares = _pares(dados, todos, res)
    escritos = saidas.gerar_tudo(pares, destino)
    for nome in escritos:
        if nome == "index.html" or os.path.splitext(nome)[0] in ids:
            print(f"OK {os.path.join(destino, nome)}")
    return 0


def cmd_sync_komga(args) -> int:
    dados = _carregar_validado(args)
    ids = _alvos_pedidos(dados, args.alvos) if dados else None
    if ids is None:
        return 1
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    pares = _pares(dados, ids, res)
    try:
        cliente, lib_id, nome_lib = komga.cliente_da_config()
        mapa = komga.mapear_livros(cliente, lib_id, nome_lib)
        for linha in komga.sincronizar(cliente, pares, mapa, aplicar=args.aplicar):
            print(linha)
    except komga.KomgaErro as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2
    if not args.aplicar:
        print("Dry-run: nada foi gravado. Use --aplicar para criar/atualizar as listas.")
    return 0


# ---------------------------------------------------------------- new comics
def _vizinhos(dados: dict, entrada: dict, limite: int = 3) -> list:
    """Units that already track the same series, nearest number first, with the tracks they sit in."""
    try:
        alvo_num = float(entrada["numero_key"].split(":")[1]) if entrada["numero_key"] else None
    except ValueError:
        alvo_num = None
    pontos = []
    for uid, u in dados["unidades"].items():
        for it in grafo.todos_os_itens(u):
            if it["tipo"] == "issue" and grafo.norm(it["serie"]) in entrada["series"]:
                dist = abs(float(it["numero"]) - alvo_num) if alvo_num is not None else 0
                pontos.append((dist, uid))
    vistos, out = set(), []
    for _, uid in sorted(pontos):
        if uid not in vistos:
            vistos.add(uid)
            out.append({"unidade": uid, "trilhas": grafo.trilhas_da_unidade(dados, uid)})
    return out[:limite]


def sugerir(dados: dict, entrada: dict) -> dict:
    """Deterministic suggestions: targets by character / big-event StoryArc, units already covering the file."""
    cobre = []
    idx = disco.Indice([entrada])
    for uid, u in dados["unidades"].items():
        if any(idx.casar(it) for it in grafo.todos_os_itens(u)):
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
        print("  trilhas sugeridas: " + (", ".join(f"{s['alvo']} ({s['motivo']})" for s in r["sugestoes"]) or "—"))
        print("  vizinhos (mesma série): " + (", ".join(
            f"{v['unidade']} [{'/'.join(v['trilhas']) or 'sem trilha'}]" for v in r["vizinhos"]) or "—"))
    return 0


# ---------------------------------------------------------------- proposals
CAMPOS_EDICAO = {"id", "add_precisa", "set_fonte", "set_data", "set_refs", "set_motivo"}
CAMPOS_INSERIR = {"trilha", "unidade", "depois_de", "antes_de", "inicio"}
CAMPOS_MOVER = {"trilha", "unidade", "depois_de", "antes_de", "inicio"}


def _aplicar_proposta(dados: dict, prop: dict, grupo: str) -> tuple:
    """Apply a proposal to a COPY. Returns (novo, relatorio dict). Errors go to novo['erros']."""
    novo = copy.deepcopy(dados)
    rel = {"unidades": [], "alvos": [], "ignorados": [], "editados": [], "trilhas": set()}
    for alvo in prop.get("alvos", []):
        if alvo.get("id") in novo["alvos"]:
            rel["ignorados"].append(f"alvo {alvo.get('id')} (já existe)")
        else:
            novo["alvos"][alvo.get("id", "")] = alvo
            novo["trilhas"].setdefault(alvo.get("id", ""), [])
            rel["alvos"].append(alvo.get("id"))
    for unit in prop.get("unidades", []):
        unit = {**unit, "status": "proposto"}
        uid = unit.get("id", "")
        existente = novo["unidades"].get(uid)
        if existente is not None:
            igual = {k: v for k, v in existente.items() if not k.startswith("_")} == unit
            if igual:
                rel["ignorados"].append(f"unidade {uid} (idêntica, ignorada)")
            else:
                novo["erros"].append(f"unidade '{uid}': id já existe — escolha outro id")
            continue
        unit["_arquivo"] = grupo
        novo["unidades"][uid] = unit
        rel["unidades"].append(uid)

    for ins in prop.get("inserir", []):
        extra = set(ins) - CAMPOS_INSERIR
        if extra:
            novo["erros"].append(f"inserir: campos não permitidos {sorted(extra)}")
            continue
        tid, uid = ins.get("trilha", ""), ins.get("unidade", "")
        if tid not in novo["alvos"]:
            novo["erros"].append(f"inserir: trilha '{tid}' não existe (proponha o alvo em \"alvos\")")
            continue
        if uid not in novo["unidades"]:
            novo["erros"].append(f"inserir: unidade '{uid}' não existe")
            continue
        if uid in novo["trilhas"].get(tid, []):
            rel["ignorados"].append(f"inserir {uid} em {tid} (já está na trilha)")
            continue
        try:
            novo["trilhas"][tid] = grafo.inserir_na_trilha(
                novo["trilhas"].get(tid, []), uid, ins.get("depois_de"), ins.get("antes_de"), bool(ins.get("inicio")))
            rel["trilhas"].add(tid)
        except ValueError as exc:
            novo["erros"].append(f"inserir '{uid}' em '{tid}': {exc}")
    sem_trilha = [u for u in rel["unidades"] if not grafo.trilhas_da_unidade(novo, u)]
    for uid in sem_trilha:
        novo["erros"].append(f"unidade nova '{uid}' precisa de um item em \"inserir\" (trilha + depois_de/antes_de/inicio)")

    for ed in prop.get("edicoes", []):
        uid = ed.get("id", "")
        unit_ed = novo["unidades"].get(uid)
        if unit_ed is None:
            novo["erros"].append(f"edição: unidade '{uid}' não existe")
            continue
        extra = set(ed) - CAMPOS_EDICAO
        if extra:
            novo["erros"].append(f"edição '{uid}': campos não permitidos {sorted(extra)}")
            continue
        if "set_fonte" in ed:
            fonte = ed["set_fonte"]
            ok = (isinstance(fonte, str) and fonte.strip()) or (
                isinstance(fonte, list) and bool(fonte)
                and all(isinstance(f, str) and f.strip() for f in fonte))
            if not ok:
                novo["erros"].append(f"edição '{uid}': set_fonte deve ser string ou lista de strings não vazias")
            elif fonte != unit_ed.get("fonte"):
                unit_ed["fonte"] = fonte
                if uid not in rel["editados"]:
                    rel["editados"].append(uid)
        if "set_data" in ed:
            data = ed["set_data"]
            if not isinstance(data, str) or not grafo.DATA_RE.match(data):
                novo["erros"].append(f"edição '{uid}': set_data deve ser AAAA ou AAAA-MM")
            elif data != unit_ed.get("data"):
                unit_ed["data"] = data
                if uid not in rel["editados"]:
                    rel["editados"].append(uid)
        if "set_refs" in ed:
            refs = ed["set_refs"]
            if not isinstance(refs, list) or not refs or not all(isinstance(r, dict) and r for r in refs):
                novo["erros"].append(f"edição '{uid}': set_refs deve ser lista não vazia de objetos")
            elif refs != unit_ed.get("refs"):
                unit_ed["refs"] = refs
                if uid not in rel["editados"]:
                    rel["editados"].append(uid)
        if "set_motivo" in ed:
            motivo = ed["set_motivo"]
            if not isinstance(motivo, str):
                novo["erros"].append(f"edição '{uid}': set_motivo deve ser string")
            elif motivo != unit_ed.get("motivo"):
                unit_ed["motivo"] = motivo
                if uid not in rel["editados"]:
                    rel["editados"].append(uid)
        for pre in ed.get("add_precisa", []):
            if pre not in unit_ed.setdefault("precisa", []):
                unit_ed["precisa"].append(pre)
                if uid not in rel["editados"]:
                    rel["editados"].append(uid)

    for mv in prop.get("mover", []):
        extra = set(mv) - CAMPOS_MOVER
        if extra:
            novo["erros"].append(f"mover: campos não permitidos {sorted(extra)}")
            continue
        tid, uid = mv.get("trilha", ""), mv.get("unidade", "")
        seq = novo["trilhas"].get(tid)
        if seq is None:
            novo["erros"].append(f"mover: trilha '{tid}' não existe")
            continue
        if uid not in seq:
            novo["erros"].append(f"mover: unidade '{uid}' não está na trilha '{tid}'")
            continue
        if not (mv.get("depois_de") or mv.get("antes_de") or mv.get("inicio")):
            novo["erros"].append(f"mover '{uid}': precisa de depois_de, antes_de ou inicio")
            continue
        resto = [u for u in seq if u != uid]
        try:
            nova = grafo.inserir_na_trilha(resto, uid, mv.get("depois_de"), mv.get("antes_de"),
                                           bool(mv.get("inicio")))
        except ValueError as exc:
            novo["erros"].append(f"mover '{uid}' em '{tid}': {exc}")
            continue
        if nova != seq:
            novo["trilhas"][tid] = nova
            rel["trilhas"].add(tid)
    return novo, rel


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
    novo, rel = _aplicar_proposta(dados, prop, grupo)
    erros, avisos = grafo.validar(novo)
    for a in avisos:
        print(f"[AVISO] {a}", file=sys.stderr)
    if erros:
        for e in erros:
            print(f"[ERRO] {e}", file=sys.stderr)
        print("Nada foi gravado.", file=sys.stderr)
        return 1
    print(f"{len(rel['unidades'])} unidade(s) nova(s), {len(rel['editados'])} editada(s), "
          f"{len(rel['alvos'])} alvo(s) novo(s), {len(rel['trilhas'])} trilha(s) alterada(s)"
          + (f"; ignorado: {'; '.join(rel['ignorados'])}" if rel["ignorados"] else ""))
    mudou = rel["unidades"] or rel["alvos"] or rel["editados"] or rel["trilhas"]
    if args.dry_run or not mudou:
        print("Dry-run: nada gravado." if args.dry_run else "Nada a gravar.")
        return 0
    grupos = {novo["unidades"][u]["_arquivo"] for u in rel["unidades"] + rel["editados"]}
    grafo.gravar_tudo(novo, args.ordem_dir, grupos, rel["trilhas"], bool(rel["alvos"]))
    print("OK gravado (status: proposto). Aprove com: reading_order.py aprovar <id> ...")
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
    fracas = [i for i in ids if grafo.FONTE_FRACA in json.dumps(dados["unidades"][i].get("fonte", ""), ensure_ascii=False)]
    if fracas and not args.forcar:
        print(f"ERRO: sem fonte verificável (só '{grafo.FONTE_FRACA}'): {', '.join(fracas)}. "
              "Peça pesquisa ao @order-planner ou use --forcar.", file=sys.stderr)
        return 1
    grupos = set()
    for uid in ids:
        dados["unidades"][uid]["status"] = "aprovado"
        grupos.add(dados["unidades"][uid]["_arquivo"])
    grafo.gravar_tudo(dados, args.ordem_dir, grupos)
    print(f"OK {len(ids)} unidade(s) aprovada(s)")
    return 0


def cmd_completa(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    aid = grafo.resolver_alvo(dados, args.alvo)
    if aid is None:
        print(f"ERRO: alvo '{args.alvo}' não existe.", file=sys.stderr)
        return 1
    if args.desmarcar:
        dados["alvos"][aid].pop("completa", None)
    else:
        dados["alvos"][aid]["completa"] = True
    grafo.gravar_tudo(dados, args.ordem_dir, alvos=True)
    print(f"OK trilha '{aid}' marcada como {'incompleta' if args.desmarcar else 'completa'}")
    return 0


def cmd_lacunas(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    res = _resolver(disco.indexar(bib.library_root(args.lib)))
    n = 0
    for aid, alvo in dados["alvos"].items():
        c = _consulta(dados, aid, res, True, opcional=True)
        if not alvo.get("completa"):
            n += 1
            print(f"[INCOMPLETA] {aid}: {len(dados['trilhas'][aid])} unidade(s), nunca marcada como rastreada até a origem")
        sem_fonte = [ln["id"] for ln in c["linhas"] if ln["papel"] == "trilha" and ln["status"] == "proposto"]
        if sem_fonte:
            n += 1
            print(f"[PROPOSTAS] {aid}: {len(sem_fonte)} unidade(s) ainda não aprovada(s)")
    for uid, u in dados["unidades"].items():
        if grafo.FONTE_FRACA in json.dumps(u.get("fonte", ""), ensure_ascii=False):
            n += 1
            print(f"[FONTE-FRACA] {uid}: só '{grafo.FONTE_FRACA}'")
    if dados.get("era"):
        indice = disco.indexar(bib.library_root(args.lib))
        cobertos = era_mod.cobertos_pelas_unidades(dados, indice)
        for aid, alvo in dados["alvos"].items():
            if alvo["tipo"] != "personagem":
                continue
            a = era_mod.analisar(dados, indice, aid, cobertos)
            if a["alcanca"] and not a["sem_unidade"]:
                continue
            n += 1
            motivo = ("trilha ainda não chega lá: termina em «" + f"{a['ultima_titulo']}» ({a['ultima_data'] or 'sem data'})"
                      if not a["alcanca"] else "a trilha chega à era")
            print(f"[ERA] {aid}: {dados['era']['nome']} começa em {dados['era']['inicio']} — {motivo}; "
                  f"{len(a['sem_unidade'])} livro(s) da era na biblioteca fora de qualquer unidade")
    print(f"{n} pendência(s)")
    return 0


def cmd_cobertura(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    aid = grafo.resolver_alvo(dados, args.alvo)
    if aid is None or dados["alvos"][aid]["tipo"] != "personagem":
        print("ERRO: informe um alvo do tipo personagem.", file=sys.stderr)
        return 1
    indice = disco.indexar(bib.library_root(args.lib))
    cobertos = set()
    for u in dados["unidades"].values():
        for it in grafo.todos_os_itens(u):
            e = indice.casar(it)
            if e:
                cobertos.add(e["path"])
    nomes = {grafo.norm(p) for p in dados["alvos"][aid]["personagens"]}
    por_pasta = {}
    for e in indice.entradas:
        if e["path"] in cobertos or not nomes & {grafo.norm(p) for p in e["personagens"]}:
            continue
        por_pasta.setdefault(os.path.dirname(e["rel"]), []).append(os.path.basename(e["rel"]))
    total = sum(len(v) for v in por_pasta.values())
    for pasta in sorted(por_pasta):
        print(f"{pasta}  ({len(por_pasta[pasta])})")
        for nome in sorted(por_pasta[pasta])[:5]:
            print(f"   {nome}")
        if len(por_pasta[pasta]) > 5:
            print(f"   … (+{len(por_pasta[pasta]) - 5})")
    print(f"{total} livro(s) com {', '.join(dados['alvos'][aid]['personagens'])} fora de qualquer unidade")
    return 0


def cmd_era(args) -> int:
    dados = _carregar_validado(args)
    if dados is None:
        return 1
    if not dados.get("era"):
        print("ERRO: alvos.json não tem 'era_atual'.", file=sys.stderr)
        return 1
    ids = _alvos_pedidos(dados, args.alvos)
    if ids is None:
        return 1
    ids = [a for a in ids if dados["alvos"][a]["tipo"] == "personagem"]
    if not ids:
        print("ERRO: informe alvo(s) do tipo personagem (eventos não têm era).", file=sys.stderr)
        return 1
    indice = disco.indexar(bib.library_root(args.lib))
    cobertos = era_mod.cobertos_pelas_unidades(dados, indice)
    res = [era_mod.analisar(dados, indice, a, cobertos) for a in ids]
    era = dados["era"]
    if args.json:
        print(json.dumps({"era": {k: era[k] for k in ("id", "nome", "inicio")}, "alvos": res}, indent=2, ensure_ascii=False))
        return 0
    print(f"Era atual: {era['nome']} (desde {era['inicio']})")
    for a in res:
        estado = "ALCANÇA a era" if a["alcanca"] else "NÃO alcança a era"
        print(f"\n{a['alvo']}  {a['nome']}: {estado} — última unidade «{a['ultima_titulo'] or '—'}» ({a['ultima_data'] or 'sem data'})")
        print(f"   {a['livros_na_era']} livro(s) da era na biblioteca · {len(a['sem_unidade'])} fora de qualquer unidade"
              f" · {len(a['sem_unidade_paralelas'])} de universo paralelo (fora da trilha principal)")
        for pasta, nomes in sorted(era_mod.agrupar_por_pasta(a["sem_unidade"]).items()):
            print(f"   {pasta}  ({len(nomes)})")
            for nome in sorted(nomes)[:3]:
                print(f"      {nome}")
            if len(nomes) > 3:
                print(f"      … (+{len(nomes) - 3})")
    return 0


# ---------------------------------------------------------------- main
def _flags_consulta(s) -> None:
    s.add_argument("--solo", action="store_true", help="só a trilha, sem expandir pré-requisitos de outras")
    s.add_argument("--desde", default=None, help="id de unidade: começa a partir dela (o resto você já conhece)")
    s.add_argument("--ate", default=None, help="id de unidade da trilha: termina nela")
    s.add_argument("--com-opcionais", action="store_true", help="inclui pré-requisitos marcados como opcionais")
    s.add_argument("--motivos", action="store_true", help="mostra o motivo livre (contém spoilers)")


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
        _flags_consulta(s)
        s.set_defaults(fn=fn)
    s = sub.add_parser("ate")
    s.add_argument("unidade")
    s.add_argument("--com-opcionais", action="store_true")
    s.add_argument("--motivos", action="store_true")
    s.set_defaults(fn=cmd_ate)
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
    s.add_argument("--forcar", action="store_true", help="aprova mesmo com fonte só 'conhecimento geral'")
    s.set_defaults(fn=cmd_aprovar)
    s = sub.add_parser("completa")
    s.add_argument("alvo")
    s.add_argument("--desmarcar", action="store_true")
    s.set_defaults(fn=cmd_completa)
    sub.add_parser("lacunas").set_defaults(fn=cmd_lacunas)
    s = sub.add_parser("cobertura")
    s.add_argument("alvo")
    s.set_defaults(fn=cmd_cobertura)
    s = sub.add_parser("era")
    s.add_argument("alvos", nargs="*")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_era)
    return p


def main() -> None:
    args = build_parser().parse_args()
    if args.cmd == "aprovar" and not (args.ids or args.todos):
        print("ERRO: informe ids ou --todos", file=sys.stderr)
        sys.exit(1)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
