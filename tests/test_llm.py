"""Regression tests for scripts/llm — settings, client retries, tool loop.

Every test is offline: `urllib.request.urlopen` is faked and the tool executor
is scripted, so the suite never touches the gateway.
"""

import io
import json
import os
import sys
import urllib.error
import urllib.request

import pytest

from scripts.llm import agent, client, settings as settings_mod
from scripts.llm import tools as tools_mod


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def headers(self):
        return {}


def _http_error(code, body="boom", headers=None):
    return urllib.error.HTTPError(
        "https://example.invalid", code, body, headers or {}, io.BytesIO(body.encode())
    )


# ---------------------------------------------------------------- settings ----

def test_load_env_parses_file_without_overwriting_real_vars(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nLLM_MODEL="quoted/model"\nLLM_BASE_URL=https://x.y/v1\n'
        "EMPTY=\nBAD LINE WITHOUT EQUALS\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_MODEL", "real/model")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)   # other tests may have loaded .env
    settings_mod._loaded = False
    try:
        settings_mod.load_env(str(env_file))
        assert settings_mod.get("LLM_MODEL") == "real/model"      # real var wins
        assert settings_mod.get("LLM_BASE_URL") == "https://x.y/v1"
        assert settings_mod.get("MISSING_KEY", "fallback") == "fallback"
    finally:
        settings_mod._loaded = True
        monkeypatch.delenv("LLM_MODEL", raising=False)


def test_settings_auth_header_styles(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_AUTH_HEADER", "authorization")
    cfg = settings_mod.settings()
    assert cfg.auth_value == "Bearer secret"
    assert cfg.headers["Authorization"] == "Bearer secret"

    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    cfg = settings_mod.settings()
    assert cfg.auth_value == "secret"
    assert cfg.headers["x-api-key"] == "secret"


def test_configured_is_false_without_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    settings_mod._loaded = True   # do not read the repo .env in this test
    assert settings_mod.configured() is False


# ------------------------------------------------------------------ client ----

def test_chat_retries_503_then_succeeds(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req)
        if len(calls) < 3:
            raise _http_error(503, "content safety screening is temporarily unavailable")
        return FakeResponse(json.dumps(
            {"choices": [{"message": {"content": "PONG"}, "finish_reason": "stop"}]}
        ).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    monkeypatch.setenv("LLM_MAX_RETRIES", "3")
    monkeypatch.setattr(client.time, "sleep", lambda *_: None)

    resp = client.chat([{"role": "user", "content": "hi"}])
    assert client.content_of(resp) == "PONG"
    assert len(calls) == 3


def test_chat_does_not_retry_client_errors(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req)
        raise _http_error(400, "bad request")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("LLM_API_KEY", "k")

    with pytest.raises(client.LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert excinfo.value.status == 400
    assert len(calls) == 1


def test_chat_posts_auth_header_model_and_tools(monkeypatch):
    seen_headers = {}
    captured = []

    def fake_urlopen(req, timeout=None):
        seen_headers.update(req.headers)
        captured.append(req.data)
        return FakeResponse(b'{"choices":[{"message":{"content":"ok"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("LLM_API_KEY", "secret-123")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")

    client.chat([{"role": "user", "content": "hi"}], model="some/model",
                tools=[{"type": "function"}])
    assert any(v == "secret-123" for v in seen_headers.values())
    body = json.loads(captured[0])
    assert body["model"] == "some/model"
    assert body["messages"][0]["role"] == "user"
    assert body["tools"] == [{"type": "function"}]


def test_chat_without_key_raises_before_any_request(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    settings_mod._loaded = True
    with pytest.raises(client.LLMError, match="LLM_API_KEY"):
        client.chat([{"role": "user", "content": "hi"}])


# ------------------------------------------------------------- extract_json ----

@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": [1, 2]}\n```', {"a": [1, 2]}),
        ('prefix prose {"nested": {"b": 2}} suffix', {"nested": {"b": 2}}),
        ("[1, 2, 3]", [1, 2, 3]),
        ('text before [{"x": 1}] after', [{"x": 1}]),
    ],
)
def test_extract_json(text, expected):
    assert client.extract_json(text) == expected


def test_extract_json_raises_on_garbage():
    with pytest.raises(ValueError):
        client.extract_json("no json here")


# -------------------------------------------------------------------- tools ----

def test_tools_refuse_config_py(tmp_path):
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("read", {"path": str(tmp_path / "config.py")})
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("bash", {"command": "cat config.py"})
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("write", {"path": "/tmp/x/config.py", "content": "x"})


def test_tools_refuse_dotenv_but_allow_example(tmp_path):
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("read", {"path": "/project/.env"})
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("bash", {"command": "cat .env"})
    with pytest.raises(tools_mod.ToolError, match="denied"):
        tools_mod.execute("write", {"path": "/project/.env", "content": "x"})
    example = tmp_path / ".env.example"
    example.write_text("LLM_MODEL=x\n", encoding="utf-8")
    assert "LLM_MODEL" in tools_mod.execute("read", {"path": str(example)})


def test_tools_write_then_read(tmp_path):
    path = str(tmp_path / "sub" / "artifact.json")
    out = tools_mod.execute("write", {"path": path, "content": '{"ok": true}'})
    assert "wrote" in out
    assert tools_mod.execute("read", {"path": path}) == '{"ok": true}'


def test_tools_unknown_and_missing_args():
    with pytest.raises(tools_mod.ToolError, match="unknown tool"):
        tools_mod.execute("nope", {})
    with pytest.raises(tools_mod.ToolError, match="missing argument"):
        tools_mod.execute("read", {})


def test_tools_bash_reports_exit_code():
    out = tools_mod.execute("bash", {"command": "echo out; echo err >&2; exit 3"})
    assert "out" in out and "err" in out and "exit code 3" in out


# -------------------------------------------------------------------- agent ----

def test_agent_loop_calls_tool_then_answers(monkeypatch):
    turns = [
        {"choices": [{
            "message": {"content": None, "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "bash", "arguments": '{"command": "echo hi"}'},
            }]},
            "finish_reason": "tool_calls",
        }]},
        {"choices": [{"message": {"content": "RESULT ok"}, "finish_reason": "stop"}]},
    ]
    seen = []

    def fake_chat(messages, **kwargs):
        seen.append([dict(m) for m in messages])
        return turns.pop(0)

    executed = []

    def fake_exec(name, args):
        executed.append((name, args))
        return "hi"

    monkeypatch.setattr(client, "chat", fake_chat)
    final = agent.run(system="sys", prompt="do it", executor=fake_exec,
                       schemas=[])
    assert final == "RESULT ok"
    assert executed == [("bash", {"command": "echo hi"})]
    # the tool output went back as a role=tool message
    assert seen[-1][-1]["role"] == "tool"
    assert seen[-1][-1]["content"] == "hi"


def test_agent_loop_writes_transcript(tmp_path, monkeypatch):
    path = str(tmp_path / "t.jsonl")
    monkeypatch.setattr(client, "chat", lambda *a, **k: {
        "choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]
    })
    agent.run(system="s", prompt="p", executor=lambda n, a: "", schemas=[],
              transcript=path)
    lines = [json.loads(l) for l in open(path, encoding="utf-8")]
    assert lines[0]["event"] == "start"
    assert lines[-1]["event"] == "end"


def test_agent_loop_raises_on_step_limit(monkeypatch):
    monkeypatch.setattr(client, "chat", lambda *a, **k: {
        "choices": [{
            "message": {"content": None, "tool_calls": [{
                "id": "c", "type": "function",
                "function": {"name": "bash", "arguments": "{}"},
            }]},
            "finish_reason": "tool_calls",
        }]
    })
    with pytest.raises(agent.AgentError, match="step limit"):
        agent.run(system="s", prompt="p", executor=lambda n, a: "ok",
                  schemas=[], max_steps=3)


def test_agent_loop_raises_on_empty_turn(monkeypatch):
    monkeypatch.setattr(client, "chat", lambda *a, **k: {
        "choices": [{"message": {"content": "  "}, "finish_reason": "length"}]
    })
    with pytest.raises(agent.AgentError, match="neither content nor tool calls"):
        agent.run(system="s", prompt="p", executor=lambda n, a: "", schemas=[])


# --------------------------------------------------------------- vision cfg ----

def test_vision_uses_openrouter_endpoint_and_numbered_key(monkeypatch, tmp_path):
    settings_mod._loaded = True
    monkeypatch.setenv("LLM_BASE_URL", "https://main.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "main-key")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    monkeypatch.setenv("LLM_VISION_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("LLM_VISION_MODEL", "google/gemma-4-31b-it:free")
    monkeypatch.setenv("LLM_VISION_API_KEY_1", "or-key")
    monkeypatch.delenv("LLM_VISION_API_KEY", raising=False)
    monkeypatch.delenv("LLM_VISION_AUTH_HEADER", raising=False)

    img = tmp_path / "probe.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = {k.lower(): v for k, v in req.headers.items()}
        captured["body"] = json.loads(req.data)
        return FakeResponse(b'{"choices":[{"message":{"content":"AB123"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = client.vision("read the code", [str(img)])
    assert out == "AB123"
    assert captured["url"].startswith(
        "https://openrouter.ai/api/v1/chat/completions")
    headers = captured["headers"]
    assert headers.get("authorization") == "Bearer or-key"
    assert "x-api-key" not in headers
    assert captured["body"]["model"] == "google/gemma-4-31b-it:free"


def test_vision_falls_back_to_main_endpoint(monkeypatch):
    settings_mod._loaded = True
    monkeypatch.setenv("LLM_BASE_URL", "https://main.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "main-key")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    monkeypatch.delenv("LLM_VISION_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_VISION_API_KEY", raising=False)
    monkeypatch.delenv("LLM_VISION_AUTH_HEADER", raising=False)
    cfg = settings_mod.settings()
    assert cfg.vision_base_url == "https://main.example/v1"
    assert cfg.vision_api_key == "main-key"
    assert cfg.vision_auth_header == "x-api-key"
    assert cfg.vision_headers["x-api-key"] == "main-key"


def test_vision_uses_groq_endpoint_and_numbered_key(monkeypatch, tmp_path):
    settings_mod._loaded = True
    monkeypatch.setenv("LLM_BASE_URL", "https://main.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "main-key")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    monkeypatch.setenv("LLM_VISION_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_VISION_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("LLM_VISION_API_KEY_1", "gsk-test")
    monkeypatch.delenv("LLM_VISION_API_KEY", raising=False)
    monkeypatch.delenv("LLM_VISION_AUTH_HEADER", raising=False)

    img = tmp_path / "probe.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = {k.lower(): v for k, v in req.headers.items()}
        return FakeResponse(b'{"choices":[{"message":{"content":"AB123"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    out = client.vision("read the code", [str(img)])
    assert out == "AB123"
    assert captured["url"].startswith("https://api.groq.com/openai/v1/chat/completions")
    assert captured["headers"].get("authorization") == "Bearer gsk-test"
    assert captured["headers"].get("user-agent") == "dc-comics-ai/1.0"
    assert "x-api-key" not in captured["headers"]


def test_headers_include_user_agent(monkeypatch):
    settings_mod._loaded = True
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    cfg = settings_mod.settings()
    assert cfg.headers["User-Agent"] == "dc-comics-ai/1.0"
    assert cfg.headers["x-api-key"] == cfg.api_key


# ----------------------------------------------------------- key rotation ----

def _clear_keys(monkeypatch):
    settings_mod._loaded = True
    for name in list(os.environ):
        if (name.startswith("LLM_API_KEY_") or name.startswith("LLM_VISION_API_KEY")
                or name in ("LLM_API_KEY", "LLM_VISION_API_KEY", "OPENROUTER_API_KEY",
                            "GOOGLE_GENERATIVE_AI_API_KEY", "GROQ_API_KEY")):
            monkeypatch.delenv(name, raising=False)


def test_numbered_text_keys_sorted_numeric_and_deduped(monkeypatch):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_API_KEY_10", "k10")
    monkeypatch.setenv("LLM_API_KEY_2", "k2")
    monkeypatch.setenv("LLM_API_KEY_1", "k1")
    monkeypatch.setenv("LLM_API_KEY", "legacy")
    monkeypatch.setenv("LLM_API_KEY_3", "k1")  # duplicate ignored
    cfg = settings_mod.settings()
    assert cfg.api_keys == ("k1", "k2", "k10", "legacy")
    assert cfg.api_key == "k1"


def test_numbered_vision_keys_fall_back_to_text_key_at_same_index(monkeypatch):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_BASE_URL", "https://ai-gateway.kilo.ai/api/v1")
    monkeypatch.setenv("LLM_AUTH_HEADER", "x-api-key")
    monkeypatch.setenv("LLM_VISION_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_API_KEY_1", "text-1")
    monkeypatch.setenv("LLM_API_KEY_2", "text-2")
    monkeypatch.setenv("LLM_API_KEY_3", "text-3")
    monkeypatch.setenv("LLM_VISION_API_KEY_1", "vision-1")
    monkeypatch.setenv("LLM_VISION_API_KEY_2", "")
    cfg = settings_mod.settings()
    assert cfg.api_keys == ("text-1", "text-2", "text-3")
    assert cfg.vision_api_keys == ("vision-1", "text-2", "text-3")
    assert cfg.vision_api_key == "vision-1"
    assert cfg.vision_auth_header == "authorization"
    vcfg = cfg.vision_settings()
    assert vcfg.api_keys == cfg.vision_api_keys
    assert vcfg.api_key == "vision-1"
    assert vcfg.headers["Authorization"] == "Bearer vision-1"


def test_provider_specific_key_variables_are_ignored(monkeypatch):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_VISION_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("GOOGLE_GENERATIVE_AI_API_KEY", "google-key")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-key")
    cfg = settings_mod.settings()
    assert cfg.api_keys == ()
    assert cfg.vision_api_keys == ()
    assert cfg.api_key == ""
    assert cfg.vision_api_key == ""


@pytest.mark.parametrize("status", [401, 403, 429])
def test_chat_rotates_key_on_rejected_or_rate_limited_key(monkeypatch, status):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_AUTH_HEADER", "authorization")
    monkeypatch.setenv("LLM_API_KEY_1", "key-one")
    monkeypatch.setenv("LLM_API_KEY_2", "key-two")
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.headers.get("Authorization"))
        if len(seen) == 1:
            raise _http_error(status, "key rejected")
        return FakeResponse(b'{"choices":[{"message":{"content":"PONG"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda *_: None)
    resp = client.chat([{"role": "user", "content": "hi"}])
    assert client.content_of(resp) == "PONG"
    assert seen == ["Bearer key-one", "Bearer key-two"]


def test_chat_tries_all_keys_and_reports_last_error(monkeypatch):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_AUTH_HEADER", "authorization")
    monkeypatch.setenv("LLM_API_KEY_1", "key-one")
    monkeypatch.setenv("LLM_API_KEY_2", "key-two")
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.headers.get("Authorization"))
        raise _http_error(401, "bad key")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(client.LLMError) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert excinfo.value.status == 401
    assert seen == ["Bearer key-one", "Bearer key-two"]


def test_chat_503_exhausts_retries_then_moves_to_next_key(monkeypatch):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_AUTH_HEADER", "authorization")
    monkeypatch.setenv("LLM_API_KEY_1", "key-one")
    monkeypatch.setenv("LLM_API_KEY_2", "key-two")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.headers.get("Authorization"))
        if len(seen) < 3:
            raise _http_error(503, "down")
        return FakeResponse(b'{"choices":[{"message":{"content":"PONG"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda *_: None)
    resp = client.chat([{"role": "user", "content": "hi"}])
    assert client.content_of(resp) == "PONG"
    assert seen == ["Bearer key-one", "Bearer key-one", "Bearer key-two"]


def test_vision_rotates_numbered_vision_keys(monkeypatch, tmp_path):
    _clear_keys(monkeypatch)
    monkeypatch.setenv("LLM_VISION_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_VISION_API_KEY_1", "gsk-one")
    monkeypatch.setenv("LLM_VISION_API_KEY_2", "gsk-two")
    img = tmp_path / "probe.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    seen = []

    def fake_urlopen(req, timeout=None):
        seen.append((req.full_url, req.headers.get("Authorization")))
        if len(seen) == 1:
            raise _http_error(429, "rate limited")
        return FakeResponse(b'{"choices":[{"message":{"content":"OK"}}]}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda *_: None)
    assert client.vision("read", [str(img)]) == "OK"
    assert seen[0][0].startswith("https://api.groq.com/openai/v1/chat/completions")
    assert [auth for _, auth in seen] == ["Bearer gsk-one", "Bearer gsk-two"]
