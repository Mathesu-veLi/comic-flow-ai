# Download from a link — `download.sh`

Reference for agents. `./scripts/cli/download.sh <source>` downloads comics into `INPUT_DIR`; the normal
pipeline (queue → `prepare_batch.sh` → `@cover-reader` → `@issue-researcher` → `convert_batch.sh`) runs afterwards, unchanged.
When it fails, load skill `comic-download` (symptom → cause → action).

## Interface

```
download.sh <source> [--serie "Name"] [--volume YYYY] [--dry-run] [--refazer] [--ids 1-12,15] [--dir /folder] [--verbose]
```

`<source>`: a saved forum page `.html` (recommended), the topic URL, or a TeraBox share link.

- `--dry-run`: print the plan only (nothing downloaded, no state written). `--refazer`: ignore what is already in `input/` and the library.
- `--ids`: only these numbered issues (HTML sources; text labels and annuals are dropped). `--dir`: TeraBox folder inside the share (override).
- Output: the plan table, one line per file (`[ OK]`/`[AVISO]`/`[ERRO]`), `DOWNLOAD_ID=<id>`, `RESUMO: ok N · pulados N · falhas N`.
- Exit: `0` ok · `1` usage/fatal (no disk space, nothing to download, share unreadable) · `2` some downloads failed · `3` a `PERGUNTA:` line needs an answer (re-run with `--serie`/`--volume`, or save the page, see Method A).
- Queue scoping: `queue.sh status|proximo --somente-download <id>` limits the queue to the files of that source.

## Intake phrases (orchestrator)

| User says | Command |
|-----------|---------|
| `processe as hqs desse link: <source>` | `download.sh` → every queue call with `--somente-download <id>` |
| `processe a pasta de input e as hqs desse link: <source>` | `download.sh` → normal queue (everything in `input/`) |
| `processe a pasta de input` | normal queue |

## Getting the forum page (Method A — recommended)

1. Open the topic in the browser (e.g. `https://site.ds-club.net/foruns/topico/asa-noturna-2016/`).
2. Right click → **"Salvar página como…"** → complete HTML. Result: ~170 KB with real tags.
3. Pass the `.html` path to `download.sh`.

Method B (`view-source:` save, ~530 KB, escaped `&lt;a href`) still parses (the script unescapes it and drops the `view-source:` prefix) but is not recommended. If a URL cannot be fetched, the script prints `PERGUNTA:` asking for the saved page.

### Page structure

Series name and volume year come from the topic `<h1>` (not the logo's `<h1>`), then `og:title`, then `<title>`: `Asa Noturna (2016)` = series `Asa Noturna`, volume start year `2016` (not each cover's year).
One edition = one `<span class="thumb ...">` block with `<img alt="#05">`, `<p>#05</p>` and `<p><a href="...">Download</a></p>`, parsed block by block. The label can be text (`Renascimento`). The file name inside the link is never used (`AnRenas #01 (2016)`, `An #05`, `Asa_Noturna_#22_(Darkseid_Club)`). Both MediaFire URL shapes occur on one page: `http://www.mediafire.com/download/ID/name.cbr` and `.../file/ID/name.cbr`. Other links (forum-internal, social) are ignored; only hosts in `constants.DOWNLOAD_HOSTS` are accepted.

### File names

`<Series> #NNN (<VolumeYear>).<ext>` (3 digits) · text label: `<Series> - <Label> (<VolumeYear>).<ext>` · annual: `<Series> Anual #NN (<VolumeYear>).<ext>`. `download_queue.group_of/number_of` group and sort by this name, so never use generic names. Everything from the network is sanitized. The extension comes from the magic bytes: `Rar!` → `.cbr`, `PK` → `.cbz`, `%PDF` → `.pdf`; anything else (7z, HTML) is a failure.

### Skipping what already exists

Per item, unless `--refazer`: a valid file with that name in `input/` → skip; the same **number inside a library folder named `<Series> (<VolumeYear>…`** → skip (`#01` = `#001`). The library has several volumes with the same title (`Asa Noturna (1996-2009)`, `(2011-2014)`, `(2016-)`), so the number alone never decides. Without a volume year nothing is pre-skipped by the library (`prepare_batch.sh` still has its own skip).

## State

The disk is the truth (a valid file = done). Only links, attempts and failure reasons are stored, in `<DATA_DIR>/downloads/<id>.json`. Re-running the same source resumes where it stopped.

## Hosts and parameters that worked

Validation: magic bytes in Python (replaces the `file` command); minimum size 1000 bytes; free space checked before starting (`DOWNLOAD_MIN_FREE_MB`). 3 attempts, 5 s between attempts, 1–3 s between files, 600 s timeout (`constants.py`). Downloads go to `<name>.part`, are validated, then renamed atomically.

### MediaFire (validated)

Plain `wget`/`curl` receive the HTML page. Method: request the file page with **`curl_cffi` + `impersonate='chrome'`** (Chrome TLS fingerprint), extract the CDN link with `href="(https?://download[^"]+)"`, stream that link to the `.part`. URL shapes that work: `/file/ID/name.cbr/file`, `/download/ID/name.cbr`, `?ID`.

### Mega (validated)

`megadl --path <dir> <url>` (megatools). One temp dir per item (megadl picks the file name, then it is validated and renamed). Accepted URLs: `https://mega.co.nz/#!ID!KEY` and `https://mega.nz/file/ID#KEY`; folder links are not supported. Install: `sudo pacman -S megatools` (Ubuntu: `sudo apt install megatools`). The pip `mega.py` does not work on Python 3.14+ (`asyncio.coroutine`).

### 4shared (NOT validated)

Best effort: page via `curl_cffi`, look for a direct `4shared.com/download|get/...` link, stream it. Old forum links are mostly dead.

### TeraBox (port of a validated script; the port is not validated)

Needs the `ndus` cookie of a logged-in account: `TERABOX_NDUS` in `config.py` (env `NDUS` as fallback). Get it: log in to TeraBox → DevTools → Application → Cookies → copy `ndus`. Never commit it; never log it. Flow (`scripts/dl_terabox.py`):

```
1. cookie ndus (domains .terabox.app / .terabox.com / .1024terabox.com)
2. GET /sharing/link?surl=X          -> jsToken, pcftoken, bdstoken
3. GET /api/shorturlinfo (shorturl=1X) -> shareid, uk, sign, timestamp (+ root listing)
4. GET /share/list (WITHOUT cookie, shorturl=X, page/num=100) -> files + fs_id; recurse into folders
5. POST /api/sharedownload (WITH bdstoken) -> dlink per file
6. aria2c, 16 connections, cookie header -> <name>.part
```

`surl` is normalized in one place (`extract_surl`): `?surl=X`, `/s/1X` and `/s/X` all give `X`; `shorturlinfo` re-adds the `1`. The root folder is taken from the share's own root listing; if absent, `--dir` is required. Only extensions in `download_queue.EXTS` are downloaded (`.cb7`, `.7z` → `pulado: formato não suportado`). Files keep their `server_filename` (sanitized); name collisions across subfolders get the subfolder as prefix. aria2c speed seen: ~2–6 MiB/s (215 MB in ~90 s).

## Dependencies

```bash
pip install -r requirements.txt        # curl_cffi (inside the venv, never sudo)
sudo pacman -S megatools aria2         # Mega / TeraBox (system)
```

Each host checks its own binary (`shutil.which`) and fails with an install hint without affecting the others.
