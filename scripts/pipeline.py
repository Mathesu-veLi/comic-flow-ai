"""
pipeline.py — the whole queue, without an agent in the loop.

Replaces the orchestrator agent: scans INPUT_DIR, runs each batch
(series_info → prepare → covers → research → convert), then the post-conversion
cleanup and the exit checklist. Every heavy step is a scripts/cli/*.sh call —
this module only sequences them, parses their stdout and applies automatic
corrections (retry the researcher with validator text, log failure after two tries).

Usage:
    python3 scripts/pipeline.py status
    python3 scripts/pipeline.py process [--source URL] [--max-batches N]
                                        [--jobs 3] [--no-vision] [--no-komga]
                                        [--order | --no-order] [--wiki-prefix P] [--dry-run]

The reading-order guide after conversion is controlled by READING_ORDER_ENABLED
in config.py (default True) and can be overridden per-run with --order or
--no-order.

Exit codes: 0 finished · 1 setup error · 2 finished with items needing attention.
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import datetime
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.cli.progress import log
from scripts.util.logger import note as log_note
from scripts.util.config_compat import reading_order_enabled
from scripts.research.research_issue import _suggest_name

MAX_BATCH = 10
MAX_TRIES = 2

# Output keys parsed from CLI stdout (contract with scripts/cli/*.sh).
KEY_MANIFEST = "MANIFEST"
KEY_DOWNLOAD_ID = "DOWNLOAD_ID"
KEY_QUESTION = "QUESTION"
KEY_PREFIX = "PREFIX"
KEY_GROUP = "GROUP"
KEY_FILES = "FILES"
KEY_QUEUE_EMPTY = "QUEUE EMPTY"
KEY_NOT_FOUND = "NOT_FOUND"


def cli(name: str, *args: str, timeout: int = 3600) -> tuple[int, str]:
    """Run one scripts/cli/<name>.sh call; returns (exit code, combined output)."""
    cmd = ["bash", os.path.join(ROOT, "scripts", "cli", name), *args]
    started = time.time()
    log_note(f"cli start: {name} {' '.join(args)}".rstrip())
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        log_note(f"cli timeout: {name} after {timeout}s")
        return 124, f"[ERROR] {name} timed out after {timeout}s"
    log_note(f"cli end: {name} exit={proc.returncode} in {time.time() - started:.1f}s")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def field(text: str, key: str) -> str:
    """Value of a KEY: value or KEY=value line (the CLIs use both)."""
    match = re.search(rf"^{re.escape(key)}[:=]\s*(.*)$", text, flags=re.M)
    return match.group(1).strip() if match else ""


def fields(text: str, key: str) -> list[str]:
    return [m.group(1).strip() for m in
            re.finditer(rf"^{re.escape(key)}[:=]\s*(.*)$", text, flags=re.M)]


def lines_with(text: str, prefix: str) -> list[str]:
    return [l for l in text.splitlines() if l.startswith(prefix)]


def config_value(name: str, default=""):
    try:
        import config
        return getattr(config, name, default)
    except Exception:
        return default


class Pipeline:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.cli = cli
        self.vision = "unknown"
        self.download_id = ""
        self.needs_attention: list[str] = []
        self.converted: list[str] = []
        self.series_info_attempted: set[str] = set()
        self.batches = 0
        self.counts = {"researched": 0, "converted": 0, "skipped": 0, "errors": 0}

    # ------------------------------------------------------------ preflight ----

    def vision_mode(self) -> str:
        if self.args.no_vision:
            self.vision = "none"
            return self.vision
        code, out = self.cli("vision_check.sh", timeout=180)
        mode = field(out, "VISION_MODE") or "unknown"
        if code == 3 or mode == "unknown":
            mode = self._probe_vision()
        if code == 2:
            mode = "none"
        self.vision = mode if mode in ("native", "none") else "none"
        log(f"[-->] VISION_MODE={self.vision}")
        return self.vision

    def _probe_vision(self) -> str:
        from scripts.llm import client

        code, out = self.cli("vision_check.sh", "probe-make", timeout=120)
        path = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if code != 0 or not os.path.exists(path):
            return "unknown"
        try:
            answer = client.vision(
                "Read the five characters printed in this image and reply with "
                "only those characters, no spaces.", [path])
        except client.LLMError as exc:
            log(f"[WARN] vision probe failed: {exc}")
            return "none"
        code, out = self.cli("vision_check.sh", "probe-verify", answer.strip(), timeout=120)
        mode = field(out, "VISION_MODE")
        return mode or "none"

    def status(self) -> None:
        extra = ("--download-only", self.download_id) if self.download_id else ()
        code, out = self.cli("queue.sh", "status", *extra)
        log(out.strip())
        if self.vision == "none":
            log("[WARN] the model cannot see images: covers are skipped "
                "(COVER_MODE=none)")

    # ---------------------------------------------------------------- intake ----

    def intake(self, source: str) -> bool:
        from scripts.util.fixers import diagnose_download

        rows: list[dict] = []
        for attempt in (1, 2):
            log(f"[-->] downloading: {source}" + ("" if attempt == 1 else " (retry)"))
            code, out = self.cli("download.sh", source, timeout=7200)
            log(out.strip())
            self.download_id = field(out, KEY_DOWNLOAD_ID) or self.download_id
            if code == 3:
                question = field(out, KEY_QUESTION)
                log(f"[ERROR] the downloader needs an answer: {question}")
                self.needs_attention.append(f"download: {question}")
                return False
            if code != 2:
                return True
            rows = diagnose_download(out)
            for row in rows:
                log(f"[-->] download error: {row['file']}: {row['reason']} "
                    f"→ {row['action']}")
            if attempt == 1 and any(r["retry"] for r in rows):
                continue
            break

        if not rows:
            for line in lines_with(out, "[ERROR]"):
                self.needs_attention.append(f"download: {line}")
        for row in rows:
            if row["retry"]:
                self.needs_attention.append(
                    f"download (retried, still failing): {row['file']} — {row['reason']}")
            else:
                self.needs_attention.append(
                    f"download: {row['file']} — {row['reason']} → {row['action']}")
        log("[WARN] some downloads failed — the finished ones continue")
        return True

    # ------------------------------------------------------------- series info ----

    def ensure_series_info(self, series: str) -> bool:
        code, out = self.cli("research_cache.sh", "get", series, "series_info")
        if code == 0 and out.strip() and KEY_NOT_FOUND not in out:
            log(f"[-->] series_info cached for {series!r}")
            return True
        if series in self.series_info_attempted:
            log(f"[WARN] series_info already failed this run for {series!r} — continuing without it")
            return False
        self.series_info_attempted.add(series)
        log(f"[-->] series_info missing for {series!r} — researching it once")
        code, out = self.cli("series_info.sh", series, timeout=900)
        log(out.strip())
        if code != 0:
            self.needs_attention.append(
                f"series_info: {series} — run `series_info.sh \"{series}\"`")
            return False
        return True

    def guess_wiki_prefix(self, series: str) -> str:
        """Every wiki column failed: find the Fandom prefix once and retry."""
        if not series or self.args.wiki_prefix or self.args.no_wiki_fix:
            return ""
        log(f"[-->] no usable wikitext for {series!r} — looking up the Fandom prefix")
        code, out = self.cli("wiki_prefix.sh", series, timeout=600)
        prefix = field(out, KEY_PREFIX)
        if code != 0 or not prefix:
            log("[WARN] no Fandom prefix found — researchers will use websearch")
            return ""
        log(f"[ OK] wiki prefix: {prefix} — re-running prepare")
        return prefix

    # ----------------------------------------------------------------- batch ----

    def next_batch(self) -> tuple[str, list[str]]:
        extra = []
        if self.download_id:
            extra += ["--download-only", self.download_id]
        if self.args.retry:
            extra.append("--retry")
        code, out = self.cli("queue.sh", "next", *extra)
        if KEY_QUEUE_EMPTY in out:
            return "", []
        group = field(out, KEY_GROUP)
        group_name = re.sub(r"\s*\(\d+ pending.*$", "", group).strip()
        raw_line = field(out, KEY_FILES)
        files = [p for p in re.findall(r'"([^"]+)"', raw_line) if os.path.exists(p)]
        log(out.strip())
        return group_name, files

    def run(self) -> int:
        log(f"[-->] pipeline start: process (batches max={self.args.max_batches or 'all'}, "
            f"jobs={self.args.jobs}, dry_run={self.args.dry_run})")
        self.vision_mode()
        self.status()

        if self.args.source and not self.intake(self.args.source):
            return 1

        while True:
            if self.args.max_batches and self.batches >= self.args.max_batches:
                log(f"[-->] stopping after {self.batches} batch(es) (--max-batches)")
                break
            series, files = self.next_batch()
            if not files:
                log("[ OK] queue empty")
                break
            if self.args.dry_run:
                log(f"[dry-run] would process {len(files)} file(s) of {series!r}")
                break
            self.batches += 1
            self.run_batch(series, files)

        self.phase2()
        self.checklist()
        return self.summary()

    def run_batch(self, series: str, files: list[str]) -> None:
        started = time.time()
        log(f"\n=== BATCH {self.batches }: ({len(files)} file(s)) ===")

        manifest = self._prepare_batch(files)
        if not manifest:
            return

        cover_mode = self._read_covers(manifest)

        briefs = self.briefs_of(manifest)
        self._inject_series_info_into_briefs(briefs)

        results = self._research_briefs(briefs, cover_mode)
        jsons = [jpath for jpath, ok in results.values() if ok and jpath]
        self._report_research_errors(results)

        self._convert_jsons(jsons)
        self.counts["researched"] += len(jsons)

        self._report_batch_timing(started)

    def _prepare_batch(self, files: list[str]) -> str | None:
        prepare_args = list(files)
        if self.args.wiki_prefix:
            prepare_args += ["--wiki-prefix", self.args.wiki_prefix]
        if self.vision == "none":
            prepare_args.append("--no-montage")
        t0 = time.time()
        code, out = self.cli("prepare_batch.sh", *prepare_args, timeout=3600)
        log(out.strip())
        manifest = field(out, KEY_MANIFEST)
        if code in (0, 2) and manifest and not re.search(r"\bwiki=ok\b", out):
            prefix = self.guess_wiki_prefix("")
            if prefix:
                prepare_args += ["--wiki-prefix", prefix]
                code, out = self.cli("prepare_batch.sh", *prepare_args, timeout=3600)
                log(out.strip())
                manifest = field(out, KEY_MANIFEST) or manifest
        t_prepare = time.time() - t0
        if code not in (0, 2) or not manifest:
            self.counts["errors"] += 1
            reason = f"prepare failed (exit {code})"
            for raw in files:
                self.cli("queue.sh", "error", raw, reason)
            self.needs_attention.append(f"prepare_batch failed (exit {code})")
            return None
        self._timing("prepare", t_prepare)
        return manifest

    def _read_covers(self, manifest: str) -> str:
        cover_mode = "sidecar"
        t0 = time.time()
        if self.vision == "native":
            code, out = self.cli("read_covers.sh", manifest, timeout=1800)
            log(out.strip())
            if code == 3:
                cover_mode = "none"
                log("[WARN] vision unavailable — continuing with COVER_MODE=none")
            elif code == 2:
                for line in lines_with(out, "ERROR:"):
                    self.needs_attention.append(f"covers: {line}")
        else:
            cover_mode = "none"
        t_covers = time.time() - t0
        self._timing("covers", t_covers)
        if cover_mode == "none":
            self._reject_nondeterministic_filenames(manifest)
        return cover_mode

    def _research_briefs(self, briefs: list[str], cover_mode: str) -> dict:
        t0 = time.time()
        results = self.research(briefs, cover_mode)
        t_research = time.time() - t0
        self._timing("research", t_research)
        return results

    def _report_research_errors(self, results: dict) -> None:
        for brief, (jpath, ok) in results.items():
            if not ok:
                self.counts["errors"] += 1
                raw = self.raw_for_brief(brief)
                if raw:
                    self.cli("queue.sh", "error", raw, "research failed")
                self.needs_attention.append(f"research: {os.path.basename(brief)}")

    def _convert_jsons(self, jsons: list[str]) -> None:
        t0 = time.time()
        if jsons:
            out = self.convert(jsons)
            for line in out.splitlines():
                if line.startswith("OK"):
                    self.counts["converted"] += 1
                elif line.startswith("SKIP"):
                    self.counts["skipped"] += 1
                elif line.startswith("FAIL"):
                    self.counts["errors"] += 1
                    self.needs_attention.append(f"convert: {line}")
                elif line.strip().startswith("[WARN]"):
                    self.needs_attention.append(f"validator warning: {line.strip()}")
            self.converted.extend(self.destinations(out))
        else:
            log("[WARN] no valid research artifact in this batch — nothing to convert")
        t_convert = time.time() - t0
        self._timing("validate+convert", t_convert)

    def _timing(self, phase: str, seconds: float) -> None:
        self.cli("queue.sh", "time", str(self.batches), phase, f"{seconds:.0f}")

    def _report_batch_timing(self, started: float) -> None:
        total = time.time() - started
        log(f"BATCH {self.batches }: researched {self.counts['researched']} · "
            f"converted {self.counts['converted']} · skipped {self.counts['skipped']} · "
            f"errors {self.counts['errors']}")
        log(f"TIMING: total {total:.0f}s")

    # ---------------------------------------------------------------- cover ----

    def _resolve_series_from_cover(self, cover_title: str) -> dict | None:
        """Resolve series_info from a cover title (e.g. 'BATMAN SUPERMAN').

        Uses series_info.sh with the cover title as the series name. Returns
        the cached series_info dict, or None when it cannot be resolved.
        """
        code, out = self.cli("series_info.sh", cover_title, timeout=900)
        log(out.strip())
        if code != 0:
            log(f"[WARN] could not resolve series_info from cover title {cover_title!r}")
            return None
        try:
            return json.loads(out)
        except (json.JSONDecodeError, ValueError):
            pass

        start = out.find("{")
        if start == -1:
            return None
        try:
            obj, _ = json.JSONDecoder().raw_decode(out[start:])
        except json.JSONDecodeError:
            return None
        return obj if isinstance(obj, dict) else None

    def _inject_series_info_into_briefs(self, briefs: list[str]) -> None:
        """Write resolved series_info into each brief that has cover data.

        Reads each brief's cover sidecar (.meta.json) to get the cover title,
        resolves series_info from that title (the cover is the source of truth,
        not the filename), and injects it into the brief's series_info section.
        """
        import json, re
        for brief in briefs:
            try:
                with open(brief, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            m_sidecar = re.search(r"^COVER_SIDECAR:\s*(.+)$", text, flags=re.M)
            if not m_sidecar:
                continue
            sidecar_path = m_sidecar.group(1).strip()
            try:
                with open(sidecar_path, encoding="utf-8") as sf:
                    sidecar_data = json.load(sf)
                series_field = str(sidecar_data.get("series") or "").strip()
                title = str(sidecar_data.get("title") or "").strip()
                cover_name = series_field or title
                if not cover_name:
                    continue
                log(f"[-->] resolving series_info from cover {cover_name!r}"
                    f"{' (series field)' if series_field else ' (title fallback)'}")
            except (OSError, json.JSONDecodeError):
                continue
            si = self._resolve_series_from_cover(cover_name)
            if si is None:
                continue
            si_json = json.dumps(si, indent=2, ensure_ascii=False)
            block = f"```json\n{si_json}\n```"
            replacement = (
                f"## series_info (stable fields — copy verbatim, do not change)\n"
                f"{block}\n"
            )
            lines = text.splitlines(keepends=True)
            out_lines: list[str] = []
            in_section = False
            inserted = False
            for line in lines:
                if not inserted and re.match(rf"^## {re.escape('series_info')}\b", line):
                    in_section = True
                    out_lines.append(replacement)
                    inserted = True
                    continue
                if in_section:
                    if re.match(r"^## ", line):
                        in_section = False
                        out_lines.append(line)
                    continue
                out_lines.append(line)
            if not inserted:
                out_lines.append(f"\n{replacement}")
            text = "".join(out_lines)
            try:
                with open(brief, "w", encoding="utf-8") as fh:
                    fh.write(text)
            except OSError:
                pass
            log(f"[ OK] series_info injected into {os.path.basename(brief)} "
                f"from cover title {title!r}: series={si.get('series')} "
                f"volume={si.get('volume')}")

    def _reject_nondeterministic_filenames(self, manifest_path: str) -> None:
        """When vision is disabled, reject files whose filename is not deterministic.

        A deterministic filename contains a 4-digit year and an issue number,
        e.g. 'Serie Nome (2020) - 5.cbr'. When it doesn't, error out asking the
        user to rename it, with a suggested pattern.
        """
        import json, re
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        for entry in manifest.get("files", []):
            raw = entry.get("raw", "")
            name = os.path.basename(raw)
            stem = os.path.splitext(name)[0]

            has_year = bool(re.search(r"\((\d{4})\)", stem))
            has_number = bool(re.search(r"#\s*\d+|-\s*\d+\s*$", stem))
            if not (has_year and has_number):
                suggestion = _suggest_name(raw, "", "")
                print(
                    f"ERROR: could not determine series, number, or essential "
                    f"info from filename '{raw}' with vision disabled.",
                    file=sys.stderr,
                )
                print(
                    f"Rename the file to the pattern: '{suggestion}'",
                    file=sys.stderr,
                )
                print(
                    f"Example: 'Batman e Superman Vol 20 (2019) #20.cbr'",
                    file=sys.stderr,
                )
                self.cli("queue.sh", "error", raw, "research failed")
                self.counts["errors"] += 1
                self.needs_attention.append(
                    f"nondeterministic filename: {name} — rename and re-run")

    @staticmethod
    def briefs_of(manifest_path: str) -> list[str]:
        import json
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        return [e["brief"] for e in manifest.get("files", [])
                if e.get("status") == "READY" and e.get("brief")]

    def convert(self, jsons: list[str]) -> str:
        """Validate+convert; on a validation block run the fixers and retry once."""
        for attempt in (1, 2):
            code, out = self.cli("convert_batch.sh", *jsons, "--jobs", "2", timeout=3600)
            log(out.strip())
            if attempt == 1 and "BLOCKED: validation failed" in out:
                log("[-->] validation blocked the convert — running fixers on the batch")
                for path in jsons:
                    fcode, fout = self.cli("fixers.sh", path)
                    for line in fout.splitlines():
                        log(line)
                continue
            return out
        return out

    def research(self, briefs: list[str], cover_mode: str) -> dict[str, tuple[str, bool]]:
        """Run the researcher on each brief (parallel); brief -> (json_path, ok)."""
        from scripts.research.research_issue import json_path_of

        if not briefs:
            return {}
        results: dict[str, tuple[str, bool]] = {}
        workers = max(1, min(self.args.jobs, len(briefs)))

        def one(brief: str) -> tuple[str, bool]:
            code, out = self.cli("research_issue.sh", "--brief", brief,
                                 "--cover-mode", cover_mode, timeout=3600)
            log(out.strip())
            return brief, code == 0

        with futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for brief, ok in pool.map(one, briefs):
                path = json_path_of(brief)
                if not path or not os.path.exists(path):
                    ok = False
                results[brief] = (path, ok)
        return results

    def raw_for_brief(self, brief_path: str) -> str:
        import json
        manifest_path = os.path.join(os.path.dirname(brief_path), "manifest.json")
        try:
            with open(manifest_path, encoding="utf-8") as fh:
                manifest = json.load(fh)
        except (OSError, ValueError):
            return ""
        for entry in manifest.get("files", []):
            if entry.get("brief") == brief_path:
                return entry.get("raw", "")
        return ""

    @staticmethod
    def destinations(convert_out: str) -> list[str]:
        found = []
        for line in convert_out.splitlines():
            match = re.search(r"OK:\s*(/.+\.cbz)\s*$", line)
            if match:
                found.append(match.group(1))
        return found

    # --------------------------------------------------------------- phase 2 ----

    def phase2(self) -> None:
        log("\n=== Phase 2 — post-conversion ===")
        code, out = self.cli("clean_input.sh", timeout=1800)
        log(out.strip())
        for line in out.splitlines():
            if line.startswith(("KEEP", "ERROR")):
                self.needs_attention.append(f"clean_input: {line}")
        if code not in (0, 2):
            self.needs_attention.append(f"clean_input failed (exit {code})")

    def checklist(self) -> None:
        log("\n=== Exit checklist ===")
        code, out = self.cli("generate_series_json.sh", "--audit")
        log(out.strip().splitlines()[-1] if out.strip() else "")
        if code != 0:
            self.needs_attention.append("series.json: folders without series.json")

        code, out = self.cli("migrate_folders.sh", "--audit")
        log(out.strip().splitlines()[-1] if out.strip() else "")
        if code != 0:
            self.needs_attention.append("folders: name diverges from series.json")

        if not self.args.no_komga:
            code, out = self.cli("komga_scan.sh", timeout=300)
            log(out.strip() or "(komga scan)")
            if code != 0:
                self.needs_attention.append("komga: scan failed")

        if self.converted:
            self.order_step()

        code, out = self.cli("audit_gaps.sh", timeout=900)
        for line in out.splitlines()[-5:]:
            log(line)
        code, out = self.cli("audit_duplicates.sh", "--fast", timeout=900)
        for line in out.splitlines()[-5:]:
            log(line)

    def order_step(self) -> None:
        """Add converted comics to the reading order.

        Controlled by READING_ORDER_ENABLED in config.py (default True) and
        overridden per-run by --order / --no-order. When enabled, runs
        `order.sh new <converted files> --json` automatically. When disabled,
        skips without asking.
        """
        # Explicit CLI flags win over config:
        #   --order      -> enable  (even if config says False)
        #   --no-order   -> disable (even if config says True)
        if self.args.no_order:
            enabled = False
        elif self.args.order:
            enabled = True
        else:
            enabled = reading_order_enabled()

        if not enabled:
            log("[-->] reading-order step disabled (READING_ORDER_ENABLED=False or --no-order)")
            return
        if not self.converted:
            log("[-->] nothing converted — skipping reading order")
            return
        log("\n=== Reading order ===")
        code, out = self.cli("order.sh", "new", *self.converted, "--json", timeout=600)
        log(out.strip())
        if code != 0:
            self.needs_attention.append("reading order: order.sh new failed")

    # ---------------------------------------------------------------- summary ----

    def summary(self) -> int:
        log("\n=== Session summary ===")
        log(f"batches: {self.batches} · researched {self.counts['researched']} · "
            f"converted {self.counts['converted']} · skipped {self.counts['skipped']} · "
            f"errors {self.counts['errors']}")
        log(f"VISION_MODE: {self.vision}")
        if self.needs_attention:
            log("Items needing attention:")
            for item in self.needs_attention:
                log(f"  - {item}")
            return 2
        log("Items needing attention: none")
        return 0


def main(argv: list[str]) -> int:
    if not os.environ.get("DC_RUN_ID"):
        os.environ["DC_RUN_ID"] = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    parser = argparse.ArgumentParser(description="comic-flow-ai pipeline (no agent).")
    parser.add_argument("command", nargs="?", default="process",
                        choices=("process", "status"))
    parser.add_argument("--source", default="", help="download from this link first")
    parser.add_argument("--max-batches", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--no-vision", action="store_true")
    parser.add_argument("--no-komga", action="store_true")
    parser.add_argument("--order", action="store_true", default=None,
                        help="enable the reading-order guide after converting (overrides config)")
    parser.add_argument("--no-order", action="store_true", default=False,
                        help="disable the reading-order guide after converting (overrides config)")
    parser.add_argument("--wiki-prefix", default="",
                        help="Fandom page prefix, e.g. Batman_Vol_1_")
    parser.add_argument("--no-wiki-fix", action="store_true",
                        help="never look up the Fandom prefix automatically")
    parser.add_argument("--retry", action="store_true",
                        help="ignore the failure block on queue.sh next")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    pipeline = Pipeline(args)
    try:
        if args.command == "status":
            pipeline.vision_mode()
            pipeline.status()
            return 0
        return pipeline.run()
    except KeyboardInterrupt:
        log("\n[WARN] interrupted — rerun and the queue resumes where it stopped")
        return 130


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
