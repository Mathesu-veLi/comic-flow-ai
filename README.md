# dc-comics-ai

Pipeline de automação para organizar e enriquecer uma biblioteca de quadrinhos DC Comics, convertendo arquivos brutos (CBR, CBZ, PDF) em CBZs padronizados com metadados `ComicInfo.xml`, prontos para o [Komga](https://komga.org/).

---

## Como funciona

1. **Você** joga arquivos brutos em `input/`
2. **O orquestrador** escaneia a fila e despacha lotes de até 10 arquivos para o `@batch-processor`
3. **O batch-processor** executa o pipeline completo para cada arquivo:
   - Extrai a capa e classifica com a visão nativa do modelo (**MiMo V2.6 Flash Free**) — detecção de anúncio e logo de grupo de scan; o orquestrador verifica a capacidade visual uma vez por sessão (`VISION_MODE`)
   - Faz busca reversa da capa (SerpApi Google Lens → Stealth → OCR)
   - Pesquisa individualmente em `dc.fandom.com`, `guiadosquadrinhos.com`, etc.
   - Gera e valida o JSON de pesquisa
   - Converte para CBZ com `ComicInfo.xml`
   - Move para a pasta correta da biblioteca
4. **O Komga** é notificado para rescanear a biblioteca

---

## Estrutura do projeto

```
~/dc-comics-ai/
├── config.py                    ← configuração local (nunca commitar)
├── config.example.py            ← template de configuração
├── opencode.json                ← configuração do OpenCode
├── scripts/
│   ├── router.py                ← roteamento determinístico de destino
│   ├── pesquisar.py             ← gerenciamento de JSONs de pesquisa
│   ├── extrair_capa.py          ← extração de capa (classificação via `read`)
│   ├── vision_check.py          ← detecta se o LLM aceita imagem (VISION_MODE)
│   ├── cover_lookup.py          ← busca reversa por imagem
│   ├── process_cbz.py           ← pipeline de conversão
│   └── trigger_komga_scan.py    ← dispara rescan no Komga
├── docs/
│   ├── comicinfo.md             ← referência de metadados ComicInfo.xml
│   ├── estrutura-pastas.md      ← regras de estrutura de pastas
│   └── research-workflow.md     ← protocolo de pesquisa do agente
└── .opencode/
    ├── agents/
    │   ├── orchestrator.md
    │   └── batch-processor.md
    └── skills/
        └── batch-processor/
            └── SKILL.md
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
    │   ├── pesquisas/           ← JSONs de pesquisa (<slug>.json)
    │   └── capas/               ← capas extraídas (<slug>.jpg)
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
sudo pacman -S unrar poppler   # CBR e PDF
```

O agente cria e ativa o venv automaticamente na primeira execução.

### 3. Visão (sem plugin)

O modelo configurado (`opencode/mimo-v2.6-flash-free`) aceita imagem nativamente, então o agente usa a ferramenta `read` do próprio OpenCode — **nenhum plugin de visão é necessário** e `describe_image` fica negado nas permissões dos agentes.

No início de cada sessão o orquestrador roda:

```bash
./scripts/cli/vision_check.sh
```

O resultado (`VISION_MODE=native|none`) vai na primeira linha do prompt de cada `@batch-processor`, que então usa `read` (native) ou pula todas as etapas de imagem (none), sem tentar contornar a falta de visão. Se o catálogo do OpenCode não souber classificar o modelo (`unknown`), o orquestrador faz um teste único com uma imagem gerada (`probe-make` / `probe-verify`). O resultado fica em cache por 12 h em `.data/cache/vision.json`; `--refresh` força nova checagem.

**Se você instalou o plugin antes** (`opencode plugin github:gitawego/opencode-vision --global`), remova `"github:gitawego/opencode-vision"` do array `plugin` em `~/.config/opencode/opencode.json` e reinicie o OpenCode.

**Trocar de modelo:** altere o `model:` em `.opencode/agents/*.md` e `opencode.json`; a próxima sessão revalida a visão sozinha (cache por modelo).

### 4. Watcher autônomo (opcional)

Processa automaticamente arquivos novos em `input/` sem precisar abrir o terminal. Um novo arquivo dispara uma contagem de 10 minutos; ao fim, o orchestrator roda e processa tudo que estiver na pasta.

**Linux (systemd):**
```bash
# Ativar
bash scripts/install_watcher.sh

# Desativar
bash scripts/uninstall_watcher.sh

# Verificar status
systemctl --user status dc-comics-watcher.path

# Acompanhar log em tempo real
tail -f /mnt/HDD/Document/comics/.data/logs/watcher.log
```

O watcher roda como serviço de usuário (`systemd --user`) — não precisa de root e para automaticamente quando você faz logout.

**Windows:** ainda não implementado. Alternativas futuras: Task Scheduler com File System Watcher via PowerShell, ou um script Python com `watchdog`.

### 5. SerpApi (opcional, mas recomendado)

Cadastre-se em [serpapi.com](https://serpapi.com) e coloque sua chave em `config.py` em `SERPAPI_KEY`.

### 4. Criar pastas de dados

```bash
mkdir -p /mnt/HDD/Document/comics/.data/{input,workspace,cache/{pesquisas,capas},logs}
```

---

## Uso

### Via OpenCode (recomendado)

```bash
cd ~/dc-comics-ai
opencode
```

O agente `orchestrator` é o padrão. Basta iniciar uma sessão e ele vai escanear `input/` e processar a fila.

### Scripts individuais (linha de comando)

```bash
# Ver modelo do JSON de pesquisa
python3 scripts/pesquisar.py modelo

# Verificar se um arquivo já foi processado
python3 scripts/pesquisar.py verificar /mnt/HDD/.../input/Batman\ #007.cbr

# Resolver destino de um JSON preenchido
python3 scripts/router.py resolve /mnt/HDD/.../cache/pesquisas/batman_007.json

# Processar manualmente um arquivo
python3 scripts/process_cbz.py <arquivo_bruto> <pesquisa.json>

# Disparar rescan no Komga
python3 scripts/trigger_komga_scan.py
```

---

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

Veja `docs/estrutura-pastas.md` para as regras completas.

---

## Metadados

Veja `docs/comicinfo.md` para a referência completa de todos os campos do `ComicInfo.xml`.

Publicadores aceitos: `DC Comics` | `Panini Comics` | `Eaglemoss Collections`

### series.json

O `series.json` gerado pelo pipeline usa o formato Mylar (compatível com Komga). Veja `docs/comicinfo.md` para a estrutura completa.

**Regra importante:** `total_issues` deve ser o total de edições publicadas da série (ComicVine), não a quantidade que o usuário tem na coleção.

---

## Commits

Commits são feitos em nome de `Mathesu-veLi` seguindo [Conventional Commits](https://www.conventionalcommits.org/).
