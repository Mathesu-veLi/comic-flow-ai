"""
tools.py — the tool surface of the agentic scripts (bash, read, write, web).

OpenCode handed its agents `bash`/`read`/`write`/`websearch`/`webfetch`; this
module is the same surface, implemented here so the pipeline runs without any
agent runtime. The permission rules from the old agent frontmatter are kept:
`config.py` is never read, never written and never named by a command.

Usage:
    from scripts.llm.tools import SCHEMAS, execute

    for call in tool_calls_of(resp):
        output = execute(call["function"]["name"],
                         json.loads(call["function"]["arguments"]))
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MAX_OUTPUT = 12_000          # characters returned to the model per tool call
BASH_TIMEOUT = 600           # seconds

DENY_RE = re.compile(r"(^|[/\s])(config\.py|\.env)\b(?!\.example)")

from scripts.logger import get_logger as _get_logger  # noqa: E402

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": (
                "Run a shell command from the project root and return its "
                "stdout/stderr. Use the scripts/cli/*.sh wrappers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The command line."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read",
            "description": "Read a text file and return its content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path."},
                    "offset": {"type": "integer", "description": "First line (1-based)."},
                    "limit": {"type": "integer", "description": "Max lines to return."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write",
            "description": "Write a whole text file (creates parent directories).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path."},
                    "content": {"type": "string", "description": "Full file content."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit",
            "description": "Replace one exact snippet in a text file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path."},
                    "old": {"type": "string", "description": "Exact text to replace."},
                    "new": {"type": "string", "description": "Replacement text."},
                },
                "required": ["path", "old", "new"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "websearch",
            "description": "Web search (Brave/Bing). Returns numbered results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "description": "Max results (default 8)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "webfetch",
            "description": "Fetch a URL and return readable text (truncated).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
]


class ToolError(RuntimeError):
    """A tool refused the call or failed; the message goes back to the model."""


def _deny(path: str) -> None:
    if DENY_RE.search(path.replace("\\", "/")):
        _get_logger("llm_tools").warn(f"tool access denied: {path}", console=False)
        raise ToolError(f"access denied: {path}")


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n[... truncated {len(text) - MAX_OUTPUT} chars]"


def _run_bash(command: str) -> str:
    if DENY_RE.search(command):
        raise ToolError("access denied: config.py and .env must never be named in a command")
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=BASH_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"command timed out after {BASH_TIMEOUT}s") from None
    out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    if proc.returncode != 0:
        out += f"\n[exit code {proc.returncode}]"
    return _truncate(out.strip()) or "(no output)"


def _read(path: str, offset: int = 1, limit: int | None = None) -> str:
    _deny(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError as exc:
        raise ToolError(f"{path}: {exc}") from None
    start = max(0, offset - 1)
    end = len(lines) if limit is None else start + max(0, limit)
    chunk = lines[start:end]
    if not chunk:
        return f"(file has {len(lines)} lines; requested {start + 1}..{end})"
    body = "".join(chunk)
    if start:
        body = f"[lines {start + 1}-{start + len(chunk)} of {len(lines)}]\n" + body
    return _truncate(body)


def _write(path: str, content: str) -> str:
    _deny(path)
    parent = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
    except OSError as exc:
        raise ToolError(f"{path}: {exc}") from None
    return f"wrote {len(content)} chars to {path}"


def _edit(path: str, old: str, new: str) -> str:
    _deny(path)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise ToolError(f"{path}: {exc}") from None
    if old not in text:
        raise ToolError(f"{path}: snippet not found (read the file and copy it exactly)")
    if text.count(old) > 1:
        raise ToolError(f"{path}: snippet appears {text.count(old)} times — add context")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(old, new, 1))
    return f"edited {path}"


def _websearch(query: str, limit: int = 8) -> str:
    script = os.path.join(ROOT, "scripts", "cli", "search.sh")
    try:
        proc = subprocess.run(
            ["bash", script, "-n", str(max(1, min(int(limit), 20))), query],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=90,
        )
    except (subprocess.TimeoutExpired, ValueError):
        raise ToolError("websearch timed out") from None
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0 and not out:
        raise ToolError(f"websearch failed (exit {proc.returncode})")
    return _truncate(out) or "(no results)"


def _webfetch(url: str) -> str:
    if not re.match(r"^https?://", url, flags=re.I):
        raise ToolError("only http(s) URLs are allowed")
    from scripts import web

    try:
        return _truncate(web.fetch_text(url))
    except Exception as exc:  # noqa: BLE001 - every failure goes back to the model
        raise ToolError(f"webfetch failed: {exc}") from None


def execute(name: str, arguments: dict | str) -> str:
    """Run one tool call. Raises ToolError with a model-readable message."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            raise ToolError(f"invalid JSON arguments: {arguments[:200]}") from None
    tlog = _get_logger("llm_tools")
    preview = ""
    if name == "bash":
        preview = str(arguments.get("command", ""))[:160]
    elif "url" in arguments:
        preview = str(arguments.get("url", ""))[:160]
    elif "query" in arguments:
        preview = str(arguments.get("query", ""))[:160]
    elif "path" in arguments:
        preview = str(arguments.get("path", ""))[:160]
    tlog.step(f"tool {name} {preview}".rstrip(), console=False)
    try:
        if name == "bash":
            return _run_bash(arguments["command"])
        if name == "read":
            return _read(
                arguments["path"],
                int(arguments.get("offset") or 1),
                arguments.get("limit"),
            )
        if name == "write":
            return _write(arguments["path"], arguments["content"])
        if name == "edit":
            return _edit(arguments["path"], arguments["old"], arguments["new"])
        if name == "websearch":
            return _websearch(
                arguments["query"], int(arguments.get("limit") or 8)
            )
        if name == "webfetch":
            return _webfetch(arguments["url"])
    except KeyError as exc:
        tlog.error(f"tool {name} missing argument {exc}", console=False)
        raise ToolError(f"{name}: missing argument {exc}") from None
    tlog.error(f"unknown tool: {name}", console=False)
    raise ToolError(f"unknown tool: {name}")
