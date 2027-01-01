"""External battery (section 4) coverage across the 3 gateway API adapters.

Drives the REAL FastAPI endpoint handlers (adaptadores reais) with only
server.MuseClient replaced by a scripted fake (no network, no credentials):
- OpenAI Chat Completions: /v1/chat/completions (server.oa_chat)
- Anthropic Messages: /v1/messages (server.anthropic_messages)
- OpenAI Responses: /v1/responses (server.responses_api)

NEVER monkeypatches server.run_chat_round or server._run_chat_round_impl so
the real TURN_POLICY-01 recovery policy executes end-to-end.

Coverage summary:
- Non-stream: F01, F02, F06, F08 on all 3 adapters (12 parametrized tests).
- Internal result["incomplete"] signal: 1 direct test on
  server._run_chat_round_impl (endpoints keep an honest stop/end_turn/
  completed finish_reason and do not expose internal orchestrator metadata).
- Streaming (SSE): F01 and F02 on /v1/chat/completions (server.oa_chat
  with stream=True, consuming StreamingResponse.body_iterator). Anthropic
  and Responses SSE streaming are covered in test_vistoria_server.py and
  test_sdk_contract.py.
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
from collections import deque
from pathlib import Path

import pytest
from starlette.requests import Request
from starlette.responses import StreamingResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from server import ConnPool  # noqa: E402

PROMISE = "Vou rodar os testes agora."
FINAL = "Conferi e os 12 testes passaram."
# Literal expectation (not server.TURN_INCOMPLETE_NOTE): the exhaustion
# warning must name the unconfirmed action, the 2 recovery attempts and
# the state check before repeating -- asserting against the product
# constant alone would pass even if its wording regressed.
EXPECTED_INCOMPLETE_NOTE = (
    "[gateway] A execução da ação pendente não foi confirmada após "
    "2 tentativas de retomada. Confira o estado antes de repetir a ação."
)
LONG_PARTIAL = "PARCIAL-LONGO " + "detalhe " * 60
assert len(LONG_PARTIAL) > 400

ADAPTERS = ["openai", "anthropic", "responses"]


class ScriptedMuseClient:
    """Fake MuseClient replaying scripted events; zero network."""

    chat_script: deque = deque()
    continue_script: deque = deque()
    recorded_chats: list = []
    recorded_continues: list = []
    recorded_registrations: list = []
    _sid_seq = 0

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self._vm_id = vm_id or "vm-bateria-adapters-test"
        self._closed = False
        self._gen = 1
        self._reg_lock = asyncio.Lock()
        self._reg_gen = None
        self._reg_commands = None
        self._last_reg_args = None
        self.ws = types.SimpleNamespace(
            state=types.SimpleNamespace(name="OPEN"))

    @classmethod
    def reset(cls) -> None:
        cls.chat_script.clear()
        cls.continue_script.clear()
        cls.recorded_chats.clear()
        cls.recorded_continues.clear()
        cls.recorded_registrations.clear()
        cls._sid_seq = 0

    async def connect(self) -> None:
        self._closed = False

    async def close(self) -> None:
        self._closed = True

    async def open_session(self) -> str:
        ScriptedMuseClient._sid_seq += 1
        return f"sid-bateria-{ScriptedMuseClient._sid_seq}"

    async def _register_device_commands_impl(self, wanted, node_id=None,
                                             display_name=None):
        ScriptedMuseClient.recorded_registrations.append(
            {"wanted": wanted, "node_id": node_id,
             "display_name": display_name})
        return {"ok": True}

    async def _cancel_chat(self, session_id: str) -> None:
        return None

    async def chat(self, session_id: str, prompt: str, items=None):
        ScriptedMuseClient.recorded_chats.append(
            {"session_id": session_id, "prompt": prompt, "items": items})
        events = (list(ScriptedMuseClient.chat_script.popleft())
                  if ScriptedMuseClient.chat_script
                  else _text_events(FINAL))
        for ev in events:
            yield ev

    async def continue_turn(self, session_id: str, invoke_results: list,
                            pre_text: str = ""):
        ScriptedMuseClient.recorded_continues.append(
            {"session_id": session_id,
             "invoke_results": list(invoke_results),
             "pre_text": pre_text})
        events = (list(ScriptedMuseClient.continue_script.popleft())
                  if ScriptedMuseClient.continue_script
                  else _text_events(FINAL))
        for ev in events:
            yield ev


def _text_events(text: str, status: str = "completed") -> list[dict]:
    return [
        {"type": "event", "event": "delta.text_append",
         "payload": {"text": text}},
        {"type": "event", "event": "delta.message_done",
         "payload": {"status": status}},
    ]


def _invoke_event(invoke_id: str, command_id: str = "run_tests",
                  params: dict | None = None) -> dict:
    return {
        "type": "event",
        "event": "client.invoke",
        "payload": {
            "invoke_id": invoke_id,
            "command_id": command_id,
            "params_json": json.dumps(params or {}, ensure_ascii=False),
        },
    }


class _ConnectedRequest(Request):
    async def is_disconnected(self) -> bool:
        return False


def _make_request(body: dict | None = None,
                  path: str = "/v1/chat/completions") -> Request:
    raw = json.dumps(body or {}).encode("utf-8")
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}

    scope = {
        "muse.responses_principal": b"synthetic-adapter",
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": [(b"content-type", b"application/json")],
        "query_string": b"",
    }
    return _ConnectedRequest(scope, receive)


@pytest.fixture()
def gateway_env(monkeypatch, tmp_path):
    ScriptedMuseClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setattr(server, "MuseClient", ScriptedMuseClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    saved_state = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": "k-bateria-test-1234567890",
        "port": 18081,
        "session": "auto",
        "cookies_file": "dummy-cookies.txt",
        "sessions": {},
        "pending_invokes": {},
        "command_names": {},
        "conv_locks": {},
        "pool": pool,
    })
    try:
        yield ScriptedMuseClient
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved_state)


# ----------------------------------------------------------------------
# Protocol helpers
# ----------------------------------------------------------------------

def _endpoint_for(adapter: str):
    if adapter == "openai":
        return "/v1/chat/completions", server.oa_chat
    if adapter == "anthropic":
        return "/v1/messages", server.anthropic_messages
    if adapter == "responses":
        return "/v1/responses", server.responses_api
    raise ValueError(f"unknown adapter: {adapter}")


def _tools_for(adapter: str) -> list[dict]:
    if adapter == "openai":
        return [{
            "type": "function",
            "function": {
                "name": "run_tests",
                "description": "Roda os testes",
                "parameters": {"type": "object", "properties": {}},
            },
        }]
    if adapter == "anthropic":
        return [{
            "name": "run_tests",
            "description": "Roda os testes",
            "input_schema": {"type": "object", "properties": {}},
        }]
    if adapter == "responses":
        return [{
            "type": "function",
            "name": "run_tests",
            "description": "Roda os testes",
            "parameters": {"type": "object", "properties": {}},
        }]
    raise ValueError(f"unknown adapter: {adapter}")


def _make_turn1_body(adapter: str, user_text: str,
                     stream: bool = False) -> dict:
    tools = _tools_for(adapter)
    if adapter == "openai":
        body = {
            "model": "muse",
            "messages": [{"role": "user", "content": user_text}],
            "tools": tools,
        }
    elif adapter == "anthropic":
        body = {
            "model": "muse",
            "max_tokens": 512,
            "messages": [{"role": "user", "content": user_text}],
            "tools": tools,
        }
    elif adapter == "responses":
        body = {
            "model": "muse",
            "input": user_text,
            "tools": tools,
        }
    else:
        raise ValueError(f"unknown adapter: {adapter}")
    if stream:
        body["stream"] = True
    return body


def _make_turn2_body(adapter: str, user_text: str, turn1_data: dict,
                     calls: list[dict],
                     results: list[tuple[str, str]],
                     stream: bool = False) -> dict:
    tools = _tools_for(adapter)
    if adapter == "openai":
        body = {
            "model": "muse",
            "tools": tools,
            "messages": [
                {"role": "user", "content": user_text},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": c["id"],
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": json.dumps(
                                c["arguments"], ensure_ascii=False),
                        },
                    } for c in calls],
                },
                *[{
                    "role": "tool",
                    "tool_call_id": tid,
                    "content": content,
                } for tid, content in results],
            ],
        }
    elif adapter == "anthropic":
        body = {
            "model": "muse",
            "max_tokens": 512,
            "tools": tools,
            "messages": [
                {"role": "user", "content": user_text},
                {
                    "role": "assistant",
                    "content": [{
                        "type": "tool_use",
                        "id": c["id"],
                        "name": c["name"],
                        "input": c["arguments"],
                    } for c in calls],
                },
                {
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": tid,
                        "content": content,
                    } for tid, content in results],
                },
            ],
        }
    elif adapter == "responses":
        body = {
            "model": "muse",
            "tools": tools,
            "previous_response_id": turn1_data["id"],
            "input": [{
                "type": "function_call_output",
                "call_id": tid,
                "output": content,
            } for tid, content in results],
        }
    else:
        raise ValueError(f"unknown adapter: {adapter}")
    if stream:
        body["stream"] = True
    return body


def _extract_calls(adapter: str, data: dict) -> list[dict]:
    if adapter == "openai":
        tcs = data["choices"][0]["message"].get("tool_calls") or []
        return [{
            "id": tc["id"],
            "name": tc["function"]["name"],
            "arguments": json.loads(tc["function"]["arguments"]),
        } for tc in tcs]
    if adapter == "anthropic":
        return [{
            "id": blk["id"],
            "name": blk["name"],
            "arguments": blk["input"],
        } for blk in data.get("content", []) if blk.get("type") == "tool_use"]
    if adapter == "responses":
        return [{
            "id": item["call_id"],
            "name": item["name"],
            "arguments": json.loads(item["arguments"]),
        } for item in data.get("output", [])
            if item.get("type") == "function_call"]
    raise ValueError(f"unknown adapter: {adapter}")


def _extract_text(adapter: str, data: dict) -> str:
    if adapter == "openai":
        return data["choices"][0]["message"].get("content") or ""
    if adapter == "anthropic":
        return "".join(
            blk.get("text", "")
            for blk in data.get("content", [])
            if blk.get("type") == "text"
        )
    if adapter == "responses":
        parts = []
        for item in data.get("output", []):
            if item.get("type") == "message":
                for blk in item.get("content", []):
                    if blk.get("type") == "output_text":
                        parts.append(blk.get("text", ""))
        return "".join(parts)
    raise ValueError(f"unknown adapter: {adapter}")


def _extract_finish(adapter: str, data: dict) -> str:
    if adapter == "openai":
        return data["choices"][0]["finish_reason"]
    if adapter == "anthropic":
        return data["stop_reason"]
    if adapter == "responses":
        return data["status"]
    raise ValueError(f"unknown adapter: {adapter}")


def _expected_finish_ok(adapter: str) -> str:
    return {"openai": "stop", "anthropic": "end_turn",
            "responses": "completed"}[adapter]


def _expected_finish_call(adapter: str) -> str:
    return {"openai": "tool_calls", "anthropic": "tool_use",
            "responses": "completed"}[adapter]


async def _call_json(adapter: str, body: dict) -> dict:
    path, handler = _endpoint_for(adapter)
    resp = await handler(_make_request(body, path=path))
    assert isinstance(resp, dict), f"expected dict 200, got {type(resp)!r}"
    return resp


async def _collect_oa_sse(body: dict) -> tuple[list[dict], bool]:
    resp = await server.oa_chat(_make_request(body, path="/v1/chat/completions"))
    assert isinstance(resp, StreamingResponse)
    raw_chunks = []
    async for chunk in resp.body_iterator:
        if isinstance(chunk, bytes):
            raw_chunks.append(chunk.decode("utf-8"))
        else:
            raw_chunks.append(chunk)
    payloads: list[dict] = []
    saw_done = False
    for raw in "".join(raw_chunks).split("\n\n"):
        raw = raw.strip()
        if not raw or raw.startswith(":"):
            continue
        if raw == "data: [DONE]":
            saw_done = True
            continue
        if raw.startswith("data: "):
            payloads.append(json.loads(raw[6:]))
    return payloads, saw_done


# ----------------------------------------------------------------------
# Non-stream: F01, F02, F06, F08 across all 3 adapters
# ----------------------------------------------------------------------

@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("nudge", [False, True])
def test_tool_case_across_turns(gateway_env, adapter, nudge):
    if nudge:
        gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append([_invoke_event("first", "RUN_TESTS", {})])
    gateway_env.continue_script.append([_invoke_event("second", "Run_Tests", {})])
    text = "Rode os testes duas vezes."

    async def go():
        first = await _call_json(adapter, _make_turn1_body(adapter, text))
        calls = _extract_calls(adapter, first)
        assert [(c["id"], c["name"]) for c in calls] == [("first", "run_tests")]
        body = _make_turn2_body(adapter, text, first, calls, [("first", "ok")])
        second = await _call_json(adapter, body)
        calls = _extract_calls(adapter, second)
        assert [(c["id"], c["name"]) for c in calls] == [("second", "run_tests")]
        assert server.state["pending_invokes"]["second"]["tool_name"] == "run_tests"

    asyncio.run(go())
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 1 + int(nudge)


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_ambiguous_command_does_not_hide_exact_call(gateway_env, adapter):
    body = _make_turn1_body(adapter, "Use run_tests")
    other = _tools_for(adapter)[0]
    other.get("function", other)["name"] = "Run_Tests"
    body["tools"].append(other)
    gateway_env.chat_script.append([_invoke_event("bad", "RUN_TESTS", {}),
                                     _invoke_event("good", "run_tests", {})])
    data = asyncio.run(_call_json(adapter, body))
    calls = _extract_calls(adapter, data)
    assert [(c["id"], c["name"]) for c in calls] == [("good", "run_tests")]
    assert set(server.state["pending_invokes"]) == {"good"}


@pytest.mark.parametrize("invoked", ["Run_Tests", "RUN_TESTS"])
def test_responses_excluded_name_cannot_be_remapped(gateway_env, invoked):
    body = _make_turn1_body("responses", "Use run_tests")
    body["tools"].append({**body["tools"][0], "name": "Run_Tests"})
    body["tool_choice"] = {"type": "allowed_tools", "mode": "auto",
                           "tools": [{"type": "function", "name": "run_tests"}]}
    gateway_env.chat_script.append([_invoke_event("bad", invoked, {})])
    data = asyncio.run(_call_json("responses", body))
    assert not _extract_calls("responses", data)
    assert not server.state["pending_invokes"]


@pytest.mark.parametrize("cid,expected", [
    ("Bash", "Bash"), ("bash", None), ("BASH", None), ("unknown", None),
    ("mcp__PROJ__read", "mcp__Proj__Read"), ("Read_File", "Read/File"),
    ("read_file", "Read/File"), ("Key", None), ([], None),
])
def test_command_case_before_permissions(cid, expected):
    names = ["Bash", "bash", "mcp__Proj__Read", "Read/File", "Read_File", "Key"]
    body = {"tools": [{"name": name} for name in names],
            "tool_choice": {"type": "allowed_tools", "tools": [
                {"name": name} for name in names if name != "bash"]}}
    commands = server._request_commands(body, "anthropic")
    allowed = server._allowed_commands(body, commands)
    assert server._resolve_command(cid, commands, allowed) == expected


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_f01_promise_promise_call_then_result(gateway_env, adapter):
    user_text = f"Rode os testes F01 ({adapter})"
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append([_invoke_event("t1", "run_tests", {})])
    gateway_env.continue_script.append(_text_events(FINAL))

    async def go():
        r1 = await _call_json(adapter, _make_turn1_body(adapter, user_text))
        calls = _extract_calls(adapter, r1)
        assert len(calls) == 1
        assert calls[0]["id"] == "t1"
        assert calls[0]["name"] == "run_tests"
        assert _extract_finish(adapter, r1) == _expected_finish_call(adapter)

        r2_body = _make_turn2_body(
            adapter, user_text, r1, calls, [("t1", "12 testes passaram")])
        r2 = await _call_json(adapter, r2_body)
        return r2

    r2 = asyncio.run(go())
    text = _extract_text(adapter, r2)
    assert FINAL in text
    assert text.count(FINAL) == 1
    assert _extract_finish(adapter, r2) == _expected_finish_ok(adapter)
    # 1 initial promise + 2 rescues to reach call t1; no extra rescue in r2.
    assert len(gateway_env.recorded_chats) == 3
    assert len(gateway_env.recorded_continues) == 1
    assert gateway_env.recorded_continues[0]["invoke_results"] == [
        ("t1", "12 testes passaram")]


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_f02_three_promises_no_fourth_call_honest_finish(
        gateway_env, adapter):
    user_text = f"Rode os testes F02 ({adapter})"
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))

    r = asyncio.run(_call_json(adapter, _make_turn1_body(adapter, user_text)))
    text = _extract_text(adapter, r)
    finish = _extract_finish(adapter, r)
    assert len(gateway_env.recorded_chats) == 3
    # Exhaustion must expose the unconfirmed action, never a fresh promise.
    assert PROMISE not in text
    assert text.strip() == EXPECTED_INCOMPLETE_NOTE
    assert "não foi confirmada" in text
    # Honest contract: finish_reason stays normal, never length/max_tokens.
    assert finish == _expected_finish_ok(adapter)
    assert finish not in ("length", "max_tokens", "incomplete")


def test_f02_internal_incomplete_signal(gateway_env):
    # Direct check against _run_chat_round_impl: an HTTP 200 alone does not
    # prove completion; the orchestrator receives result["incomplete"].
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))

    body = _make_turn1_body("openai", "Rode os testes F02 (interno)")
    result: dict = {}

    async def go():
        async for _ in server._run_chat_round_impl(
                _make_request(body), body, "openai", result):
            pass

    asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    incomplete = result.get("incomplete")
    assert isinstance(incomplete, dict)
    assert incomplete["recovery_attempts"] == 2
    assert incomplete["reason"] == "pending_promise"
    assert "pending_tool_calls" in incomplete
    assert "side_effect_unknown" in incomplete
    assert EXPECTED_INCOMPLETE_NOTE in (result.get("text") or "")


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_f06_long_interrupted_partial_loses_to_short_complete(
        gateway_env, adapter):
    # Selection by validity, not length: the short COMPLETE answer must
    # beat the long INTERRUPTED partial. The request is informational
    # and the winning text makes no execution claim -- a success
    # declaration such as FINAL would need a tool call and its result
    # as proof (covered by F01/F08), never text alone.
    short_complete = "Resposta curta e completa."
    user_text = f"Explique o caso F06 ({adapter})"
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(
        _text_events(LONG_PARTIAL, status="interrupted"))
    gateway_env.chat_script.append(_text_events(short_complete))

    r = asyncio.run(_call_json(adapter, _make_turn1_body(adapter, user_text)))
    text = _extract_text(adapter, r)
    assert text.strip() == short_complete
    assert text.count(short_complete) == 1
    assert "PARCIAL-LONGO" not in text
    assert FINAL not in text
    assert _extract_calls(adapter, r) == []
    assert _extract_finish(adapter, r) == _expected_finish_ok(adapter)
    assert len(gateway_env.recorded_chats) == 3
    assert len(gateway_env.recorded_continues) == 0


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_f08_two_calls_reversed_results_match_ids(gateway_env, adapter):
    user_text = f"Rode os testes F08 ({adapter})"
    gateway_env.chat_script.append([
        _invoke_event("inv-1", "run_tests", {"suite": "a"}),
        _invoke_event("inv-2", "run_tests", {"suite": "b"}),
    ])
    gateway_env.continue_script.append(_text_events(FINAL))

    async def go():
        r1 = await _call_json(adapter, _make_turn1_body(adapter, user_text))
        calls = _extract_calls(adapter, r1)
        assert [c["id"] for c in calls] == ["inv-1", "inv-2"]
        assert [c["arguments"] for c in calls] == [
            {"suite": "a"}, {"suite": "b"}]
        assert _extract_finish(adapter, r1) == _expected_finish_call(adapter)

        # Results returned in REVERSE order: inv-2 before inv-1. Each
        # result states its suite count, and 5 + 7 = 12 is exactly what
        # FINAL claims -- the conclusion is backed by the results
        # supplied, not by association of IDs alone.
        r2_body = _make_turn2_body(
            adapter, user_text, r1, calls,
            [("inv-2", "suite b: 7 testes passaram"),
             ("inv-1", "suite a: 5 testes passaram")])
        r2 = await _call_json(adapter, r2_body)
        return r2

    r2 = asyncio.run(go())
    text = _extract_text(adapter, r2)
    assert FINAL in text
    assert _extract_finish(adapter, r2) == _expected_finish_ok(adapter)
    assert len(gateway_env.recorded_chats) == 1
    assert len(gateway_env.recorded_continues) == 1
    inv_results = gateway_env.recorded_continues[0]["invoke_results"]
    assert len(inv_results) == 2
    assert dict(inv_results) == {
        "inv-1": "suite a: 5 testes passaram",
        "inv-2": "suite b: 7 testes passaram",
    }


# ----------------------------------------------------------------------
# Streaming (SSE): /v1/chat/completions
# ----------------------------------------------------------------------

def test_oa_stream_f01_promise_promise_call_then_result(gateway_env):
    user_text = "Rode os testes F01 stream (openai)"
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append([_invoke_event("t1", "run_tests", {})])
    gateway_env.continue_script.append(_text_events(FINAL))

    async def go():
        p1, done1 = await _collect_oa_sse(
            _make_turn1_body("openai", user_text, stream=True))
        assert done1 is True
        tcs = [
            tc
            for ch in p1
            for c in ch.get("choices", [])
            for tc in (c.get("delta", {}).get("tool_calls") or [])
        ]
        assert len(tcs) == 1
        assert tcs[0]["id"] == "t1"
        finishes1 = [
            c["finish_reason"]
            for ch in p1
            for c in ch.get("choices", [])
            if c.get("finish_reason")
        ]
        assert finishes1 == ["tool_calls"]

        calls = [{
            "id": tcs[0]["id"],
            "name": tcs[0]["function"]["name"],
            "arguments": json.loads(tcs[0]["function"]["arguments"]),
        }]
        p2, done2 = await _collect_oa_sse(_make_turn2_body(
            "openai", user_text, {}, calls,
            [("t1", "12 testes passaram")], stream=True))
        assert done2 is True
        text2 = "".join(
            c.get("delta", {}).get("content") or ""
            for ch in p2
            for c in ch.get("choices", [])
        )
        finishes2 = [
            c["finish_reason"]
            for ch in p2
            for c in ch.get("choices", [])
            if c.get("finish_reason")
        ]
        assert FINAL in text2
        assert text2.count(FINAL) == 1
        assert finishes2 == ["stop"]

    asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert len(gateway_env.recorded_continues) == 1


def test_oa_stream_f02_three_promises_no_fourth_call(gateway_env):
    user_text = "Rode os testes F02 stream (openai)"
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))

    p, done = asyncio.run(_collect_oa_sse(
        _make_turn1_body("openai", user_text, stream=True)))
    assert done is True
    text = "".join(
        c.get("delta", {}).get("content") or ""
        for ch in p
        for c in ch.get("choices", [])
    )
    finishes = [
        c["finish_reason"]
        for ch in p
        for c in ch.get("choices", [])
        if c.get("finish_reason")
    ]
    assert len(gateway_env.recorded_chats) == 3
    assert PROMISE not in text
    assert text.strip() == EXPECTED_INCOMPLETE_NOTE
    assert "não foi confirmada" in text
    assert not any(c.get("delta", {}).get("tool_calls") for ch in p
                   for c in ch.get("choices", []))
    assert finishes == ["stop"]
