"""Tests for download.sh (scripts/download.py + dl_*). Network, aria2c and megadl are ALWAYS mocked;
every path lives in tmp_path — the real library, input/ and cookie are never touched."""

import json
import os
import sys

import pytest

from scripts import download, dl_4shared, dl_common as K, dl_source as F, dl_mediafire, dl_mega, dl_terabox as T, download_queue

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "darkseid_asa_noturna_2016.html")
RAR = b"Rar!\x1a\x07\x00" + b"x" * 3000
ZIP = b"PK\x03\x04" + b"x" * 3000
SECRET = "SECRETCOOKIE123456"
DLINK = "https://d.terabox.app/file/abc?token=SECRETDLINK987654"


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = sys.modules["config"]
    for k, sub in (("INPUT_DIR", "input"), ("LIBRARY_DIR", "lib"), ("DATA_DIR", "data")):
        os.makedirs(tmp_path / sub, exist_ok=True)
        monkeypatch.setattr(c, k, str(tmp_path / sub), raising=False)
    monkeypatch.setattr(c, "TERABOX_NDUS", "", raising=False)
    monkeypatch.delenv("NDUS", raising=False)
    monkeypatch.setattr("time.sleep", lambda s: None)
    return c


def html_page(blocks, h1="Asa Noturna (2016)"):
    body = "".join(
        f'<span class="thumb left"><img src="x.jpg" alt="{lab}"><p>{lab}</p>'
        f'<p><a href="{url}" target="_blank">Download</a></p></span>' for lab, url in blocks)
    return f"<html><body><h1>{h1}</h1>{body}</body></html>"


def mf(i):
    return f"http://www.mediafire.com/file/ID{i}/qualquer+nome.cbr"


# ------------------------------------------------------------------ parser: real fixture
def test_fixture_plan():
    f = F.parse_page(open(FIXTURE, encoding="utf-8").read())
    assert (f.serie, f.volume) == ("Asa Noturna", "2016")
    assert [i.label for i in f.itens] == ["Renascimento", "#01", "#05", "#06", "#22", "#39"]
    assert [i.nome for i in f.itens] == [
        "Asa Noturna - Renascimento (2016)", "Asa Noturna #001 (2016)", "Asa Noturna #005 (2016)",
        "Asa Noturna #006 (2016)", "Asa Noturna #022 (2016)", "Asa Noturna #039 (2016)"]
    assert {i.host for i in f.itens} == {"mediafire"} and f.ignorados == []
    assert "/download/" in f.itens[1].url and "/file/" in f.itens[2].url  # both formats accepted as-is


def test_dry_run_on_fixture(cfg, capsys):
    assert download.main([FIXTURE, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "plano: 6 item(ns)" in out and "DRY-RUN: baixar 6 · pular 0" in out
    assert "Asa Noturna #001 (2016)" in out and os.listdir(cfg.INPUT_DIR) == []


def test_title_fallbacks_and_overrides():
    blk = [("#01", mf(1))]
    og = '<meta property="og:title" content="Batman (2025)"><h1><a class="logo"></a></h1>'
    assert F.parse_page(og + html_page(blk, h1="").split("<body>")[1]).serie == "Batman"
    ttl = "<title>Tópico: Superman (2018) | Darkseid Club</title>"
    f = F.parse_page(ttl + html_page(blk, h1="").split("<body>")[1])
    assert (f.serie, f.volume) == ("Superman", "2018")
    f = F.parse_page(html_page(blk, h1="Qualquer coisa"), serie="Robin", volume="1993")
    assert f.itens[0].nome == "Robin #001 (1993)"


def test_view_source_page():
    plain = html_page([("#07", mf(7))])
    esc = "view-source:https://x/\n" + plain.replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    esc = esc.replace("&quot;", '"')
    f = F.parse_page(esc)
    assert [i.nome for i in f.itens] == ["Asa Noturna #007 (2016)"]


def test_hosts_ignored_mega_4shared_and_names():
    page = html_page([
        ("#01", "https://mega.co.nz/#!AbCdEf12!KeyKeyKey_-1"),
        ("#02", "https://mega.nz/file/AbCdEf12#KeyKeyKey_-2"),
        ("#03", "https://www.4shared.com/rar/abc/x.html"),
        ("#04", "https://evil-mediafire.com.attacker.net/file/x"),
        ("Anual #01", mf(9)),
        ("#05", mf(5)), ("#05", mf(55)),
        ("#0.5", mf(6)),
    ])
    f = F.parse_page(page)
    assert [i.host for i in f.itens] == ["mega", "mega", "4shared", "mediafire", "mediafire", "mediafire"]
    assert [i.nome for i in f.itens][3:] == ["Asa Noturna Anual #01 (2016)", "Asa Noturna #005 (2016)",
                                              "Asa Noturna #000.5 (2016)"]
    assert f.ignorados[0][0] == "#04" and f.duplicados == ["#05"]


def test_mega_parts_both_formats():
    assert F.mega_parts("https://mega.co.nz/#!xwRhkZCS!YCCk_dW-ADt") == ("xwRhkZCS", "YCCk_dW-ADt")
    assert F.mega_parts("https://mega.nz/file/xwRhkZCS#YCCk_dW-ADt") == ("xwRhkZCS", "YCCk_dW-ADt")
    assert F.mega_parts("https://mega.nz/folder/abc#def") is None


def test_ids_filter():
    f = F.parse_page(html_page([("Renascimento", mf(0)), ("#01", mf(1)), ("#02", mf(2)), ("#15", mf(15)),
                                ("Anual #01", mf(99))]))
    F.apply_ids(f, "2,15-16")
    assert [i.label for i in f.itens] == ["#02", "#15"]


def test_allowlist_and_sanitize():
    assert F.host_of("https://download123.mediafire.com/x") == "mediafire"
    assert F.host_of("https://mediafire.com.evil.com/x") is None
    assert F.host_of("https://1024terabox.com/s/1abc") == "terabox"
    assert F.host_of("ftp://localhost/x") is None
    s = K.sanitize("../../etc/passwd\x00\n/x\\y")
    assert "/" not in s and "\\" not in s and ".." not in s and "\x00" not in s and "\n" not in s
    assert K.sanitize("   ") == "arquivo"


# ------------------------------------------------------------------ validation
def test_magic_bytes_and_html_rejected(tmp_path):
    def w(name, data):
        p = tmp_path / name
        p.write_bytes(data)
        return str(p)
    assert K.validate_part(w("a", RAR)) == ".cbr"
    assert K.validate_part(w("b", ZIP)) == ".cbz"
    assert K.validate_part(w("c", b"%PDF-1.7" + b"x" * 3000)) == ".pdf"
    with pytest.raises(K.DownloadError, match="HTML"):
        K.validate_part(w("d", b"<!DOCTYPE html><html>" + b"x" * 3000))
    with pytest.raises(K.DownloadError, match="não suportado") as e:
        K.validate_part(w("e", b"7z\xbc\xaf\x27\x1c" + b"x" * 3000))
    assert e.value.retry is False
    with pytest.raises(K.DownloadError, match="pequeno"):
        K.validate_part(w("f", RAR[:50]))


def test_finalize_extension_follows_content(tmp_path):
    p = tmp_path / "x.part"
    p.write_bytes(ZIP)
    final = K.finalize(str(p), "Asa Noturna #001 (2016)", str(tmp_path))
    assert final.endswith("Asa Noturna #001 (2016).cbz") and not p.exists()


def test_space_guard_blocks_before_downloading(cfg, monkeypatch, capsys):
    monkeypatch.setattr(K, "free_mb", lambda d: 5.0)
    called = []
    monkeypatch.setattr(dl_mediafire, "download", lambda *a, **k: called.append(1))
    assert download.main([FIXTURE]) == 1
    assert "pouco espaço livre" in capsys.readouterr().out and called == []


# ------------------------------------------------------------------ hosts (mocked)
class Resp:
    def __init__(self, text="", status=200, body=b"", js=None):
        self.text, self.status_code, self._body, self._js = text, status, body, js

    def iter_content(self, chunk_size=0):
        for i in range(0, len(self._body), 1000):
            yield self._body[i:i + 1000]

    def json(self):
        return self._js

    def close(self):
        pass


def test_mediafire_cdn_and_stream(tmp_path):
    def get(url, **kw):
        if "mediafire.com/file" in url:
            return Resp(text='<a href="https://download1.mediafire.com/x/y.cbr?a=1&amp;b=2">d</a>')
        assert url == "https://download1.mediafire.com/x/y.cbr?a=1&b=2" and kw.get("stream") is True
        return Resp(body=RAR)
    part = str(tmp_path / "n.part")
    dl_mediafire.download("http://www.mediafire.com/file/ID/n.cbr", part, get=get)
    assert open(part, "rb").read() == RAR


def test_mediafire_page_without_cdn_link_is_error(tmp_path):
    with pytest.raises(K.DownloadError, match="CDN"):
        dl_mediafire.download("u", str(tmp_path / "p"), get=lambda u, **k: Resp(text="<html>gone</html>"))


def test_mega_missing_binary_hint(monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda n: None)
    with pytest.raises(K.DownloadError, match="pacman -S megatools") as e:
        dl_mega.download("https://mega.nz/file/AbCdEf12#KeyKey", str(tmp_path / "p"))
    assert e.value.retry is False


def test_mega_downloads_in_temp_dir_and_moves(cfg, monkeypatch, tmp_path):
    monkeypatch.setattr("shutil.which", lambda n: "/usr/bin/megadl")

    class R:
        returncode, stdout, stderr = 0, "", ""

    def fake_run(cmd, **kw):
        path = cmd[cmd.index("--path") + 1]
        open(os.path.join(path, "nome-do-mega.cbr"), "wb").write(RAR)
        return R()
    monkeypatch.setattr("subprocess.run", fake_run)
    part = str(tmp_path / "n.part")
    dl_mega.download("https://mega.co.nz/#!AbCdEf12!KeyKeyKey", part)
    assert open(part, "rb").read() == RAR
    assert os.listdir(os.path.join(cfg.DATA_DIR, "downloads")) == []   # temp dir removed


def test_4shared_best_effort(tmp_path):
    def get(url, **kw):
        if "4shared.com/rar" in url:
            return Resp(text='<a href="https://www.4shared.com/download/abc/x.cbr">go</a>')
        return Resp(body=RAR)
    p = str(tmp_path / "p")
    dl_4shared.download("https://www.4shared.com/rar/abc/x.html", p, get=get)
    assert os.path.getsize(p) == len(RAR)
    with pytest.raises(K.DownloadError, match="não validado"):
        dl_4shared.download("u", p, get=lambda u, **k: Resp(text="nada"))


# ------------------------------------------------------------------ download.main: skip / resume
def fake_mediafire(fail=()):
    calls = []

    def _b(url, part, label="", get=None, verbose=False):
        calls.append(label)
        if label in fail:
            raise K.DownloadError("HTTP 500 na página do MediaFire")
        open(part, "wb").write(RAR)
    return _b, calls


def test_download_then_resume(cfg, monkeypatch, capsys):
    fake, calls = fake_mediafire(fail={"Asa Noturna #005 (2016)"})
    monkeypatch.setattr(dl_mediafire, "download", fake)
    assert download.main([FIXTURE]) == 2
    out = capsys.readouterr().out
    assert "RESUMO: ok 5 · pulados 0 · falhas 1" in out and "[ERRO] Asa Noturna #005 (2016): HTTP 500" in out
    assert sorted(os.listdir(cfg.INPUT_DIR))[0].endswith(".cbr")
    assert not [f for f in os.listdir(cfg.INPUT_DIR) if f.endswith(".part")]
    dl_id = [l for l in out.splitlines() if l.startswith("DOWNLOAD_ID=")][0].split("=")[1]
    state = json.load(open(os.path.join(cfg.DATA_DIR, "downloads", dl_id + ".json")))
    assert state["itens"]["Asa Noturna #005 (2016)"]["estado"] == "falha"
    # second run: only the failed one is fetched
    fake2, calls2 = fake_mediafire()
    monkeypatch.setattr(dl_mediafire, "download", fake2)
    assert download.main([FIXTURE]) == 0
    out = capsys.readouterr().out
    assert calls2 == ["Asa Noturna #005 (2016)"] and "RESUMO: ok 1 · pulados 5 · falhas 0" in out
    state = json.load(open(os.path.join(cfg.DATA_DIR, "downloads", dl_id + ".json")))
    assert state["itens"]["Asa Noturna #005 (2016)"]["tentativas"] == 2


def test_html_response_is_rejected_and_not_kept(cfg, monkeypatch, capsys):
    def html_download(url, part, label="", get=None, verbose=False):
        open(part, "wb").write(b"<html>" + b"x" * 3000)
    monkeypatch.setattr(dl_mediafire, "download", html_download)
    assert download.main([FIXTURE, "--ids", "1"]) == 2
    assert "HTML" in capsys.readouterr().out and os.listdir(cfg.INPUT_DIR) == []


def make_lib(cfg, folder, *files):
    d = os.path.join(cfg.LIBRARY_DIR, "Batman", "Dick Grayson", folder)
    os.makedirs(d, exist_ok=True)
    for f in files:
        open(os.path.join(d, f), "wb").write(b"x")


def test_preskip_uses_volume_not_just_number(cfg, monkeypatch, capsys):
    make_lib(cfg, "Asa Noturna (1996-2009)", "Asa Noturna #001.cbz", "Asa Noturna #022.cbz")
    fake, calls = fake_mediafire()
    monkeypatch.setattr(dl_mediafire, "download", fake)
    assert download.main([FIXTURE, "--dry-run"]) == 0
    assert "pular 0" in capsys.readouterr().out          # other volume must not cause a skip
    make_lib(cfg, "Asa Noturna (2016-)", "Asa Noturna #01.cbz", "Asa Noturna #039.cbz")
    assert download.main([FIXTURE, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "pular 2" in out and "#001 (2016)  → pular (já na biblioteca)" in out
    assert download.main([FIXTURE, "--dry-run", "--refazer"]) == 0
    assert "pular 0" in capsys.readouterr().out
    make_lib(cfg, "Asa Noturna (2011-2014)", "Asa Noturna #005.cbz")
    page = html_page([("#05", mf(5))], h1="Asa Noturna")        # no volume year -> never pre-skip by library
    p = os.path.join(cfg.DATA_DIR, "p.html")
    open(p, "w", encoding="utf-8").write(page)
    assert download.main([p, "--dry-run"]) == 0
    assert "pular 0" in capsys.readouterr().out


def test_unknown_series_asks_and_url_failure_asks(cfg, monkeypatch, capsys):
    p = os.path.join(cfg.DATA_DIR, "p.html")
    open(p, "w", encoding="utf-8").write(html_page([("#01", mf(1))], h1=""))
    assert download.main([p]) == 3 and "PERGUNTA:" in capsys.readouterr().out
    assert download.main([p, "--serie", "Robin", "--dry-run"]) == 0
    monkeypatch.setattr(K, "cf_get", lambda u, **k: Resp(text="<html>nada</html>"))
    assert download.main(["https://site.ds-club.net/foruns/topico/x/"]) == 3
    assert "Salvar página como" in capsys.readouterr().out


# ------------------------------------------------------------------ fila --somente-download
def test_fila_somente_download(cfg, monkeypatch, capsys):
    for n in ("Asa Noturna #001 (2016).cbr", "Asa Noturna #002 (2016).cbr", "Outra Serie #009.cbz"):
        open(os.path.join(cfg.INPUT_DIR, n), "wb").write(RAR)
    K.save_state("abc123def0", {"itens": {"Asa Noturna #001 (2016)": {}, "Asa Noturna #002 (2016)": {}}})
    assert download_queue.download_stems("abc123def0") == {"Asa Noturna #001 (2016)", "Asa Noturna #002 (2016)"}
    names = {i["name"] for i in download_queue.snapshot(download_queue.download_stems("abc123def0"))}
    assert names == {"Asa Noturna #001 (2016).cbr", "Asa Noturna #002 (2016).cbr"}
    assert len(download_queue.snapshot()) == 3
    monkeypatch.setattr(sys, "argv", ["download_queue.py", "proximo", "--somente-download", "abc123def0"])
    with pytest.raises(SystemExit) as e:
        download_queue.main()
    out = capsys.readouterr().out
    assert e.value.code == 0 and "Outra Serie" not in out and "GRUPO: Asa Noturna" in out
    with pytest.raises(ValueError):
        download_queue.download_stems("../../x")
    with pytest.raises(ValueError):
        download_queue.download_stems("ffffffffff")


# ------------------------------------------------------------------ TeraBox (mocked)
def test_extract_surl_three_formats():
    assert T.extract_surl("https://www.terabox.app/sharing/link?surl=AbC123") == "AbC123"
    assert T.extract_surl("https://1024terabox.com/s/1AbC123") == "AbC123"
    assert T.extract_surl("https://terabox.com/s/AbC123") == "AbC123"
    assert T.extract_surl("https://terabox.com/outra/coisa") is None


def entry(fs, name, size=5000, isdir="0", path=""):
    return {"fs_id": fs, "server_filename": name, "size": str(size), "isdir": isdir, "path": path}


class FakeSession:
    def __init__(self, tree, root, dlink_errno=0):
        self.tree, self.root, self.dlink_errno, self.list_calls = tree, root, dlink_errno, []

    def get(self, url, params=None, timeout=0):
        if "sharing/link" in url:
            return Resp(text='x fn%28%22JSTOKEN%22%29 var templateData = {"pcftoken":"pcf","bdstoken":"bdt"};</script>')
        if "shorturlinfo" in url:
            assert params["shorturl"] == "1AbC123"
            return Resp(js={"errno": 0, "shareid": 11, "uk": 22, "sign": "sg", "timestamp": 33, "list": self.root})
        if "share/list" in url:
            assert params["shorturl"] == "AbC123"
            self.list_calls.append((params["dir"], params["page"]))
            items = self.tree[params["dir"]]
            n = int(params["page"])
            return Resp(js={"errno": 0, "list": items[(n - 1) * 100:n * 100]})
        raise AssertionError(url)

    def post(self, url, params=None, data=None, headers=None, timeout=0):
        assert "sharedownload" in url and data["bdstoken"] == "bdt"
        if self.dlink_errno:
            return Resp(js={"errno": self.dlink_errno})
        return Resp(js={"errno": 0, "list": [{"dlink": DLINK}]})


def tb_setup(monkeypatch, tree, root, dlink_errno=0):
    sess = FakeSession(tree, root, dlink_errno)
    monkeypatch.setattr(T, "_session", lambda auth: sess)
    monkeypatch.setattr(T, "ndus", lambda: SECRET)
    monkeypatch.setattr(T, "requires", lambda: None)
    return sess


def test_terabox_pagination_recursion_filter_and_collisions(cfg, monkeypatch):
    big = [entry(str(1000 + i), f"Nightwing #{i:03d}.cbz") for i in range(130)]
    tree = {
        "/comics": big,
        "/comics/Extras": [entry("5000", "Nightwing #001.cbz"), entry("5001", "old.cb7"), entry("5002", "n.txt"),
                           entry("5003", "Fundo", isdir="1", path="/comics/Extras/Fundo")],
        "/comics/Extras/Fundo": [entry("6000", "Anual.pdf")],
    }
    root = [entry("1", "comics", isdir="1", path="/comics")]
    tree["/comics"] = big + [entry("2", "Extras", isdir="1", path="/comics/Extras")]
    sess = tb_setup(monkeypatch, tree, root)
    share = T.open_file("https://terabox.com/s/1AbC123")
    assert ("/comics", "1") in sess.list_calls and ("/comics", "2") in sess.list_calls   # paginated
    assert ("/comics/Extras/Fundo", "1") in sess.list_calls                                # recursed
    assert len(share.remotes) == 130 + 1 + 1
    assert {n for n, _ in share.skipped} == {"old.cb7", "n.txt"}
    assert all(why == "formato não suportado" for _, why in share.skipped)
    stems = {r.fs_id: r.stem for r in share.remotes}
    names = [r.stem for r in share.remotes]
    assert len(names) == len(set(n.casefold() for n in names))                             # no collision survives
    assert stems["5000"] == "Extras - Nightwing #001" and stems["1001"] == "comics - Nightwing #001"
    assert stems["1002"] == "Nightwing #002"                                              # only colliders get a prefix


def test_terabox_dir_override_and_root_required(cfg, monkeypatch):
    sess = tb_setup(monkeypatch, {"/pasta": [entry("1", "A #01.cbr")]}, root=[])
    with pytest.raises(K.DownloadError, match="--dir") as e:
        T.open_file("https://terabox.com/s/1AbC123")
    assert e.value.retry is False
    share = T.open_file("https://terabox.com/s/1AbC123", dir_override="/pasta")
    assert [r.stem for r in share.remotes] == ["A #01"] and sess.list_calls == [("/pasta", "1")]


def test_terabox_empty_cookie_is_clear_error(cfg, monkeypatch):
    monkeypatch.setattr(T, "_session", lambda auth: pytest.fail("no request without cookie"))
    with pytest.raises(K.DownloadError, match="TERABOX_NDUS"):
        T.open_file("https://terabox.com/s/1AbC123")


def test_terabox_cookie_from_config_then_env(cfg, monkeypatch):
    assert T.ndus() == ""
    monkeypatch.setenv("NDUS", "from-env-123456")
    assert T.ndus() == "from-env-123456"
    monkeypatch.setattr(cfg, "TERABOX_NDUS", "from-config-1")
    assert T.ndus() == "from-config-1"


class FakeStdin:
    def write(self, data):
        FakePopen.last_input = data

    def close(self):
        pass


class FakePopen:
    ok = True
    last_input = ""
    last_cmd = []

    def __init__(self, cmd, **kw):
        self.cmd = cmd
        FakePopen.last_cmd = list(cmd)
        self.stdin = FakeStdin()
        out = [a.split("=", 1)[1] for a in cmd if a.startswith("--out=")][0]
        d = [a.split("=", 1)[1] for a in cmd if a.startswith("--dir=")][0]
        if FakePopen.ok:
            open(os.path.join(d, out), "wb").write(RAR)
        self.returncode = 0 if FakePopen.ok else 1
        self.stdout = type("S", (), {"read": lambda s: f"errno 1 {DLINK} Cookie: ndus={SECRET}"})()

    def poll(self):
        return self.returncode

    def kill(self):
        pass


def run_terabox(cfg, monkeypatch, ok):
    tree = {"/comics": [entry("7", "Batman #001.cbz", size=len(RAR))]}
    tb_setup(monkeypatch, tree, [entry("1", "comics", isdir="1", path="/comics")])
    monkeypatch.setattr(T, "requires", lambda: None)
    monkeypatch.setattr("subprocess.Popen", FakePopen)
    FakePopen.ok = ok
    return download.main(["https://terabox.com/s/1AbC123"])


def test_terabox_download_and_secrets_never_logged(cfg, monkeypatch, capsys):
    assert run_terabox(cfg, monkeypatch, ok=False) == 2
    out = capsys.readouterr().out
    state_txt = open(os.path.join(cfg.DATA_DIR, "downloads", os.listdir(os.path.join(cfg.DATA_DIR, "downloads"))[0])).read()
    for blob in (out, state_txt):
        assert SECRET not in blob and "SECRETDLINK" not in blob and "--header" not in blob and "--split" not in blob
    cmd = " ".join(FakePopen.last_cmd)
    assert SECRET not in cmd and "SECRETDLINK" not in cmd  # never visible in `ps`
    assert SECRET in FakePopen.last_input and "SECRETDLINK" in FakePopen.last_input
    assert "[ERRO] Batman #001: aria2c falhou" in out
    assert run_terabox(cfg, monkeypatch, ok=True) == 0                  # second run succeeds, atomic rename
    out = capsys.readouterr().out
    assert "[ OK] Batman #001.cbr" in out and SECRET not in out and "SECRETDLINK" not in out
    assert os.listdir(cfg.INPUT_DIR) == ["Batman #001.cbr"]


def test_terabox_skips_when_size_matches(cfg, monkeypatch, capsys):
    open(os.path.join(cfg.INPUT_DIR, "Batman #001.cbr"), "wb").write(RAR)
    assert run_terabox(cfg, monkeypatch, ok=False) == 0
    assert "RESUMO: ok 0 · pulados 1 · falhas 0" in capsys.readouterr().out


def test_terabox_dlink_error_reports_errno(cfg, monkeypatch, capsys):
    tb_setup(monkeypatch, {"/comics": [entry("7", "B #1.cbz", size=5000)]},
             [entry("1", "comics", isdir="1", path="/comics")], dlink_errno=-9)
    assert download.main(["https://terabox.com/s/1AbC123"]) == 2
    assert "sharedownload errno=-9" in capsys.readouterr().out
