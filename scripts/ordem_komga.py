"""ordem_komga.py — Publish reading orders as Komga read lists through the REST API.

Why the API and not ComicInfo: inserting in the middle of a ComicInfo-numbered list would
mean rewriting every CBZ after it. API lists live outside the files, so an insertion is just
a new order of book ids.

Lists are named "Ordem · <target>" so they never collide with the lists Komga builds from
<StoryArc> (small events keep following docs/comicinfo.md). Dry-run unless apply=True.

Endpoints used (confirm in your Komga's /swagger-ui.html if a call is rejected):
  GET   /api/v1/books?library_id=&page=&size=      -> book.url (absolute path) -> book id
  GET   /api/v1/readlists?search=&unpaged=true     -> existing lists
  POST  /api/v1/readlists   {name, summary, ordered, bookIds}
  PATCH /api/v1/readlists/{id}   {summary, ordered, bookIds}
"""

import json
import os
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

PREFIXO = "Ordem · "
RESUMO = "Gerado por ordem.py (dc-comics-ai). Não edite à mão: a ordem vive em ordem/ no repositório."
PAGE_SIZE = 500


class KomgaErro(RuntimeError):
    pass


class Cliente:
    """Tiny JSON client. `abrir` is injectable so tests never touch the network."""

    def __init__(self, base: str, chave: str, abrir=None):
        self.base = base.rstrip("/")
        self.chave = chave
        self._abrir = abrir or self._http

    def _http(self, metodo: str, url: str, corpo: bytes | None):
        req = urllib.request.Request(url, data=corpo, method=metodo)
        req.add_header("X-API-Key", self.chave)
        req.add_header("Accept", "application/json")
        if corpo is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                dados = resp.read()
                return json.loads(dados) if dados else {}
        except urllib.error.HTTPError as exc:
            raise KomgaErro(f"HTTP {exc.code} em {metodo} {url}: {exc.read()[:200]!r}") from exc
        except urllib.error.URLError as exc:
            raise KomgaErro(f"não foi possível conectar ao Komga: {exc.reason}") from exc

    def req(self, metodo: str, caminho: str, params: dict | None = None, corpo: dict | None = None):
        url = f"{self.base}{caminho}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        return self._abrir(metodo, url, json.dumps(corpo).encode("utf-8") if corpo is not None else None)


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto.replace("\\", "/"))


def mapear_livros(cliente: Cliente, library_id: str, nome_biblioteca: str) -> dict:
    """{path relative to the library folder: book id}, built from the books' absolute `url`."""
    marcador = f"/{_nfc(nome_biblioteca)}/"
    mapa, pagina = {}, 0
    while True:
        res = cliente.req("GET", "/api/v1/books", {"library_id": library_id, "page": pagina, "size": PAGE_SIZE})
        for livro in res.get("content", []):
            url = _nfc(livro.get("url", ""))
            i = url.find(marcador)
            if i >= 0:
                mapa[url[i + len(marcador):]] = livro["id"]
        if res.get("last", True):
            return mapa
        pagina += 1


def ids_da_consulta(consulta: dict, mapa: dict) -> tuple:
    """(ordered book ids found in Komga, [rel paths Komga doesn't know yet])."""
    ids, ausentes, vistos = [], [], set()
    for ln in consulta["linhas"]:
        for it in ln["itens"]:
            rel = it.get("rel")
            if not rel:
                continue
            bid = mapa.get(_nfc(rel))
            if bid is None:
                ausentes.append(rel)
            elif bid not in vistos:
                vistos.add(bid)
                ids.append(bid)
    return ids, ausentes


def _lista_existente(cliente: Cliente, nome: str):
    res = cliente.req("GET", "/api/v1/readlists", {"search": nome, "unpaged": "true"})
    for lista in res.get("content", []):
        if lista.get("name") == nome:
            return lista
    return None


SUFIXO_SOLO = " — só a trilha"


def resumo_lista(consulta: dict, solo: bool) -> str:
    """Spoiler-free summary: where the prerequisites live (no plot, only titles and relation kinds)."""
    linhas = [RESUMO]
    pres = {}
    for ln in consulta["linhas"]:
        if ln["via"]:
            pres[(ln["via"]["trilha_id"], ln["via"]["ate_id"])] = ln["via"]
    if pres:
        cab = "Pré-requisitos em outras ordens (já expandidos nesta lista):" if not solo else \
            "Esta lista NÃO inclui os pré-requisitos de outras ordens. Leia antes:"
        linhas.append(cab)
        for via in pres.values():
            linhas.append(f"- {PREFIXO}{via['trilha_nome']} até «{via['ate_titulo']}» ({via['rotulo']})")
    return "\n".join(linhas)


def listas_do_alvo(completa: dict, solo: dict) -> list:
    """[(list name, consulta, summary)] — 'Ordem · X' expanded (prerequisites inline) and 'Ordem · X — só a trilha'."""
    nome = PREFIXO + completa["alvo"]["nome"]
    out = [(nome, completa, resumo_lista(completa, solo=False))]
    if completa["resumo"]["externas"]:
        out.append((nome + SUFIXO_SOLO, solo, resumo_lista(completa, solo=True)))
    return out


def sincronizar(cliente: Cliente, itens: list, mapa: dict, aplicar: bool = False) -> list:
    """One action line per list: criar | atualizar | igual (+ counts). Writes only with aplicar.
    `itens` = [(consulta completa, consulta só da trilha)] per target."""
    relatorio = []
    for completa, solo in itens:
        for nome, c, resumo in listas_do_alvo(completa, solo):
            ids, ausentes = ids_da_consulta(c, mapa)
            nota = f"{len(ids)} livros" + (f", {len(ausentes)} no disco mas ainda fora do Komga (rode o scan)" if ausentes else "")
            if not ids:
                relatorio.append(f"PULAR     {nome}: nenhum livro da ordem está no Komga")
                continue
            atual = _lista_existente(cliente, nome)
            corpo = {"summary": resumo, "ordered": True, "bookIds": ids}
            if atual is None:
                acao = "criar"
                if aplicar:
                    cliente.req("POST", "/api/v1/readlists", corpo={"name": nome, **corpo})
            elif atual.get("bookIds") == ids and atual.get("ordered", True) and atual.get("summary") == resumo:
                acao = "igual"
            else:
                acao = "atualizar"
                if aplicar:
                    cliente.req("PATCH", f"/api/v1/readlists/{atual['id']}", corpo=corpo)
            marca = "" if aplicar or acao == "igual" else " (dry-run)"
            relatorio.append(f"{acao.upper():<9} {nome}: {nota}{marca}")
    return relatorio


def cliente_da_config(abrir=None) -> tuple:
    """(Cliente, library_id, library folder name) from config.py; raises KomgaErro if unset."""
    import config
    if not (config.KOMGA_BASE_URL and config.KOMGA_API_KEY and config.KOMGA_LIBRARY_ID):
        raise KomgaErro("KOMGA_BASE_URL / KOMGA_API_KEY / KOMGA_LIBRARY_ID não configurados em config.py")
    nome = os.path.basename(os.path.normpath(config.LIBRARY_DIR))
    return Cliente(config.KOMGA_BASE_URL, config.KOMGA_API_KEY, abrir), config.KOMGA_LIBRARY_ID, nome
