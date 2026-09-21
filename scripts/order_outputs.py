"""order_outputs.py — Views GENERATED from the reading-order data (never edited by hand).

text / checklist (.md) / ComicRack .cbl / one self-contained HTML page (`index.html`).
All views are spoiler-free by default: they show titles and the *kind* of relation
(`continuação`, `gatilho`…); the free-text `motivo` only appears with `motivos=True`.
Pure string builders except `gerar_tudo`, which writes under a single output directory.
"""

import json
import os
from xml.sax.saxutils import quoteattr

from scripts.order_graph import TIPOS_RELACAO

ROTULO = {"tem": "TEM", "parcial": "PARCIAL", "falta": "FALTA"}


def _faltam(ln: dict, limite: int = 3) -> str:
    f = ln["faltam"]
    if not f or ln["estado"] == "tem":
        return ""
    mostra = ", ".join(f[:limite]) + (f" … (+{len(f) - limite})" if len(f) > limite else "")
    return f"faltam: {mostra}"


def agrupar(linhas: list) -> list:
    """[('linha', row) | ('grupo', raiz_id, raiz_titulo, [rows])] — contiguous prerequisites of one unit."""
    blocos, atual = [], None
    for ln in linhas:
        if ln["papel"] != "trilha" and ln["raiz"]:
            if atual is None or atual[1] != ln["raiz"]:
                atual = ["grupo", ln["raiz"], ln["raiz_titulo"], []]
                blocos.append(atual)
            atual[3].append(ln)
        else:
            atual = None
            blocos.append(("linha", ln))
    return blocos


def _cabecalho_grupo(raiz_titulo: str, rows: list) -> str:
    trilhas = sorted({r["trilha_nome"] for r in rows})
    falta = sum(1 for r in rows if r["estado"] != "tem")
    estado = f"{falta} incompleto(s)" if falta else "tudo na biblioteca"
    return f"↪ antes de «{raiz_titulo}»: {len(rows)} de outra(s) trilha(s) — {', '.join(trilhas)} ({estado})"


def _rotulo_via(via: dict | None) -> str:
    if not via:
        return ""
    opc = " (opcional)" if via["opcional"] else ""
    return f"{via['trilha_nome']} até «{via['ate_titulo']}» — {via['rotulo']}{opc}"


def render_texto(consulta: dict, motivos: bool = False) -> str:
    alvo, r = consulta["alvo"], consulta["resumo"]
    modo = "completa (pré-requisitos expandidos)" if consulta["completa"] else "só a trilha"
    out = [f"Para começar: {alvo['nome']}  [{alvo['tipo']}] — {modo}",
           f"{r['total']} unidades ({r['externas']} de outras trilhas) · "
           f"TEM {r['tem']} · PARCIAL {r['parcial']} · FALTA {r['falta']}", ""]
    n = 0
    for bloco in agrupar(consulta["linhas"]):
        rows = [bloco[1]] if bloco[0] == "linha" else bloco[3]
        if bloco[0] == "grupo":
            out.append(f"     {_cabecalho_grupo(bloco[2], rows)}")
        for ln in rows:
            n += 1
            marca = "*" if ln["status"] == "proposto" else " "
            tag = f" [{ln['trilha_nome']}]" if ln["papel"] != "trilha" else ""
            alt = f"  (edição: {ln['edicao']})" if ln["edicao"] != "principal" else ""
            out.append(f"{n:>3}. {ROTULO[ln['estado']]:<7}{marca}{tag} {ln['titulo']}{alt}  [{ln['id']}]")
            if ln["via"] and ln is rows[0]:
                out.append(f"       exigido por: {_rotulo_via(ln['via'])}")
            if motivos and ln["motivo"]:
                out.append(f"       motivo (spoiler): {ln['motivo']}")
            if _faltam(ln):
                out.append(f"       {_faltam(ln)}")
    out.append("")
    prox = next((ln for ln in consulta["linhas"] if ln["estado"] != "tem"), None)
    out.append(f"Primeiro a baixar: {prox['titulo']} [{prox['id']}]" if prox else "Nada falta: tudo na biblioteca.")
    if any(ln["status"] == "proposto" for ln in consulta["linhas"]):
        out.append("* = proposto (ainda não aprovado por você)")
    return "\n".join(out)


def render_baixar(consulta: dict) -> str:
    out = [f"Para baixar ({consulta['alvo']['nome']}), na ordem de leitura:"]
    n = 0
    for ln in consulta["linhas"]:
        if ln["estado"] == "tem":
            continue
        n += 1
        tag = f" [{ln['trilha_nome']}]" if ln["papel"] != "trilha" else ""
        out.append(f"{n:>3}.{tag} {ln['titulo']} [{ln['id']}]")
        for rot in ln["faltam"]:
            out.append(f"       - {rot}")
    if n == 0:
        out.append("Nada falta.")
    return "\n".join(out)


def render_checklist_md(consulta: dict, motivos: bool = False) -> str:
    alvo, r = consulta["alvo"], consulta["resumo"]
    out = [f"# {alvo['nome']} — ordem de leitura", "",
           f"_Gerado por `reading_order.py` — não edite à mão._ {r['total']} unidades ({r['externas']} de outras trilhas): "
           f"{r['tem']} na biblioteca, {r['parcial']} parciais, {r['falta']} faltando. "
           "Sem spoilers: só títulos e o tipo da relação.", ""]
    n = 0
    for bloco in agrupar(consulta["linhas"]):
        rows = [bloco[1]] if bloco[0] == "linha" else bloco[3]
        if bloco[0] == "grupo":
            out += ["", f"> **{_cabecalho_grupo(bloco[2], rows)}**", ""]
        for ln in rows:
            n += 1
            box = "x" if ln["estado"] == "tem" else " "
            extra = []
            if ln["papel"] != "trilha":
                extra.append(ln["trilha_nome"])
            if ln["status"] == "proposto":
                extra.append("proposto")
            if ln["edicao"] != "principal":
                extra.append(f"edição: {ln['edicao']}")
            sufixo = f" _({', '.join(extra)})_" if extra else ""
            out.append(f"{n}. [{box}] **{ln['titulo']}**{sufixo} — `{ln['id']}`")
            if ln["via"] and ln is rows[0]:
                out.append(f"   - exigido por: {_rotulo_via(ln['via'])}")
            if motivos and ln["motivo"]:
                out.append(f"   - motivo (spoiler): {ln['motivo']}")
            if _faltam(ln):
                out.append(f"   - {_faltam(ln)}")
        if bloco[0] == "grupo":
            out.append("")
    return "\n".join(out) + "\n"


def render_cbl(consulta: dict) -> str:
    """ComicRack reading list (best effort; Komga matches by Series/Number/Volume/Year). Each book once."""
    livros, vistos = [], set()
    for ln in consulta["linhas"]:
        for it in ln["itens"]:
            if it["tipo"] == "issue":
                num = f"Annual {it['numero']}" if it["anual"] else it["numero"]
                chave = (it["serie"], num, it.get("volume"))
                attrs = f"Series={quoteattr(it['serie'])} Number={quoteattr(num)}"
                if it.get("volume"):
                    attrs += f" Volume={quoteattr(str(it['volume']))}"
            else:
                chave = (it["obra"], "1", it.get("ano"))
                attrs = f"Series={quoteattr(it['obra'])} Number=\"1\""
                if it.get("ano"):
                    attrs += f" Year={quoteattr(str(it['ano']))}"
            if chave in vistos:
                continue
            vistos.add(chave)
            livros.append(f"    <Book {attrs} />")
    return ('<?xml version="1.0" encoding="utf-8"?>\n<ReadingList>\n'
            f"  <n>Ordem · {consulta['alvo']['nome']}</n>\n  <Books>\n"
            + "\n".join(livros) + "\n  </Books>\n  <Matchers />\n</ReadingList>\n")


# ---------------------------------------------------------------- HTML
def _linha_html(ln: dict) -> dict:
    via = ln["via"]
    return {"id": ln["id"], "t": ln["titulo"], "e": ln["estado"], "f": ln["faltam"], "n": len(ln["itens"]),
            "ed": ln["edicao"], "s": ln["status"], "tr": ln["trilha_id"], "trn": ln["trilha_nome"],
            "p": ln["papel"] != "trilha", "r": ln["raiz"], "rt": ln["raiz_titulo"], "m": ln["motivo"],
            "v": {"tr": via["trilha_id"], "trn": via["trilha_nome"], "ate": via["ate_id"],
                  "att": via["ate_titulo"], "rot": via["rotulo"], "opc": via["opcional"]} if via else None}


def payload_html(itens: list) -> dict:
    """itens = [(completa_consulta, solo_consulta)] per target."""
    alvos = []
    for comp, solo in itens:
        a = comp["alvo"]
        alvos.append({"id": comp["alvo_id"], "nome": a["nome"], "tipo": a["tipo"], "completa": bool(a.get("completa")),
                      "rc": comp["resumo"], "rs": solo["resumo"],
                      "lc": [_linha_html(x) for x in comp["linhas"]],
                      "ls": [_linha_html(x) for x in solo["linhas"]]})
    return {"alvos": alvos, "tipos": TIPOS_RELACAO}


HTML = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ordens de leitura</title>
<style>
:root{--bg:#fff;--fg:#1d2330;--mut:#6b7280;--bd:#e3e6ec;--card:#f6f7fa;--tem:#2e7d32;--par:#f9a825;--fal:#c62828;--ac:#2563eb}
@media (prefers-color-scheme:dark){:root{--bg:#12151c;--fg:#e6e9f0;--mut:#9aa3b2;--bd:#2a3040;--card:#1a1f2b;--ac:#7aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--bd);padding:.7rem 1rem;z-index:2}
header a{color:var(--ac);text-decoration:none}main{max-width:900px;margin:0 auto;padding:1rem}
h1{font-size:1.25rem;margin:.2rem 0}.mut{color:var(--mut);font-size:.85rem}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:.8rem}
.card{display:block;background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:.8rem;color:inherit;text-decoration:none}
.card:hover{border-color:var(--ac)}.bar{display:flex;height:8px;border-radius:4px;overflow:hidden;background:var(--bd);margin:.5rem 0}
.bar i{display:block}.b-tem{background:var(--tem)}.b-par{background:var(--par)}.b-fal{background:var(--fal)}
.tools{display:flex;flex-wrap:wrap;gap:.8rem;align-items:center;margin:.6rem 0}
.tools label{font-size:.85rem;cursor:pointer}button,select{font:inherit;padding:.25rem .6rem;border:1px solid var(--bd);background:var(--card);color:var(--fg);border-radius:6px;cursor:pointer}
ol{list-style:none;margin:0;padding:0 0 0 1.4rem;border-left:3px solid var(--bd)}
li.row{position:relative;padding:.35rem 0 .35rem .6rem}li.row:before{content:"";position:absolute;left:-1.78rem;top:.75rem;width:12px;height:12px;border-radius:50%;background:var(--c);border:2px solid var(--bg)}
li.tem{--c:var(--tem)}li.parcial{--c:var(--par)}li.falta{--c:var(--fal)}li.dim{opacity:.35}
.n{color:var(--mut);font-size:.8rem;margin-right:.4rem}.tag{font-size:.72rem;border:1px solid var(--bd);border-radius:999px;padding:0 .45rem;margin-left:.3rem;color:var(--mut)}
.falta-l{font-size:.82rem;color:var(--fal)}details.grp{margin:.5rem 0 .5rem -.2rem;border:1px solid var(--bd);border-left:4px solid var(--gc);border-radius:8px;background:var(--card);padding:.2rem .6rem}
details.grp>summary{cursor:pointer;padding:.3rem 0;font-size:.9rem}details.grp ol{margin:.3rem 0}
.marker{background:var(--ac);color:#fff;border-radius:6px;padding:.1rem .5rem;font-size:.78rem;margin-left:.4rem}
pre{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:.7rem;overflow:auto;font-size:.82rem}
.sp{color:var(--mut);font-size:.8rem;font-style:italic;display:block}
</style></head><body>
<header><a href="#/">← Ordens de leitura</a> <span class="mut" id="sub"></span></header>
<main id="app"></main>
<script>
const D=/*DADOS*/null;
const $=s=>document.querySelector(s);const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const cor=id=>{let h=0;for(const c of id)h=(h*31+c.charCodeAt(0))%360;return`hsl(${h} 55% 50%)`};
const S={pre:'rec',falta:false,mot:false,solo:false,dl:false};
function barra(r){const t=r.total||1;return`<div class="bar"><i class="b-tem" style="width:${100*r.tem/t}%"></i><i class="b-par" style="width:${100*r.parcial/t}%"></i><i class="b-fal" style="width:${100*r.falta/t}%"></i></div>`}
function home(){$('#sub').textContent='';$('#app').innerHTML=`<h1>Ordens de leitura</h1><p class="mut">Sem spoilers: só títulos e o tipo da relação. Clique em uma trilha.</p><div class="cards">`+D.alvos.map(a=>`<a class="card" href="#/t/${a.id}"><b>${esc(a.nome)}</b><div class="mut">${a.tipo}${a.completa?'':' · trilha ainda não marcada como completa'}</div>${barra(a.rs)}<div class="mut">${a.rs.total} unidades · ${a.rs.tem} tem · ${a.rs.parcial} parcial · ${a.rs.falta} falta${a.rc.externas?`<br>+${a.rc.externas} pré-requisito(s) de outras trilhas`:''}</div></a>`).join('')+'</div>'}
function linha(l,i,ate,passou){const cls=`row ${l.e}${passou?' dim':''}`;const tags=[];if(l.s==='proposto')tags.push('proposto');if(l.ed!=='principal')tags.push('edição: '+esc(l.ed));if(l.p&&!l.v)tags.push(esc(l.trn));
const f=l.f.length&&l.e!=='tem'?`<details><summary class="falta-l">faltam ${l.f.length}</summary><div class="falta-l">${l.f.map(esc).join('<br>')}</div></details>`:'';
return`<li class="${cls}" id="u-${l.id}"><span class="n">${i}</span>${esc(l.t)}${tags.map(t=>`<span class="tag">${t}</span>`).join('')}${ate===l.id?'<span class="marker">você precisa chegar até aqui</span>':''}${S.mot&&l.m?`<span class="sp">motivo (spoiler): ${esc(l.m)}</span>`:''}${f}</li>`}
function trilha(id,ate){const a=D.alvos.find(x=>x.id===id);if(!a){home();return}
let L=(S.pre==='ocultar'||S.solo)?a.ls:a.lc;if(S.falta)L=L.filter(l=>l.e!=='tem');
$('#sub').textContent='/ '+a.nome;
const r=S.solo||S.pre==='ocultar'?a.rs:a.rc;let h=`<h1>${esc(a.nome)}</h1>${barra(r)}<div class="mut">${r.total} unidades · ${r.tem} tem · ${r.parcial} parcial · ${r.falta} falta${a.completa?'':' · trilha ainda não marcada como completa'}</div>
<div class="tools"><label>Pré-requisitos de outras trilhas: <select id="pre"><option value="rec">recolhidos</option><option value="exp">expandidos</option><option value="ocultar">ocultos</option></select></label>
<label><input type="checkbox" id="falta"> só o que falta</label><label><input type="checkbox" id="mot"> mostrar motivos (spoilers)</label><button id="dl">Lista de downloads</button></div><div id="dlbox"></div>`;
let n=0,passou=false;const rows=[];let i=0;
while(i<L.length){const l=L[i];if(l.p&&l.r&&S.pre!=='ocultar'){const g=[];while(i<L.length&&L[i].p&&L[i].r===l.r){g.push(L[i]);i++}
const falta=g.filter(x=>x.e!=='tem').length;const trs=[...new Set(g.map(x=>x.trn))].join(', ');const v=g[0].v;
const lnk=v?` · <a href="#/t/${v.tr}?ate=${v.ate}">abrir ordem de ${esc(v.trn)}</a>`:'';
rows.push(`<details class="grp" style="--gc:${cor(g[0].tr)}" ${S.pre==='exp'?'open':''}><summary>↪ Antes de «${esc(l.rt)}»: ${g.length} livro(s) — ${esc(trs)} · ${falta?falta+' incompleto(s)':'tudo na biblioteca'}${lnk}</summary><ol>${g.map(x=>{n++;return linha(x,n,ate,false)}).join('')}</ol></details>`);continue}
n++;const dim=ate&&passou;rows.push(linha(l,n,ate,dim));if(ate===l.id)passou=true;i++}
h+=`<ol>${rows.join('')}</ol>`;$('#app').innerHTML=h;
$('#pre').value=S.pre;$('#falta').checked=S.falta;$('#mot').checked=S.mot;
$('#pre').onchange=e=>{S.pre=e.target.value;trilha(id,ate)};$('#falta').onchange=e=>{S.falta=e.target.checked;trilha(id,ate)};$('#mot').onchange=e=>{S.mot=e.target.checked;trilha(id,ate)};
$('#dl').onclick=()=>{const m=a.lc.filter(x=>x.e!=='tem');let k=0;const t=m.map(x=>{k++;return`${k}. ${x.p?'['+x.trn+'] ':''}${x.t}\n`+x.f.map(f=>'   - '+f).join('\n')}).join('\n')||'Nada falta.';
$('#dlbox').innerHTML=`<pre id="dlt">${esc(t)}</pre><button id="cp">Copiar</button>`;$('#cp').onclick=()=>navigator.clipboard&&navigator.clipboard.writeText(t)};
if(ate){const el=document.getElementById('u-'+ate);if(el){const p=el.closest('details');if(p)p.open=true;el.scrollIntoView({block:'center'})}}}
function rota(){const m=location.hash.match(/^#\/t\/([^?]+)(?:\?ate=(.+))?$/);m?trilha(decodeURIComponent(m[1]),m[2]&&decodeURIComponent(m[2])):home()}
addEventListener('hashchange',rota);rota();
</script></body></html>
"""


def render_html(itens: list) -> str:
    dados = json.dumps(payload_html(itens), ensure_ascii=False).replace("</", "<\\/")
    return HTML.replace("/*DADOS*/null", dados)


def _escrever(path: str, texto: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(texto)


def gerar_tudo(itens: list, saida: str) -> list:
    """Write every view under `saida`; itens = [(completa, solo)] per target. Returns written relative paths."""
    escritos = []
    for comp, _solo in itens:
        aid = comp["alvo_id"]
        for nome, texto in ((f"{aid}.md", render_checklist_md(comp)), (f"{aid}.cbl", render_cbl(comp))):
            _escrever(os.path.join(saida, nome), texto)
            escritos.append(nome)
    _escrever(os.path.join(saida, "index.html"), render_html(itens))
    escritos.append("index.html")
    return escritos
