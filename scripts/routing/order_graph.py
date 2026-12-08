"""order_graph.py — Reading-order model v2 (pure data; knows nothing about the library on disk).

Source of truth: JSON files under order/ (local only, gitignored):
  order/targets.json              targets = tracks a person can ask for (characters, big events)
                                  + `current_era`: the publishing era every character track must reach
  order/tracks/<target>.json      {"sequence": [unit ids]} — the reading order of ONE track, as a plain list
  order/units/<group>.json        units (what to read) + cross-track checkpoints (`prerequisites`)

A *unit* is the smallest thing worth tracking: an issue range, an annual, a TPB or a one-shot.
A *track* is the ordered list of units of one character/event. Order lives in the list, not in edges,
so inserting a comic is "put it after X". A unit may sit in several tracks (events, crossovers).

Cross-track dependency = *checkpoint*: `prerequisites: [{track, until, type, reason}]` means "before this unit,
read track `track` from its start up to and including unit `until`" (recursively, deduplicated).
That is what links "Lanterna Verde #36" to everything of Superman that leads to "A Morte e o Retorno".
"""

import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORDER_DIR = os.path.join(ROOT, "order")

VALID_STATUSES = ("proposed", "approved")
TARGET_TYPES = ("character", "event")
RELATION_TYPES = {
    "continuation": "continuação direta",
    "trigger": "gatilho da história",
    "context": "contexto necessário",
    "tie-in": "tie-in",
    "with": "publicado junto",
}
WEAK_SOURCE = "conhecimento geral"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")
DATE_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)(?:-(\d+))?$")
MAX_SPAN = 500
PREREQUISITE_FIELDS = {"track", "until", "type", "reason", "optional"}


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
    """Return {'targets', 'units', 'tracks': {target: [ids]}, 'errors'} (nothing validated yet)."""
    base = order_dir or ORDER_DIR
    data = {"targets": {}, "units": {}, "tracks": {}, "errors": [], "era": None}
    raw = _read_json(os.path.join(base, "targets.json"), data["errors"]) or {}
    data["era"] = raw.get("current_era")
    for target in raw.get("targets", []):
        target_id = target.get("id", "")
        if target_id in data["targets"]:
            data["errors"].append(f"targets.json: duplicate id '{target_id}'")
        data["targets"][target_id] = target
    udir = os.path.join(base, "units")
    if os.path.isdir(udir):
        for name in sorted(os.listdir(udir)):
            if not name.endswith(".json"):
                continue
            group = name[:-5]
            raw = _read_json(os.path.join(udir, name), data["errors"]) or {}
            for unit in raw.get("units", []):
                unit_id = unit.get("id", "")
                if unit_id in data["units"]:
                    data["errors"].append(
                        f"units/{name}: id '{unit_id}' already exists in units/"
                        f"{data['units'][unit_id]['_file']}.json")
                    continue
                unit["_file"] = group
                data["units"][unit_id] = unit
    tdir = os.path.join(base, "tracks")
    if os.path.isdir(tdir):
        for name in sorted(os.listdir(tdir)):
            if name.endswith(".json"):
                raw = _read_json(os.path.join(tdir, name), data["errors"]) or {}
                data["tracks"][name[:-5]] = list(raw.get("sequence", []))
    for target_id in data["targets"]:
        data["tracks"].setdefault(target_id, [])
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
            for unit in data["units"].values() if unit.get("_file") == group]


def write_all(data: dict, base: str | None = None, groups=None, tracks=None,
              targets: bool = False) -> None:
    """Write the touched pieces only (unit groups, tracks, targets.json)."""
    base = base or ORDER_DIR
    for group in sorted(groups or []):
        write_json(os.path.join(base, "units", f"{group}.json"),
                   {"units": file_units(data, group)})
    for tid in sorted(tracks or []):
        write_json(os.path.join(base, "tracks", f"{tid}.json"),
                   {"sequence": data["tracks"][tid]})
    if targets:
        payload = {"current_era": data["era"]} if data.get("era") else {}
        write_json(os.path.join(base, "targets.json"),
                   {**payload, "targets": list(data["targets"].values())})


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
        if "work" in ref:
            year = ref.get("year")
            label = f"{ref['work']} ({year})" if year else ref["work"]
            items.append({"type": "work", "work": ref["work"], "year": year, "label": label})
            continue
        series_name, volume = ref.get("series", ""), ref.get("volume")
        campo = "annuals" if "annuals" in ref else "numbers"
        annual = campo == "annuals"
        for n in expand_numbers(ref.get(campo, "")):
            nome = f"{series_name} Annual" if annual else series_name
            label = f"{nome} ({volume}) #{n}" if volume else f"{nome} #{n}"
            items.append({"type": "issue", "series": series_name, "volume": volume,
                          "number": n, "annual": annual, "label": label})
    return items


def unit_editions(unit: dict) -> list:
    """[(label, refs)] — the main edition first, then `alternatives` (e.g. TPB vs loose issues)."""
    eds = [("main", unit.get("refs", []))]
    for alt in unit.get("alternatives", []):
        eds.append((alt.get("label") or "alternative", alt.get("refs", [])))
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
    if "work" in ref:
        if not str(ref["work"]).strip():
            errors.append(f"{onde}: 'work' empty")
        extra = set(ref) - {"work", "year"}
        if extra:
            errors.append(f"{onde}: unknown fields {sorted(extra)}")
        return
    if not str(ref.get("series", "")).strip():
        errors.append(f"{onde}: needs 'series' (or 'work')")
    campos = [c for c in ("numbers", "annuals") if c in ref]
    if len(campos) != 1:
        errors.append(f"{onde}: exactly one of 'numbers' or 'annuals'")
    else:
        try:
            expand_numbers(ref[campos[0]])
        except ValueError as exc:
            errors.append(f"{onde}: {exc}")
    extra = set(ref) - {"series", "volume", "numbers", "annuals"}
    if extra:
        errors.append(f"{onde}: unknown fields {sorted(extra)}")


def _validate_unit(unit_id: str, u: dict, data: dict, errors: list) -> None:
    if not ID_RE.match(unit_id or ""):
        errors.append(f"unit '{unit_id}': invalid id (use a-z, 0-9, hyphen)")
    if not str(u.get("title", "")).strip():
        errors.append(f"unit '{unit_id}': 'title' required")
    refs = u.get("refs", [])
    if not refs:
        errors.append(f"unit '{unit_id}': needs at least one ref")
    for i, ref in enumerate(refs):
        _validate_ref(f"unit '{unit_id}'", i, ref, errors)
    for j, alt in enumerate(u.get("alternatives", [])):
        if not isinstance(alt, dict) or not alt.get("refs"):
            errors.append(f"unit '{unit_id}' alternative #{j + 1 }: needs object with 'refs'")
            continue
        for i, ref in enumerate(alt["refs"]):
            _validate_ref(f"unit '{unit_id}' alternative #{j + 1 }", i, ref, errors)
    if u.get("status") not in VALID_STATUSES:
        errors.append(f"unit '{unit_id}': status must be one of {VALID_STATUSES}")
    if not u.get("source"):
        errors.append(f"unit '{unit_id}': 'source' required (URL or '{WEAK_SOURCE} — verify')")
    if u.get("date") and not DATE_RE.match(str(u["date"])):
        errors.append(f"unit '{unit_id}': 'date' must be YYYY or YYYY-MM")
    for k, pre in enumerate(u.get("prerequisites", [])):
        onde = f"unit '{unit_id}' checkpoint #{k + 1}"
        if not isinstance(pre, dict):
            errors.append(f"{onde}: must be an object")
            continue
        extra = set(pre) - PREREQUISITE_FIELDS
        if extra:
            errors.append(f"{onde}: unknown fields {sorted(extra)}")
        if pre.get("track") not in data["targets"]:
            errors.append(f"{onde}: track '{pre.get('track')}' does not exist in targets.json")
        elif pre.get("until") not in data["tracks"].get(pre["track"], []):
            errors.append(f"{onde}: unit '{pre.get('until')}' not in track '{pre['track']}'")
        if pre.get("type") not in RELATION_TYPES:
            errors.append(f"{onde}: type must be one of {sorted(RELATION_TYPES)}")
        if not str(pre.get("reason", "")).strip():
            errors.append(f"{onde}: 'reason' required (audit-only, not shown)")


def validate(data: dict) -> tuple:
    """Return (errors, warnings). Errors block writes/syncs; warnings are informative."""
    errors, warnings = list(data.get("errors", [])), []
    targets, units, tracks = data["targets"], data["units"], data.get("tracks", {})

    for target_id, target in targets.items():
        if not ID_RE.match(target_id or ""):
            errors.append(f"target '{target_id}': invalid id (use a-z, 0-9, hyphen)")
        if target.get("type") not in TARGET_TYPES:
            errors.append(f"target '{target_id}': type must be one of {TARGET_TYPES}")
        if not str(target.get("name", "")).strip():
            errors.append(f"target '{target_id}': 'name' required")
        if target.get("type") == "character" and not target.get("characters"):
            errors.append(f"target '{target_id}': character needs 'characters' "
                          f"(civil names, as in ComicInfo)")
        if target.get("type") == "event" and target.get("scope") != "grande":
            errors.append(f"target '{target_id}': event needs \"scope\": \"grande\" (small events stay StoryArc only — docs/reading-order.md)")

    era = data.get("era")
    if era is not None:
        if not isinstance(era, dict) or not ID_RE.match(str(era.get("id", ""))):
            errors.append("targets.json: current_era needs 'id' (a-z, 0-9, hyphen)")
        else:
            if not str(era.get("name", "")).strip():
                errors.append("targets.json: current_era needs 'name'")
            if not DATE_MONTH_RE.match(str(era.get("start", ""))):
                errors.append("targets.json: current_era.start must be YYYY-MM")
            if not era.get("source"):
                errors.append("targets.json: current_era needs 'source' (URL)")
            if not isinstance(era.get("parallels", []), list):
                errors.append("targets.json: current_era.parallels must be a list of series name fragments")

    aliases = {}
    for target_id, target in targets.items():
        for chave in {norm(target_id), norm(target.get("name", "")),
                      *(norm(a) for a in target.get("aliases", []))}:
            if chave and aliases.setdefault(chave, target_id) != target_id:
                errors.append(f"target '{target_id}': alias '{chave}' already belongs to '{aliases[chave]}'")

    for track_id, seq in tracks.items():
        if track_id not in targets:
            errors.append(f"tracks/{track_id}.json: target '{track_id}' does not exist in targets.json")
        seen = set()
        for unit_id in seq:
            if unit_id not in units:
                errors.append(f"track '{track_id}': unit '{unit_id}' does not exist")
            if unit_id in seen:
                errors.append(f"track '{track_id}': unit '{unit_id}' repeated")
            seen.add(unit_id)

    for unit_id, u in units.items():
        _validate_unit(unit_id, u, data, errors)

    if not errors:
        for target_id in targets:
            try:
                expand(data, target_id, optional=True)
            except ValueError as exc:
                errors.append(str(exc))

    nas_trilhas = {uid for seq in tracks.values() for uid in seq}
    for unit_id in units:
        if unit_id not in nas_trilhas:
            warnings.append(f"unit '{unit_id}': not in any track (unreachable)")
    for target_id in targets:
        if not tracks.get(target_id):
            warnings.append(f"target '{target_id}': empty track")
    referenciadas = {pre.get("track") for u in units.values() for pre in u.get("prerequisites", [])}
    for aid in sorted(r for r in referenciadas if r in targets and not targets[r].get("complete")):
        warnings.append(f"track '{aid}' is a prerequisite of others but not marked complete "
                        f"({len(tracks.get(aid, []))} unit(s)) — trace back to origin and run "
                        f"'order.sh complete {aid}'")
    for unit_id, u in units.items():
        if u.get("status") == "approved" and WEAK_SOURCE in json.dumps(u.get("source", ""),
                                                                        ensure_ascii=False):
            warnings.append(f"unit '{unit_id}': approved with weak source '{WEAK_SOURCE}' — verify")
    return errors, warnings


def resolve_target(data: dict, consulta: str) -> str | None:
    """Accepts id, name or alias (accent/case-insensitive)."""
    chave = norm(consulta)
    for target_id, target in data["targets"].items():
        if chave in {norm(target_id), norm(target.get("name", "")),
                     *(norm(a) for a in target.get("aliases", []))}:
            return target_id
    return None


def date_key(date: str, default_month: int = 1) -> tuple:
    """'2024-10' -> (2024, 10); '2024' -> (2024, default_month). Empty/invalid -> (0, 0)."""
    m = re.match(r"^(\d{4})(?:-(\d{2}))?$", str(date or ""))
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else default_month)


def situacao_era(data: dict, target_id: str) -> dict | None:
    """Does the character track reach the current era? None when no era is configured.
    A year-only unit date ('2024') counts as January, so era units must carry YYYY-MM to count."""
    era = data.get("era")
    if not era:
        return None
    seq = data["tracks"].get(target_id, [])
    start = date_key(era["start"])
    in_era = [uid for uid in seq if date_key(data["units"][uid].get("date", "")) >= start]
    last = data["units"][seq[-1]] if seq else None
    return {"reaches": bool(in_era), "units_in_era": in_era,
            "last_id": seq[-1] if seq else None,
            "last_title": last["title"] if last else "",
            "last_date": last.get("date", "") if last else ""}


def unit_tracks(data: dict, unit_id: str) -> list:
    return [tid for tid, seq in data["tracks"].items() if unit_id in seq]


def expand(data: dict, target_id: str, complete: bool = True, optional: bool = False,
           until: str | None = None) -> list:
    """Flat reading order of a track.

    With `complete`, every checkpoint (`prerequisites`) is expanded in place: the prerequisite track from its
    start up to the checkpoint unit, recursively, each unit once (first time it is needed).
    Returns [{'id', 'track', 'own', 'via', 'root'}]; `via` describes the checkpoint that pulled a
    prerequisite in, `root` is the unit of the requested track that needed it. Raises ValueError on cycles.
    """
    units, tracks = data["units"], data["tracks"]
    own = set(tracks.get(target_id, []))
    out, seen, in_progress = [], set(), []

    def visit(uid, tid, via, root):
        if uid in seen:
            return
        if uid in in_progress:
            cycle = " → ".join(in_progress[in_progress.index(uid):] + [uid])
            raise ValueError(f"prerequisite cycle: {cycle}")
        in_progress.append(uid)
        if complete:
            for pre in units[uid].get("prerequisites", []):
                if pre.get("optional") and not optional:
                    continue
                seq = tracks.get(pre.get("track"), [])
                if pre.get("until") not in seq:
                    continue
                new_via = {"track": pre["track"], "until": pre["until"],
                           "type": pre.get("type", ""), "para": uid,
                           "optional": bool(pre.get("optional"))}
                for outro in seq[:seq.index(pre["until"]) + 1]:
                    visit(outro, pre["track"], new_via, root or uid)
        in_progress.pop()
        seen.add(uid)
        out.append({"id": uid, "track": tid, "own": uid in own,
                    "via": via, "root": root})

    seq = tracks.get(target_id, [])
    limit = seq.index(until) + 1 if until in seq else len(seq)
    for uid in seq[:limit]:
        visit(uid, target_id, None, None)
    return out


def expand_unit(data: dict, unit_id: str, optional: bool = False) -> list:
    """Everything needed to read ONE unit: its checkpoints (expanded) followed by the unit itself."""
    home = (unit_tracks(data, unit_id) or [None])[0]
    if home is None:
        return [{"id": unit_id, "track": None, "own": True, "via": None, "root": None}]
    return expand(data, home, complete=True, optional=optional, until=unit_id)


def _track_name(data: dict, tid) -> str:
    return data["targets"].get(tid, {}).get("name", tid or "")


def build_query(data: dict, target_id: str, resolver, complete: bool = True, optional: bool = False,
                desde: str | None = None, until: str | None = None,
                lines_base: list | None =None) -> dict:
    """Ordered rows for a target. `resolver(unit) -> {'state','missing','items','edition'}` supplies disk status."""
    base = lines_base if lines_base is not None else expand(data, target_id, complete, optional, until)
    if desde:
        ids = [b["id"] for b in base]
        if desde not in ids:
            raise ValueError(f"unit '{desde}' is not in this order")
        base = base[ids.index(desde):]
    units = data["units"]
    linhas = []
    for b in base:
        u = units[b["id"]]
        res = resolver(u)
        via = None
        if b["via"]:
            para = units[b["via"]["para"]]
            via = {"track_id": b["via"]["track"], "track_name": _track_name(data, b["via"]["track"]),
                   "until_id": b["via"]["until"], "until_title": units[b["via"]["until"]]["title"],
                   "type": b["via"]["type"],
                   "label": RELATION_TYPES.get(b["via"]["type"], b["via"]["type"]),
                   "root_id": b["via"]["para"], "root_title": para["title"],
                   "optional": b["via"]["optional"]}
        linhas.append({
            "id": b["id"], "title": u["title"], "status": u.get("status", ""),
            "date": u.get("date", ""),
            "role": "track" if b["own"] else "prerequisite",
            "track_id": b["track"], "track_name": _track_name(data, b["track"]), "via": via,
            "root": b["root"],
            "root_title": units[b["root"]]["title"] if b["root"] else "",
            "state": res["state"], "missing": res["missing"], "items": res["items"],
            "edition": res.get("edition", "main"), "reason": u.get("reason", ""),
        })
    summary = {"total": len(lines)}
    for state in ("has", "partial", "missing"):
        summary[state] = sum(1 for ln in lines if ln["state"] == state)
    summary["external"] = sum(1 for ln in lines if ln["role"] != "track")
    return {"target_id": target_id, "target": data["targets"][target_id], "lines": linhas,
            "summary": summary, "complete": complete}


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
