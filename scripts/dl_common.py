"""dl_common.py — shared helpers for download.py: names, magic-byte validation, free space,
resumable state, retries, streaming. No host-specific logic here.

Rules: everything that comes from the network is sanitized before it becomes a path;
a download is written to `<name>.part`, validated, then renamed atomically; the cookie
and signed download links are never logged (`redact`).
"""

import hashlib
import json
import os
import random
import re
import shutil
import time

from scripts import constants as C
from scripts.cli.progress import log

MAGIC_EXT = {b"Rar!": ".cbr", b"PK\x03\x04": ".cbz", b"PK\x05\x06": ".cbz", b"%PDF": ".pdf"}
UNSUPPORTED_MAGIC = {b"7z\xbc\xaf\x27\x1c": "7z"}


class DownloadError(Exception):
    """A failed attempt. `retry=False` means trying again cannot help."""

    def __init__(self, reason: str, retry: bool = True):
        super().__init__(reason)
        self.reason = reason
        self.retry = retry


def _cfg():
    import config
    return config


def input_dir() -> str:
    d = _cfg().INPUT_DIR
    os.makedirs(d, exist_ok=True)
    return d


def redact(text: str, *secrets: str) -> str:
    """Remove secrets (cookie, dlink) from anything about to be logged or stored."""
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, "***")
    return re.sub(r"(ndus=)[^;\s'\"]+", r"\1***", text)


# ---------------------------------------------------------------- names
def sanitize(name: str, default: str = "arquivo") -> str:
    """Safe single path component: no separators, no `..`, no control characters."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", str(name))
    name = name.replace("/", "-").replace("\\", "-")
    name = re.sub(r"\.{2,}", ".", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:150].strip(" .") or default


def stem_of(filename: str) -> str:
    return os.path.splitext(filename)[0]


# ---------------------------------------------------------------- validation
def sniff(path: str) -> tuple:
    """-> (kind, ext). kind: ok | html | unsupported | unknown | empty."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(512)
    except OSError:
        return "empty", ""
    if not head:
        return "empty", ""
    for magic, ext in MAGIC_EXT.items():
        if head.startswith(magic):
            return "ok", ext
    for magic, label in UNSUPPORTED_MAGIC.items():
        if head.startswith(magic):
            return "unsupported", label
    low = head.decode("ascii", errors="ignore").lower().lstrip()
    if low.startswith(("<!doc", "<html", "<head", "<?xml")) or "<html" in low[:300]:
        return "html", ""
    return "unknown", ""


def validate_part(path: str) -> str:
    """Return the final extension (.cbr/.cbz/.pdf) or raise DownloadError."""
    size = os.path.getsize(path) if os.path.exists(path) else 0
    kind, ext = sniff(path)
    if kind == "html":
        raise DownloadError("o servidor devolveu uma página HTML em vez do arquivo")
    if kind == "unsupported":
        raise DownloadError(f"formato não suportado ({ext})", retry=False)
    if kind in ("empty", "unknown"):
        raise DownloadError("arquivo vazio" if kind == "empty" else "formato não reconhecido")
    if size < C.DOWNLOAD_MIN_BYTES:
        raise DownloadError(f"arquivo pequeno demais ({size} bytes)")
    return ext


def find_valid(directory: str, stem: str):
    """Existing, valid file `<stem>.<ext>` in `directory` -> path, else None."""
    from scripts.download_queue import EXTS
    for ext in EXTS:
        p = os.path.join(directory, stem + ext)
        if os.path.isfile(p):
            try:
                validate_part(p)
                return p
            except DownloadError:
                continue
    return None


def finalize(part: str, stem: str, directory: str) -> str:
    """Validate `<part>`, then atomically rename it to `<stem><ext>` (ext from magic bytes)."""
    ext = validate_part(part)
    final = os.path.join(directory, stem + ext)
    os.replace(part, final)
    return final


def free_mb(directory: str) -> float:
    return shutil.disk_usage(directory).free / 1024 / 1024


def check_space(directory: str, need_bytes: int = 0) -> None:
    need_mb = max(C.DOWNLOAD_MIN_FREE_MB, need_bytes * 1.1 / 1024 / 1024)
    have = free_mb(directory)
    if have < need_mb:
        raise DownloadError(f"pouco espaço livre em INPUT_DIR: {have:.0f} MB (precisa de {need_mb:.0f} MB)",
                            retry=False)


# ---------------------------------------------------------------- state
def downloads_dir() -> str:
    d = os.path.join(_cfg().DATA_DIR, "downloads")
    os.makedirs(d, exist_ok=True)
    return d


def download_id(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def state_path(dl_id: str) -> str:
    return os.path.join(_cfg().DATA_DIR, "downloads", f"{dl_id}.json")


def load_state(dl_id: str) -> dict:
    try:
        with open(state_path(dl_id), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_state(dl_id: str, state: dict) -> None:
    downloads_dir()
    tmp = state_path(dl_id) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, state_path(dl_id))


# ---------------------------------------------------------------- retries / pacing
def pause_between_items() -> None:
    time.sleep(random.uniform(*C.DOWNLOAD_ITEM_SLEEP))


def with_retries(fn, label: str, verbose: bool = False):
    """Run fn() up to DOWNLOAD_RETRIES times. Returns fn's result; raises the last DownloadError."""
    last = DownloadError("falha desconhecida")
    for attempt in range(1, C.DOWNLOAD_RETRIES + 1):
        try:
            return fn()
        except DownloadError as exc:
            last = exc
            if not exc.retry or attempt == C.DOWNLOAD_RETRIES:
                break
            if verbose:
                log(f"[AVISO] {label}: tentativa {attempt}/{C.DOWNLOAD_RETRIES} falhou ({exc.reason})")
            time.sleep(C.DOWNLOAD_RETRY_SLEEP)
        except Exception as exc:  # noqa: BLE001 — network libs raise many types
            last = DownloadError(f"{type(exc).__name__}: {str(exc)[:160]}")
            if attempt == C.DOWNLOAD_RETRIES:
                break
            time.sleep(C.DOWNLOAD_RETRY_SLEEP)
    raise last


# ---------------------------------------------------------------- streaming
def cf_get(url: str, **kw):
    """curl_cffi GET with a Chrome TLS fingerprint (the only method that worked)."""
    from curl_cffi import requests as cfreq
    return cfreq.get(url, impersonate="chrome", **kw)


def stream_to_part(url: str, part: str, get=None, label: str = "", verbose: bool = False) -> int:
    """Stream `url` to `part` in chunks (never the whole body in memory). Returns bytes written."""
    get = get or cf_get
    r = get(url, timeout=C.DOWNLOAD_TIMEOUT, stream=True)
    if r.status_code != 200:
        raise DownloadError(f"HTTP {r.status_code} no download")
    written, t0, beat = 0, time.time(), time.time()
    try:
        with open(part, "wb") as fh:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                fh.write(chunk)
                written += len(chunk)
                if time.time() - beat >= C.DOWNLOAD_HEARTBEAT:
                    beat = time.time()
                    log(f"[-->] {label}: {written / 1024 / 1024:.0f} MB em {time.time() - t0:.0f}s")
    except DownloadError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise DownloadError(f"transferência interrompida: {type(exc).__name__}") from exc
    finally:
        close = getattr(r, "close", None)
        if close:
            close()
    return written
