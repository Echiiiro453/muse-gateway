"""Testes de regressao dos fixes da vistoria no server.py.

Cobre:
- BLOQUEADOR 1: shutdown do lifespan sem NameError (_HTTP_SESSION removido).
- BLOQUEADOR 2: GatewayGuard com Authorization contendo byte > 0x7f -> 401.
- BLOQUEADOR 3: _tool_choice_mode com mode na raiz em allowed_tools.
- MEDIO 4: stream_options nao-dict em /v1/chat/completions -> 400.
- MEDIO 5: _anth_stream com indices contiguos (tool_use comeca em 0 sem texto).
- MEDIO 6: _schema_min_errors sem confusao bool/int em const/enum.
- MEDIO 8: /v1/messages nao-stream com turno vazio -> 502.
- MENOR 10: REQUIRED_FAIL_WARNING anexado ao full/result["text"] no skip/suffix.
- MENOR 11: _record_consumption nao conta turno vazio (502) com input_tokens.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import sys
from pathlib import Path

import pytest
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402


def _make_request(body: dict | None = None, path: str = "/v1/chat/completions"):
    raw = json.dumps(body or {}).encode("utf-8")
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}

    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": [(b"content-type", b"application/json")],
        "query_string": b"",
    }
    return Request(scope, receive)


# ---------- BLOQUEADOR 1 ----------


def test_b1_lifespan_sem_http_session():
    src = inspect.getsource(server.lifespan)
    assert "_HTTP_SESSION" not in src


# ---------- BLOQUEADOR 2 ----------


def test_b2_auth_bearer_non_ascii_retorna_401():
    state = {"port": 18081, "api_key": "k-teste-1234567890"}
    events = []
    reached = []

    async def send(ev):
        events.append(ev)

    async def receive():
        return {"type": "http.request"}

    async def inner(scope, receive2, send2):
        reached.append(True)
        await send2({"type": "http.response.start", "status": 200})
        await send2({"type": "http.response.body", "body": b"ok"})

    guard = server.GatewayGuard(inner, state)
    headers = [
        (b"host", b"127.0.0.1:18081"),
        (b"authorization", b"Bearer caf\xe9"),
    ]
    scope = {"type": "http", "method": "POST", "path": "/v1/chat/completions",
             "headers": headers, "query_string": b""}
    asyncio.run(guard(scope, receive, send))

    assert reached == []
    statuses = [e["status"] for e in events if e["type"] == "http.response.start"]
    assert statuses == [401]


# ---------- BLOQUEADOR 3 ----------


def test_b3_tool_choice_mode_allowed_tools_raiz_e_fallback():
    assert server._tool_choice_mode(
        {"type": "allowed_tools", "mode": "required"}) == "required"
    assert server._tool_choice_mode(
        {"type": "allowed_tools", "mode": "none"}) == "auto"
    assert server._tool_choice_mode(
        {"type": "allowed_tools", "allowed_tools": {"mode": "required"}}) == "required"
    assert server._tool_choice_mode(
        {"type": "allowed_tools", "mode": "auto"}) == "auto"


# ---------- MEDIO 4 ----------


@pytest.mark.parametrize("bad_opts", ["x", [], True, 123])
def test_m4_stream_options_invalido_retorna_400(bad_opts):
    req = _make_request({
        "model": "muse",
        "messages": [{"role": "user", "content": "oi"}],
        "stream_options": bad_opts,
    })
    resp = asyncio.run(server.oa_chat(req))
    assert resp.status_code == 400
    data = json.loads(resp.body.decode("utf-8"))
    assert "stream_options" in data["error"]["message"]


# ---------- MEDIO 5 ----------


def _parse_sse_events(chunks: list[str]) -> list[tuple[str, dict]]:
    out = []
    for chunk in chunks:
        if not chunk.startswith("event: "):
            continue
        lines = [ln for ln in chunk.strip().splitlines() if ln]
        ev = lines[0].split("event: ", 1)[1]
        data = json.loads(lines[1].split("data: ", 1)[1])
        out.append((ev, data))
    return out


def test_m5_anth_stream_tool_use_sem_texto_indice_comeca_em_0(monkeypatch):
    async def fake_round(request, body, protocol, result):
        result["text"] = ""
        result["calls"] = [
            {"id": "toolu_1", "name": "f1", "arguments": {"a": 1}},
            {"id": "toolu_2", "name": "f2", "arguments": {"b": 2}},
        ]
        if False:
            yield None

    monkeypatch.setattr(server, "run_chat_round", fake_round)

    async def run():
        out = []
        async for c in server._anth_stream(_make_request(), {}, "muse", "msg_1"):
            out.append(c)
        return out

    events = _parse_sse_events(asyncio.run(run()))
    starts = [d["index"] for e, d in events if e == "content_block_start"]
    stops = [d["index"] for e, d in events if e == "content_block_stop"]
    assert starts == [0, 1]
    assert stops == [0, 1]


def test_m5_anth_stream_tool_use_com_texto_indice_continua_em_1(monkeypatch):
    async def fake_round(request, body, protocol, result):
        yield ("text", "oi")
        result["text"] = "oi"
        result["calls"] = [
            {"id": "toolu_1", "name": "f1", "arguments": {"a": 1}},
        ]

    monkeypatch.setattr(server, "run_chat_round", fake_round)

    async def run():
        out = []
        async for c in server._anth_stream(_make_request(), {}, "muse", "msg_2"):
            out.append(c)
        return out

    events = _parse_sse_events(asyncio.run(run()))
    starts = [d["index"] for e, d in events if e == "content_block_start"]
    stops = [d["index"] for e, d in events if e == "content_block_stop"]
    assert starts == [0, 1]
    assert stops == [0, 1]


# ---------- MEDIO 6 ----------


def test_m6_schema_min_errors_sem_confusao_bool_int():
    assert server._schema_min_errors(True, {"const": 1}) != []
    assert server._schema_min_errors(False, {"const": 0}) != []
    assert server._schema_min_errors(1, {"const": True}) != []
    assert server._schema_min_errors(False, {"enum": [0]}) != []
    assert server._schema_min_errors(True, {"enum": [1]}) != []
    assert server._schema_min_errors(1, {"const": 1}) == []
    assert server._schema_min_errors(0, {"enum": [0]}) == []
    assert server._schema_min_errors(True, {"const": True}) == []


# ---------- MEDIO 8 ----------


def test_m8_anthropic_messages_nao_stream_vazio_retorna_502(monkeypatch):
    async def fake_round(request, body, protocol, result):
        result["text"] = ""
        result["calls"] = None
        if False:
            yield None

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    req = _make_request({
        "model": "muse",
        "messages": [{"role": "user", "content": "oi"}],
    }, path="/v1/messages")
    resp = asyncio.run(server.anthropic_messages(req))
    assert resp.status_code == 502


# ---------- MENOR 10 ----------


def test_menor10_required_fail_warning_anexado_no_full_skip_e_suffix():
    src = inspect.getsource(server._run_chat_round_impl)
    assert 'full = (full or streamed) + aviso' in src
    assert (r'full = (best + "\n\n" + REQUIRED_FAIL_WARNING) if force_call else ('
            in src)
    # TURN_POLICY-01: nota de pendencia anexada nos mesmos pontos
    assert 'TURN_INCOMPLETE_NOTE' in src


# ---------- MENOR 11 ----------


def test_menor11_record_consumption_ignora_turno_vazio(monkeypatch):
    recorded = []

    def fake_record(in_tok, out_tok, session_id=None):
        recorded.append((in_tok, out_tok, session_id))

    async def fake_inner(request, body, protocol, result, turn_id=None):
        result["input_tokens"] = 42
        result["text"] = ""
        result["calls"] = None
        if False:
            yield None

    monkeypatch.setattr(server, "_record_consumption", fake_record)
    monkeypatch.setattr(server, "_run_chat_round_impl", fake_inner)
    monkeypatch.setattr(server, "_journal_append", lambda *a, **k: None)
    monkeypatch.setattr(server, "_metrics_turn", lambda *a, **k: None)

    async def run():
        async for _ in server.run_chat_round(
                _make_request(), {}, "openai", {}):
            pass

    asyncio.run(run())
    assert recorded == []
