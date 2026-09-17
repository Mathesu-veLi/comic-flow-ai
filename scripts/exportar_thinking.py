"""
exportar_thinking.py — Dump one session's reasoning / tool-call transcript to Markdown.

Why: an @issue-researcher run can take 10+ minutes with nothing visible of where
the time goes. opencode persists every part of a session (reasoning blocks, tool
calls, per-step token counts) in its SQLite store; this reads ONE session and
writes it out in chronological order, so you can see exactly why a run was slow.

Usage:
    python3 scripts/exportar_thinking.py <session_id> [--out FILE] [--full]
    python3 scripts/exportar_thinking.py --latest [--agent issue-researcher] [--out FILE]

    <session_id>   a session id (ses_…). If it is a parent (a batch orchestrating
                   several subagents), the newest child is exported instead.
    --latest       most recently updated session, optionally filtered by --agent
    --out FILE     write here instead of stdout
    --full         do not truncate tool outputs / inputs (default: 400 / 300 chars)
    --no-tools     reasoning only

Exit codes: 0 ok · 1 error/not found.
"""

import argparse
import datetime as _dt
import json
import os
import sqlite3
import sys

DB = os.path.expanduser("~/.local/share/opencode/opencode.db")
TOOL_OUT_MAX = 400
TOOL_IN_MAX = 300


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _connect() -> sqlite3.Connection:
    if not os.path.exists(DB):
        raise SystemExit(f"ERRO: opencode store não encontrado: {DB}")
    # read-only: never touch the live store
    return sqlite3.connect(f"file:{DB}?mode=ro", uri=True)


def _resolve(conn, args) -> str:
    if args.latest:
        sql = "SELECT id FROM session"
        where, params = [], []
        if args.agent:
            where.append("agent = ?")
            params.append(args.agent)
        sql += (" WHERE " + " AND ".join(where)) if where else ""
        sql += " ORDER BY time_updated DESC LIMIT 1"
        row = conn.execute(sql, params).fetchone()
        if not row:
            raise SystemExit(f"ERRO: nenhuma session{' do agente ' + args.agent if args.agent else ''}")
        return row[0]

    sid = args.session_id
    # a parent batch session -> newest child (the subagent we actually want)
    kids = conn.execute(
        "SELECT id FROM session WHERE parent_id = ? ORDER BY time_updated DESC", (sid,)).fetchall()
    if kids:
        _log(f"session {sid} é pai — exportando a child mais recente {kids[0][0]} "
             f"({len(kids)} child(s) no total)")
        sid = kids[0][0]
    return sid


def _session(conn, sid: str):
    row = conn.execute(
        "SELECT agent, model, title, directory, time_created, time_updated,"
        " tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write"
        " FROM session WHERE id = ?", (sid,)).fetchone()
    if not row:
        raise SystemExit(f"ERRO: session não encontrada: {sid}")
    return dict(zip(
        ("agent", "model", "title", "directory", "time_created", "time_updated",
         "tokens_input", "tokens_output", "tokens_reasoning",
         "tokens_cache_read", "tokens_cache_write"), row))


def _parts(conn, sid: str) -> list:
    out = []
    for data, tc in conn.execute(
            "SELECT data, time_created FROM part WHERE session_id = ? ORDER BY time_created", (sid,)):
        try:
            o = json.loads(data)
        except (ValueError, TypeError):
            continue
        o["_t"] = tc
        out.append(o)
    return out


def _iso(ms: int) -> str:
    return _dt.datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S")


def _short(text: str, limit: int, full: bool) -> str:
    text = (text or "").strip()
    if full or len(text) <= limit:
        return text
    return text[:limit] + f"\n… [{len(text) - limit} chars truncados — use --full]"


def _steps(parts: list, fallback_end: int) -> tuple:
    """Split parts into (preamble, steps).

    The preamble is everything before the first step-start (the dispatch prompt,
    plus any latency between it and the first token) — it is NOT a step, or it
    would swallow the whole session duration. Each step runs step-start …
    step-finish; a missing end falls back to the next step's start, else the
    session end.
    """
    preamble, steps, cur = [], [], None
    for p in parts:
        t = p.get("type")
        if t == "step-start":
            cur = {"start": p["_t"], "items": [], "tokens": {}, "reason": "", "end": None}
            steps.append(cur)
        elif cur is None:
            preamble.append(p)
        elif t in ("reasoning", "tool", "text"):
            cur["items"].append(p)
        elif t == "step-finish":
            cur["end"] = p["_t"]
            cur["tokens"] = p.get("tokens") or {}
            cur["reason"] = p.get("reason") or ""

    for i, s in enumerate(steps):
        if s["end"] is None:
            s["end"] = steps[i + 1]["start"] if i + 1 < len(steps) else fallback_end
        s["ms"] = max(0, s["end"] - s["start"])
    return preamble, steps


def _modelo(s) -> str:
    """`session.model` is stored as JSON text: {'providerID': …, 'id'/'modelID': …}."""
    m = s.get("model")
    if isinstance(m, str):
        try:
            m = json.loads(m)
        except ValueError:
            return m or "—"
    if isinstance(m, dict):
        return f"{m.get('providerID', '?')}/{m.get('modelID') or m.get('id') or '?'}"
    return str(m or "—")


def render(sid: str, s: dict, preamble: list, steps: list, full: bool, tools: bool) -> str:
    dur_ms = max(0, s["time_updated"] - s["time_created"])
    n_reason = sum(1 for st in steps for i in st["items"] if i.get("type") == "reasoning")
    n_tool = sum(1 for st in steps for i in st["items"] if i.get("type") == "tool")

    L = [
        f"# Thinking — {s['agent'] or 'session'} `{sid}`",
        "",
        f"- **título:** {s['title'] or '—'}",
        f"- **modelo:** {_modelo(s)}",
        f"- **início:** {_iso(s['time_created'])} · **fim:** {_iso(s['time_updated'])}"
        f" · **duração:** {dur_ms / 1000:.0f}s",
        f"- **steps:** {len(steps)} · **reasoning:** {n_reason} blocos"
        f" · **tool calls:** {n_tool}",
        f"- **tokens:** in {s['tokens_input']:,} · out {s['tokens_output']:,}"
        f" · **reasoning {s['tokens_reasoning']:,}**"
        f" · cache read {s['tokens_cache_read']:,} · cache write {s['tokens_cache_write']:,}",
        "",
    ]

    if preamble:
        first = steps[0]["start"] if steps else s["time_updated"]
        gap = max(0, first - preamble[0]["_t"])
        L += ["## Antes do step 1", "",
              f"Latência dispatch → 1ª atividade: **{gap / 1000:.1f}s**", ""]
        for it in preamble:
            if it.get("type") == "text":
                L += ["**input**", "", (it.get("text") or "").strip(), ""]

    if steps:
        L += ["## Onde foi o tempo", "",
              "| step | duração | reasoning tok | tool calls | motivo do fim |",
              "|---:|---:|---:|---:|---|"]
        ranked = sorted(enumerate(steps, 1), key=lambda kv: -kv[1]["ms"])
        for idx, st in ranked:
            rt = (st.get("tokens") or {}).get("reasoning", 0)
            nt = sum(1 for i in st["items"] if i.get("type") == "tool")
            L.append(f"| {idx} | {st['ms'] / 1000:.1f}s | {rt:,} | {nt} | {st['reason'] or '—'} |")
        total = sum(st["ms"] for st in steps) or 1
        L += ["", f"Soma dos steps: {total / 1000:.0f}s"
              f" (duração da session: {dur_ms / 1000:.0f}s)", ""]

    L.append("## Transcript (cronológico)")
    for idx, st in enumerate(steps, 1):
        L += ["", f"### Step {idx} — {st['ms'] / 1000:.1f}s"
              f" · reasoning {(st.get('tokens') or {}).get('reasoning', 0):,} tok"
              + (f" · fim: {st['reason']}" if st["reason"] else ""), ""]
        for it in st["items"]:
            t = it.get("type")
            if t == "reasoning":
                ms = (it.get("time") or {}).get("end", 0) - (it.get("time") or {}).get("start", 0)
                L.append(f"**thinking** ({max(0, ms) / 1000:.1f}s)")
                L += ["", "> " + (it.get("text") or "").strip().replace("\n", "\n> "), ""]
            elif t == "text":
                L += [f"**saída**", "", (it.get("text") or "").strip(), ""]
            elif t == "tool" and tools:
                stt = it.get("state") or {}
                inp = _short(json.dumps(stt.get("input") or {}, ensure_ascii=False),
                             TOOL_IN_MAX, full)
                out = _short(str(stt.get("output") or ""), TOOL_OUT_MAX, full)
                L += [f"**tool** `{it.get('tool')}` [{stt.get('status', '?')}]",
                      "", "```json", inp, "```", ""]
                if out:
                    L += ["```", out, "```", ""]
    return "\n".join(L) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description="Export one session's reasoning transcript to Markdown.")
    p.add_argument("session_id", nargs="?", default="", help="ses_… (or use --latest)")
    p.add_argument("--latest", action="store_true", help="most recently updated session")
    p.add_argument("--agent", default="", help="with --latest: filter by agent name")
    p.add_argument("--out", default="", help="write to FILE instead of stdout")
    p.add_argument("--full", action="store_true", help="do not truncate tool input/output")
    p.add_argument("--no-tools", action="store_true", help="reasoning only")
    args = p.parse_args()

    if not args.session_id and not args.latest:
        p.error("passe um session_id ou use --latest")

    try:
        conn = _connect()
        sid = _resolve(conn, args)
        s = _session(conn, sid)
        preamble, steps = _steps(_parts(conn, sid), s["time_updated"])
        conn.close()
    except sqlite3.Error as exc:
        _log(f"ERRO: sqlite: {exc}")
        return 1

    md = render(sid, s, preamble, steps, args.full, not args.no_tools)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(md)
        _log(f"OK {sid} -> {args.out} ({len(md):,} bytes)")
    else:
        sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
