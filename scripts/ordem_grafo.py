"""ordem_grafo.py — Reading-order model v2 (pure data; knows nothing about the library on disk).

Source of truth: JSON files under ordem/ (versioned in git):
  ordem/alvos.json              targets = tracks a person can ask for (characters, big events)
                                + `era_atual`: the publishing era every character track must reach
  ordem/trilhas/<alvo>.json     {"sequencia": [unit ids]} — the reading order of ONE track, as a plain list
  ordem/unidades/<group>.json   units (what to read) + cross-track checkpoints (`precisa`)

A *unit* is the smallest thing worth tracking: an issue range, an annual, a TPB or a one-shot.
A *track* is the ordered list of units of one character/event. Order lives in the list, not in edges,
so inserting a comic is "put it after X". A unit may sit in several tracks (events, crossovers).

Cross-track dependency = *checkpoint*: `precisa: [{trilha, ate, tipo, motivo}]` means "before this unit,
read track `trilha` from its start up to and including unit `ate`" (recursively, deduplicated).
That is what links "Lanterna Verde #36" to everything of Superman that leads to "A Morte e o Retorno".
"""

import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORDEM_DIR = os.path.join(ROOT, "ordem")

STATUS_VALIDOS = ("proposto", "aprovado")
TIPOS_ALVO = ("personagem", "evento")
# Spoiler-free reason for a checkpoint. Shown in every view; the free-text `motivo` is audit-only.
TIPOS_RELACAO = {
    "continuacao": "continuação direta",
    "gatilho": "gatilho da história",
    "contexto": "contexto necessário",
    "tie-in": "tie-in",
    "junto": "publicado junto",
}
FONTE_FRACA = "conhecimento geral"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATA_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")
DATA_MES_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)(?:-(\d+))?$")
MAX_SPAN = 500
CAMPOS_PRECISA = {"trilha", "ate", "tipo", "motivo", "opcional"}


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
    """Return {'alvos', 'unidades', 'trilhas': {alvo: [ids]}, 'erros'} (nothing validated yet)."""
    base = ordem_dir or ORDEM_DIR
    dados = {"alvos": {}, "unidades": {}, "trilhas": {}, "erros": [], "era": None}
    raw = _ler_json(os.path.join(base, "alvos.json"), dados["erros"]) or {}
    dados["era"] = raw.get("era_atual")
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
    tdir = os.path.join(base, "trilhas")
    if os.path.isdir(tdir):
        for nome in sorted(os.listdir(tdir)):
            if nome.endswith(".json"):
                raw = _ler_json(os.path.join(tdir, nome), dados["erros"]) or {}
                dados["trilhas"][nome[:-5]] = list(raw.get("sequencia", []))
    for aid in dados["alvos"]:
        dados["trilhas"].setdefault(aid, [])
    return dados


def gravar_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def unidades_do_arquivo(dados: dict, grupo: str) -> list:
    return [{k: v for k, v in unit.items() if not k.startswith("_")}
            for unit in dados["unidades"].values() if unit.get("_arquivo") == grupo]


def gravar_tudo(dados: dict, base: str | None = None, grupos=None, trilhas=None, alvos: bool = False) -> None:
    """Write the touched pieces only (unit groups, tracks, alvos.json)."""
    base = base or ORDEM_DIR
    for grupo in sorted(grupos or []):
        gravar_json(os.path.join(base, "unidades", f"{grupo}.json"), {"unidades": unidades_do_arquivo(dados, grupo)})
    for tid in sorted(trilhas or []):
        gravar_json(os.path.join(base, "trilhas", f"{tid}.json"), {"sequencia": dados["trilhas"][tid]})
    if alvos:
        payload = {"era_atual": dados["era"]} if dados.get("era") else {}
        gravar_json(os.path.join(base, "alvos.json"), {**payload, "alvos": list(dados["alvos"].values())})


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


def itens_de_refs(refs: list) -> list:
    """Expand refs (in the given order = reading order) into trackable items."""
    itens = []
    for ref in refs:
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


def edicoes_da_unidade(unit: dict) -> list:
    """[(rotulo, refs)] — the main edition first, then `alternativas` (e.g. TPB vs loose issues)."""
    eds = [("principal", unit.get("refs", []))]
    for alt in unit.get("alternativas", []):
        eds.append((alt.get("rotulo") or "alternativa", alt.get("refs", [])))
    return eds


def itens_da_unidade(unit: dict) -> list:
    """Items of the MAIN edition (raises ValueError on a malformed ref)."""
    return itens_de_refs(unit.get("refs", []))


def todos_os_itens(unit: dict) -> list:
    """Items of every edition (used to ask 'does any unit already cover this file?')."""
    out = []
    for _, refs in edicoes_da_unidade(unit):
        out.extend(itens_de_refs(refs))
    return out


# ---------------------------------------------------------------- validation
def _validar_ref(onde: str, i: int, ref, erros: list) -> None:
    onde = f"{onde} ref #{i + 1}"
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


def _validar_unidade(uid: str, u: dict, dados: dict, erros: list) -> None:
    if not ID_RE.match(uid or ""):
        erros.append(f"unidade '{uid}': id inválido (use a-z, 0-9, hífen)")
    if not str(u.get("titulo", "")).strip():
        erros.append(f"unidade '{uid}': 'titulo' obrigatório")
    refs = u.get("refs", [])
    if not refs:
        erros.append(f"unidade '{uid}': precisa de ao menos um ref")
    for i, ref in enumerate(refs):
        _validar_ref(f"unidade '{uid}'", i, ref, erros)
    for j, alt in enumerate(u.get("alternativas", [])):
        if not isinstance(alt, dict) or not alt.get("refs"):
            erros.append(f"unidade '{uid}' alternativa #{j + 1}: precisa de objeto com 'refs'")
            continue
        for i, ref in enumerate(alt["refs"]):
            _validar_ref(f"unidade '{uid}' alternativa #{j + 1}", i, ref, erros)
    if u.get("status") not in STATUS_VALIDOS:
        erros.append(f"unidade '{uid}': status deve ser um de {STATUS_VALIDOS}")
    if not u.get("fonte"):
        erros.append(f"unidade '{uid}': 'fonte' obrigatória (URL ou '{FONTE_FRACA} — verificar')")
    if u.get("data") and not DATA_RE.match(str(u["data"])):
        erros.append(f"unidade '{uid}': 'data' deve ser AAAA ou AAAA-MM")
    for k, pre in enumerate(u.get("precisa", [])):
        onde = f"unidade '{uid}' precisa #{k + 1}"
        if not isinstance(pre, dict):
            erros.append(f"{onde}: deve ser objeto")
            continue
        extra = set(pre) - CAMPOS_PRECISA
        if extra:
            erros.append(f"{onde}: campos desconhecidos {sorted(extra)}")
        if pre.get("trilha") not in dados["alvos"]:
            erros.append(f"{onde}: trilha '{pre.get('trilha')}' não existe em alvos.json")
        elif pre.get("ate") not in dados["trilhas"].get(pre["trilha"], []):
            erros.append(f"{onde}: unidade '{pre.get('ate')}' não está na trilha '{pre['trilha']}'")
        if pre.get("tipo") not in TIPOS_RELACAO:
            erros.append(f"{onde}: tipo deve ser um de {sorted(TIPOS_RELACAO)}")
        if not str(pre.get("motivo", "")).strip():
            erros.append(f"{onde}: 'motivo' obrigatório (auditoria, não é exibido)")


def validar(dados: dict) -> tuple:
    """Return (erros, avisos). Errors block writes/syncs; warnings are informative."""
    erros, avisos = list(dados.get("erros", [])), []
    alvos, unidades, trilhas = dados["alvos"], dados["unidades"], dados.get("trilhas", {})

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

    era = dados.get("era")
    if era is not None:
        if not isinstance(era, dict) or not ID_RE.match(str(era.get("id", ""))):
            erros.append("alvos.json: era_atual precisa de 'id' (a-z, 0-9, hífen)")
        else:
            if not str(era.get("nome", "")).strip():
                erros.append("alvos.json: era_atual precisa de 'nome'")
            if not DATA_MES_RE.match(str(era.get("inicio", ""))):
                erros.append("alvos.json: era_atual.inicio deve ser YYYY-MM")
            if not era.get("fonte"):
                erros.append("alvos.json: era_atual precisa de 'fonte' (URL)")
            if not isinstance(era.get("paralelas", []), list):
                erros.append("alvos.json: era_atual.paralelas deve ser uma lista de trechos de nome de série")

    aliases = {}
    for aid, alvo in alvos.items():
        for chave in {norm(aid), norm(alvo.get("nome", "")), *(norm(a) for a in alvo.get("aliases", []))}:
            if chave and aliases.setdefault(chave, aid) != aid:
                erros.append(f"alvo '{aid}': apelido '{chave}' já pertence a '{aliases[chave]}'")

    for tid, seq in trilhas.items():
        if tid not in alvos:
            erros.append(f"trilhas/{tid}.json: não existe alvo '{tid}' em alvos.json")
        vistos = set()
        for uid in seq:
            if uid not in unidades:
                erros.append(f"trilha '{tid}': unidade '{uid}' não existe")
            if uid in vistos:
                erros.append(f"trilha '{tid}': unidade '{uid}' repetida")
            vistos.add(uid)

    for uid, u in unidades.items():
        _validar_unidade(uid, u, dados, erros)

    if not erros:
        for aid in alvos:
            try:
                expandir(dados, aid, opcional=True)
            except ValueError as exc:
                erros.append(str(exc))

    nas_trilhas = {uid for seq in trilhas.values() for uid in seq}
    for uid in unidades:
        if uid not in nas_trilhas:
            avisos.append(f"unidade '{uid}': não está em nenhuma trilha (inalcançável)")
    for aid in alvos:
        if not trilhas.get(aid):
            avisos.append(f"alvo '{aid}': trilha vazia")
    referenciadas = {pre.get("trilha") for u in unidades.values() for pre in u.get("precisa", [])}
    for aid in sorted(r for r in referenciadas if r in alvos and not alvos[r].get("completa")):
        avisos.append(f"trilha '{aid}' é pré-requisito de outras mas não está marcada como completa "
                      f"({len(trilhas.get(aid, []))} unidade(s)) — rastreie até a origem e rode 'ordem.sh completa {aid}'")
    for uid, u in unidades.items():
        if u.get("status") == "aprovado" and FONTE_FRACA in json.dumps(u.get("fonte", ""), ensure_ascii=False):
            avisos.append(f"unidade '{uid}': aprovada com fonte '{FONTE_FRACA}' — verificar")
    return erros, avisos


# ---------------------------------------------------------------- queries
def resolver_alvo(dados: dict, consulta: str) -> str | None:
    """Accepts id, name or alias (accent/case-insensitive)."""
    chave = norm(consulta)
    for aid, alvo in dados["alvos"].items():
        if chave in {norm(aid), norm(alvo.get("nome", "")), *(norm(a) for a in alvo.get("aliases", []))}:
            return aid
    return None


def chave_data(data: str, mes_padrao: int = 1) -> tuple:
    """'2024-10' -> (2024, 10); '2024' -> (2024, mes_padrao). Empty/invalid -> (0, 0)."""
    m = re.match(r"^(\d{4})(?:-(\d{2}))?$", str(data or ""))
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else mes_padrao)


def situacao_era(dados: dict, alvo_id: str) -> dict | None:
    """Does the character track reach the current era? None when no era is configured.
    A year-only unit date ('2024') counts as January, so era units must carry YYYY-MM to count."""
    era = dados.get("era")
    if not era:
        return None
    seq = dados["trilhas"].get(alvo_id, [])
    inicio = chave_data(era["inicio"])
    na_era = [uid for uid in seq if chave_data(dados["unidades"][uid].get("data", "")) >= inicio]
    ultima = dados["unidades"][seq[-1]] if seq else None
    return {"alcanca": bool(na_era), "unidades_na_era": na_era,
            "ultima_id": seq[-1] if seq else None,
            "ultima_titulo": ultima["titulo"] if ultima else "", "ultima_data": ultima.get("data", "") if ultima else ""}


def trilhas_da_unidade(dados: dict, uid: str) -> list:
    return [tid for tid, seq in dados["trilhas"].items() if uid in seq]


def expandir(dados: dict, alvo_id: str, completa: bool = True, opcional: bool = False,
             ate: str | None = None) -> list:
    """Flat reading order of a track.

    With `completa`, every checkpoint (`precisa`) is expanded in place: the prerequisite track from its
    start up to the checkpoint unit, recursively, each unit once (first time it is needed).
    Returns [{'id', 'trilha', 'proprio', 'via', 'raiz'}]; `via` describes the checkpoint that pulled a
    prerequisite in, `raiz` is the unit of the requested track that needed it. Raises ValueError on cycles.
    """
    unidades, trilhas = dados["unidades"], dados["trilhas"]
    propria = set(trilhas.get(alvo_id, []))
    out, vistos, em_curso = [], set(), []

    def visitar(uid, tid, via, raiz):
        if uid in vistos:
            return
        if uid in em_curso:
            ciclo = " → ".join(em_curso[em_curso.index(uid):] + [uid])
            raise ValueError(f"ciclo de pré-requisitos: {ciclo}")
        em_curso.append(uid)
        if completa:
            for pre in unidades[uid].get("precisa", []):
                if pre.get("opcional") and not opcional:
                    continue
                seq = trilhas.get(pre.get("trilha"), [])
                if pre.get("ate") not in seq:
                    continue
                novo_via = {"trilha": pre["trilha"], "ate": pre["ate"], "tipo": pre.get("tipo", ""),
                            "para": uid, "opcional": bool(pre.get("opcional"))}
                for outro in seq[:seq.index(pre["ate"]) + 1]:
                    visitar(outro, pre["trilha"], novo_via, raiz or uid)
        em_curso.pop()
        vistos.add(uid)
        out.append({"id": uid, "trilha": tid, "proprio": uid in propria, "via": via, "raiz": raiz})

    seq = trilhas.get(alvo_id, [])
    limite = seq.index(ate) + 1 if ate in seq else len(seq)
    for uid in seq[:limite]:
        visitar(uid, alvo_id, None, None)
    return out


def expandir_unidade(dados: dict, uid: str, opcional: bool = False) -> list:
    """Everything needed to read ONE unit: its checkpoints (expanded) followed by the unit itself."""
    unidades, trilhas = dados["unidades"], dados["trilhas"]
    home = (trilhas_da_unidade(dados, uid) or [None])[0]
    if home is None:
        return [{"id": uid, "trilha": None, "proprio": True, "via": None, "raiz": None}]
    # Own track prefix up to the unit, expanded, then keep only what is needed by the unit itself:
    # simplest faithful answer is the full prefix of its home track.
    return expandir(dados, home, completa=True, opcional=opcional, ate=uid)


def _nome_trilha(dados: dict, tid) -> str:
    return dados["alvos"].get(tid, {}).get("nome", tid or "")


def montar_consulta(dados: dict, alvo_id: str, resolver, completa: bool = True, opcional: bool = False,
                    desde: str | None = None, ate: str | None = None, linhas_base: list | None = None) -> dict:
    """Ordered rows for a target. `resolver(unit) -> {'estado','faltam','itens','edicao'}` supplies disk status."""
    base = linhas_base if linhas_base is not None else expandir(dados, alvo_id, completa, opcional, ate)
    if desde:
        ids = [b["id"] for b in base]
        if desde not in ids:
            raise ValueError(f"unidade '{desde}' não está nesta ordem")
        base = base[ids.index(desde):]
    unidades = dados["unidades"]
    linhas = []
    for b in base:
        u = unidades[b["id"]]
        res = resolver(u)
        via = None
        if b["via"]:
            para = unidades[b["via"]["para"]]
            via = {"trilha_id": b["via"]["trilha"], "trilha_nome": _nome_trilha(dados, b["via"]["trilha"]),
                   "ate_id": b["via"]["ate"], "ate_titulo": unidades[b["via"]["ate"]]["titulo"],
                   "tipo": b["via"]["tipo"], "rotulo": TIPOS_RELACAO.get(b["via"]["tipo"], b["via"]["tipo"]),
                   "para_id": b["via"]["para"], "para_titulo": para["titulo"], "opcional": b["via"]["opcional"]}
        linhas.append({
            "id": b["id"], "titulo": u["titulo"], "status": u.get("status", ""), "data": u.get("data", ""),
            "papel": "trilha" if b["proprio"] else "pre-requisito",
            "trilha_id": b["trilha"], "trilha_nome": _nome_trilha(dados, b["trilha"]), "via": via,
            "raiz": b["raiz"], "raiz_titulo": unidades[b["raiz"]]["titulo"] if b["raiz"] else "",
            "estado": res["estado"], "faltam": res["faltam"], "itens": res["itens"],
            "edicao": res.get("edicao", "principal"), "motivo": u.get("motivo", ""),
        })
    resumo = {"total": len(linhas)}
    for estado in ("tem", "parcial", "falta"):
        resumo[estado] = sum(1 for ln in linhas if ln["estado"] == estado)
    resumo["externas"] = sum(1 for ln in linhas if ln["papel"] != "trilha")
    return {"alvo_id": alvo_id, "alvo": dados["alvos"][alvo_id], "linhas": linhas, "resumo": resumo,
            "completa": completa}


def inserir_na_trilha(seq: list, uid: str, depois_de: str | None = None, antes_de: str | None = None,
                      inicio: bool = False) -> list:
    """Return a new sequence with `uid` placed after/before a unit (or at the start). Raises ValueError."""
    if uid in seq:
        raise ValueError(f"'{uid}' já está na trilha")
    nova = list(seq)
    if inicio:
        nova.insert(0, uid)
    elif depois_de is not None:
        if depois_de not in nova:
            raise ValueError(f"'depois_de' '{depois_de}' não está na trilha")
        nova.insert(nova.index(depois_de) + 1, uid)
    elif antes_de is not None:
        if antes_de not in nova:
            raise ValueError(f"'antes_de' '{antes_de}' não está na trilha")
        nova.insert(nova.index(antes_de), uid)
    else:
        nova.append(uid)
    return nova
