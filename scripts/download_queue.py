"""
download_queue.py — Resumable queue for input/. The phase of every file is DERIVED from what exists on
disk, so the queue can never drift from reality and needs no manual sync. Only what cannot
be derived is stored: failures (<DATA_DIR>/fila_erros.json) and phase timings
(<LOGS_DIR>/lotes.jsonl).

Usage:
    python3 scripts/download_queue.py status [--somente-download <id>]
    python3 scripts/download_queue.py proximo [--n 10] [--retentar] [--somente-download <id>]
    python3 scripts/download_queue.py erro "<arquivo>" "<motivo>"
    python3 scripts/download_queue.py limpar-erros
    python3 scripts/download_queue.py tempo <lote_id> <fase> <segundos>
    python3 scripts/download_queue.py historico

Derived phases (most advanced wins):
    convertido        the CBZ already exists in the library (raw only awaits clean_input.sh)
    pesquisado        pesquisa.json exists, is filled and passes validation
    pesquisa_parcial  pesquisa.json exists but is pristine/invalid
    capa_lida         the cover sidecar exists
    novo              nothing yet
"""

import json
import os
import re
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

EXTS = (".cbz", ".cbr", ".zip", ".rar", ".pdf")
RANK = {"novo": 0, "capa_lida": 1, "pesquisa_parcial": 2, "pesquisado": 3, "convertido": 4}
MAX_TRIES = 2


def _cfg():
    import config
    return config


def errors_path() -> str:
    return os.path.join(_cfg().DATA_DIR, "fila_erros.json")


def timing_path() -> str:
    d = _cfg().LOGS_DIR
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "lotes.jsonl")


def load_errors() -> dict:
    try:
        with open(errors_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return {}


def save_errors(data: dict) -> None:
    os.makedirs(os.path.dirname(errors_path()), exist_ok=True)
    with open(errors_path(), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)


def input_files() -> list:
    out = []
    for dirpath, dirnames, filenames in os.walk(_cfg().INPUT_DIR):
        dirnames.sort()
        for f in sorted(filenames):
            if f.lower().endswith(EXTS):
                out.append(os.path.join(dirpath, f))
    return out


def download_stems(dl_id: str) -> set:
    """Stems of every file that belongs to a download.sh download (<DATA_DIR>/downloads/<id>.json)."""
    if not re.fullmatch(r"[0-9a-f]{6,16}", dl_id or ""):
        raise ValueError(f"id de download inválido: {dl_id!r}")
    path = os.path.join(_cfg().DATA_DIR, "downloads", f"{dl_id}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        raise ValueError(f"download desconhecido: {dl_id}") from None
    return set(state.get("itens", {}))


def group_of(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.split(r"\s+#", stem)[0]
    stem = re.sub(r"\s*\([^)]*\)\s*$", "", stem).strip()
    return stem or os.path.basename(os.path.dirname(path))


def number_of(path: str) -> float:
    m = re.search(r"#\s*(\d+(?:\.\d+)?)", os.path.basename(path))
    return float(m.group(1)) if m else 1e9


def phase_of(raw: str) -> str:
    from scripts import research
    from scripts.batch import _already_processed
    cfg = _cfg()
    if _already_processed(raw):
        return "convertido"
    jp = research.json_path_for(raw)
    if os.path.exists(jp):
        try:
            with open(jp, encoding="utf-8") as fh:
                data = json.load(fh)
            if not research._is_pristine_template(data) and not research._validate(data):
                return "pesquisado"
        except Exception:  # noqa: BLE001
            pass
        return "pesquisa_parcial"
    if os.path.exists(os.path.join(cfg.CACHE_CAPAS, research.slug_for(raw) + ".meta.json")):
        return "capa_lida"
    return "novo"


def snapshot(only_stems: set | None = None) -> list:
    errs = load_errors()
    items = []
    for raw in input_files():
        if only_stems is not None and os.path.splitext(os.path.basename(raw))[0] not in only_stems:
            continue
        name = os.path.basename(raw)
        items.append({"raw": raw, "name": name, "group": group_of(raw), "phase": phase_of(raw),
                      "erro": errs.get(name)})
    if only_stems is None:  # a filtered view must not forget other files' failures
        live = {i["name"] for i in items if i["phase"] != "convertido"}
        pruned = {k: v for k, v in errs.items() if k in live}  # gone or converted -> forget
        if pruned != errs:
            save_errors(pruned)
    return items


def cmd_status(only_stems: set | None = None) -> int:
    items = snapshot(only_stems)
    by_phase = {p: [i for i in items if i["phase"] == p] for p in RANK}
    print(f"INPUT: {len(items)} arquivo(s)")
    for p in sorted(RANK, key=RANK.get):
        print(f"  {p:<17} {len(by_phase[p])}")
    blocked = [i for i in items if i["erro"] and i["erro"]["tentativas"] >= MAX_TRIES]
    print(f"  bloqueados (≥{MAX_TRIES} falhas) {len(blocked)}")
    groups = {}
    for i in items:
        if i["phase"] != "convertido":
            groups.setdefault(i["group"], []).append(i)
    print(f"GRUPOS pendentes: {len(groups)}")
    for g, its in sorted(groups.items(), key=lambda kv: (-max(RANK[i["phase"]] for i in kv[1]), kv[0])):
        best = max(its, key=lambda i: RANK[i["phase"]])["phase"]
        print(f"  {g}: {len(its)} arquivo(s) (mais adiantado: {best})")
    if by_phase["convertido"]:
        print(f"AVISO: {len(by_phase['convertido'])} já convertido(s) ainda em input/ — rode ./scripts/cli/clean_input.sh")
    for i in blocked:
        print(f"BLOQUEADO: {i['name']} — {i['erro']['motivo']} ({i['erro']['tentativas']}×)")
    return 0


def cmd_proximo(n: int, retry: bool, only_stems: set | None = None) -> int:
    items = [i for i in snapshot(only_stems) if i["phase"] != "convertido"]
    if not retry:
        items = [i for i in items if not (i["erro"] and i["erro"]["tentativas"] >= MAX_TRIES)]
    if not items:
        print("FILA VAZIA")
        return 0
    groups = {}
    for i in items:
        groups.setdefault(i["group"], []).append(i)
    # resume first: the group whose files are furthest along, then the biggest, then by name
    gname, files = sorted(groups.items(),
                          key=lambda kv: (-max(RANK[i["phase"]] for i in kv[1]), -len(kv[1]), kv[0]))[0]
    files.sort(key=lambda i: (number_of(i["raw"]), i["name"]))
    batch = files[:max(1, min(n, 10))]
    print(f"GRUPO: {gname} ({len(files)} pendente(s); lote de {len(batch)})")
    for k, i in enumerate(batch, 1):
        print(f"{k:02d} [{i['phase']}] {i['raw']}")
    adv = [i for i in batch if i["phase"] in ("pesquisado", "pesquisa_parcial")]
    if adv:
        print(f"NOTA: {len(adv)} arquivo(s) já têm pesquisa.json — o preparar_lote reaproveita capas/sidecars; "
              "o researcher só completa/valida.")
    print("ARQUIVOS: " + " ".join(f'"{i["raw"]}"' for i in batch))
    return 0


def cmd_error(name: str, motivo: str) -> int:
    errs = load_errors()
    name = os.path.basename(name)
    cur = errs.get(name, {"tentativas": 0})
    errs[name] = {"motivo": motivo[:300], "tentativas": cur["tentativas"] + 1,
                  "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_errors(errs)
    t = errs[name]["tentativas"]
    print(f"ERRO registrado: {name} ({t}×){' — bloqueado até --retentar' if t >= MAX_TRIES else ''}")
    return 0


def registrar_tempo(lote: str, fase: str, segundos: float, extra: dict | None = None) -> None:
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "lote": lote, "fase": fase, "s": round(float(segundos), 1)}
    rec.update(extra or {})
    try:
        with open(timing_path(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def cmd_historico() -> int:
    try:
        with open(timing_path(), encoding="utf-8") as fh:
            recs = [json.loads(ln) for ln in fh if ln.strip()]
    except OSError:
        recs = []
    if not recs:
        print("Sem histórico ainda (lotes.jsonl vazio).")
        return 0
    by = {}
    for r in recs:
        by.setdefault(r["fase"], []).append(r["s"])
    lotes = {r["lote"] for r in recs}
    print(f"HISTÓRICO: {len(lotes)} lote(s), {len(recs)} medições")
    print(f"{'fase':<14}{'n':>4}{'mediana':>10}{'última':>9}{'máx':>8}")
    for fase, vals in sorted(by.items()):
        print(f"{fase:<14}{len(vals):>4}{statistics.median(vals):>9.0f}s{vals[-1]:>8.0f}s{max(vals):>7.0f}s")
    return 0


def main() -> None:
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        sys.exit(1)
    cmd, rest = a[0], a[1:]
    only = None
    if "--somente-download" in rest:
        k = rest.index("--somente-download")
        try:
            only = download_stems(rest[k + 1] if k + 1 < len(rest) else "")
        except ValueError as exc:
            print(f"ERRO: {exc}")
            sys.exit(2)
        print(f"FILTRO: somente o download {rest[k + 1]} ({len(only)} item(ns) na fonte)")
    if cmd == "status":
        rc = cmd_status(only)
    elif cmd == "proximo":
        n = int(rest[rest.index("--n") + 1]) if "--n" in rest else 10
        rc = cmd_proximo(n, "--retentar" in rest, only)
    elif cmd == "erro" and len(rest) >= 2:
        rc = cmd_error(rest[0], " ".join(rest[1:]))
    elif cmd == "limpar-erros":
        save_errors({})
        print("erros limpos")
        rc = 0
    elif cmd == "tempo" and len(rest) == 3:
        registrar_tempo(rest[0], rest[1], float(rest[2]))
        rc = 0
    elif cmd == "historico":
        rc = cmd_historico()
    else:
        print(__doc__)
        rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
