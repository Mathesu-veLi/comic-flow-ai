"""ordem_saidas.py — Views GENERATED from the reading-order data (never edited by hand).

text / checklist (.md) / Mermaid / ComicRack .cbl / Obsidian vault. All pure string
builders except `gerar_tudo`, which writes under a single output directory.
"""

import json
import os
import re
from xml.sax.saxutils import quoteattr

ROTULO = {"tem": "TEM", "parcial": "PARCIAL", "falta": "FALTA"}


def _faltam(ln: dict, limite: int = 3) -> str:
    f = ln["faltam"]
    if not f or ln["estado"] == "tem":
        return ""
    mostra = ", ".join(f[:limite]) + (f" … (+{len(f) - limite})" if len(f) > limite else "")
    return f"faltam: {mostra}"


def render_texto(consulta: dict) -> str:
    alvo, r = consulta["alvo"], consulta["resumo"]
    linhas = [f"Para começar: {alvo['nome']}  [{alvo['tipo']}]",
              f"{r['total']} unidades · TEM {r['tem']} · PARCIAL {r['parcial']} · FALTA {r['falta']}", ""]
    for i, ln in enumerate(consulta["linhas"], 1):
        marca = "*" if ln["status"] == "proposto" else " "
        papel = "" if ln["papel"] == "alvo" else "  (pré-requisito)"
        linhas.append(f"{i:>3}. {ROTULO[ln['estado']]:<7}{marca} {ln['titulo']}{papel}  [{ln['id']}]")
        if ln["motivo"] and ln["papel"] != "alvo":
            linhas.append(f"       por quê: {ln['motivo']}")
        if _faltam(ln):
            linhas.append(f"       {_faltam(ln)}")
    linhas.append("")
    if consulta["bloqueadores"]:
        linhas.append("Bloqueadores (faltam e destravam outras): " + ", ".join(consulta["bloqueadores"]))
    prox = next((ln for ln in consulta["linhas"] if ln["estado"] != "tem"), None)
    linhas.append(f"Primeiro a baixar: {prox['titulo']} [{prox['id']}]" if prox else "Nada falta: tudo na biblioteca.")
    if any(ln["status"] == "proposto" for ln in consulta["linhas"]):
        linhas.append("* = proposto (ainda não aprovado por você)")
    return "\n".join(linhas)


def render_baixar(consulta: dict) -> str:
    linhas = [f"Para baixar ({consulta['alvo']['nome']}), na ordem de leitura:"]
    n = 0
    for ln in consulta["linhas"]:
        if ln["estado"] == "tem":
            continue
        n += 1
        linhas.append(f"{n:>3}. {ln['titulo']} [{ln['id']}]")
        for rot in ln["faltam"]:
            linhas.append(f"       - {rot}")
    if n == 0:
        linhas.append("Nada falta.")
    return "\n".join(linhas)


def render_checklist_md(consulta: dict) -> str:
    alvo, r = consulta["alvo"], consulta["resumo"]
    out = [f"# {alvo['nome']} — ordem de leitura", "",
           f"_Gerado por `ordem.py` — não edite à mão._ {r['total']} unidades: "
           f"{r['tem']} na biblioteca, {r['parcial']} parciais, {r['falta']} faltando.", ""]
    for i, ln in enumerate(consulta["linhas"], 1):
        box = "x" if ln["estado"] == "tem" else " "
        extra = [] if ln["papel"] == "alvo" else ["pré-requisito"]
        if ln["status"] == "proposto":
            extra.append("proposto")
        sufixo = f" _({', '.join(extra)})_" if extra else ""
        out.append(f"{i}. [{box}] **{ln['titulo']}**{sufixo} — `{ln['id']}`")
        if ln["motivo"]:
            out.append(f"   - por quê: {ln['motivo']}")
        if _faltam(ln):
            out.append(f"   - {_faltam(ln)}")
    return "\n".join(out) + "\n"


def render_mermaid(consulta: dict) -> str:
    out = ["```mermaid", "flowchart LR",
           "  classDef tem fill:#2e7d32,color:#fff;",
           "  classDef parcial fill:#f9a825,color:#000;",
           "  classDef falta fill:#c62828,color:#fff;"]
    for ln in consulta["linhas"]:
        nid = re.sub(r"[^A-Za-z0-9_]", "_", ln["id"])
        titulo = ln["titulo"].replace('"', "'")
        out.append(f'  {nid}["{titulo}"]:::{ln["estado"]}')
    for ln in consulta["linhas"]:
        nid = re.sub(r"[^A-Za-z0-9_]", "_", ln["id"])
        for dep in ln["requer"]:
            out.append(f"  {re.sub(r'[^A-Za-z0-9_]', '_', dep)} --> {nid}")
    out.append("```")
    return f"# {consulta['alvo']['nome']} — grafo\n\n" + "\n".join(out) + "\n"


def render_cbl(consulta: dict) -> str:
    """ComicRack reading list (best effort; Komga matches by Series/Number/Volume/Year)."""
    livros = []
    for ln in consulta["linhas"]:
        for it in ln["itens"]:
            if it["tipo"] == "issue":
                num = f"Annual {it['numero']}" if it["anual"] else it["numero"]
                attrs = f"Series={quoteattr(it['serie'])} Number={quoteattr(num)}"
                if it.get("volume"):
                    attrs += f" Volume={quoteattr(str(it['volume']))}"
            else:
                attrs = f"Series={quoteattr(it['obra'])} Number=\"1\""
                if it.get("ano"):
                    attrs += f" Year={quoteattr(str(it['ano']))}"
            livros.append(f"    <Book {attrs} />")
    return ('<?xml version="1.0" encoding="utf-8"?>\n<ReadingList>\n'
            f"  <Name>Ordem · {consulta['alvo']['nome']}</Name>\n  <Books>\n"
            + "\n".join(livros) + "\n  </Books>\n  <Matchers />\n</ReadingList>\n")


def _escrever(path: str, texto: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(texto)


def render_nota_obsidian(unit: dict, res: dict) -> str:
    def links(ids):
        return ", ".join(f"[[{d}]]" for d in ids) if ids else "—"
    fm = ["---", "aliases: [" + json.dumps(unit["titulo"], ensure_ascii=False) + "]", f"estado: {res['estado']}",
          f"status: {unit.get('status', '')}", f"data: {unit.get('data', '')}",
          "alvos: [" + ", ".join(unit.get("alvos", [])) + "]", "---"]
    corpo = [f"# {unit['titulo']}", "", f"**Requer:** {links(unit.get('requer', []))}",
             f"**Recomenda:** {links(unit.get('recomenda', []))}"]
    if unit.get("motivo"):
        corpo += ["", f"**Por quê:** {unit['motivo']}"]
    corpo += ["", "## Itens"] + [f"- {'x' if it['path'] else ' '} {it['rotulo']}" for it in res["itens"]]
    fonte = unit.get("fonte")
    corpo += ["", "## Fonte"] + [f"- {f}" for f in ([fonte] if isinstance(fonte, str) else fonte or [])]
    return "\n".join(fm + [""] + corpo) + "\n"


def gerar_vault(dados: dict, resolver, destino: str) -> int:
    """One note per unit with [[links]] for Obsidian's graph view. Returns the note count."""
    for uid, unit in dados["unidades"].items():
        _escrever(os.path.join(destino, f"{uid}.md"), render_nota_obsidian(unit, resolver(unit)))
    return len(dados["unidades"])


def gerar_tudo(dados: dict, consultas: list, resolver, saida: str) -> list:
    """Write every view under `saida`; returns the written relative paths."""
    escritos = []
    for c in consultas:
        aid = c["alvo_id"]
        for nome, texto in ((f"{aid}.md", render_checklist_md(c)), (f"{aid}.grafo.md", render_mermaid(c)),
                            (f"{aid}.cbl", render_cbl(c))):
            _escrever(os.path.join(saida, nome), texto)
            escritos.append(nome)
    n = gerar_vault(dados, resolver, os.path.join(saida, "vault"))
    escritos.append(f"vault/ ({n} notas)")
    return escritos
