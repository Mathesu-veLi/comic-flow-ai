"""dl_source.py — turns a scan-forum page (Darkseid Club) into a download plan.

One edition = one `<span class="thumb ...">` block (label + link). Parsed block by block:
the label (`#05`, `Renascimento`, `Anual #01`) names the file, NEVER the file name inside
the link. `(2016)` in the topic title is the VOLUME start year, not each cover year.
"""

import html as htmllib
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from scripts import library as bib
from scripts import constants as C
from scripts.dl_common import sanitize

BLOCK_RE = re.compile(r'<span\s+class="thumb\b[^"]*"[^>]*>(.*?)</span>', re.S | re.I)
HREF_RE = re.compile(r'<a\s+[^>]*?href="([^"]+)"', re.I)
P_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)
ALT_RE = re.compile(r'<img\b[^>]*?\balt="([^"]*)"', re.I)
H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)
OG_RE = re.compile(r'<meta\s+property="og:title"\s+content="([^"]*)"', re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
VOLUME_TITLE_RE = re.compile(r"^(.*?)\s*\((\d{4})(?:\s*[-–]\s*(?:\d{4})?)?\)\s*$")
NUM_LABEL_RE = re.compile(r"^(?:(anual|annual)\s*)?#?\s*(\d+(?:\.\d+)?)$", re.I)
MEGA_OLD_RE = re.compile(r"#!([A-Za-z0-9_-]+)!([A-Za-z0-9_-]+)")
MEGA_NEW_RE = re.compile(r"/file/([A-Za-z0-9_-]+)#([A-Za-z0-9_-]+)")


@dataclass
class Item:
    label: str
    kind: str            # issue | annual | label
    number: float | None
    url: str
    host: str            # mediafire | mega | 4shared | terabox
    nome: str = ""       # destination stem, e.g. "Asa Noturna #001 (2016)"


@dataclass
class Fonte:
    series: str = ""
    volume: str = ""
    itens: list = field(default_factory=list)
    ignorados: list = field(default_factory=list)   # (label, url, motivo) for edition blocks only
    duplicados: list = field(default_factory=list)  # labels repeated in the page


# ---------------------------------------------------------------- urls
def host_of(url: str) -> str | None:
    """Handler name when the URL's domain is allowlisted, else None."""
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    for dom, name in C.DOWNLOAD_HOSTS.items():
        if h == dom or h.endswith("." + dom):
            return name
    return None


def normalize_url(url: str, host: str) -> str:
    """Unescape only. The URL formats that worked in practice are kept exactly as the page has them."""
    return htmllib.unescape(url).strip()


def mega_parts(url: str):
    """Both Mega formats -> (id, key) or None. (`#!ID!KEY` and `/file/ID#KEY`.)"""
    m = MEGA_OLD_RE.search(url) or MEGA_NEW_RE.search(url)
    return (m.group(1), m.group(2)) if m else None


# ---------------------------------------------------------------- names
def parse_label(label: str) -> tuple:
    """'#05' -> ('issue', 5.0); 'Anual #01' -> ('annual', 1.0); 'Renascimento' -> ('label', None)."""
    m = NUM_LABEL_RE.match(label.strip())
    if not m:
        return "label", None
    return ("annual" if m.group(1) else "issue"), float(m.group(2))


def _fmt_number(raw_num: float, width: int) -> str:
    whole, _, frac = repr(raw_num).partition(".")
    out = f"{int(whole):0{width}d}"
    return out + (f".{frac}" if frac and frac != "0" else "")


def build_stem(serie: str, volume: str, label: str, kind: str, number) -> str:
    """`<Série> #NNN (<Ano>)`; text label -> `<Série> - <Rótulo> (<Ano>)`; annual -> `<Série> Anual #NN (<Ano>)`."""
    serie = sanitize(serie)
    if kind == "issue":
        core = f"{serie} #{_fmt_number(number, 3)}"
    elif kind == "annual":
        core = f"{serie} Anual #{_fmt_number(number, 2)}"
    else:
        core = f"{serie} - {sanitize(label)}"
    return f"{core} ({volume})" if volume else core


# ---------------------------------------------------------------- page
def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def prepare_html(text: str) -> str:
    """`view-source` saves (escaped tags, `view-source:` prefixes) -> normal HTML. Not the recommended path."""
    if "&lt;a href" in text or "view-source:" in text[:2000] or "&lt;span class" in text:
        text = htmllib.unescape(text).replace("view-source:", "")
    return text


def parse_title(text: str) -> str:
    """Topic title: the topic <h1> (not the logo's), then og:title, then <title>."""
    for m in H1_RE.finditer(text):
        t = _clean(m.group(1))
        if t and "link-modal" not in m.group(0) and not re.search(r'class="logo"', m.group(1)):
            return t
    m = OG_RE.search(text)
    if m and m.group(1).strip():
        return htmllib.unescape(m.group(1)).strip()
    m = TITLE_RE.search(text)
    if m:
        t = _clean(m.group(1))
        t = re.sub(r"^\s*T[óo]pico\s*:\s*", "", t)
        t = re.sub(r"\s*[|\-–]\s*Darkseid Club\s*$", "", t)
        return t.strip()
    return ""


def split_title(title: str) -> tuple:
    """'Asa Noturna (2016)' -> ('Asa Noturna', '2016'); no year -> (title, '')."""
    m = VOLUME_TITLE_RE.match(title.strip())
    if m:
        return m.group(1).strip(), m.group(2)
    return title.strip(), ""


def parse_page(text: str, serie: str = "", volume: str = "") -> Fonte:
    """Plan from the page. `serie`/`volume` override the title. Series stays '' when unknown."""
    text = prepare_html(text)
    t_serie, t_vol = split_title(parse_title(text))
    same = not serie or serie.casefold() == t_serie.casefold()
    fonte = Fonte(series=serie or t_serie, volume=volume or (t_vol if same else ""))
    seen = set()
    for m in BLOCK_RE.finditer(text):
        block = m.group(1)
        href = HREF_RE.search(block)
        if not href:
            continue
        p = P_RE.search(block)
        alt = ALT_RE.search(block)
        label = _clean(p.group(1)) if p and _clean(p.group(1)) else (_clean(alt.group(1)) if alt else "")
        if not label:
            continue
        url = htmllib.unescape(href.group(1)).strip()
        host = host_of(url)
        if host is None:
            fonte.ignorados.append((label, url, "host não suportado"))
            continue
        kind, number = parse_label(label)
        stem = build_stem(fonte.series or "?", fonte.volume, label, kind, number)
        if stem in seen:
            fonte.duplicados.append(label)
            continue
        seen.add(stem)
        fonte.itens.append(Item(label=label, kind=kind, number=number, url=normalize_url(url, host),
                                host=host, nome=stem))
    return fonte


def apply_ids(fonte: Fonte, spec: str) -> None:
    """--ids 1-12,15: keep only the numbered issues in the range (text labels and annuals are dropped)."""
    wanted = bib.parse_ranges(spec)
    fonte.itens = [i for i in fonte.itens
                   if i.kind == "issue" and i.number is not None and i.number == int(i.number)
                   and int(i.number) in wanted]


def read_source(path_or_text: str) -> str:
    with open(os.path.expanduser(path_or_text), encoding="utf-8", errors="replace") as fh:
        return fh.read()


# ---------------------------------------------------------------- library pre-skip
def library_index(library_dir: str) -> list:
    """[(folder_name, kind, number)] for every CBZ in the library (kind issue|annual; numbers as int)."""
    out = []
    if not library_dir or not os.path.isdir(library_dir):
        return out
    for rel, _abs, cbz, _other in bib.iter_series(library_dir):
        folder = os.path.basename(rel)
        for f in cbz:
            info = bib.parse_name(f)
            if info["number"] is not None and info["kind"] in ("issue", "annual"):
                out.append((folder, info["kind"], info["number"]))
    return out


def in_library(item: Item, serie: str, volume: str, index: list) -> bool:
    """Same NUMBER inside a series folder named `<Série> (<Ano>…` — never by number alone.

    Without a volume year nothing is pre-skipped (the same title has several volumes)."""
    if not volume or item.number is None or item.number != int(item.number):
        return False
    prefix = f"{serie} ({volume}".casefold()
    for folder, kind, number in index:
        f = folder.casefold()
        if f.startswith(prefix) and f[len(prefix):len(prefix) + 1] in ("-", ")"):
            if kind == item.kind and number == int(item.number):
                return True
    return False
