"""dl_terabox.py — TeraBox public shares via the web API + aria2c.

PORT of `terabox_download.py` (validated by the user on a real share). The API calls, params and
the order of the flow are the reference's; do not invent endpoints here:

  1. cookie `ndus` -> GET /sharing/link?surl=X          -> jsToken, pcftoken, bdstoken
  2. GET /api/shorturlinfo (shorturl=1X)                -> shareid, uk, sign, timestamp
  3. GET /share/list (WITHOUT the cookie; shorturl=X)   -> files + fs_id
  4. POST /api/sharedownload (WITH bdstoken)            -> dlink per file
  5. aria2c (16 connections, cookie header)             -> <name>.part

Differences from the reference (all intentional): cookie from config/env, never in code or logs;
paginated + recursive listing; root discovered from the share itself; `extract_surl` normalized in
ONE place; `.part` + magic-byte validation + atomic rename; quiet aria2c with our own heartbeat.
Never log the cookie, the aria2c command line or the full dlink (it carries a token).
"""

import json
import os
import random
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from scripts import constants as C
from scripts.cli.progress import log
from scripts.dl_common import DownloadError, redact, sanitize, stem_of

APP_ID = "250528"
BASE = "https://www.terabox.app"
PAGE_SIZE = 100
MAX_PAGES = 200
HINT_ARIA2 = "aria2c não encontrado — instale: sudo pacman -S aria2"
HINT_NDUS = ("TERABOX_NDUS vazio — coloque o cookie `ndus` do TeraBox em config.py (TERABOX_NDUS) "
             "ou na variável de ambiente NDUS (veja config.example.py)")


@dataclass
class Remote:
    fs_id: str
    name: str
    size: int
    subdir: str = ""
    stem: str = ""


@dataclass
class Share:
    surl: str
    session: object
    tokens: dict
    info: dict
    remotes: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # (name, reason)


def ndus() -> str:
    import config
    return (getattr(config, "TERABOX_NDUS", "") or os.environ.get("NDUS", "")).strip()


def requires():
    return None if shutil.which("aria2c") else HINT_ARIA2


# ---------------------------------------------------------------- surl (single normalization point)
def extract_surl(url: str):
    """Share id WITHOUT the leading `1` that `/s/1XXXX` links carry.

    ?surl=XXXX -> XXXX (taken as is) · /s/1XXXX -> XXXX · /s/XXXX -> XXXX.
    The API calls re-add the `1` only where the reference did (`shorturlinfo`)."""
    parsed = urlparse(url.strip())
    qs = parse_qs(parsed.query)
    if qs.get("surl"):
        return qs["surl"][0] or None
    m = re.search(r"/s/([A-Za-z0-9_-]+)", parsed.path)
    if m:
        sid = m.group(1)
        return sid[1:] if sid.startswith("1") and len(sid) > 1 else sid
    return None


# ---------------------------------------------------------------- http
def _session(auth: bool):
    from curl_cffi import requests as cfreq
    s = cfreq.Session(impersonate="chrome")
    if auth:
        cookie = ndus()
        for dom in (".terabox.app", ".terabox.com", ".1024terabox.com"):
            s.cookies.set("ndus", cookie, domain=dom)
    return s


def common_params(tokens: dict) -> dict:
    return {"app_id": APP_ID, "web": "1", "channel": "dubox", "clienttype": "0",
            "jsToken": tokens["js_token"], "dp-logid": tokens["dp_logid"],
            "clientfrom": "h5", "psign": "0", "pcftoken": tokens["pcftoken"]}


def _dp_logid() -> str:
    return f"{random.randint(0, 999999):06d}00{random.randint(0, 99999999):08d}0001"


def get_page_tokens(session, surl: str) -> dict:
    r = session.get(f"{BASE}/sharing/link?surl={surl}", timeout=30)
    html = r.text
    m = re.search(r"fn%28%22([^%]+)%22%29", html)
    js_token = m.group(1) if m else ""
    m = re.search(r"var templateData = (\{.*?\});</script>", html, re.DOTALL)
    template = {}
    if m:
        try:
            template = json.loads(m.group(1))
        except ValueError:
            template = {}
    if not js_token:
        raise DownloadError("não consegui ler a página da share (jsToken ausente; link inválido?)")
    if not template.get("bdstoken"):
        raise DownloadError("bdstoken vazio — o cookie `ndus` expirou ou é inválido (faça login de novo "
                            "no TeraBox e atualize TERABOX_NDUS)", retry=False)
    return {"js_token": js_token, "pcftoken": template.get("pcftoken", ""),
            "bdstoken": template.get("bdstoken", ""), "dp_logid": _dp_logid()}


def get_share_info(session, tokens: dict, surl: str) -> dict:
    params = {**common_params(tokens), "shorturl": f"1{surl}", "root": "1"}
    data = session.get(f"{BASE}/api/shorturlinfo", params=params, timeout=30).json()
    if data.get("errno") != 0:
        raise DownloadError(f"shorturlinfo errno={data.get('errno')}")
    return data


def list_dir(tokens: dict, surl: str, dir_path: str, session_factory=None) -> list:
    """One directory, all pages. Listing uses a session WITHOUT the cookie (auth causes 'need verify')."""
    s = (session_factory or _session)(False)
    out = []
    for page in range(1, MAX_PAGES + 1):
        params = {**common_params(tokens), "shorturl": surl, "root": "0", "dir": dir_path,
                  "page": str(page), "num": str(PAGE_SIZE)}
        data = s.get(f"{BASE}/share/list", params=params, timeout=30).json()
        if data.get("errno") != 0:
            raise DownloadError(f"share/list errno={data.get('errno')} em {dir_path}")
        chunk = data.get("list", []) or []
        out.extend(chunk)
        if len(chunk) < PAGE_SIZE:
            break
    return out


def scan(share_info: dict, tokens: dict, surl: str, dir_override: str = "", session_factory=None) -> tuple:
    """Walk the share recursively -> (remotes, skipped). Root = `--dir` override, else the share's own
    root listing (`shorturlinfo.list`); if neither exists we cannot guess it, so `--dir` is required."""
    if dir_override:
        entries, root_dir = list_dir(tokens, surl, dir_override, session_factory), dir_override
    else:
        entries, root_dir = share_info.get("list") or [], ""
        if not entries:
            raise DownloadError("não consegui descobrir a pasta raiz da share — informe --dir <pasta>", retry=False)
    from scripts.download_queue import EXTS
    remotes, skipped, seen = [], [], set()
    stack = [(e, root_dir) for e in entries]
    while stack:
        e, parent = stack.pop(0)
        if str(e.get("isdir")) == "1":
            path = e.get("path") or f"{parent.rstrip('/')}/{e.get('server_filename', '')}"
            if path in seen:
                continue
            seen.add(path)
            stack.extend((c, path) for c in list_dir(tokens, surl, path, session_factory))
            continue
        name = e.get("server_filename", "") or f"file_{e.get('fs_id')}"
        if not name.lower().endswith(EXTS):
            skipped.append((name, "formato não suportado"))
            continue
        remotes.append(Remote(fs_id=str(e["fs_id"]), name=name, size=int(e.get("size") or 0),
                              subdir=os.path.basename(parent.rstrip("/")) if parent != root_dir else ""))
    resolve_names(remotes)
    return remotes, skipped


def resolve_names(remotes: list) -> None:
    """Keep `server_filename` (sanitized). Same name in several subfolders -> prefix the subfolder."""
    for r in remotes:
        r.stem = sanitize(stem_of(r.name))
    counts = {}
    for r in remotes:
        counts[r.stem.casefold()] = counts.get(r.stem.casefold(), 0) + 1
    for r in remotes:
        if counts[r.stem.casefold()] > 1 and r.subdir:
            r.stem = sanitize(f"{r.subdir} - {stem_of(r.name)}")
    counts = {}
    for r in remotes:
        counts[r.stem.casefold()] = counts.get(r.stem.casefold(), 0) + 1
    for r in remotes:
        if counts[r.stem.casefold()] > 1:
            r.stem = sanitize(f"{r.stem} [{r.fs_id}]")


def open_file(url: str, dir_override: str = "", session_factory=None) -> Share:
    """Everything up to the file list. Raises DownloadError (retry=False when retrying is pointless)."""
    surl = extract_surl(url)
    if not surl:
        raise DownloadError("não consegui extrair o surl do link do TeraBox", retry=False)
    if not ndus():
        raise DownloadError(HINT_NDUS, retry=False)
    factory = session_factory or _session
    session = factory(True)
    tokens = get_page_tokens(session, surl)
    info = get_share_info(session, tokens, surl)
    share = Share(surl=surl, session=session, tokens=tokens, info=info)
    share.remotes, share.skipped = scan(info, tokens, surl, dir_override, factory)
    return share


# ---------------------------------------------------------------- download
def get_dlink(share: Share, fs_id: str) -> str:
    info, tokens = share.info, share.tokens
    params = {**common_params(tokens), "shareid": str(info["shareid"]), "sign": info.get("sign", ""),
              "timestamp": str(info.get("timestamp", "")), "type": "dlink", "need_speed": "1"}
    body = {"product": "share", "fid_list": json.dumps([int(fs_id)]), "uk": str(info["uk"]),
            "primaryid": str(info["shareid"]), "bdstoken": tokens.get("bdstoken", "")}
    r = share.session.post(f"{BASE}/api/sharedownload", params=params, data=body,
                           headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
    data = r.json()
    if data.get("errno") != 0 or not data.get("list"):
        raise DownloadError(f"sharedownload errno={data.get('errno')}")
    dlink = data["list"][0].get("dlink")
    if not dlink:
        raise DownloadError("sharedownload não devolveu dlink")
    return dlink


def _aria2_cmd(part: str) -> list:
    # The URL and the auth headers travel through stdin (`-i -`): the cookie
    # and the token-bearing dlink must never appear in the process argv.
    return ["aria2c", "--continue=true", "--max-connection-per-server=16", "--split=16",
            "--min-split-size=1M", "--file-allocation=none", "--auto-file-renaming=false",
            "--console-log-level=error", "--summary-interval=0",
            f"--dir={os.path.dirname(part) or '.'}", f"--out={os.path.basename(part)}",
            "-i", "-"]


def _aria2_input(dlink: str, part: str) -> str:
    """aria2 input file: the URL plus its per-download headers, fed via stdin."""
    return (f"{dlink}\n"
            f"  dir={os.path.dirname(part) or '.'}\n"
            f"  out={os.path.basename(part)}\n"
            f"  header=Referer: https://www.terabox.app/\n"
            f"  header=Cookie: ndus={ndus()}\n")


def download_aria2(dlink: str, part: str, label: str = "") -> None:
    """aria2c -> `part`, silent, with our own heartbeat (one line per minute for a slow file only)."""
    if requires():
        raise DownloadError(HINT_ARIA2, retry=False)
    secrets = (ndus(), dlink)
    proc = subprocess.Popen(_aria2_cmd(part), stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    proc.stdin.write(_aria2_input(dlink, part))
    proc.stdin.close()
    t0 = beat = time.time()
    out = ""
    try:
        while proc.poll() is None:
            time.sleep(0.5)
            now = time.time()
            if now - t0 > C.TERABOX_ARIA2_TIMEOUT:
                proc.kill()
                raise DownloadError("aria2c excedeu o tempo limite")
            if now - beat >= C.DOWNLOAD_HEARTBEAT:
                beat = now
                size = os.path.getsize(part) if os.path.exists(part) else 0
                log(f"[-->] {label}: {size / 1024 / 1024:.0f} MB em {now - t0:.0f}s")
        out = (proc.stdout.read() if proc.stdout else "") or ""
    finally:
        if proc.poll() is None:
            proc.kill()
    if proc.returncode != 0:
        tail = re.sub(r"https?://\S+", "<url>", redact(out.strip().splitlines()[-1] if out.strip() else "", *secrets))
        raise DownloadError(f"aria2c falhou (código {proc.returncode}){': ' + tail[:140] if tail else ''}")


def download(share: Share, remote: Remote, part: str, label: str = "", verbose: bool = False) -> None:
    dlink = get_dlink(share, remote.fs_id)
    if verbose:
        log(f"  [dlink] obtido para fs_id={remote.fs_id}")
    download_aria2(dlink, part, label)
