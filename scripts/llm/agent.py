"""
agent.py — the tool-calling loop that replaces an OpenCode agent run.

`@issue-researcher`, `@order-planner` and the cover reader were OpenCode agents:
a system prompt (their skill), a user message (the brief) and a model free to call
tools until it answered. This module is exactly that loop, on top of
`client.chat` + `tools.execute`, with no runtime dependency.

Usage:
    from scripts.llm.agent import run

    final = run(system=PROMPT, prompt=brief, max_steps=30,
                transcript=".data/logs/transcripts/research-001.jsonl",
                on_event=lambda ev, data: print(ev, data))

Events passed to `on_event`: `start`, `step`, `tool`, `tool_result`, `end`, `error`.

Exit contract of the callers: the returned string is the model's final message
(its `RESULT` block, in the project's convention).
"""

from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.llm import client  # noqa: E402
from scripts.llm import tools as tools_mod  # noqa: E402
from scripts.logger import get_logger as _get_logger  # noqa: E402


class AgentError(RuntimeError):
    """The loop could not produce a final answer (step limit, empty turn, …)."""


def _emit(on_event, event: str, data: dict | None = None) -> None:
    if on_event:
        try:
            on_event(event, data or {})
        except Exception:  # noqa: BLE001 - progress logging must never break a run
            pass


def _append(transcript_path: str | None, record: dict) -> None:
    if not transcript_path:
        return
    try:
        os.makedirs(os.path.dirname(os.path.abspath(transcript_path)), exist_ok=True)
        with open(transcript_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def run(
    system: str,
    prompt: str,
    schemas: list | None = None,
    executor=None,
    model: str | None = None,
    max_steps: int = 30,
    max_tokens: int | None = None,
    transcript: str | None = None,
    on_event=None,
) -> str:
    """Run one agent to completion and return its final text."""
    schemas = tools_mod.SCHEMAS if schemas is None else schemas
    executor = tools_mod.execute if executor is None else executor

    messages: list = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    alog = _get_logger("llm_agent")
    alog.step(f"agent start model={model or 'default'} max_steps={max_steps}",
              console=False)
    _emit(on_event, "start", {"model": model, "steps": max_steps})
    _append(transcript, {"event": "start", "model": model, "prompt": prompt[:4000]})

    started = time.time()
    for step in range(1, max_steps + 1):
        resp = client.chat(messages, model=model, tools=schemas or None,
                           max_tokens=max_tokens)
        calls = client.tool_calls_of(resp)
        content = client.content_of(resp)

        _append(transcript, {
            "event": "step", "step": step,
            "content": content[:4000],
            "tool_calls": [
                {"name": c["function"]["name"], "arguments": c["function"]["arguments"]}
                for c in calls
            ],
            "finish_reason": client.finish_reason(resp),
        })
        alog.note(f"step {step}: {len(calls)} tool call(s), {len(content)} chars")
        _emit(on_event, "step", {"step": step, "tools": len(calls),
                                 "chars": len(content)})

        if not calls:
            if content.strip():
                alog.ok(f"agent finished in {step} step(s), "
                        f"{time.time() - started:.1f}s", console=False)
                _emit(on_event, "end", {"seconds": round(time.time() - started, 1),
                                        "steps": step})
                _append(transcript, {"event": "end", "seconds": time.time() - started})
                return content
            alog.error(f"agent empty turn at step {step}", console=False)
            raise AgentError(
                f"model returned neither content nor tool calls "
                f"(finish_reason={client.finish_reason(resp)!r}, step {step})"
            )

        messages.append({"role": "assistant", "content": content or None,
                         "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            raw_args = call["function"]["arguments"]
            try:
                arguments = (json.loads(raw_args) if isinstance(raw_args, str)
                             else (raw_args or {}))
            except ValueError:
                arguments = {"__raw__": raw_args}
            alog.note(f"step {step} tool={name}")
            _emit(on_event, "tool", {"step": step, "name": name})
            try:
                output = executor(name, arguments)
                status = "ok"
            except tools_mod.ToolError as exc:
                output = f"ERROR: {exc}"
                status = "refused"
                alog.warn(f"step {step} tool={name} refused: {exc}", console=False)
            except Exception as exc:  # noqa: BLE001 - failures are model feedback
                output = f"ERROR: {type(exc).__name__}: {exc}"
                status = "failed"
                alog.error(f"step {step} tool={name} failed: {exc}", console=False)
            _append(transcript, {"event": "tool", "step": step, "name": name,
                                 "status": status, "output": output[:4000]})
            _emit(on_event, "tool_result", {"step": step, "name": name,
                                            "status": status})
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "name": name,
                "content": output,
            })

    alog.error(f"agent step limit reached ({max_steps})", console=False)
    raise AgentError(f"step limit reached ({max_steps}) without a final answer")
