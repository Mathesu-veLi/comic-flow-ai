"""order_graph.py — Reading-order model v2 (pure data; knows nothing about the library on disk).

Source of truth: JSON files under order/ (local only, gitignored):
  order/alvos.json              targets = tracks a person can ask for (characters, big events)
                                + `era_atual`: the publishing era every character track must reach
  order/trilhas/<alvo>.json     {"sequencia": [unit ids]} — the reading order of ONE track, as a plain list
  order/unidades/<group>.json   units (what to read) + cross-track checkpoints (`precisa`)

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
ORDER_DIR = os.path.join(ROOT, "order")

VALID_STATUSES = ("proposto", "aprovado")
TARGET_TYPES = ("personagem", "evento")
RELATION_TYPES = {
    "continuacao": "continuação direta",
    "gatilho": "gatilho da história",
    "contexto": "contexto necessário",
    "tie-in": "tie-in",
    "junto": "publicado junto",
}
WEAK_SOURCE = "conhecimento geral"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")
DATE_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)(?:-(\d+))?$")
MAX_SPAN = 500
PRECISA_FIELDS = {"trilha", "ate", "tipo", "motivo", "opcional"}


def norm(texto: str) -> str:
    """Accent/case/punctuation-insensitive key: 'Batman - Ano Um' -> 'batman ano um'."""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.]+", " ", s)).strip()


def _read_json(path: str, errors: list):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        errors.append(f"{os.path.basename(path)}: invalid JSON ({exc})")
        return None


def load(order_dir: str | None = None) -> dict:
    """Return {'alvos', 'unidades', 'trilhas': {alvo: [ids]}, 'erros'} (nothing validated yet)."""
    base = order_dir or ORDER_DIR
    data = {"alvos": {}, "unidades": {}, "trilhas": {}, "erros": [], "era": None}
    raw = _read_json(os.path.join(base, "alvos.json"), data["erros"]) or {}
    data["era"] = raw.get("era_atual")
    for alvo in raw.get("alvos", []):
        target_id = alvo.get("id", "")
        if target_id in data["alvos"]:
            data["erros"].append(f"alvos.json: id duplicado '{target_id}'")
        data["alvos"][target_id] = alvo
    udir = os.path.join(base, "unidades")
    if os.path.isdir(udir):
        for name in sorted(os.listdir(udir)):
            if not name.endswith(".json"):
                continue
            group = name[:-5]
            raw = _read_json(os.path.join(udir, name), data["erros"]) or {}
            for unit in raw.get("unidades", []):
                unit_id = unit.get("id", "")
                if unit_id in data["unidades"]:
                    data["erros"].append(
                        f"unidades/{name}: id '{unit_id}' já existe em unidades/"
                        f"{data['unidades'][unit_id]['_arquivo']}.json")
                    continue
                unit["_arquivo"] = group
                data["unidades"][unit_id] = unit
    tdir = os.path.join(base, "trilhas")
    if os.path.isdir(tdir):
        for name in sorted(os.listdir(tdir)):
            if name.endswith(".json"):
                raw = _read_json(os.path.join(tdir, name), data["erros"]) or {}
                data["trilhas"][name[:-5]] = list(raw.get("sequencia", []))
    for target_id in data["alvos"]:
        data["trilhas"].setdefault(target_id, [])
    return data


def write_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def file_units(data: dict, group: str) -> list:
    return [{k: v for k, v in unit.items() if not k.startswith("_")}
            for unit in data["unidades"].values() if unit.get("_arquivo") == group]


def write_all(data: dict, base: str | None = None, groups=None, tracks=None,
              targets: bool = False) -> None:
    """Write the touched pieces only (unit groups, tracks, alvos.json)."""
    base = base or ORDER_DIR
    for group in sorted(groups or []):
        write_json(os.path.join(base, "unidades", f"{group}.json"),
                   {"unidades": file_units(data, group)})
    for tid in sorted(tracks or []):
        write_json(os.path.join(base, "trilhas", f"{tid}.json"),
                   {"sequencia": data["trilhas"][tid]})
    if targets:
        payload = {"era_atual": data["era"]} if data.get("era") else {}
        write_json(os.path.join(base, "alvos.json"),
                   {**payload, "alvos": list(data["alvos"].values())})


def expand_numbers(spec: str) -> list:
    """'635-641, 645' -> ['635', ..., '641', '645']; decimals allowed only as single values."""
    out = []
    for token in re.split(r"\s*,\s*", str(spec).strip()):
        m = NUM_RE.match(token)
        if not m:
            raise ValueError(f"invalid number '{token}'")
        first, last = m.group(1), m.group(2)
        if last is None:
            out.append(first.lstrip("0") or "0" if "." not in first else first)
            continue
        if "." in first:
            raise ValueError(f"intervalo com decimal '{token}'")
        a, b = int(first), int(last)
        if b < a or b - a >= MAX_SPAN:
            raise ValueError(f"invalid range '{token}'")
        out.extend(str(n) for n in range(a, b + 1))
    return out


def ref_items(refs: list) -> list:
    """Expand refs (in the given order = reading order) into trackable items."""
    items = []
    for ref in refs:
        if "obra" in ref:
            ano = ref.get("ano")
            rotulo = f"{ref['obra']} ({ano})" if ano else ref["obra"]
            items.append({"tipo": "obra", "obra": ref["obra"], "ano": ano, "rotulo": rotulo})
            continue
        serie, volume = ref.get("serie", ""), ref.get("volume")
        campo = "anuais" if "anuais" in ref else "numeros"
        anual = campo == "anuais"
        for n in expand_numbers(ref.get(campo, "")):
            nome = f"{serie} Annual" if anual else serie
            rotulo = f"{nome} ({volume}) #{n}" if volume else f"{nome} #{n}"
            items.append({"tipo": "issue", "serie": serie, "volume": volume,
                          "numero": n, "anual": anual, "rotulo": rotulo})
    return items


def unit_editions(unit: dict) -> list:
    """[(rotulo, refs)] — the main edition first, then `alternativas` (e.g. TPB vs loose issues)."""
    eds = [("principal", unit.get("refs", []))]
    for alt in unit.get("alternativas", []):
        eds.append((alt.get("rotulo") or "alternativa", alt.get("refs", [])))
    return eds


def unit_items(unit: dict) -> list:
    """Items of the MAIN edition (raises ValueError on a malformed ref)."""
    return ref_items(unit.get("refs", []))


def all_items(unit: dict) -> list:
    """Items of every edition (used to ask 'does any unit already cover this file?')."""
    out = []
    for _, refs in unit_editions(unit):
        out.extend(ref_items(refs))
    return out


def _validate_ref(onde: str, i: int, ref, errors: list) -> None:
    onde = f"{onde} ref #{i + 1}"
    if not isinstance(ref, dict):
        errors.append(f"{onde}: must be an object")
        return
    if "obra" in ref:
        if not str(ref["obra"]).strip():
            errors.append(f"{onde}: 'obra' empty")
        extra = set(ref) - {"obra", "ano"}
        if extra:
            errors.append(f"{onde}: unknown fields {sorted(extra)}")
        return
    if not str(ref.get("serie", "")).strip():
        errors.append(f"{onde}: needs 'serie' (or 'obra')")
    campos = [c for c in ("numeros", "anuais") if c in ref]
    if len(campos) != 1:
        errors.append(f"{onde}: exactly one of 'numeros' or 'anuais'")
    else:
        try:
            expand_numbers(ref[campos[0]])
        except ValueError as exc:
            errors.append(f"{onde}: {exc}")
    extra = set(ref) - {"serie", "volume", "numeros", "anuais"}
    if extra:
        errors.append(f"{onde}: unknown fields {sorted(extra)}")


def _validate_unit(unit_id: str, u: dict, data: dict, errors: list) -> None:
    if not ID_RE.match(unit_id or ""):
        errors.append(f"unit '{unit_id}': invalid id (use a-z, 0-9, hyphen)")
    if not str(u.get("titulo", "")).strip():
        errors.append(f"unit '{unit_id}': 'titulo' required")
    refs = u.get("refs", [])
    if not refs:
        errors.append(f"unit '{unit_id}': needs at least one ref")
    for i, ref in enumerate(refs):
        _validate_ref(f"unit '{unit_id}'", i, ref, errors)
    for j, alt in enumerate(u.get("alternativas", [])):
        if not isinstance(alt, dict) or not alt.get("refs"):
            errors.append(f"unit '{unit_id}' alternative #{j + 1 }: needs object with 'refs'")
            continue
        for i, ref in enumerate(alt["refs"]):
            _validate_ref(f"unit '{unit_id}' alternative #{j + 1 }", i, ref, errors)
    if u.get("status") not in VALID_STATUSES:
        errors.append(f"unit '{unit_id}': status must be one of {VALID_STATUSES}")
    if not u.get("fonte"):
        errors.append(f"unit '{unit_id}': 'fonte' required (URL or '{WEAK_SOURCE} — verify')")
    if u.get("data") and not DATE_RE.match(str(u["data"])):
        errors.append(f"unit '{unit_id}': 'data' must be YYYY or YYYY-MM")
    for k, pre in enumerate(u.get("precisa", [])):
        onde = f"unit '{unit_id}' checkpoint #{k + 1}"
        if not isinstance(pre, dict):
            errors.append(f"{onde}: must be an object")
            continue
        extra = set(pre) - PRECISA_FIELDS
        if extra:
            errors.append(f"{onde}: unknown fields {sorted(extra)}")
        if pre.get("trilha") not in data["alvos"]:
            errors.append(f"{onde}: track '{pre.get('trilha')}' does not exist in alvos.json")
        elif pre.get("ate") not in data["trilhas"].get(pre["trilha"], []):
            errors.append(f"{onde}: unit '{pre.get('ate')}' not in track '{pre['trilha']}'")
        if pre.get("tipo") not in RELATION_TYPES:
            errors.append(f"{onde}: type must be one of {sorted(RELATION_TYPES)}")
        if not str(pre.get("motivo", "")).strip():
            errors.append(f"{onde}: 'motivo' obrigatório (auditoria, não é exibido)")


def validate(data: dict) -> tuple:
    """Return (errors, warnings). Errors block writes/syncs; warnings are informative."""
    errors, warnings = list(data.get("erros", [])), []
    targets, units, tracks = data["alvos"], data["unidades"], data.get("trilhas", {})

    for target_id, alvo in targets.items():
        if not ID_RE.match(target_id or ""):
            errors.append(f"target '{target_id}': invalid id (use a-z, 0-9, hyphen)")
        if alvo.get("tipo") not in TARGET_TYPES:
            errors.append(f"target '{target_id}': type must be one of {TARGET_TYPES}")
        if not str(alvo.get("nome", "")).strip():
            errors.append(f"target '{target_id}': 'nome' required")
        if alvo.get("tipo") == "personagem" and not alvo.get("personagens"):
            errors.append(f"target '{target_id}': character needs 'personagens' "
                          f"(civil names, as in ComicInfo)")
        if alvo.get("tipo") == "evento" and alvo.get("escopo") != "grande":
            errors.append(f"target '{target_id}': event needs \"escopo\": \"grande\" (small events stay StoryArc only — docs/reading-order.md)")

    era = data.get("era")
    if era is not None:
        if not isinstance(era, dict) or not ID_RE.match(str(era.get("id", ""))):
            errors.append("alvos.json: era_atual needs 'id' (a-z, 0-9, hyphen)")
        else:
            if not str(era.get("nome", "")).strip():
                errors.append("alvos.json: era_atual needs 'nome'")
            if not DATE_MONTH_RE.match(str(era.get("inicio", ""))):
                errors.append("alvos.json: era_atual.inicio must be YYYY-MM")
            if not era.get("fonte"):
                errors.append("alvos.json: era_atual needs 'fonte' (URL)")
            if not isinstance(era.get("paralelas", []), list):
                errors.append("alvos.json: era_atual.paralelas must be a list of series name fragments")

    aliases = {}
    for target_id, alvo in targets.items():
        for chave in {norm(target_id), norm(alvo.get("nome", "")),
                      *(norm(a) for a in alvo.get("aliases", []))}:
            if chave and aliases.setdefault(chave, target_id) != target_id:
                errors.append(f"target '{target_id}': alias '{chave}' already belongs to '{aliases[chave]}'")

    for track_id, seq in tracks.items():
        if track_id not in targets:
            errors.append(f"trilhas/{track_id}.json: target '{track_id}' does not exist in alvos.json")
        vistos = set()
        for unit_id in seq:
            if unit_id not in units:
                errors.append(f"track '{track_id}': unit '{unit_id}' does not exist")
            if unit_id in vistos:
                errors.append(f"track '{track_id}': unit '{unit_id}' repeated")
            vistos.add(unit_id)

    for unit_id, u in units.items():
        _validate_unit(unit_id, u, data, errors)

    if not errors:
        for target_id in targets:
            try:
                expand(data, target_id, opcional=True)
            except ValueError as exc:
                errors.append(str(exc))

    nas_trilhas = {uid for seq in tracks.values() for uid in seq}
    for unit_id in units:
        if unit_id not in nas_trilhas:
            warnings.append(f"unit '{unit_id}': not in any track (unreachable)")
    for target_id in targets:
        if not tracks.get(target_id):
            warnings.append(f"target '{target_id}': empty track")
    referenciadas = {pre.get("trilha") for u in units.values() for pre in u.get("precisa", [])}
    for aid in sorted(r for r in referenciadas if r in targets and not targets[r].get("completa")):
        warnings.append(f"track '{aid}' is a prerequisite of others but not marked complete "
                        f"({len(tracks.get(aid, []))} unit(s)) — trace back to origin and run "
                        f"'order.sh complete {aid}'")
    for unit_id, u in units.items():
        if u.get("status") == "aprovado" and WEAK_SOURCE in json.dumps(u.get("fonte", ""),
                                                                        ensure_ascii=False):
            warnings.append(f"unit '{unit_id}': approved with weak source '{WEAK_SOURCE}' — verify")
    return errors, warnings


def resolve_target(data: dict, consulta: str) -> str | None:
    """Accepts id, name or alias (accent/case-insensitive)."""
    chave = norm(consulta)
    for target_id, alvo in data["alvos"].items():
        if chave in {norm(target_id), norm(alvo.get("nome", "")),
                     *(norm(a) for a in alvo.get("aliases", []))}:
            return target_id
    return None


def date_key(data: str, mes_padrao: int = 1) -> tuple:
    """'2024-10' -> (2024, 10); '2024' -> (2024, mes_padrao). Empty/invalid -> (0, 0)."""
    m = re.match(r"^(\d{4})(?:-(\d{2}))?$", str(data or ""))
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else mes_padrao)


def situacao_era(data: dict, alvo_id: str) -> dict | None:
    """Does the character track reach the current era? None when no era is configured.
    A year-only unit date ('2024') counts as January, so era units must carry YYYY-MM to count."""
    era = data.get("era")
    if not era:
        return None
    seq = data["trilhas"].get(alvo_id, [])
    inicio = date_key(era["inicio"])
    in_era = [uid for uid in seq if date_key(data["unidades"][uid].get("data", "")) >= inicio]
    ultima = data["unidades"][seq[-1]] if seq else None
    return {"alcanca": bool(in_era), "unidades_na_era": in_era,
            "ultima_id": seq[-1] if seq else None,
            "ultima_titulo": ultima["titulo"] if ultima else "",
            "ultima_data": ultima.get("data", "") if ultima else ""}


def unit_tracks(data: dict, unit_id: str) -> list:
    return [tid for tid, seq in data["trilhas"].items() if unit_id in seq]


def expand(data: dict, alvo_id: str, completa: bool = True, opcional: bool = False,
           ate: str | None = None) -> list:
    """Flat reading order of a track.

    With `completa`, every checkpoint (`precisa`) is expanded in place: the prerequisite track from its
    start up to the checkpoint unit, recursively, each unit once (first time it is needed).
    Returns [{'id', 'trilha', 'proprio', 'via', 'raiz'}]; `via` describes the checkpoint that pulled a
    prerequisite in, `raiz` is the unit of the requested track that needed it. Raises ValueError on cycles.
    """
    units, tracks = data["unidades"], data["trilhas"]
    propria = set(tracks.get(alvo_id, []))
    out, vistos, em_curso = [], set(), []

    def visit(uid, tid, via, raiz):
        if uid in vistos:
            return
        if uid in em_curso:
            ciclo = " → ".join(em_curso[em_curso.index(uid):] + [uid])
            raise ValueError(f"prerequisite cycle: {ciclo}")
        em_curso.append(uid)
        if completa:
            for pre in units[uid].get("precisa", []):
                if pre.get("opcional") and not opcional:
                    continue
                seq = tracks.get(pre.get("trilha"), [])
                if pre.get("ate") not in seq:
                    continue
                novo_via = {"trilha": pre["trilha"], "ate": pre["ate"],
                            "tipo": pre.get("tipo", ""), "para": uid,
                            "opcional": bool(pre.get("opcional"))}
                for outro in seq[:seq.index(pre["ate"]) + 1]:
                    visit(outro, pre["trilha"], novo_via, raiz or uid)
        em_curso.pop()
        vistos.add(uid)
        out.append({"id": uid, "trilha": tid, "proprio": uid in propria,
                    "via": via, "raiz": raiz})

    seq = tracks.get(alvo_id, [])
    limite = seq.index(ate) + 1 if ate in seq else len(seq)
    for uid in seq[:limite]:
        visit(uid, alvo_id, None, None)
    return out


def expand_unit(data: dict, unit_id: str, opcional: bool = False) -> list:
    """Everything needed to read ONE unit: its checkpoints (expanded) followed by the unit itself."""
    home = (unit_tracks(data, unit_id) or [None])[0]
    if home is None:
        return [{"id": unit_id, "trilha": None, "proprio": True, "via": None, "raiz": None}]
    return expand(data, home, completa=True, opcional=opcional, ate=unit_id)


def _track_name(data: dict, tid) -> str:
    return data["alvos"].get(tid, {}).get("nome", tid or "")


def build_query(data: dict, alvo_id: str, resolver, completa: bool = True, opcional: bool = False,
                desde: str | None = None, ate: str | None = None,
                linhas_base: list | None =None) -> dict:
    """Ordered rows for a target. `resolver(unit) -> {'estado','faltam','itens','edicao'}` supplies disk status."""
    base = linhas_base if linhas_base is not None else expand(data, alvo_id, completa, opcional, ate)
    if desde:
        ids = [b["id"] for b in base]
        if desde not in ids:
            raise ValueError(f"unit '{desde}' is not in this order")
        base = base[ids.index(desde):]
    units = data["unidades"]
    linhas = []
    for b in base:
        u = units[b["id"]]
        res = resolver(u)
        via = None
        if b["via"]:
            para = units[b["via"]["para"]]
            via = {"trilha_id": b["via"]["trilha"], "trilha_nome": _track_name(data, b["via"]["trilha"]),
                   "ate_id": b["via"]["ate"], "ate_titulo": units[b["via"]["ate"]]["titulo"],
                   "tipo": b["via"]["tipo"],
                   "rotulo": RELATION_TYPES.get(b["via"]["tipo"], b["via"]["tipo"]),
                   "para_id": b["via"]["para"], "para_titulo": para["titulo"],
                   "opcional": b["via"]["opcional"]}
        linhas.append({
            "id": b["id"], "titulo": u["titulo"], "status": u.get("status", ""),
            "data": u.get("data", ""),
            "papel": "trilha" if b["proprio"] else "pre-requisito",
            "trilha_id": b["trilha"], "trilha_nome": _track_name(data, b["trilha"]), "via": via,
            "raiz": b["raiz"],
            "raiz_titulo": units[b["raiz"]]["titulo"] if b["raiz"] else "",
            "estado": res["estado"], "faltam": res["faltam"], "itens": res["itens"],
            "edicao": res.get("edicao", "principal"), "motivo": u.get("motivo", ""),
        })
    resumo = {"total": len(linhas)}
    for estado in ("tem", "parcial", "falta"):
        resumo[estado] = sum(1 for ln in linhas if ln["estado"] == estado)
    resumo["externas"] = sum(1 for ln in linhas if ln["papel"] != "trilha")
    return {"alvo_id": alvo_id, "alvo": data["alvos"][alvo_id], "linhas": linhas,
            "resumo": resumo, "completa": completa}


def insert_into_track(seq: list, uid: str, depois_de: str | None = None, antes_de: str | None = None,
                      inicio: bool = False) -> list:
    """Return a new sequence with `uid` placed after/before a unit (or at the start). Raises ValueError."""
    if uid in seq:
        raise ValueError(f"'{uid}' is already in the track")
    nova = list(seq)
    if inicio:
        nova.insert(0, uid)
    elif depois_de is not None:
        if depois_de not in nova:
            raise ValueError(f"'after' '{depois_de}' is not in the track")
        nova.insert(nova.index(depois_de) + 1, uid)
    elif antes_de is not None:
        if antes_de not in nova:
            raise ValueError(f"'before' '{antes_de}' is not in the track")
        nova.insert(nova.index(antes_de), uid)
    else:
        nova.append(uid)
    return nova
