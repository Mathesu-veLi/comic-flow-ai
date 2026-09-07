"""Tests for the reading-order model v2 (tracks + checkpoints), disk matching, views, Komga sync and CLI."""

import copy
import json
import os
import zipfile

import pytest

from scripts import ordem as cli
from scripts import ordem_disco as disco
from scripts import ordem_grafo as g
from scripts import ordem_komga as kg
from scripts import ordem_saidas as out

FONTE = "teste"
ALVO_A = {"id": "a", "tipo": "personagem", "nome": "Alvo A", "personagens": ["Jason Todd"]}
ALVO_B = {"id": "b", "tipo": "personagem", "nome": "Alvo B", "personagens": ["Bruce Wayne"]}


def unit(uid, titulo=None, refs=None, precisa=(), data="", motivo="", status="proposto", fonte=FONTE, **extra):
    return {"id": uid, "titulo": titulo or uid, "refs": refs or [{"serie": "S", "numeros": "1"}],
            "precisa": list(precisa), "data": data, "motivo": motivo, "fonte": fonte, "status": status, **extra}


def pre(trilha, ate, tipo="contexto", motivo="m", **kw):
    return {"trilha": trilha, "ate": ate, "tipo": tipo, "motivo": motivo, **kw}


def dados_de(units, trilhas, alvos=None):
    alvos = alvos or {"a": ALVO_A, "b": ALVO_B}
    return {"alvos": copy.deepcopy(alvos), "unidades": {u["id"]: {**u, "_arquivo": "t"} for u in units},
            "trilhas": {k: list(v) for k, v in trilhas.items()}, "erros": []}


def mundo():
    """B: b1 b2 b3.  A: a1, a2 (needs B up to b2), a3."""
    return dados_de(
        [unit("b1", titulo="B um"), unit("b2", titulo="B dois"), unit("b3", titulo="B três"),
         unit("a1", titulo="A um"), unit("a2", titulo="A dois", precisa=[pre("b", "b2", "gatilho")]),
         unit("a3", titulo="A três")],
        {"a": ["a1", "a2", "a3"], "b": ["b1", "b2", "b3"]})


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)


def make_cbz(root, rel, info=None):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("001.jpg", b"x")
        if info:
            body = "".join(f"<{k}>{v}</{k}>" for k, v in info.items())
            zf.writestr("ComicInfo.xml", f"<ComicInfo>{body}</ComicInfo>")
    return path


# ---------------------------------------------------------------- graph model
def test_expandir_numeros():
    assert g.expandir_numeros("635-637, 645") == ["635", "636", "637", "645"]
    assert g.expandir_numeros("007") == ["7"]
    assert g.expandir_numeros("0.5") == ["0.5"]
    for bad in ("a", "5-3", "1-2000", "0.5-3", ""):
        with pytest.raises(ValueError):
            g.expandir_numeros(bad)


def test_validar_ok_e_erros():
    assert g.validar(mundo())[0] == []
    def com(**mud):
        d = mundo()
        d["unidades"]["a1"].update(mud)
        return d
    casos = {
        "sem fonte": com(fonte=""), "status ruim": com(status="talvez"), "data ruim": com(data="87"),
        "ref ruim": com(refs=[{"serie": "S"}]),
        "precisa sem motivo": com(precisa=[pre("b", "b1", motivo="")]),
        "precisa tipo ruim": com(precisa=[pre("b", "b1", tipo="x")]),
        "precisa trilha inexistente": com(precisa=[pre("zzz", "b1")]),
        "precisa ate fora da trilha": com(precisa=[pre("b", "a3")]),
        "precisa campo extra": com(precisa=[{**pre("b", "b1"), "x": 1}]),
        "alternativa sem refs": com(alternativas=[{"rotulo": "x"}]),
    }
    for nome, d in casos.items():
        assert g.validar(d)[0], nome
    d = mundo()
    d["trilhas"]["a"].append("a1")
    assert any("repetida" in e for e in g.validar(d)[0])
    d = mundo()
    d["trilhas"]["a"].append("fantasma")
    assert any("não existe" in e for e in g.validar(d)[0])
    d = mundo()
    d["alvos"]["e"] = {"id": "e", "tipo": "evento", "nome": "Evento"}
    d["trilhas"]["e"] = []
    assert any("escopo" in e for e in g.validar(d)[0])


def test_validar_avisos():
    d = mundo()
    d["unidades"]["solta"] = {**unit("solta"), "_arquivo": "t"}
    d["unidades"]["a1"]["status"] = "aprovado"
    d["unidades"]["a1"]["fonte"] = "conhecimento geral — verificar"
    _, avisos = g.validar(d)
    assert any("solta" in a and "nenhuma trilha" in a for a in avisos)
    assert any("trilha 'b'" in a and "completa" in a for a in avisos)
    assert any("a1" in a and "conhecimento geral" in a for a in avisos)
    d["alvos"]["b"]["completa"] = True
    assert not any("trilha 'b'" in a for a in g.validar(d)[1])


def test_expandir_checkpoint_traz_prefixo_da_outra_trilha():
    d = mundo()
    ids = [x["id"] for x in g.expandir(d, "a")]
    assert ids == ["a1", "b1", "b2", "a2", "a3"]  # b3 is NOT needed: only the prefix up to the checkpoint
    linhas = {x["id"]: x for x in g.expandir(d, "a")}
    assert linhas["b1"]["proprio"] is False and linhas["b1"]["raiz"] == "a2" and linhas["b1"]["via"]["ate"] == "b2"
    assert linhas["a1"]["proprio"] is True and linhas["a1"]["via"] is None
    assert [x["id"] for x in g.expandir(d, "a", completa=False)] == ["a1", "a2", "a3"]
    assert [x["id"] for x in g.expandir(d, "a", ate="a2")] == ["a1", "b1", "b2", "a2"]


def test_expandir_transitivo_dedup_e_opcional():
    d = dados_de(
        [unit("c1"), unit("c2"), unit("b1", precisa=[pre("c", "c1")]), unit("b2"),
         unit("a1", precisa=[pre("b", "b2"), pre("c", "c2", opcional=True)]), unit("a2", precisa=[pre("c", "c1")])],
        {"a": ["a1", "a2"], "b": ["b1", "b2"], "c": ["c1", "c2"]},
        {"a": ALVO_A, "b": ALVO_B, "c": {**ALVO_B, "id": "c", "nome": "Alvo C", "aliases": []}})
    assert [x["id"] for x in g.expandir(d, "a")] == ["c1", "b1", "b2", "a1", "a2"]  # c1 once, c2 optional skipped
    assert [x["id"] for x in g.expandir(d, "a", opcional=True)] == ["c1", "b1", "b2", "c2", "a1", "a2"]
    assert [x["id"] for x in g.expandir_unidade(d, "b2")] == ["c1", "b1", "b2"]


def test_expandir_detecta_ciclo():
    d = dados_de([unit("a1", precisa=[pre("b", "b1")]), unit("b1", precisa=[pre("a", "a1")])],
                 {"a": ["a1"], "b": ["b1"]})
    with pytest.raises(ValueError, match="ciclo"):
        g.expandir(d, "a")
    assert any("ciclo" in e for e in g.validar(d)[0])


def test_inserir_na_trilha():
    seq = ["x", "y"]
    assert g.inserir_na_trilha(seq, "n", depois_de="x") == ["x", "n", "y"]
    assert g.inserir_na_trilha(seq, "n", antes_de="x") == ["n", "x", "y"]
    assert g.inserir_na_trilha(seq, "n", inicio=True) == ["n", "x", "y"]
    assert g.inserir_na_trilha(seq, "n") == ["x", "y", "n"] and seq == ["x", "y"]
    for kw in ({"depois_de": "?"}, {"antes_de": "?"}):
        with pytest.raises(ValueError):
            g.inserir_na_trilha(seq, "n", **kw)
    with pytest.raises(ValueError):
        g.inserir_na_trilha(seq, "x")


def test_resolver_alvo_por_apelido():
    d = mundo()
    d["alvos"]["a"]["aliases"] = ["Lanterna Verde"]
    assert g.resolver_alvo(d, "lanterna  VERDE") == "a" and g.resolver_alvo(d, "nada") is None


# ---------------------------------------------------------------- disk matching
@pytest.fixture
def lib(tmp_path):
    root = str(tmp_path / "DC Comics")
    make_cbz(root, "Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz",
             {"Series": "Batman", "Volume": "1940", "Number": "635", "Characters": "Bruce Wayne, Jason Todd"})
    make_cbz(root, "Batman/Bruce Wayne/Batman (1940-2011)/Batman Annual #25.cbz",
             {"Series": "Batman", "Volume": "1940", "Number": "25", "Format": "Annual"})
    make_cbz(root, "Batman/Bruce Wayne/_oneshots/Batman - Ano Um (2005).cbz", {"Series": "Batman - Ano Um", "Year": "2005"})
    make_cbz(root, "Arqueiro Verde/Arqueiro Verde (1988-1998)/Arqueiro Verde #114.cbz")  # no ComicInfo: names only
    make_cbz(root, "_oneshots/The Final Night #002.cbz")  # numbered one-shot, series only in the file name
    return root


def test_indexar_e_casar(lib):
    idx = disco.indexar(lib)
    assert idx.casar({"tipo": "issue", "serie": "Batman", "volume": "1940", "numero": "635", "anual": False})
    assert not idx.casar({"tipo": "issue", "serie": "Batman", "volume": "2025", "numero": "635", "anual": False})
    assert idx.casar({"tipo": "issue", "serie": "Batman", "volume": None, "numero": "25", "anual": True})
    assert not idx.casar({"tipo": "issue", "serie": "Batman", "volume": None, "numero": "25", "anual": False})
    assert idx.casar({"tipo": "obra", "obra": "batman ano um", "ano": 2005})
    assert not idx.casar({"tipo": "obra", "obra": "Batman - Ano Um", "ano": 1987})
    assert idx.casar({"tipo": "issue", "serie": "Arqueiro Verde", "volume": "1988", "numero": "114", "anual": False})
    assert idx.casar({"tipo": "issue", "serie": "The Final Night", "volume": None, "numero": "2", "anual": False})


def test_resolver_unidade_estados(lib):
    idx = disco.indexar(lib)
    u = unit("x", refs=[{"serie": "Batman", "volume": "1940", "numeros": "635-636"}])
    r = disco.resolver_unidade(u, idx)
    assert r["estado"] == "parcial" and r["faltam"] == ["Batman (1940) #636"]
    assert disco.resolver_unidade(unit("y", refs=[{"serie": "Batman", "numeros": "635"}]), idx)["estado"] == "tem"
    assert disco.resolver_unidade(unit("z", refs=[{"serie": "Nada", "numeros": "1"}]), idx)["estado"] == "falta"


# ---------------------------------------------------------------- alternative editions
def test_edicoes_alternativas(lib):
    idx = disco.indexar(lib)
    u = unit("x", refs=[{"obra": "Livro que não existe"}],
             alternativas=[{"rotulo": "issues soltas", "refs": [{"serie": "Batman", "volume": "1940", "numeros": "635"}]}])
    r = disco.resolver_unidade(u, idx)
    assert r["estado"] == "tem" and r["edicao"] == "issues soltas" and r["faltam"] == []
    parcial = unit("y", refs=[{"obra": "Livro que não existe"}],
                   alternativas=[{"rotulo": "alt", "refs": [{"serie": "Batman", "numeros": "635-636"}]}])
    r = disco.resolver_unidade(parcial, idx)
    assert r["estado"] == "parcial" and r["edicao"] == "alt"  # most items on disk wins when none is complete
    principal = unit("z", refs=[{"serie": "Batman", "numeros": "635"}], alternativas=[
        {"rotulo": "alt", "refs": [{"serie": "Batman", "numeros": "635"}]}])
    assert disco.resolver_unidade(principal, idx)["edicao"] == "principal"


# ---------------------------------------------------------------- views
def consulta_mundo(lib, completa=True):
    d = mundo()
    d["unidades"]["b1"]["refs"] = [{"serie": "Batman", "volume": "1940", "numeros": "635"}]
    d["unidades"]["b2"]["refs"] = [{"serie": "Batman", "numeros": "700"}]
    d["unidades"]["a2"]["motivo"] = "SEGREDO DO ENREDO"
    idx = disco.indexar(lib)
    res = lambda u: disco.resolver_unidade(u, idx)  # noqa: E731
    return d, res, g.montar_consulta(d, "a", res, completa=completa)


def test_saidas_sem_spoiler_e_agrupadas(lib, tmp_path):
    d, res, c = consulta_mundo(lib)
    assert c["resumo"]["externas"] == 2 and c["resumo"]["total"] == 5
    txt = out.render_texto(c)
    assert "↪ antes de «A dois»" in txt and "[Alvo B] B um" in txt and "gatilho da história" in txt
    assert "SEGREDO" not in txt and "SEGREDO" in out.render_texto(c, motivos=True)
    assert "SEGREDO" not in out.render_checklist_md(c)
    baixar = out.render_baixar(c)
    assert "B dois" in baixar and "B um" not in baixar
    md = out.render_checklist_md(c)
    assert "[x] **B um**" in md and "exigido por: Alvo B até «B dois» — gatilho da história" in md
    solo = g.montar_consulta(d, "a", res, completa=False)
    assert solo["resumo"]["total"] == 3 and "↪" not in out.render_texto(solo)
    assert g.montar_consulta(d, "a", res, desde="a2")["linhas"][0]["id"] == "a2"
    with pytest.raises(ValueError):
        g.montar_consulta(d, "a", res, desde="zzz")


def test_cbl_sem_livro_repetido(lib):
    d, res, c = consulta_mundo(lib)
    d["unidades"]["a1"]["refs"] = [{"serie": "Batman", "volume": "1940", "numeros": "635"}]  # same book as b1
    c = g.montar_consulta(d, "a", res)
    cbl = out.render_cbl(c)
    assert cbl.count('Number="635"') == 1 and "<n>Ordem · Alvo A</n>" in cbl


def test_html_e_gerar_tudo(lib, tmp_path):
    d, res, c = consulta_mundo(lib)
    solo = g.montar_consulta(d, "a", res, completa=False)
    cb = g.montar_consulta(d, "b", res)
    cbs = g.montar_consulta(d, "b", res, completa=False)
    escritos = out.gerar_tudo([(c, solo), (cb, cbs)], str(tmp_path / "saida"))
    assert {"a.md", "a.cbl", "b.md", "b.cbl", "index.html"} <= set(escritos)
    html = (tmp_path / "saida" / "index.html").read_text(encoding="utf-8")
    assert "Alvo A" in html and "B dois" in html and "/*DADOS*/" not in html and "</script><" not in html.split("<script>")[1][:-20]
    payload = out.payload_html([(c, solo)])
    assert payload["alvos"][0]["rc"]["externas"] == 2 and payload["alvos"][0]["rs"]["externas"] == 0
    assert payload["tipos"]["gatilho"] == "gatilho da história"


# ---------------------------------------------------------------- Komga
class FakeKomga:
    def __init__(self, livros, listas=None):
        self.livros, self.listas, self.escritas = livros, listas or [], []

    def __call__(self, metodo, url, corpo):
        if "/api/v1/books" in url:
            pg = int(url.split("page=")[1].split("&")[0])
            return {"content": self.livros[pg * 2:(pg + 1) * 2], "last": (pg + 1) * 2 >= len(self.livros)}
        if metodo == "GET" and "/api/v1/readlists" in url:
            return {"content": self.listas}
        self.escritas.append((metodo, url, json.loads(corpo)))
        return {}


def test_komga_sync_duas_listas(lib):
    d, res, c = consulta_mundo(lib)
    solo = g.montar_consulta(d, "a", res, completa=False)
    c["linhas"][0]["itens"] = [{"rel": "A/a1.cbz"}]
    c["linhas"][1]["itens"] = [{"rel": "B/b1.cbz"}]
    solo["linhas"][0]["itens"] = [{"rel": "A/a1.cbz"}]
    livros = [{"id": "ID-A1", "url": "/mnt/x/DC Comics/A/a1.cbz"}, {"id": "ID-B1", "url": "/mnt/x/DC Comics/B/b1.cbz"}]
    fake = FakeKomga(livros)
    cli_ = kg.Cliente("http://k", "key", fake)
    mapa = kg.mapear_livros(cli_, "lib", "DC Comics")
    rel = kg.sincronizar(cli_, [(c, solo)], mapa)
    assert [r.split(":")[0].split()[0] for r in rel] == ["CRIAR", "CRIAR"] and not fake.escritas
    kg.sincronizar(cli_, [(c, solo)], mapa, aplicar=True)
    corpos = {e[2]["name"]: e[2] for e in fake.escritas}
    assert corpos["Ordem · Alvo A"]["bookIds"] == ["ID-A1", "ID-B1"]  # prerequisites expanded in place
    assert corpos["Ordem · Alvo A — só a trilha"]["bookIds"] == ["ID-A1"]
    resumo = corpos["Ordem · Alvo A"]["summary"]
    assert "Ordem · Alvo B até «B dois»" in resumo and "gatilho" in resumo and "SEGREDO" not in resumo
    assert "NÃO inclui" in corpos["Ordem · Alvo A — só a trilha"]["summary"]
    solo_corpo = corpos["Ordem · Alvo A — só a trilha"]
    fake.listas = [{"id": "L1", "name": "Ordem · Alvo A", "bookIds": ["ID-A1", "ID-B1"], "ordered": True,
                    "summary": resumo},
                   {"id": "L2", "name": "Ordem · Alvo A — só a trilha", "bookIds": ["ID-A1"], "ordered": True,
                    "summary": solo_corpo["summary"]}]
    fake.escritas.clear()
    assert [r[:5] for r in kg.sincronizar(cli_, [(c, solo)], mapa, aplicar=True)] == ["IGUAL", "IGUAL"]
    assert not fake.escritas
    fake.listas[0]["bookIds"] = ["Z"]
    kg.sincronizar(cli_, [(c, solo)], mapa, aplicar=True)
    assert [e[0] for e in fake.escritas] == ["PATCH"] and fake.escritas[0][1].endswith("/L1")


def test_komga_sem_externas_uma_lista_so(lib):
    d, res, _ = consulta_mundo(lib)
    c = g.montar_consulta(d, "b", res)
    c["linhas"][0]["itens"] = [{"rel": "B/b1.cbz"}]
    fake = FakeKomga([{"id": "ID-B1", "url": "/mnt/x/DC Comics/B/b1.cbz"}])
    cli_ = kg.Cliente("http://k", "key", fake)
    rel = kg.sincronizar(cli_, [(c, c)], kg.mapear_livros(cli_, "lib", "DC Comics"))
    assert len(rel) == 1


# ---------------------------------------------------------------- CLI
@pytest.fixture
def ordem_dir(tmp_path):
    base = str(tmp_path / "ordem")
    write_json(os.path.join(base, "alvos.json"), {"alvos": [ALVO_A, ALVO_B]})
    write_json(os.path.join(base, "unidades", "t.json"), {"unidades": [
        {k: v for k, v in unit(u, refs=[{"serie": "Batman", "volume": "1940", "numeros": n}]).items()} for u, n in
        (("b1", "635"), ("a1", "700"))]})
    write_json(os.path.join(base, "trilhas", "a.json"), {"sequencia": ["a1"]})
    write_json(os.path.join(base, "trilhas", "b.json"), {"sequencia": ["b1"]})
    return base


def run(argv, capsys):
    import sys
    old = sys.argv
    sys.argv = ["ordem.py", *argv]
    try:
        with pytest.raises(SystemExit) as exc:
            cli.main()
    finally:
        sys.argv = old
    cap = capsys.readouterr()
    return exc.value.code, cap.out, cap.err


def proposta(tmp_path, **corpo):
    p = tmp_path / "prop.json"
    p.write_text(json.dumps({"destino": "novo", **corpo}), encoding="utf-8")
    return str(p)


def ler(ordem_dir, *partes):
    return json.load(open(os.path.join(ordem_dir, *partes), encoding="utf-8"))


def test_cli_aplicar_insere_na_trilha_e_aprova(ordem_dir, tmp_path, capsys):
    nova = unit("a0", titulo="Antes de tudo")
    prop = proposta(tmp_path, unidades=[nova], inserir=[{"trilha": "a", "unidade": "a0", "inicio": True}])
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", prop, "--dry-run"], capsys)
    assert code == 0 and not os.path.exists(os.path.join(ordem_dir, "unidades", "novo.json"))
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", prop], capsys)
    assert code == 0 and ler(ordem_dir, "trilhas", "a.json")["sequencia"] == ["a0", "a1"]
    assert ler(ordem_dir, "unidades", "novo.json")["unidades"][0]["status"] == "proposto"
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", prop], capsys)  # idempotent
    assert code == 0 and ler(ordem_dir, "trilhas", "a.json")["sequencia"] == ["a0", "a1"]
    code, _, err = run(["--ordem-dir", ordem_dir, "aprovar", "a0"], capsys)
    assert code == 0 and ler(ordem_dir, "unidades", "novo.json")["unidades"][0]["status"] == "aprovado"


def test_cli_aplicar_rejeita_sem_gravar(ordem_dir, tmp_path, capsys):
    ruins = [
        {"unidades": [unit("x")]},  # new unit without "inserir"
        {"unidades": [unit("x")], "inserir": [{"trilha": "zzz", "unidade": "x"}]},
        {"unidades": [unit("x")], "inserir": [{"trilha": "a", "unidade": "x", "depois_de": "nao"}]},
        {"unidades": [unit("a1", titulo="outra coisa")], "inserir": []},
        {"unidades": [unit("x", precisa=[pre("b", "a1")])], "inserir": [{"trilha": "a", "unidade": "x"}]},
        {"unidades": [unit("x", precisa=[pre("b", "y")]), unit("y", precisa=[pre("a", "x")])],
         "inserir": [{"trilha": "a", "unidade": "x"}, {"trilha": "b", "unidade": "y", "inicio": True}]},
    ]
    for ruim in ruins:
        code, _, err = run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, **ruim)], capsys)
        assert code == 1 and "Nada foi gravado" in err, ruim
    assert not os.path.exists(os.path.join(ordem_dir, "unidades", "novo.json"))
    assert ler(ordem_dir, "trilhas", "a.json")["sequencia"] == ["a1"]


def test_cli_aplicar_edicoes_add_precisa(ordem_dir, tmp_path, capsys):
    prop = proposta(tmp_path, unidades=[], edicoes=[{"id": "a1", "add_precisa": [pre("b", "b1", "tie-in")]}])
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", prop], capsys)
    assert code == 0 and "1 editada(s)" in so
    assert ler(ordem_dir, "unidades", "t.json")["unidades"][1]["precisa"][0]["tipo"] == "tie-in"
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", prop], capsys)  # idempotent
    assert code == 0 and "0 editada(s)" in so
    bad = proposta(tmp_path, unidades=[], edicoes=[{"id": "a1", "titulo": "x"}, {"id": "nada"}])
    code, _, err = run(["--ordem-dir", ordem_dir, "aplicar", bad], capsys)
    assert code == 1 and "não permitidos" in err and "não existe" in err


def test_cli_aprovar_exige_fonte_verificavel(ordem_dir, tmp_path, capsys):
    fraca = unit("f", fonte="conhecimento geral — verificar")
    run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, unidades=[fraca], inserir=[{"trilha": "a", "unidade": "f"}])], capsys)
    code, _, err = run(["--ordem-dir", ordem_dir, "aprovar", "f"], capsys)
    assert code == 1 and "fonte" in err
    code, *_ = run(["--ordem-dir", ordem_dir, "aprovar", "f", "--forcar"], capsys)
    assert code == 0


def test_cli_comecar_ate_novos(ordem_dir, lib, capsys):
    base = ["--ordem-dir", ordem_dir, "--lib", lib]
    run([*base, "aplicar", proposta(__import__("pathlib").Path(ordem_dir).parent, unidades=[], edicoes=[
        {"id": "a1", "add_precisa": [pre("b", "b1")]}])], capsys)
    code, so, _ = run([*base, "comecar", "alvo a"], capsys)
    assert code == 0 and "Para começar: Alvo A" in so and "↪ antes de" in so
    code, so, _ = run([*base, "comecar", "alvo a", "--solo"], capsys)
    assert "↪" not in so
    code, so, _ = run([*base, "ate", "a1"], capsys)
    assert code == 0 and "[Alvo B]" in so
    code, *_ = run([*base, "ate", "nada"], capsys)
    assert code == 1
    code, *_ = run([*base, "comecar", "inexistente"], capsys)
    assert code == 1
    cbz = os.path.join(lib, "Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz")
    code, so, _ = run([*base, "novos", cbz, "--json"], capsys)
    r = json.loads(so)[0]
    assert {"alvo": "a", "motivo": "personagem Jason Todd"} in r["sugestoes"] and r["ja_em_unidades"] == ["b1"]
    assert {"alvo": "b", "motivo": "personagem Bruce Wayne"} in r["sugestoes"]
    assert r["vizinhos"][0] == {"unidade": "b1", "trilhas": ["b"]}


def test_cli_completa_lacunas_cobertura(ordem_dir, lib, capsys):
    base = ["--ordem-dir", ordem_dir, "--lib", lib]
    code, so, _ = run([*base, "lacunas"], capsys)
    assert code == 0 and "[INCOMPLETA] b" in so
    code, *_ = run([*base, "completa", "b"], capsys)
    assert code == 0 and ler(ordem_dir, "alvos.json")["alvos"][1]["completa"] is True
    code, so, _ = run([*base, "lacunas"], capsys)
    assert "[INCOMPLETA] b" not in so
    code, *_ = run([*base, "completa", "b", "--desmarcar"], capsys)
    assert "completa" not in ler(ordem_dir, "alvos.json")["alvos"][1]
    # Batman #635 (Jason Todd in Characters) is covered by b1 -> nothing outside any unit for Alvo A
    code, so, _ = run([*base, "cobertura", "alvo a"], capsys)
    assert code == 0 and "0 livro(s)" in so
    make_cbz(lib, "Batman/Bruce Wayne/Batman (1940-2011)/Batman #636.cbz",
             {"Series": "Batman", "Volume": "1940", "Number": "636", "Characters": "Jason Todd"})
    code, so, _ = run([*base, "cobertura", "alvo a"], capsys)
    assert "1 livro(s)" in so and "Batman (1940-2011)" in so
