"""ordem_grafo.py — Reading-order graph model (pure data; knows nothing about the library on disk).

Source of truth: JSON files under ordem/ (versioned in git):
  ordem/alvos.json            targets a person can ask for (characters, big events)
  ordem/unidades/<group>.json reading units + dependency edges

A *unit* is the smallest thing worth tracking: an issue range, an annual, a TPB or a one-shot.
Edges: `requer` (hard prerequisite) and `recomenda` (soft). Edges carry the reason in `motivo`.
Publication date (`data`) is only a deterministic tie-break; the real order lives in the edges.
"""

import heapq
import json
import os
import re
import unicodedata
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORDEM_DIR = os.path.join(ROOT, "ordem")

STATUS_VALIDOS = ("proposto", "aprovado")
TIPOS_ALVO = ("personagem", "evento")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATA_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")
NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)(?:-(\d+))?$")
MAX_SPAN = 500


def norm(texto: str) -> str:
    """Accent/case/punctuation-insensitive key: 'Batman - Ano Um' -> 'batman ano um'."""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.]+", " ", s)).strip()


# ---------------------------------------------------------------- loading
def _ler_json(path: str, erros: list):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        erros.append(f"{os.path.basename(path)}: JSON inválido ({exc})")
        return None


def carregar(ordem_dir: str | None = None) -> dict:
    """Return {'alvos': {id: alvo}, 'unidades': {id: unit}, 'erros': [..]} (nothing validated yet)."""
    base = ordem_dir or ORDEM_DIR
    dados = {"alvos": {}, "unidades": {}, "erros": []}
    raw = _ler_json(os.path.join(base, "alvos.json"), dados["erros"]) or {}
    for alvo in raw.get("alvos", []):
        aid = alvo.get("id", "")
        if aid in dados["alvos"]:
            dados["erros"].append(f"alvos.json: id duplicado '{aid}'")
        dados["alvos"][aid] = alvo
    udir = os.path.join(base, "unidades")
    if os.path.isdir(udir):
        for nome in sorted(os.listdir(udir)):
            if not nome.endswith(".json"):
                continue
            grupo = nome[:-5]
            raw = _ler_json(os.path.join(udir, nome), dados["erros"]) or {}
            for unit in raw.get("unidades", []):
                uid = unit.get("id", "")
                if uid in dados["unidades"]:
                    dados["erros"].append(
                        f"unidades/{nome}: id '{uid}' já existe em unidades/{dados['unidades'][uid]['_arquivo']}.json")
                    continue
                unit["_arquivo"] = grupo
                dados["unidades"][uid] = unit
    return dados


def gravar_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def unidades_do_arquivo(dados: dict, grupo: str) -> list:
    out = []
    for unit in dados["unidades"].values():
        if unit.get("_arquivo") == grupo:
            out.append({k: v for k, v in unit.items() if not k.startswith("_")})
    return out


# ---------------------------------------------------------------- refs
def expandir_numeros(spec: str) -> list:
    """'635-641, 645' -> ['635', ..., '641', '645']; decimals allowed only as single values."""
    out = []
    for token in re.split(r"\s*,\s*", str(spec).strip()):
        m = NUM_RE.match(token)
        if not m:
            raise ValueError(f"número inválido '{token}'")
        first, last = m.group(1), m.group(2)
        if last is None:
            out.append(first.lstrip("0") or "0" if "." not in first else first)
            continue
        if "." in first:
            raise ValueError(f"intervalo com decimal '{token}'")
        a, b = int(first), int(last)
        if b < a or b - a >= MAX_SPAN:
            raise ValueError(f"intervalo inválido '{token}'")
        out.extend(str(n) for n in range(a, b + 1))
    return out


def itens_da_unidade(unit: dict) -> list:
    """Expand refs into trackable items (raises ValueError on a malformed ref)."""
    itens = []
    for ref in unit.get("refs", []):
        if "obra" in ref:
            ano = ref.get("ano")
            rotulo = f"{ref['obra']} ({ano})" if ano else ref["obra"]
            itens.append({"tipo": "obra", "obra": ref["obra"], "ano": ano, "rotulo": rotulo})
            continue
        serie, volume = ref.get("serie", ""), ref.get("volume")
        campo = "anuais" if "anuais" in ref else "numeros"
        anual = campo == "anuais"
        for n in expandir_numeros(ref.get(campo, "")):
            nome = f"{serie} Annual" if anual else serie
            rotulo = f"{nome} ({volume}) #{n}" if volume else f"{nome} #{n}"
            itens.append({"tipo": "issue", "serie": serie, "volume": volume, "numero": n,
                          "anual": anual, "rotulo": rotulo})
    return itens


# ---------------------------------------------------------------- validation
def _validar_ref(uid: str, i: int, ref, erros: list) -> None:
    onde = f"unidade '{uid}' ref #{i + 1}"
    if not isinstance(ref, dict):
        erros.append(f"{onde}: deve ser objeto")
        return
    if "obra" in ref:
        if not str(ref["obra"]).strip():
            erros.append(f"{onde}: 'obra' vazio")
        extra = set(ref) - {"obra", "ano"}
        if extra:
            erros.append(f"{onde}: campos desconhecidos {sorted(extra)}")
        return
    if not str(ref.get("serie", "")).strip():
        erros.append(f"{onde}: precisa de 'serie' (ou 'obra')")
    campos = [c for c in ("numeros", "anuais") if c in ref]
    if len(campos) != 1:
        erros.append(f"{onde}: exatamente um entre 'numeros' e 'anuais'")
    else:
        try:
            expandir_numeros(ref[campos[0]])
        except ValueError as exc:
            erros.append(f"{onde}: {exc}")
    extra = set(ref) - {"serie", "volume", "numeros", "anuais"}
    if extra:
        erros.append(f"{onde}: campos desconhecidos {sorted(extra)}")


def _ciclo(unidades: dict) -> list:
    """Return the ids that sit on/behind a cycle (empty when the graph is a DAG)."""
    indeg = {uid: 0 for uid in unidades}
    filhos = {uid: [] for uid in unidades}
    for uid, u in unidades.items():
        for dep in set(u.get("requer", [])) | set(u.get("recomenda", [])):
            if dep in unidades:
                indeg[uid] += 1
                filhos[dep].append(uid)
    fila = deque(uid for uid, d in indeg.items() if d == 0)
    vistos = 0
    while fila:
        cur = fila.popleft()
        vistos += 1
        for f in filhos[cur]:
            indeg[f] -= 1
            if indeg[f] == 0:
                fila.append(f)
    return sorted(uid for uid, d in indeg.items() if d > 0) if vistos != len(unidades) else []


def validar(dados: dict) -> tuple:
    """Return (erros, avisos). Errors block writes/syncs; warnings are informative."""
    erros, avisos = list(dados.get("erros", [])), []
    alvos, unidades = dados["alvos"], dados["unidades"]

    for aid, alvo in alvos.items():
        if not ID_RE.match(aid or ""):
            erros.append(f"alvo '{aid}': id inválido (use a-z, 0-9, hífen)")
        if alvo.get("tipo") not in TIPOS_ALVO:
            erros.append(f"alvo '{aid}': tipo deve ser um de {TIPOS_ALVO}")
        if not str(alvo.get("nome", "")).strip():
            erros.append(f"alvo '{aid}': 'nome' obrigatório")
        if alvo.get("tipo") == "personagem" and not alvo.get("personagens"):
            erros.append(f"alvo '{aid}': personagem precisa de 'personagens' (nomes civis, como no ComicInfo)")
        if alvo.get("tipo") == "evento" and alvo.get("escopo") != "grande":
            erros.append(f"alvo '{aid}': evento precisa de \"escopo\": \"grande\" "
                         "(eventos pequenos ficam só com StoryArc — docs/reading-order.md)")

    aliases = {}
    for aid, alvo in alvos.items():
        for chave in {norm(aid), norm(alvo.get("nome", "")), *(norm(a) for a in alvo.get("aliases", []))}:
            if chave and aliases.setdefault(chave, aid) != aid:
                erros.append(f"alvo '{aid}': apelido '{chave}' já pertence a '{aliases[chave]}'")

    for uid, u in unidades.items():
        if not ID_RE.match(uid or ""):
            erros.append(f"unidade '{uid}': id inválido (use a-z, 0-9, hífen)")
        if not str(u.get("titulo", "")).strip():
            erros.append(f"unidade '{uid}': 'titulo' obrigatório")
        refs = u.get("refs", [])
        if not refs:
            erros.append(f"unidade '{uid}': precisa de ao menos um ref")
        for i, ref in enumerate(refs):
            _validar_ref(uid, i, ref, erros)
        if u.get("status") not in STATUS_VALIDOS:
            erros.append(f"unidade '{uid}': status deve ser um de {STATUS_VALIDOS}")
        if not u.get("fonte"):
            erros.append(f"unidade '{uid}': 'fonte' obrigatória (URL ou 'conhecimento geral — verificar')")
        if u.get("data") and not DATA_RE.match(str(u["data"])):
            erros.append(f"unidade '{uid}': 'data' deve ser AAAA ou AAAA-MM")
        for aid in u.get("alvos", []):
            if aid not in alvos:
                erros.append(f"unidade '{uid}': alvo '{aid}' não existe em alvos.json")
        for campo in ("requer", "recomenda"):
            for dep in u.get(campo, []):
                if dep == uid:
                    erros.append(f"unidade '{uid}': {campo} aponta para si mesma")
                elif dep not in unidades:
                    erros.append(f"unidade '{uid}': {campo} '{dep}' não existe")
        both = set(u.get("requer", [])) & set(u.get("recomenda", []))
        if both:
            erros.append(f"unidade '{uid}': {sorted(both)} em requer e recomenda ao mesmo tempo")
        if u.get("requer") and not str(u.get("motivo", "")).strip():
            erros.append(f"unidade '{uid}': 'motivo' obrigatório quando há 'requer' (por que a aresta existe)")

    ciclo = _ciclo(unidades)
    if ciclo:
        erros.append(f"ciclo de dependências envolvendo: {', '.join(ciclo)}")

    dependentes = {dep for u in unidades.values() for dep in u.get("requer", []) + u.get("recomenda", [])}
    for uid, u in unidades.items():
        if not u.get("alvos") and uid not in dependentes:
            avisos.append(f"unidade '{uid}': sem alvo e ninguém depende dela (inalcançável)")
    for aid in alvos:
        if not any(aid in u.get("alvos", []) for u in unidades.values()):
            avisos.append(f"alvo '{aid}': nenhuma unidade marcada")
    return erros, avisos


# ---------------------------------------------------------------- queries
def resolver_alvo(dados: dict, consulta: str) -> str | None:
    """Accepts id, name or alias (accent/case-insensitive)."""
    chave = norm(consulta)
    for aid, alvo in dados["alvos"].items():
        if chave in {norm(aid), norm(alvo.get("nome", "")), *(norm(a) for a in alvo.get("aliases", []))}:
            return aid
    return None


def _deps(u: dict, recomenda: bool) -> list:
    return list(u.get("requer", [])) + (list(u.get("recomenda", [])) if recomenda else [])


def fecho(dados: dict, alvo_id: str, profundidade: int | None = None, recomenda: bool = False) -> dict:
    """{unit_id: depth} — units tagged with the target (depth 0) plus prerequisites up to `profundidade` hops."""
    unidades = dados["unidades"]
    prof = {uid: 0 for uid, u in unidades.items() if alvo_id in u.get("alvos", [])}
    fila = deque(prof)
    while fila:
        cur = fila.popleft()
        if profundidade is not None and prof[cur] >= profundidade:
            continue
        for dep in _deps(unidades[cur], recomenda):
            if dep in unidades and dep not in prof:
                prof[dep] = prof[cur] + 1
                fila.append(dep)
    return prof


def _chave(u: dict) -> tuple:
    return (str(u.get("data") or "9999"), u["id"])


def ordenar(dados: dict, ids, recomenda: bool = False) -> list:
    """Deterministic topological order (Kahn + heap on publication date, then id)."""
    unidades = dados["unidades"]
    ids = set(ids)
    indeg = {uid: 0 for uid in ids}
    filhos = {uid: [] for uid in ids}
    for uid in ids:
        for dep in set(_deps(unidades[uid], recomenda)):
            if dep in ids:
                indeg[uid] += 1
                filhos[dep].append(uid)
    heap = [(_chave(unidades[uid]), uid) for uid, d in indeg.items() if d == 0]
    heapq.heapify(heap)
    out = []
    while heap:
        _, cur = heapq.heappop(heap)
        out.append(cur)
        for f in filhos[cur]:
            indeg[f] -= 1
            if indeg[f] == 0:
                heapq.heappush(heap, (_chave(unidades[f]), f))
    if len(out) != len(ids):
        raise ValueError("ciclo de dependências — rode 'ordem.py validar'")
    return out


def montar_consulta(dados: dict, alvo_id: str, resolver, profundidade: int | None = None,
                    recomenda: bool = False) -> dict:
    """Ordered rows for a target. `resolver(unit) -> {'estado','faltam','itens'}` supplies disk status."""
    prof = fecho(dados, alvo_id, profundidade, recomenda)
    ordem = ordenar(dados, prof, recomenda)
    unidades = dados["unidades"]
    dependentes = {uid: 0 for uid in prof}
    for uid in prof:
        for dep in _deps(unidades[uid], recomenda):
            if dep in dependentes:
                dependentes[dep] += 1
    linhas = []
    for uid in ordem:
        u = unidades[uid]
        res = resolver(u)
        linhas.append({
            "id": uid, "titulo": u["titulo"], "status": u.get("status", ""),
            "papel": "alvo" if prof[uid] == 0 else "pré-requisito",
            "profundidade": prof[uid], "motivo": u.get("motivo", ""), "data": u.get("data", ""),
            "requer": [d for d in _deps(u, recomenda) if d in prof],
            "estado": res["estado"], "faltam": res["faltam"], "itens": res["itens"],
            "bloqueia": dependentes[uid],
        })
    resumo = {"total": len(linhas)}
    for estado in ("tem", "parcial", "falta"):
        resumo[estado] = sum(1 for ln in linhas if ln["estado"] == estado)
    bloqueadores = [ln["id"] for ln in linhas if ln["estado"] != "tem" and ln["bloqueia"] > 0]
    return {"alvo_id": alvo_id, "alvo": dados["alvos"][alvo_id], "linhas": linhas, "resumo": resumo, "bloqueadores": bloqueadores}
