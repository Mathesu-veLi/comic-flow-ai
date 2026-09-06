"""Tests for the reading-order graph (model, disk matching, views, Komga sync, CLI)."""

import copy
import io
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


def unit(uid, titulo=None, refs=None, alvos=("a",), requer=(), recomenda=(), data="", motivo="", status="proposto"):
    return {"id": uid, "titulo": titulo or uid, "refs": refs or [{"serie": "S", "numeros": "1"}],
            "alvos": list(alvos), "requer": list(requer), "recomenda": list(recomenda), "data": data,
            "motivo": motivo, "fonte": FONTE, "status": status}


def dados_de(units, alvos=None):
    alvos = alvos or {"a": {"id": "a", "tipo": "personagem", "nome": "Alvo A", "personagens": ["Alvo A"]}}
    return {"alvos": copy.deepcopy(alvos), "unidades": {u["id"]: {**u, "_arquivo": "t"} for u in units}, "erros": []}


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


def test_validar_ok_and_errors():
    ok = dados_de([unit("x"), unit("y", requer=["x"], motivo="porque")])
    assert g.validar(ok) == ([], [])
    cases = {
        "sem motivo": unit("y", requer=["x"]),
        "requer inexistente": unit("y", requer=["zzz"], motivo="m"),
        "alvo inexistente": unit("y", alvos=["nope"]),
        "ref ruim": unit("y", refs=[{"serie": "S"}]),
        "sem fonte": {**unit("y"), "fonte": ""},
        "status ruim": unit("y", status="talvez"),
        "data ruim": unit("y", data="87"),
        "id ruim": unit("Y Z"),
        "ambos": unit("y", requer=["x"], recomenda=["x"], motivo="m"),
    }
    for nome, bad in cases.items():
        erros, _ = g.validar(dados_de([unit("x"), bad]))
        assert erros, nome


def test_validar_ciclo_e_evento_pequeno():
    ciclo = dados_de([unit("x", requer=["y"], motivo="m"), unit("y", requer=["x"], motivo="m")])
    assert any("ciclo" in e for e in g.validar(ciclo)[0])
    alvos = {"e": {"id": "e", "tipo": "evento", "nome": "Evento"}}
    erros, _ = g.validar(dados_de([unit("x", alvos=["e"])], alvos))
    assert any("escopo" in e for e in erros)


def test_fecho_ordem_e_bloqueadores():
    d = dados_de([
        unit("raiz", alvos=(), data="1990"),
        unit("meio", alvos=(), requer=["raiz"], motivo="m", data="1995"),
        unit("fim", requer=["meio"], motivo="m", data="2000"),
        unit("solta", alvos=(), data="1980"),
        unit("extra", alvos=(), recomenda=["solta"], data="1999"),
    ])
    assert g.fecho(d, "a") == {"fim": 0, "meio": 1, "raiz": 2}
    assert g.fecho(d, "a", profundidade=1) == {"fim": 0, "meio": 1}
    assert g.ordenar(d, ["fim", "meio", "raiz"]) == ["raiz", "meio", "fim"]
    fake = lambda u: {"estado": "falta" if u["id"] != "raiz" else "tem", "faltam": ["x"], "itens": []}  # noqa: E731
    c = g.montar_consulta(d, "a", fake)
    assert [ln["id"] for ln in c["linhas"]] == ["raiz", "meio", "fim"]
    assert c["bloqueadores"] == ["meio"] and c["resumo"]["falta"] == 2
    assert [ln["papel"] for ln in c["linhas"]] == ["pré-requisito", "pré-requisito", "alvo"]


def test_ordenar_desempata_por_data_e_id():
    d = dados_de([unit("b", data="2000"), unit("a", data="2000"), unit("c", data="1999")])
    assert g.ordenar(d, ["a", "b", "c"]) == ["c", "a", "b"]


def test_resolver_alvo_por_apelido():
    d = dados_de([unit("x")])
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


# ---------------------------------------------------------------- views
def consulta_exemplo(lib):
    d = dados_de([unit("raiz", titulo="Raiz", refs=[{"serie": "Batman", "volume": "1940", "numeros": "635"}], data="1990"),
                  unit("fim", titulo="Fim", refs=[{"serie": "Batman", "numeros": "700"}], requer=["raiz"], motivo="m")])
    idx = disco.indexar(lib)
    res = lambda u: disco.resolver_unidade(u, idx)  # noqa: E731
    return d, res, g.montar_consulta(d, "a", res)


def test_saidas(lib, tmp_path):
    d, res, c = consulta_exemplo(lib)
    txt = out.render_texto(c)
    assert "TEM" in txt and "FALTA" in txt and "Primeiro a baixar: Fim" in txt
    assert "Batman #700" in out.render_baixar(c) and "Raiz" not in out.render_baixar(c)
    md = out.render_checklist_md(c)
    assert "1. [x] **Raiz**" in md and "2. [ ] **Fim**" in md
    assert "raiz --> fim" in out.render_mermaid(c)
    cbl = out.render_cbl(c)
    assert '<Book Series="Batman" Number="635" Volume="1940" />' in cbl and "<Name>Ordem · Alvo A</Name>" in cbl
    escritos = out.gerar_tudo(d, [c], res, str(tmp_path / "saida"))
    assert "a.md" in escritos and os.path.isfile(tmp_path / "saida" / "vault" / "fim.md")
    assert "[[raiz]]" in (tmp_path / "saida" / "vault" / "fim.md").read_text(encoding="utf-8")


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


def test_komga_sync(lib):
    d, res, c = consulta_exemplo(lib)
    c["linhas"][0]["itens"][0]["rel"] = "Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz"
    livros = [{"id": f"b{i}", "url": f"/mnt/x/DC Comics/pasta{i}/f.cbz"} for i in range(4)]
    livros.append({"id": "B", "url": "/mnt/x/DC Comics/Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz"})
    fake = FakeKomga(livros)
    cli_ = kg.Cliente("http://k", "key", fake)
    mapa = kg.mapear_livros(cli_, "lib", "DC Comics")
    assert mapa["Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz"] == "B"
    assert kg.sincronizar(cli_, [c], mapa)[0].startswith("CRIAR") and not fake.escritas
    assert kg.sincronizar(cli_, [c], mapa, aplicar=True) and fake.escritas[0][0] == "POST"
    assert fake.escritas[0][2]["name"] == "Ordem · Alvo A" and fake.escritas[0][2]["bookIds"] == ["B"]
    fake.listas = [{"id": "L1", "name": "Ordem · Alvo A", "bookIds": ["B"], "ordered": True}]
    assert kg.sincronizar(cli_, [c], mapa, aplicar=True)[0].startswith("IGUAL")
    fake.listas[0]["bookIds"] = ["Z"]
    kg.sincronizar(cli_, [c], mapa, aplicar=True)
    assert fake.escritas[-1][0] == "PATCH" and fake.escritas[-1][1].endswith("/L1")


# ---------------------------------------------------------------- CLI
@pytest.fixture
def ordem_dir(tmp_path):
    base = str(tmp_path / "ordem")
    write_json(os.path.join(base, "alvos.json"), {"alvos": [
        {"id": "a", "tipo": "personagem", "nome": "Alvo A", "personagens": ["Jason Todd"]}]})
    write_json(os.path.join(base, "unidades", "t.json"), {"unidades": [unit("raiz")]})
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


def proposta(tmp_path, units, destino="novo"):
    p = tmp_path / "prop.json"
    p.write_text(json.dumps({"destino": destino, "unidades": units}), encoding="utf-8")
    return str(p)


def test_cli_aplicar_e_aprovar(ordem_dir, tmp_path, capsys):
    novo = {**unit("filha", requer=["raiz"], motivo="m"), "status": "aprovado"}
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, [novo]), "--dry-run"], capsys)
    assert code == 0 and not os.path.exists(os.path.join(ordem_dir, "unidades", "novo.json"))
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, [novo])], capsys)
    saved = json.load(open(os.path.join(ordem_dir, "unidades", "novo.json"), encoding="utf-8"))
    assert code == 0 and saved["unidades"][0]["status"] == "proposto"  # status is forced to proposto
    code, *_ = run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, [novo])], capsys)
    assert code == 0  # identical re-apply is idempotent
    code, _, err = run(["--ordem-dir", ordem_dir, "aprovar", "filha"], capsys)
    saved = json.load(open(os.path.join(ordem_dir, "unidades", "novo.json"), encoding="utf-8"))
    assert code == 0 and saved["unidades"][0]["status"] == "aprovado"


def test_cli_aplicar_rejeita_sem_gravar(ordem_dir, tmp_path, capsys):
    dup = unit("raiz", titulo="outra coisa")
    ciclo = [unit("p", requer=["q"], motivo="m"), unit("q", requer=["p"], motivo="m")]
    for ruim in ([dup], ciclo, [unit("z", alvos=["nada"])]):
        code, _, err = run(["--ordem-dir", ordem_dir, "aplicar", proposta(tmp_path, ruim)], capsys)
        assert code == 1 and "Nada foi gravado" in err
    assert not os.path.exists(os.path.join(ordem_dir, "unidades", "novo.json"))


def test_cli_comecar_e_novos(ordem_dir, lib, capsys):
    code, so, _ = run(["--ordem-dir", ordem_dir, "--lib", lib, "comecar", "alvo a"], capsys)
    assert code == 0 and "Para começar: Alvo A" in so
    code, so, _ = run(["--ordem-dir", ordem_dir, "--lib", lib, "comecar", "inexistente"], capsys)
    assert code == 1
    cbz = os.path.join(lib, "Batman/Bruce Wayne/Batman (1940-2011)/Batman #635.cbz")
    code, so, _ = run(["--ordem-dir", ordem_dir, "--lib", lib, "novos", cbz, "--json"], capsys)
    r = json.loads(so)[0]
    assert r["sugestoes"] == [{"alvo": "a", "motivo": "personagem Jason Todd"}]


def test_cli_aplicar_edicoes(ordem_dir, tmp_path, capsys):
    novo = unit("antes", alvos=["a"])
    prop = tmp_path / "prop.json"
    edit = {"id": "raiz", "add_requer": ["antes"], "motivo": "antes vem primeiro"}
    prop.write_text(json.dumps({"destino": "novo", "unidades": [novo], "edicoes": [edit]}), encoding="utf-8")
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", str(prop)], capsys)
    assert code == 0 and "1 editada(s)" in so
    raiz = json.load(open(os.path.join(ordem_dir, "unidades", "t.json"), encoding="utf-8"))["unidades"][0]
    assert raiz["requer"] == ["antes"] and raiz["motivo"] == "antes vem primeiro"
    code, so, _ = run(["--ordem-dir", ordem_dir, "aplicar", str(prop)], capsys)  # idempotent
    assert code == 0 and "0 editada(s)" in so
    bad = {"destino": "novo", "unidades": [], "edicoes": [{"id": "raiz", "titulo": "x"}, {"id": "nada"}]}
    prop.write_text(json.dumps(bad), encoding="utf-8")
    code, _, err = run(["--ordem-dir", ordem_dir, "aplicar", str(prop)], capsys)
    assert code == 1 and "não permitidos" in err and "não existe" in err
