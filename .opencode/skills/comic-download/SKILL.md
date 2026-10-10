---
name: comic-download
description: Diagnose and fix failures of download.sh (MediaFire, Mega, 4shared, TeraBox downloads into INPUT_DIR). Load only when download.sh printed [ERROR] or exited 2.
---

# comic-download — what to do when `download.sh` fails

Read the `[ERROR] <file>: <reason>` lines. Find the reason below, do the action, re-run the **same**
`./scripts/cli/download.sh "<fonte>"` command. It resumes: valid files are skipped, only failures are retried.
Never edit `config.py` (read-only for you): when it must change, tell the user exactly what to set.
Never print or ask for the cookie in chat. Full detail: `docs/download.md`.

## Any host

| Symptom | Cause | Action |
|---------|-------|--------|
| `o servidor devolveu uma página HTML` | Host sent a web page, not the file (dead link, block) | Re-run once. Still HTML → dead link: report the file to the user. |
| `formato não suportado (7z)` | Archive is not RAR/ZIP/PDF | Not retryable. Report; the user converts it by hand. |
| `arquivo pequeno demais` / `arquivo vazio` | Truncated or empty download | Re-run once; then report. |
| `pouco espaço livre em INPUT_DIR` (exit 1) | Disk almost full | Stop. Tell the user to free space. |
| `HTTP 403/429` | Rate limit or block | Wait 2 minutes, re-run once. Still failing → report. |

## MediaFire (validated)

| Symptom | Cause | Action |
|---------|-------|--------|
| `link do CDN não encontrado na página` | File removed or link expired | Report the edition as a dead link. No retry helps. |
| `HTTP 5xx na página do MediaFire` | Temporary | Re-run once. |
| `ModuleNotFoundError: curl_cffi` | venv missing the package | `source scripts/cli/setup_venv.sh`; if still missing: `pip install -r requirements.txt` (never `sudo`). |

## Mega (validated with `megadl`)

| Symptom | Cause | Action |
|---------|-------|--------|
| `megadl não encontrado` | megatools not installed | Tell the user: `sudo pacman -S megatools`. |
| `link do Mega inválido` | Not `#!ID!KEY` nor `/file/ID#KEY` | Report the link. |
| `pasta do Mega não suportada` | Folder link | Ask the user for the per-file links. |
| `megadl falhou: …Over quota…` | Mega transfer quota | Wait (about 1 h) and re-run, or report. |
| `mega.py` import errors | pip `mega.py` breaks on Python 3.14+ | Do not use it. Only `megadl`. |

## 4shared (NOT validated — best effort)

| Symptom | Cause | Action |
|---------|-------|--------|
| `link de download não encontrado` | Dead link or changed page | Report as dead. Do not try other tools. |

## TeraBox (port of a validated script; the port itself is not validated)

| Symptom | Cause | Action |
|---------|-------|--------|
| `TERABOX_NDUS vazio` | No cookie configured | Tell the user: set `TERABOX_NDUS` in `config.py` (or env `NDUS`) with the `ndus` cookie of a logged-in account. |
| `bdstoken vazio — o cookie ndus expirou` | Cookie expired | Tell the user to log in to TeraBox again and update `TERABOX_NDUS`. |
| `jsToken ausente` | Wrong link or page changed | Check the link; report. |
| `não consegui descobrir a pasta raiz da share — informe --dir` | Share root not in the response | Ask the user for the folder name in the share, re-run with `--dir "/folder"`. |
| `sharedownload errno=N` | Share or account refused the link | Re-run once; errno persists → report the number. |
| `aria2c não encontrado` | aria2 not installed | Tell the user: `sudo pacman -S aria2`. |
| `aria2c falhou (código N)` | Network or expired download link | Re-run (a fresh link is requested; `.part` resumes). |
| `pulado (formato não suportado)` | `.cb7`, `.7z` or non-comic file in the share | Informational. |
