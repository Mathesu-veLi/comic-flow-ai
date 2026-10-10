# dc-comics-ai

Pipeline de automação para organizar e enriquecer uma biblioteca de quadrinhos DC Comics, convertendo arquivos brutos (CBR, CBZ, PDF) em CBZs padronizados com metadados `ComicInfo.xml`, prontos para o [Komga](https://komga.org/).

[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)
[![Komga](https://img.shields.io/badge/Komga-compat%C3%ADvel-6f42c1)](https://komga.org/)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue)](https://www.python.org/)
[![Agentes](https://img.shields.io/badge/agentes-OpenCode-111)](https://opencode.ai)

### O que ele faz

- 🗂️ **Organiza sozinho** — cada edição vai para `Núcleo/Personagem/Série (AAAA-)`, sem renomear à mão
- 🔎 **Pesquisa com agentes** — fandom, capa e código de barras viram um `ComicInfo.xml` completo em português
- ⬇️ **Baixa por link** — MediaFire, Mega, 4shared e TeraBox, com retomada e sem duplicar o que já existe
- 🧭 **Ordens de leitura** — trilhas por personagem/evento, com pré-requisitos entre trilhas e listas no Komga
- 🩺 **Auditorias** — lacunas, duplicatas, `series.json` e rescan automático no Komga

## Sumário

- [Como funciona](#como-funciona)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Instalação](#instalação)
- [Uso](#uso)
- [Ordens de leitura](#ordens-de-leitura)
- [Estrutura de pastas da biblioteca](#estrutura-de-pastas-da-biblioteca)
- [Metadados](#metadados)
- [Licença](#licença)

---

## Como funciona

1. **Você** joga arquivos brutos em `input/` — zip-lotes (`.zip` cujos membros são todos raws) são expandidos automaticamente para `input/<nome>/` e apagados após extração verificada
2. **O orquestrador** escaneia a fila e processa lotes de até 10 arquivos do mesmo grupo
3. Para cada lote, **scripts fazem o trabalho mecânico** e **subagentes só o que exige julgamento**:
   - `prepare_batch.sh` — pula o que já foi processado, extrai as capas, baixa e interpreta o wikitext do fandom (em paralelo), monta as montagens de capa/código de barras e gera um *brief* por arquivo
   - `@cover-reader` — **1 despacho por lote**, só visão: 2–3 `read`s nas montagens → `covers.json` → `write_sidecars.sh`
   - `@issue-researcher` — **1 por arquivo, 3 em paralelo**: pesquisa e preenche o artefato de pesquisa (`<slug>.json`) e valida
   - `convert_batch.sh` — valida o lote inteiro (bloqueia se houver erro) e converte em paralelo (2 jobs) com `ComicInfo.xml`
4. **O orquestrador** limpa o `input/`, audita pastas e `series.json` e dispara o rescan do **Komga**

```
orquestrador ─ prepare_batch.sh ─ series_info (cache) ─ @cover-reader ─┬─ @issue-researcher #1 ─┐
                                                                         ├─ @issue-researcher #2 ─┼─ convert_batch.sh ─ limpar_input ─ Komga
                                                                         └─ @issue-researcher #3 ─┘
```

---

## Estrutura do projeto

```
~/dc-comics-ai/
├── config.py                    ← configuração local (nunca commitar)
├── config.example.py            ← template de configuração
├── opencode.json                ← configuração do OpenCode (default_agent, agente build)
├── prompts/
│   └── build.txt                ← system prompt do agente build
├── scripts/
│   ├── cli/                     ← wrappers .sh usados pelos agentes (referência: scripts/cli/README.md)
│   ├── router.py                ← roteamento determinístico de destino
│   ├── research.py             ← gerenciamento de JSONs de pesquisa
│   ├── extract_cover.py          ← extração de capa (classificação via `read`)
│   ├── vision_check.py          ← detecta se o LLM aceita imagem (VISION_MODE)
│   ├── batch.py                  ← preparar / wikitext / sidecars / converter (em lote)
│   ├── download_queue.py                  ← fila retomável (fase derivada do disco) + histórico de tempos
│   ├── download.py                ← baixa HQs de um link para o input/ (módulos dl_*.py: fonte, MediaFire, Mega, 4shared, TeraBox)
│   ├── library.py            ← helpers somente-leitura sobre a biblioteca em disco
│   ├── audit_gaps.py       ← edições faltando, padding misto, nomes estranhos
│   ├── audit_duplicates.py    ← duplicatas por bytes, por nome e por capa
│   ├── reading_order.py                 ← ordens de leitura (CLI); módulos order_graph/disk/outputs/komga
│   ├── switch_model.py         ← troca o modelo dos agentes num lugar só
│   ├── cover_lookup.py          ← busca reversa por imagem
│   ├── process_cbz.py           ← pipeline de conversão
│   └── trigger_komga_scan.py    ← dispara rescan no Komga
├── order/                       ← ordens de leitura (dados locais, fora do git): alvos.json, trilhas/, unidades/
├── docs/
│   ├── comicinfo.md             ← referência de metadados ComicInfo.xml
│   ├── download.md              ← download por link: fontes, hosts, estado (para os agentes)
│   ├── folder-structure.md      ← regras de estrutura de pastas
│   ├── reading-order.md         ← ordens de leitura (personagens e grandes eventos)
│   └── research-workflow.md     ← protocolo de pesquisa do agente
├── tests/                       ← pytest (config falso; nunca toca a biblioteca real)
├── requirements.txt             ← dependências de execução
├── requirements-dev.txt         ← dependências dos testes
├── LICENSE                      ← MIT
└── .opencode/
    ├── agents/
    │   ├── orchestrator.md      ← primário: fila, lote, limpeza
    │   ├── cover-reader.md      ← subagente de visão (1 por lote)
    │   ├── issue-researcher.md  ← subagente de pesquisa (1 por arquivo)
    │   ├── order-planner.md     ← subagente de ordem de leitura (1 por série, opcional)
    │   └── commit.md            ← agente de commits (histórico atômico)
    └── skills/
        ├── comic-download/      ← diagnóstico de falhas do download.sh, sob demanda pelo orchestrator
        ├── cover-reading/       ← carregada sob demanda pelo cover-reader
        ├── issue-research/      ← carregada sob demanda pelo issue-researcher
        └── order-research/      ← carregada sob demanda pelo order-planner
```

```
/mnt/HDD/Document/comics/
├── DC Comics/                   ← biblioteca organizada
│   ├── Batman/
│   │   ├── Bruce Wayne/
│   │   └── Dick Grayson/
│   ├── _crossovers/             ← séries com co-protagonistas de núcleos diferentes
│   └── _oneshots/               ← eventos multi-personagem sem dono único
└── .data/
    ├── input/                   ← arquivos brutos chegam aqui
    ├── cache/
    │   ├── research/            ← JSONs de pesquisa (<slug>.json)
    │   └── covers/              ← capas extraídas (<slug>.jpg)
    └── logs/
```

---

## Instalação

### 1. Clonar e configurar

```bash
git clone <repo> ~/dc-comics-ai
cd ~/dc-comics-ai
cp config.example.py config.py
# Editar config.py com seus caminhos e chaves de API
```

### 2. Dependências Python

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Dependências de sistema (CachyOS / Arch):
```bash
sudo pacman -S unrar poppler hunspell-pt-br   # CBR, PDF e dicionário pt_BR (accents.sh)
sudo pacman -S megatools aria2 # só para baixar por link: Mega (megadl) e TeraBox (aria2c)
```

O `curl_cffi` (MediaFire/4shared/TeraBox) vem no `requirements.txt`. Para links do **TeraBox**, preencha `TERABOX_NDUS` no `config.py` com o cookie `ndus` de uma conta logada (DevTools → Application → Cookies); a variável de ambiente `NDUS` serve de alternativa. Nunca commite esse valor.

O agente cria e ativa o venv automaticamente na primeira execução (`./scripts/cli/setup_venv.sh`).

### 3. Visão (sem plugin)

O modelo configurado (`opencode/mimo-v2.6-flash-free`) aceita imagem nativamente, então o agente usa a ferramenta `read` do próprio OpenCode — **nenhum plugin de visão é necessário** e `describe_image` fica negado nas permissões dos agentes.

No início de cada sessão o orquestrador roda:

```bash
./scripts/cli/vision_check.sh
```

O resultado (`VISION_MODE=native|none`) decide o fluxo do lote: `native` → o orquestrador despacha o `@cover-reader` (o único agente que olha imagens, via `read`); `none` → pula `@cover-reader` e as montagens, e os pesquisadores recebem `COVER_MODE=none` (título vem do `StoryTitle1`, sem contornos). Se o catálogo do OpenCode não souber classificar o modelo (`unknown`), o orquestrador faz um teste único com uma imagem gerada (`probe-make` / `probe-verify`). O resultado fica em cache por 12 h em `.data/cache/vision.json`; `--refresh` força nova checagem.

**Se você instalou o plugin antes** (`opencode plugin github:gitawego/opencode-vision --global`), remova `"github:gitawego/opencode-vision"` do array `plugin` em `~/.config/opencode/opencode.json` e reinicie o OpenCode.

**Trocar de modelo (somente gratuitos):** `./scripts/cli/switch_model.sh <provider/model> [agente ...]` atualiza `.opencode/agents/*.md` e `opencode.json` e revalida a visão. Só aceita ids `*-free` (OpenCode Zen) ou `*:free` (OpenRouter); `--permitir-pago` força outro. Dá para usar modelos diferentes por agente (ex.: só o `cover-reader` precisa de visão). Fallbacks gratuitos sugeridos: `opencode/mimo-v2.5-free` (OpenCode Zen) e um modelo `:free` com visão no OpenRouter — confirme a modalidade de imagem com `./scripts/cli/vision_check.sh` depois de trocar.

### 4. SerpApi (opcional, mas recomendado)

Cadastre-se em [serpapi.com](https://serpapi.com) e coloque sua chave em `config.py` em `SERPAPI_KEY`.

### 5. Criar pastas de dados

```bash
mkdir -p /mnt/HDD/Document/comics/.data/{input,cache/{research,covers},logs}
```

---

## Uso

### Via OpenCode (recomendado)

```bash
cd ~/dc-comics-ai
opencode
```

O agente `orchestrator` é o padrão. Basta iniciar uma sessão e ele vai escanear `input/` e processar a fila.

### Fila, auditorias e testes

O disco é a fonte de verdade: nada abaixo mantém um banco paralelo.

- `./scripts/cli/queue.sh status|next [--download-only <id>] [--retry]` — a fase de cada arquivo do `input/` (`new` → `cover_read` → `research_partial` → `researched` → `converted`) é **derivada** de sidecars, artefatos de pesquisa (`<slug>.json`) e do CBZ já existente; só falhas (`queue_errors.json`, bloqueia após 2; `fila_erros.json` legado ainda é lido) e tempos por fase (`logs/batches.jsonl`, `queue.sh history`; `logs/lotes.jsonl` legado ainda é lido) são gravados. `--download-only` limita a fila ao que veio de um `download.sh`; `--retry` remove o bloqueio de falhas. Sessão interrompida retoma de onde parou.
- `./scripts/cli/audit_gaps.sh` — buracos em séries numeradas (≥5 edições; `Volume N` conta como edição N), padding de dígitos misto (o validador exige 3) e nomes estranhos. Buracos aceitos: `--ignore "<pasta relativa>" 29-31,34` (gravado em `.data/ignored_gaps.json`; `.data/lacunas_ignoradas.json` legado ainda é lido).
- `./scripts/cli/audit_duplicates.sh [--fast]` — mesmos bytes, mesmo número na mesma série (`#01` × `#001`) ou capa parecida (dHash); sugere qual manter, **nunca apaga**. Heurística: edição brasileira (Panini/Abril/Eaglemoss) > `DC Comics`, depois mais páginas, depois maior arquivo.
- `pip install -r requirements-dev.txt && ./scripts/cli/test.sh` — testes de regressão do validador (uma regra de negócio por teste) e dos helpers; usam um `config` falso e nunca tocam a biblioteca real. Rode após qualquer mudança em `research.py`/`constants.py`.

**Segurança:** os agentes têm `read` e `bash` negados para `config.py` (chaves de API). Isso reduz o risco, mas não é um sandbox.

### Baixar HQs por link

Peça ao orquestrador em linguagem natural:

- `processe as hqs desse link: <fonte>` — baixa só o que está na fonte para o `input/` e processa **apenas esses arquivos**
- `processe a pasta de input e as hqs desse link: <fonte>` — baixa e processa **tudo** que estiver no `input/`
- `processe a pasta de input` — como antes, sem download

`<fonte>` pode ser o `.html` da página de scan do Darkseid Club (**recomendado**), a URL do tópico ou o link de uma pasta compartilhada do TeraBox. Os links das edições podem ser MediaFire, Mega ou 4shared (4shared sem validação).

**Como salvar a página do fórum:** abra o tópico no navegador → botão direito → **"Salvar página como…"** (HTML completo, ~170 KB) → informe o caminho do `.html`. Não use `view-source:`.

```bash
./scripts/cli/download.sh ~/Downloads/topico.html --dry-run   # só mostra o plano (nº, host, nome, baixar/pular)
./scripts/cli/download.sh ~/Downloads/topico.html             # baixa; reexecutar retoma de onde parou
./scripts/cli/download.sh "https://terabox.com/s/1AbC..."     # pasta do TeraBox (precisa de TERABOX_NDUS)
```

Os arquivos ganham o nome `<Série> #NNN (<Ano do volume>).cbr`; o que já está no `input/` ou na biblioteca (mesmo número **na pasta do mesmo volume**) é pulado, e o estado fica em `.data/downloads/<id>.json`. Use `--series`/`--volume` quando a fonte não trouxer a série no nome, `--ids 1-12,15` para baixar só parte e `--redo` para ignorar o estado anterior. Detalhes e parâmetros por host: `docs/download.md`.

### Comandos (linha de comando)

Referência completa de todos os wrappers — flags, códigos de saída e armadilhas: [`scripts/cli/README.md`](scripts/cli/README.md).

**Pipeline de lote**

```bash
./scripts/cli/extract_batch.sh --dry-run     # zip-lote → raws em input/<nome>/ (automático no preparar_lote)
./scripts/cli/prepare_batch.sh <raw>…            # fase 1: skip-check, capas, wikitext, montagens, brief
./scripts/cli/write_sidecars.sh <manifest> <covers.json>
./scripts/cli/convert_batch.sh <slug>.json…
./scripts/cli/clean_input.sh --dry-run          # apaga o raw só se o CBZ passar no verify_cbz.sh
```

**Manutenção da biblioteca**

```bash
./scripts/cli/repair_cbz.sh --audit             # ComicInfo fora de ordem, Volume divergente, Title placeholder
./scripts/cli/restore_cbz.sh --audit <cbz> <backup>
./scripts/cli/audit_years.sh                    # sufixo de ano x series.json/CBZs
./scripts/cli/accents.sh --dry-run               # acentuação pt_BR (hunspell)
./scripts/cli/generate_series_json.sh --audit       # pastas sem series.json
./scripts/cli/migrate_folders.sh --audit           # nome da pasta x series.json
./scripts/cli/clean_orphans.sh --dry-run         # .cbz.tmp, backups e pastas vazias
```

Todos são read-only por padrão: `--fix` (reparar/restaurar), `--apply` (gerar/migrar) e `--apply` (limpar órfãos) exigem caminho ou manifesto explícito. O `accents.sh` só propõe — a correção passa pelo `repair_cbz.sh --apply` com o manifesto TSV.

**Pesquisa e diagnósticos**

```bash
./scripts/cli/search.sh "consulta"               # busca web da fase de pesquisa
./scripts/cli/export_thinking.sh --latest      # raciocínio, ferramentas e tempos de uma sessão
```

**Scripts Python diretos**

```bash
python3 scripts/research.py model
python3 scripts/research.py verify /mnt/HDD/.../input/Batman\ #007.cbr
python3 scripts/router.py resolve /mnt/HDD/.../cache/research/batman_007.json
python3 scripts/process_cbz.py <arquivo_bruto> <slug>.json
python3 scripts/trigger_komga_scan.py
```

---

### Ordens de leitura

Ordem completa para **personagens** e **grandes eventos** (ex.: Crise nas Infinitas Terras); eventos pequenos continuam só como `StoryArc`. Cada personagem/evento é uma **trilha** (lista ordenada em `order/trilhas/`); uma unidade pode exigir outra trilha **até um ponto** (ex.: antes de Lanterna Verde #36, o Superman até *A Morte e o Retorno*, tudo expandido). Vira uma lista `Ordem · <nome>` por trilha no Komga via API (só a trilha do personagem, sem pré-requisitos expandidos) e uma página `index.html` offline, sem mexer nos CBZs.

```bash
# consulta e navegação
./scripts/cli/order.sh start "Lanterna Verde"   # ordem com pré-requisitos de outras trilhas expandidos (TEM / PARCIAL / FALTA)
./scripts/cli/order.sh download  "Batman"           # só o que falta, na ordem
./scripts/cli/order.sh until lv-finais-era-jones    # tudo que precisa ser lido até essa unidade
./scripts/cli/order.sh generate                      # index.html (visual), .md e .cbl em .data/order/
./scripts/cli/order.sh sync-komga --apply       # cria/atualiza as listas no Komga
./scripts/cli/order.sh gaps                    # trilhas incompletas, propostas, fontes fracas e trilhas que não chegam à era
./scripts/cli/order.sh era                        # cada trilha de personagem x era atual (DC All In): onde parou e o que falta
./scripts/cli/order.sh coverage "Batman"         # o que do personagem ainda não está em nenhuma trilha
./scripts/cli/order.sh validate                    # consistência dos dados (0 erros obrigatório)
./scripts/cli/order.sh targets                      # alvos e era atual
./scripts/cli/order.sh complete <alvo>            # marca uma trilha pré-requisito como completa

# fluxo do @order-planner
./scripts/cli/order.sh new <cbz>…               # o que não está em trilha nenhuma
./scripts/cli/order.sh apply <proposta> --dry-run
./scripts/cli/order.sh approve <id>…
```

Detalhes, formato dos dados e fluxo pós-pipeline: `docs/reading-order.md`.

## Estrutura de pastas da biblioteca

```
DC Comics/
  <Núcleo>/
    <Personagem>/
      <Série> (AAAA-)/
      _oneshots/
  <Núcleo sem personagem>/
    <Série> (AAAA-)/
    _oneshots/
  <Personagem sem núcleo>/
    <Série> (AAAA-)/
    _oneshots/
  _crossovers/
    <Série co-protagonistas de núcleos diferentes>/
  _oneshots/
    (eventos multi-personagem e TPBs sem dono único)
```

**Núcleos sem personagem (atuais):** Lanternas, Liga da Justiça, Titãs, Lobo, Caçador de Marte, Katar Hol, Vigilante, Slade Wilson, Vril Dox, Zatanna.

Veja `docs/folder-structure.md` para as regras completas.

---

## Metadados

Veja `docs/comicinfo.md` para a referência completa de todos os campos do `ComicInfo.xml`.

Publicadores aceitos: `DC Comics` | `Panini Comics` | `Eaglemoss Collections` | `Editora Abril`

### series.json

O `series.json` gerado pelo pipeline usa o formato Mylar (compatível com Komga). Veja `docs/comicinfo.md` para a estrutura completa.

**Regra importante:** `total_issues` deve ser o total de edições publicadas da série (ComicVine), não a quantidade que o usuário tem na coleção. O arquivo criado automaticamente pela conversão nasce com `null` (desconhecido); preencha quando o total for pesquisado (`generate_series_json.sh --apply` aceita o campo no manifesto).

---

## Commits

Commits são feitos em nome de `Mathesu-veLi` seguindo [Conventional Commits](https://www.conventionalcommits.org/).

---

## Licença

[MIT](LICENSE) © 2026 Mathesu-veLi
