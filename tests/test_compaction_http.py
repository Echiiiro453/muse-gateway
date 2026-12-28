"""Compactacao via alias HTTP: erro do backend nao vira resumo.

Contrato sintetico (sem rede nem credenciais) nos tres protocolos, com e
sem SSE: a frase de erro do backend, saida truncada e saida sem
``delta.message_done`` sao falha terminal -- HTTP 502 fora de SSE (ou
antes do commit do stream) ou evento de erro do protocolo em SSE, sem
conteudo invalido, sem terminal de sucesso, sem ``remember_response``
e com uma unica geracao. Resumo curto e Unicode fragmentado continuam
validos e sao entregues exatamente como gerados.
"""
import asyncio
import copy
import json
import re

import pytest

import server
from test_compaction_isolation import _http_client
from test_turn_policy_repro import gateway_env, _FakeRequest

ALIAS = "muse/muse-compaction"
MSG = "Encontrei um problema ao responder. Tente novamente."
PARCIAL = "Resumo parcial verificado"
SEM_TERMINAL = "Resumo sem terminal confirmado."


def _events(fragments, *, done=True, status="completed", truncated=False):
    events = [
        {"type": "event", "event": "delta.text_append",
         "payload": {"message_id": "msg-compaction-http", "text": text}}
        for text in fragments
    ]
    if truncated:
        events.append({"type": "event", "event": "delta.stream_truncated",
                       "payload": {"reason": "connection_lost"}})
    if done:
        events.append({"type": "event", "event": "delta.message_done",
                       "payload": {"status": status}})
    return events


INVALID = [
    pytest.param(
        _events([MSG[:19], MSG[19:38], MSG[38:]]),
        "Encontrei um problema ao responder",
        id="frase-exata-fragmentada"),
    pytest.param(
        _events([" \u00a0", MSG, "\u2003\n"]),
        "Encontrei um problema ao responder",
        id="frase-com-espacos-ao-redor"),
    pytest.param(_events([" \t\n"]), "PRIVATE", id="so-espacos"),
    pytest.param(_events([]), "PRIVATE", id="vazio"),
    pytest.param(_events([PARCIAL, ["malformed"]]), PARCIAL, id="texto-nao-string"),
    pytest.param(_events([PARCIAL]) + _events([], done=False, truncated=True),
                 PARCIAL, id="truncado-apos-terminal"),
    pytest.param(_events([PARCIAL]) + _events([], status="cancelled"),
                 PARCIAL, id="terminal-contraditorio"),
    pytest.param(_events([PARCIAL], status=""), PARCIAL, id="status-ausente"),
    pytest.param(_events([PARCIAL], status="cancelled"), PARCIAL, id="cancelado"),
    pytest.param(
        _events([PARCIAL], done=False, truncated=True),
        PARCIAL,
        id="truncado-stream-truncated"),
    pytest.param(
        _events([PARCIAL], status="interrupted"),
        PARCIAL,
        id="truncado-message-done-interrupted"),
    pytest.param(
        _events([SEM_TERMINAL], done=False),
        SEM_TERMINAL,
        id="sem-message-done"),
]

VALID = [
    pytest.param([MSG.replace("um ", "um  ")], MSG.replace("um ", "um  "),
                 id="espaco-interno-nao-e-frase-exata"),
    pytest.param(["Citação: ", MSG], "Citação: " + MSG, id="citacao"),
    pytest.param(["A" * 52], "A" * 52, id="52-legitimos"),
    pytest.param(["Resumo curto."], "Resumo curto.", id="valido-curto"),
    pytest.param(
        ["Resumo: cafe", "\u0301, ac", "\u0327a", "\u0303o e \U0001f469",
         "\u200d\U0001f4bb concluidos."],
        "Resumo: cafe\u0301, ac\u0327a\u0303o e "
        "\U0001f469\u200d\U0001f4bb concluidos.",
        id="unicode-dividido"),
]


def _request(protocol, stream):
    if protocol == "chat":
        return "/v1/chat/completions", {
            "model": ALIAS, "stream": stream, "user": "compact-http-1",
            "messages": [{"role": "user",
                          "content": "Resuma o historico PRIVATE acima."}],
        }
    if protocol == "responses":
        return "/v1/responses", {
            "model": ALIAS, "stream": stream, "user": "compact-http-1",
            "input": "Resuma o historico PRIVATE acima.",
        }
    assert protocol == "anthropic"
    return "/v1/messages", {
        "model": ALIAS, "stream": stream, "max_tokens": 1024,
        "metadata": {"user_id": "compact-http-1"},
        "messages": [{"role": "user",
                      "content": "Resuma o historico PRIVATE acima."}],
    }


def _run(fake, monkeypatch, protocol, stream, events, *, number_literal=None, **options):
    remembered = []
    monkeypatch.setattr(
        server.responses_bridge, "remember_response",
        lambda response_id, messages: remembered.append(
            (response_id, messages)))
    fake.chat_script.append(copy.deepcopy(events))
    path, body = _request(protocol, stream)
    body.update(options)

    async def scenario():
        async with _http_client() as http:
            if number_literal is not None:
                raw = json.dumps(body).replace('"NUMBER_LITERAL"', number_literal)
                return await http.post(path, content=raw, headers={"content-type": "application/json"})
            return await http.post(path, json=body)

    response = asyncio.run(scenario())
    # Uma unica geracao: sem retry, nudge ou continuation escondidos.
    assert len(fake.recorded_chats) == 1
    assert fake.recorded_continues == []
    return response, remembered


def _sse_frames(text):
    frames = []
    for block in text.split("\n\n"):
        event = None
        data = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if not data:
            continue
        raw = "\n".join(data)
        if raw == "[DONE]":
            frames.append(("[DONE]", {}))
            continue
        payload = json.loads(raw)
        assert isinstance(payload, dict)
        frames.append((event or payload.get("type"), payload))
    return frames


def _assert_invalid(protocol, stream, response, remembered, forbidden):
    # Nada invalido e entregue nem guardado para previous_response_id.
    assert remembered == []
    assert forbidden not in response.text
    if not stream or response.status_code == 502:
        assert response.status_code == 502, response.text
        payload = response.json()
        assert payload.get("error"), payload
        assert not {"choices", "output", "output_text", "content", "stop_reason", "id"} & payload.keys()
        if protocol == "anthropic":
            assert payload.get("type") == "error"
        return
    # SSE ja commitado: terminal de erro do protocolo, sem sucesso.
    assert response.status_code == 200, response.text
    frames = _sse_frames(response.text)
    assert frames, response.text
    types = [payload.get("type") or event for event, payload in frames]
    assert "[DONE]" not in types
    if protocol == "chat":
        assert frames[-1][1].get("error")
        # No choices at all: neither assistant content nor a finish_reason.
        assert not any(payload.get("choices") for _, payload in frames)
    elif protocol == "responses":
        assert types[-1] == "response.failed", types
        failed = frames[-1][1]["response"]
        assert failed["status"] == "failed" and failed["error"]
        assert failed["output"] == [] and not failed.get("output_text")
        assert "response.output_item.done" not in types
        assert "response.completed" not in types
        assert "response.incomplete" not in types
        assert not any(
            payload.get("delta") for _event, payload in frames
            if payload.get("type") == "response.output_text.delta")
        assert not any(
            payload.get("text") for _event, payload in frames
            if payload.get("type") == "response.output_text.done")
    else:
        assert types[-1] == "error", types
        assert frames[-1][1]["error"]
        assert "content_block_start" not in types
        assert "message_stop" not in types
        assert not any(
            (payload.get("delta") or {}).get("text")
            for _event, payload in frames
            if payload.get("type") == "content_block_delta")
        assert not any(
            (payload.get("delta") or {}).get("stop_reason")
            for _event, payload in frames
            if payload.get("type") == "message_delta")


def _assert_valid(protocol, stream, response, remembered, expected):
    assert response.status_code == 200, response.text
    if protocol == "responses":
        assert len(remembered) == 1
        assert remembered[0][1][-1] == {
            "role": "assistant", "content": expected}
    else:
        assert remembered == []
    if not stream:
        payload = response.json()
        if protocol == "chat":
            choice = payload["choices"][0]
            assert choice["message"]["content"] == expected
            assert choice["finish_reason"] == "stop"
        elif protocol == "responses":
            assert payload["status"] == "completed"
            assert payload["output_text"] == expected
        else:
            assert payload["content"] == [
                {"type": "text", "text": expected}]
            assert payload["stop_reason"] == "end_turn"
        return
    frames = _sse_frames(response.text)
    types = [payload.get("type") or event for event, payload in frames]
    assert "error" not in types
    assert "response.failed" not in types
    if protocol == "chat":
        choices = [choice for _event, payload in frames
                   for choice in payload.get("choices") or []
                   if isinstance(choice, dict)]
        text = "".join((choice.get("delta") or {}).get("content") or ""
                       for choice in choices)
        assert text == expected
        assert any(choice.get("finish_reason") == "stop"
                   for choice in choices)
        assert "[DONE]" in response.text
    elif protocol == "responses":
        text = "".join(payload.get("delta") or ""
                       for _event, payload in frames
                       if payload.get("type")
                       == "response.output_text.delta")
        assert text == expected
        assert types[-1] == "response.completed", types
    else:
        text = "".join(
            (payload.get("delta") or {}).get("text") or ""
            for _event, payload in frames
            if payload.get("type") == "content_block_delta")
        assert text == expected
        assert "message_stop" in types
        assert any(
            (payload.get("delta") or {}).get("stop_reason") == "end_turn"
            for _event, payload in frames
            if payload.get("type") == "message_delta")


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True],
                         ids=["sem-sse", "com-sse"])
@pytest.mark.parametrize("events,forbidden", INVALID)
def test_alias_resumo_invalido_e_erro_terminal(
        gateway_env, monkeypatch, protocol, stream, events, forbidden):
    response, remembered = _run(
        gateway_env, monkeypatch, protocol, stream, events)
    _assert_invalid(protocol, stream, response, remembered, forbidden)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True],
                         ids=["sem-sse", "com-sse"])
@pytest.mark.parametrize("fragments,expected", VALID)
def test_alias_resumo_valido_e_entregue_exato(
        gateway_env, monkeypatch, protocol, stream, fragments, expected):
    response, remembered = _run(
        gateway_env, monkeypatch, protocol, stream, _events(fragments))
    _assert_valid(protocol, stream, response, remembered, expected)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("events,forbidden", [
    pytest.param(_events([MSG[:19], MSG[19:38], MSG[38:]]), MSG[:19], id="fragmented"),
    pytest.param(_events([]), "PRIVATE", id="empty"),
    pytest.param(_events([PARCIAL], status="interrupted"), PARCIAL, id="interrupted"),
    pytest.param(_events([PARCIAL], status="cancelled"), PARCIAL, id="cancelled"),
    pytest.param(_events([PARCIAL], done=False, truncated=True), PARCIAL, id="truncated"),
])
def test_falha_depois_do_ping(gateway_env, monkeypatch, protocol, events, forbidden):
    original = server.chat_events

    async def ping(*args, **kwargs):
        assert kwargs["ping_until_output"]
        yield "ping", None
        async for item in original(*args, **kwargs):
            yield item

    monkeypatch.setattr(server, "chat_events", ping)
    response, stored = _run(gateway_env, monkeypatch, protocol, True, events)
    assert response.status_code == 200
    _assert_invalid(protocol, True, response, stored, forbidden)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("mode", ["http", "sse", "sse-after-ping"])
@pytest.mark.parametrize("legacy", [False, True], ids=["alias", "legacy"])
@pytest.mark.parametrize("surrogate", ["\ud800", "\udfff"], ids=["high", "low"])
def test_summary_invalid_utf8(gateway_env, monkeypatch, protocol, mode, legacy, surrogate):
    hist = server.state["metrics_history"] = []
    journal = []
    monkeypatch.setattr(server, "_journal_append", journal.append)
    if mode == "sse-after-ping":
        original = server.chat_events

        async def ping(*args, **kwargs):
            yield "ping", None
            async for item in original(*args, **kwargs):
                yield item

        monkeypatch.setattr(server, "chat_events", ping)

    stream = mode != "http"
    options = {"model": "muse", "request_kind": "compaction"} if legacy else {}
    response, stored = _run(gateway_env, monkeypatch, protocol, stream,
                            _events(["PRIVATE_PREFIX", surrogate, "PRIVATE_SUFFIX"]), **options)
    _assert_invalid(protocol, stream, response, stored, "PRIVATE")
    committed = mode == "sse-after-ping" or (stream and protocol == "responses")
    assert response.status_code == (200 if committed else 502)
    assert "[DONE]" not in response.text
    if committed:
        payload = _sse_frames(response.text)[-1][1]
        if protocol == "responses":
            payload = payload["response"]
            assert payload["output"] == [] and not payload.get("output_text")
    else:
        payload = response.json()
        assert not {"choices", "output", "output_text", "content"} & payload.keys()
    error = payload["error"]
    reason = "invalid_summary_encoding"
    if protocol == "anthropic":
        assert error["message"] == f"Falha de compactacao: {reason}"
    else:
        assert error["code"] == reason
    for record in (hist[-1], journal[-1]):
        assert record["terminal"] == "completed"
        assert record["reason"] == reason and record["outcome"] == "failure"
        assert record["ok"] is False and "PRIVATE" not in str(record)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("reply,valid", [
    pytest.param(r'{"PRIVATE":["\ud800"]}', False, id="escaped-value"),
    pytest.param(r'{"PRIVATE":{"\udfff":1}}', False, id="escaped-key"),
    pytest.param(r'{"ok":"\ud83d\ude80"}', True, id="escaped-pair"),
    pytest.param(r'{"ok":"\\ud800"}', True, id="literal-backslash"),
])
def test_summary_json_unicode_escapes(gateway_env, monkeypatch, protocol, stream, reply, valid):
    response, stored = _run(gateway_env, monkeypatch, protocol, stream,
                            _events([reply[:10], reply[10:]]),
                            **_schema_options(protocol, {"type": "object"}))
    if valid:
        _assert_valid(protocol, stream, response, stored, reply)
    else:
        _assert_invalid(protocol, stream, response, stored, "PRIVATE")
        assert "invalid_summary_format" in response.text


@pytest.mark.parametrize("protocol", ["chat", "anthropic", "responses"])
@pytest.mark.parametrize("stream,mode", [
    pytest.param(False, "cancel", id="http-cancelado"),
    pytest.param(True, "cancel", id="sse-cancelado"),
    pytest.param(True, "disconnect", id="sse-desconectado"),
    pytest.param(False, "send_failed", id="http-falha-envio"),
    pytest.param(True, "send_failed", id="sse-falha-envio"),
    pytest.param(False, "ok", id="http-entregue"),
    pytest.param(True, "ok", id="sse-entregue"),
])
def test_cancelamento_envio_terminal(
        gateway_env, tmp_path, monkeypatch, protocol, stream, mode):
    """Só o envio ASGI do terminal autoriza sucesso e, em Responses, persistência."""
    from muse.response_store import ResponseStore

    delivered = mode == "ok"
    spec = "2.3" if mode == "disconnect" else "2.4"
    db = tmp_path / "r3.sqlite"
    store = ResponseStore(db)
    bridge = server.responses_bridge
    monkeypatch.setattr(bridge, "_STORE", store)
    path, body = _request(protocol, stream)
    if protocol == "chat" and stream:
        body["stream_options"] = {"include_usage": True}
    reply = "Resumo final sintético R3"
    gateway_env.chat_script.append(_events([reply]))
    terminal = []
    accepted = []
    accepted_frames = []
    writes = []
    journal = []
    metrics = server.state["metrics_history"] = []
    monkeypatch.setattr(server, "_journal_append", journal.append)
    pending = []
    original = bridge.remember_response

    def observe(rid, messages):
        writes.append((rid, list(accepted)))
        original(rid, messages)

    monkeypatch.setattr(bridge, "remember_response", observe)

    async def scenario():
        reached = asyncio.Event()
        blocked = asyncio.Event()
        data = json.dumps(body).encode()
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": spec},
            "method": "POST", "path": path, "query_string": b"",
            "scheme": "http", "http_version": "1.1",
            "headers": [(b"host", b"127.0.0.1"), (b"content-type", b"application/json"),
                        (b"authorization", b"Bearer " + server.state["api_key"].encode())],
        }

        async def receive():
            nonlocal data
            if data is None:
                if mode == "disconnect":
                    await reached.wait()
                    return {"type": "http.disconnect"}
                await blocked.wait()
            chunk, data = data, None
            return {"type": "http.request", "body": chunk, "more_body": False}

        async def send(msg):
            if msg["type"] == "http.response.start":
                assert msg["status"] == 200
                return
            raw = msg.get("body", b"")
            if not raw:
                return
            if stream:
                frames = _sse_frames(raw.decode())
                last = {"chat": "[DONE]", "anthropic": "message_stop",
                        "responses": "response.completed"}[protocol]
                if not frames or frames[-1][0] != last:
                    accepted_frames.extend(frames)
                    return
                rid = last
                if protocol == "responses":
                    response = frames[-1][1]["response"]
                    rid = response["id"]
            else:
                response = json.loads(raw)
                rid = response["id"]
                if protocol == "chat":
                    choice, = response["choices"]
                    assert choice["finish_reason"] == "stop"
                    assert choice["message"]["content"] == reply
                elif protocol == "anthropic":
                    assert response["stop_reason"] == "end_turn"
                    assert response["content"] == [{"type": "text", "text": reply}]
            if protocol == "responses":
                assert response["status"] == "completed"
                assert response["output_text"] == reply
            terminal.append(rid)
            pending.append(([e["ev"] for e in journal], len(metrics)))
            reached.set()
            if mode == "send_failed":
                raise RuntimeError("terminal send failed")
            if not delivered:
                await blocked.wait()  # envio iniciado, ainda não aceito
            if stream:
                accepted_frames.extend(frames)
            accepted.append(rid)

        task = asyncio.create_task(server.app(scope, receive, send))
        if mode == "cancel":
            try:
                await asyncio.wait_for(reached.wait(), timeout=5)
            finally:
                task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        elif mode == "send_failed":
            with pytest.raises(RuntimeError, match="terminal send failed"):
                await asyncio.wait_for(task, timeout=5)
        else:
            await asyncio.wait_for(task, timeout=5)
        assert len(terminal) == 1
        assert pending == [(["start"], 0)]
        assert [e["ev"] for e in journal] == ["start", "end"]
        metric, = metrics
        assert journal[0]["id"] == journal[1]["id"] == metric["turn_id"]
        outcome, reason = {
            "ok": ("success", "ok"),
            "cancel": ("cancelled", "cancelled"),
            "disconnect": ("cancelled", "cancelled"),
            "send_failed": ("failure", "send_failed"),
        }[mode]
        for record in (journal[1], metric):
            assert record["ok"] is delivered
            assert record["outcome"] == outcome
            assert record["reason"] == reason
            assert record["terminal"] == "completed"  # provider, not delivery
            assert record["client_acceptance"] == "unknown"
        rid = terminal[0]
        assert accepted == ([rid] if delivered else [])
        if stream:
            names = [name for name, _ in accepted_frames]
            finishes = [choice["finish_reason"] for _, frame in accepted_frames
                        for choice in frame.get("choices", []) if choice.get("finish_reason")]
            stops = [frame["delta"]["stop_reason"] for name, frame in accepted_frames
                     if name == "message_delta" and frame["delta"].get("stop_reason")]
            assert finishes == (["stop"] if delivered and protocol == "chat" else [])
            assert stops == (["end_turn"] if delivered and protocol == "anthropic" else [])
            for api, end in (("chat", "[DONE]"), ("anthropic", "message_stop"),
                             ("responses", "response.completed")):
                assert names.count(end) == int(delivered and api == protocol)
            if protocol == "chat" and delivered:
                assert accepted_frames[-3][1]["choices"][0]["finish_reason"] == "stop"
                assert accepted_frames[-2][1]["usage"]
                assert names[-1] == "[DONE]"
        if protocol != "responses":
            assert not writes
            return
        if not delivered:
            assert store.get(rid) is None, "resumo persistido antes do envio terminal"
            assert not writes
            async with _http_client() as http:
                retry = await http.post(path, json={"model": "muse", "input": "Continuar",
                                                   "previous_response_id": rid})
                assert retry.status_code == 400
        else:
            assert writes == [(rid, [rid])]
            assert store.get(rid)[-1]["content"] == reply

    try:
        asyncio.run(scenario())
    finally:
        store.close()
    reopened = ResponseStore(db)
    try:
        assert (reopened.get(terminal[0]) is not None) == (delivered and protocol == "responses")
    finally:
        reopened.close()


def test_summary_responses_serialized_before_store(gateway_env, monkeypatch):
    order = []
    render = server.JSONResponse.render

    def observe_render(self, content):
        data = render(self, content)
        if content.get("object") == "response":
            order.append(("render", json.loads(data)["output_text"]))
        return data

    monkeypatch.setattr(server.JSONResponse, "render", observe_render)
    monkeypatch.setattr(server.responses_bridge, "remember_response",
                        lambda _, messages: order.append(("store", messages[-1]["content"])))
    reply = "Próxima ação 🚀"
    gateway_env.chat_script.append(_events([reply]))

    async def scenario():
        path, body = _request("responses", False)
        async with _http_client() as http:
            return await http.post(path, json=body)

    response = asyncio.run(scenario())
    assert response.status_code == 200 and response.json()["output_text"] == reply
    assert order == [("render", reply), ("store", reply)]


@pytest.mark.parametrize("status", [401, 429, 503])
def test_erro_estruturado_antes_de_conteudo(gateway_env, monkeypatch, status):
    async def reject(*a, **kw):
        raise server.MuseError("PRIVATE", status=status)
        yield

    monkeypatch.setattr(gateway_env, "chat", reject)
    path, body = _request("chat", True)

    async def scenario():
        async with _http_client() as http:
            response = await http.post(path, json=body)
            assert response.status_code == status
            assert "PRIVATE" not in response.text
    asyncio.run(scenario())


def test_summary_ignores_non_error_metadata_and_quoted_codes():
    assert server._summary_event_error({"kind": "progress", "code": "PRIVATE"}) is None
    assert server._summary_event_error({"status": 200, "message": "insufficient_quota"}) is None
    delta = _events(['{"code":"insufficient_quota"}'])[0]
    assert server._summary_event_error(delta) is None


@pytest.mark.parametrize("field", ["status", "status_code"])
def test_explicit_http_error_range(field):
    for status in range(400, 600):
        for value in (status, str(status)):
            event = {"type": "error", field: value, "error": {
                "type": "rate_limit_error", "code": "insufficient_quota"}}
            failure = server._summary_event_error(event)
            error = server._summary_exception(failure)
            assert (error.status, error.kind, error.responses_code) == (
                status, "insufficient_quota", "insufficient_quota")
            exc = server.MuseError("PRIVATE", kind="rate_limit_error")
            setattr(exc, field, value)
            error = server._summary_exception(exc)
            assert (error.status, error.kind, error.responses_code) == (
                status, "rate_limit_exceeded", "rate_limit_exceeded")
            for state in ("cancelled", "canceled", "interrupted"):
                reason = "interrupted" if state == "interrupted" else "cancelled"
                for name in ("task.status", "delta.message_done"):
                    event = {"type": "event", "event": name, field: value,
                             "payload": {"status": state}}
                    error = server._summary_event_error(event)
                    assert (error.status, error.kind, error.responses_code) == (status, reason, reason)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse-after-ping"])
@pytest.mark.parametrize("source,status,category,code", [
    ("exception", 401, "authentication_error", "authentication_error"),
    ("error", 403, "permission_error", "permission_error"),
    ("delta.error", 429, "rate_limit_error", "rate_limit_exceeded"),
    ("quota", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_payload", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_root", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_nested", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_siblings", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_numeric", 429, "rate_limit_error", "insufficient_quota"),
    ("numeric_without_status", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_without_status", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_same_object", 429, "rate_limit_error", "insufficient_quota"),
    ("quota_alone", 402, "billing_error", "insufficient_quota"),
    ("bare_code", 402, "billing_error", "insufficient_quota"),
    ("task_payload_error", 402, "billing_error", "insufficient_quota"),
    ("task_payload_code", 402, "billing_error", "insufficient_quota"),
    ("task_root_code", 402, "billing_error", "insufficient_quota"),
    ("task_payload_kind", 429, "rate_limit_error", "rate_limit_exceeded"),
    ("task_running_code", 402, "billing_error", "insufficient_quota"),
    *[(f"task_stop_{where}_{field}_{value}", 502, "api_error", reason)
      for where in ("payload", "root")
      for field in ("code", "kind")
      for value, reason in (("interrupted", "interrupted"), ("cancelled", "cancelled"),
                            ("canceled", "cancelled"))],
    ("task_stop_http", 503, "overloaded_error", "interrupted"),
    ("task_stop_quota", 402, "billing_error", "insufficient_quota"),
    ("task_stop_nested", 502, "api_error", "cancelled"),
    ("done_stop_code", 502, "api_error", "interrupted"),
    *[(f"done_nested_{where}_{value}_{transport}", http, category, reason)
      for where in ("root", "payload")
      for value, reason in (("interrupted", "interrupted"), ("cancelled", "cancelled"),
                            ("canceled", "cancelled"))
      for transport, http, category in (("plain", 502, "api_error"),
                                        ("503", 503, "overloaded_error"))],
    ("done_nested_payload_interrupted_quota", 503, "overloaded_error", "insufficient_quota"),
    ("task_root_error", 402, "billing_error", "insufficient_quota"),
    ("task_failed", 402, "billing_error", "insufficient_quota"),
    ("task_failed_only", 502, "api_error", "provider_error"),
    ("task_cancelled", 502, "api_error", "cancelled"),
    ("task_canceled", 502, "api_error", "cancelled"),
    ("task_interrupted", 502, "api_error", "interrupted"),
    ("task_cancelled_499", 499, "api_error", "cancelled"),
    ("task_canceled_502", 502, "api_error", "cancelled"),
    ("task_interrupted_409", 409, "api_error", "interrupted"),
    ("task_cancelled_500", 500, "api_error", "cancelled"),
    ("task_canceled_503", 503, "overloaded_error", "cancelled"),
    ("task_interrupted_429", 429, "rate_limit_error", "interrupted"),
    ("task_interrupted_quota", 503, "overloaded_error", "insufficient_quota"),
    ("done_cancelled", 502, "api_error", "cancelled"),
    ("done_canceled", 502, "api_error", "cancelled"),
    ("done_interrupted", 502, "api_error", "interrupted"),
    ("done_interrupted_503", 503, "overloaded_error", "interrupted"),
    ("done_cancelled_499", 499, "api_error", "cancelled"),
    ("done_canceled_500", 500, "api_error", "cancelled"),
    ("done_interrupted_409", 409, "api_error", "interrupted"),
    ("done_cancelled_429", 429, "rate_limit_error", "cancelled"),
    ("done_interrupted_quota", 503, "overloaded_error", "insufficient_quota"),
    ("done_outer_cancelled", 502, "api_error", "cancelled"),
    ("done_outer_canceled", 502, "api_error", "cancelled"),
    ("done_outer_interrupted", 502, "api_error", "interrupted"),
    ("done_outer_failed", 502, "api_error", "failed"),
    ("done_outer_error", 502, "api_error", "provider_error"),
    ("done_outer_quota", 402, "billing_error", "insufficient_quota"),
    ("done_failed_interrupted", 502, "api_error", "interrupted"),
    ("done_failed_cancelled", 502, "api_error", "cancelled"),
    ("done_failed_canceled", 502, "api_error", "cancelled"),
    ("done_error_interrupted", 502, "api_error", "interrupted"),
    ("done_error_cancelled", 502, "api_error", "cancelled"),
    ("done_error_canceled", 502, "api_error", "cancelled"),
    ("done_failed_quota", 402, "billing_error", "insufficient_quota"),
    ("presentation_error", 402, "billing_error", "insufficient_quota"),
    ("bare_kind", 402, "billing_error", "insufficient_quota"),
    ("bare_payload", 429, "rate_limit_error", "rate_limit_exceeded"),
    ("terminal_code", 402, "billing_error", "insufficient_quota"),
    ("quota_explicit_402", 402, "billing_error", "insufficient_quota"),
    ("quota_explicit_502", 502, "api_error", "insufficient_quota"),
    ("quota_explicit_503", 503, "overloaded_error", "insufficient_quota"),
    ("quota_exception_503", 503, "overloaded_error", "insufficient_quota"),
    ("limit_explicit_500", 500, "api_error", "rate_limit_exceeded"),
    ("timeout_explicit_503", 503, "overloaded_error", "timeout"),
    ("unknown_explicit_503", 503, "overloaded_error", "service_unavailable"),
    ("text_http_503", 503, "overloaded_error", "service_unavailable"),
    ("bare_502", 502, "api_error", "insufficient_quota"),
    ("terminal_409", 409, "api_error", "provider_error"),
    ("exception_status_code", 507, "api_error", "insufficient_quota"),
    ("nested_422", 422, "api_error", "provider_error"),
    ("exception_599", 599, "api_error", "provider_error"),
    ("invalid_status", 429, "rate_limit_error", "insufficient_quota"),
    ("limit_only", 429, "rate_limit_error", "rate_limit_exceeded"),
    ("pool", 429, "rate_limit_error", "pool_busy"),
    ("unknown", 502, "api_error", "provider_error"),
    ("delta.message_done", 503, "overloaded_error", "service_unavailable"),
    ("kind", 504, "timeout_error", "timeout"),
    ("type", 529, "overloaded_error", "overloaded_error"),
])
def test_structured_error_category(gateway_env, monkeypatch, capsys, protocol, stream,
                                   source, status, category, code):
    """A structured failure wins over partial text and a later completed."""
    hist = server.state["metrics_history"] = []
    journal, sends, stored = [], [], []
    monkeypatch.setattr(server, "_journal_append", journal.append)
    monkeypatch.setattr(server.responses_bridge, "remember_response",
                        lambda *args: stored.append(args))
    original = server.chat_events

    async def ping(*args, **kwargs):
        if stream:
            yield "ping", None
        events = original(*args, **kwargs)
        try:
            async for item in events:
                yield item
        finally:
            await events.aclose()

    async def reject(*args, **kwargs):
        sends.append(True)
        yield _events(["PRIVATE_PARTIAL"])[0]
        if source == "exception":
            raise server.MuseError("PRIVATE_DETAIL", kind="chat_stream", status=status)
        if source == "exception_599":
            raise server.MuseError("PRIVATE_DETAIL", kind="PRIVATE_KIND", status=599)
        if source == "exception_status_code":
            exc = server.MuseError("PRIVATE_DETAIL", kind="insufficient_quota")
            exc.status_code = 507
            raise exc
        if source == "quota_exception_503":
            exc = server.MuseError("PRIVATE_DETAIL", kind="rate_limit_error")
            exc.status_code = 503
            exc.code = "quota_exceeded"
            raise exc
        if source == "pool":
            raise server.PoolBusyError("PRIVATE_DETAIL")
        if source == "kind":
            raise server.MuseError("PRIVATE_DETAIL", kind="timeout")
        if source == "type":
            yield {"type": "error", "error": {"type": category, "message": "PRIVATE"}}
        elif source == "quota":
            yield {"type": "error", "status": "429",
                   "error": {"code": "insufficient_quota", "message": "PRIVATE"}}
        elif source == "quota_payload":
            yield {"type": "event", "event": "delta.error", "payload": {
                "status": 429, "error": {"type": "rate_limit_error"},
                "code": "insufficient_quota"}}
        elif source == "quota_root":
            yield {"type": "error", "status_code": "429", "code": "quota_exceeded",
                   "payload": {"kind": "rate_limit", "error": {"code": "429"}}}
        elif source == "quota_nested":
            yield {"type": "event", "event": "delta.message_done", "payload": {
                "status": "failed", "status_code": 429, "type": "rate_limit_error",
                "error": {"code": "INSUFFICIENT_QUOTA"}}}
        elif source == "quota_siblings":
            yield {"type": "error", "status": 429,
                   "error": {"code": "insufficient_quota"},
                   "payload": {"error": {"code": "rate_limit_exceeded"}}}
        elif source == "quota_numeric":
            yield {"type": "error", "status": 429, "code": 402,
                   "error": {"kind": "rate_limit"}}
        elif source == "numeric_without_status":
            yield {"type": "error", "code": "402", "error": {"type": "rate_limit_error"}}
        elif source == "quota_without_status":
            yield {"type": "error", "payload": {"code": " INSUFFICIENT_QUOTA ",
                                                "error": {"type": "rate_limit_error"}}}
        elif source == "quota_same_object":
            yield {"type": "event", "event": "delta.error", "payload": {
                "type": "rate_limit_error", "code": "insufficient_quota"}}
        elif source == "quota_alone":
            yield {"type": "error", "error": {"code": "insufficient_quota"}}
        elif source == "bare_code":
            yield {"code": "insufficient_quota"}
        elif source.startswith("done_nested_"):
            where, value, transport = source.removeprefix("done_nested_").split("_")
            event = {"type": "event", "event": "delta.message_done",
                     "payload": {"status": "completed"}}
            nested = {"status": value}
            if transport != "plain":
                nested["status_code"] = 503
            if transport == "quota":
                event["code"] = "insufficient_quota"
            envelope = event if where == "root" else event["payload"]
            envelope["error"] = nested
            yield event
        elif source == "done_stop_code":
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"status": "completed", "code": "interrupted"}}
        elif source == "task_stop_http":
            yield {"type": "event", "event": "task.status",
                   "payload": {"kind": " INTERRUPTED ", "status_code": 503}}
        elif source == "task_stop_quota":
            yield {"type": "event", "event": "task.status",
                   "payload": {"code": "canceled", "kind": "insufficient_quota"}}
        elif source == "task_stop_nested":
            yield {"type": "event", "event": "task.status",
                   "payload": {"error": {"kind": "cancelled"}}}
        elif source.startswith("task_stop_"):
            where, field, value = source.removeprefix("task_stop_").split("_")
            event = {"type": "event", "event": "task.status"}
            if where == "payload":
                event["payload"] = {field: value}
            else:
                event[field] = value
            yield event
        elif source.startswith(("done_failed_", "done_error_")):
            _, outer, inner = source.split("_")
            payload = {"status": inner}
            if inner == "quota":
                payload.update(status="interrupted", code="insufficient_quota")
            yield {"type": "event", "event": "delta.message_done",
                   "status": outer, "payload": payload}
        elif source.startswith("done_outer_"):
            outer = source.removeprefix("done_outer_")
            payload = {"status": "completed"}
            if outer == "quota":
                outer = "interrupted"
                payload["code"] = "insufficient_quota"
            yield {"type": "event", "event": "delta.message_done",
                   "status": outer, "payload": payload}
        elif source.startswith(("task_cancelled", "task_canceled", "task_interrupted", "done_")):
            origin, suffix = source.split("_", 1)
            state, _, transport = suffix.partition("_")
            payload = {"status": state}
            name = "delta.message_done" if origin == "done" else "task.status"
            event = {"type": "event", "event": name, "payload": payload}
            if transport == "quota":
                payload.update(status_code=503, code="insufficient_quota")
            elif transport == "409" or source == "task_canceled_503":
                event["status_code"] = transport
            elif transport:
                payload["status_code"] = int(transport)
            yield event
        elif source in ("task_failed", "task_failed_only"):
            payload = {"status": "failed"}
            if source == "task_failed":
                payload.update(status_code=402, code="insufficient_quota")
            yield {"type": "event", "event": "task.status", "payload": payload}
        elif source == "task_payload_code":
            yield {"type": "event", "event": "task.status",
                   "payload": {"code": "insufficient_quota"}}
        elif source == "task_root_code":
            yield {"type": "event", "event": "task.status", "code": "insufficient_quota"}
        elif source == "task_payload_kind":
            yield {"type": "event", "event": "task.status",
                   "payload": {"kind": "rate_limit_error"}}
        elif source == "task_running_code":
            yield {"type": "event", "event": "task.status",
                   "payload": {"status": "running", "code": "insufficient_quota"}}
        elif source == "task_payload_error":
            yield {"type": "event", "event": "task.status",
                   "payload": {"error": {"code": "insufficient_quota"}}}
        elif source == "task_root_error":
            yield {"type": "event", "event": "task.status",
                   "error": {"code": "insufficient_quota"}, "payload": {"status": "running"}}
        elif source == "presentation_error":
            yield {"type": "event", "event": "delta.presentation",
                   "payload": {"error": {"code": "insufficient_quota"}}}
        elif source == "bare_kind":
            yield {"kind": "insufficient_quota"}
        elif source == "bare_payload":
            yield {"payload": {"kind": "rate_limit_error"}}
        elif source == "terminal_code":
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"status": "completed", "code": "insufficient_quota"}}
        elif source == "quota_explicit_402":
            yield {"type": "error", "status": 402, "error": {
                "type": "rate_limit_error", "code": "insufficient_quota"}}
        elif source in ("quota_explicit_502", "invalid_status"):
            yield {"type": "event", "event": "delta.error", "payload": {
                "status": 502 if source == "quota_explicit_502" else 200,
                "type": "rate_limit_error", "code": "insufficient_quota"}}
        elif source == "bare_502":
            yield {"type": "rate_limit_error", "status": 502,
                   "code": "insufficient_quota"}
        elif source == "quota_explicit_503":
            yield {"type": "error", "status_code": 503, "code": "insufficient_quota"}
        elif source == "limit_explicit_500":
            yield {"type": "event", "event": "delta.error", "payload": {
                "status": "500", "error": {"code": "rate_limit_exceeded"}}}
        elif source == "timeout_explicit_503":
            yield {"type": "event", "event": "delta.message_done", "payload": {
                "status": "failed", "status_code": "503", "error": {"kind": "timeout"}}}
        elif source == "unknown_explicit_503":
            yield {"type": "error", "status": 503, "code": "PRIVATE_CODE",
                   "message": "PRIVATE insufficient_quota"}
        elif source == "text_http_503":
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"message_id": "msg-compaction-http",
                               "text": "PRIVATE_FAILED_DELTA",
                               "status_code": 503}}
        elif source == "terminal_409":
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"status_code": "409", "message": "PRIVATE"}}
        elif source == "nested_422":
            yield {"type": "error", "error": {"status_code": "422",
                                              "code": "PRIVATE_CODE"}}
        elif source == "limit_only":
            yield {"type": "error", "status": 429, "error": {
                "type": "rate_limit_error", "message": "PRIVATE insufficient_quota"}}
        elif source == "error":
            yield {"type": "event", "event": "error",
                   "payload": {"status": status, "message": "PRIVATE"}}
        elif source == "unknown":
            yield {"type": "event", "event": "delta.error",
                   "payload": {"kind": "PRIVATE_KIND", "message": "PRIVATE"}}
        else:
            yield {"type": "event", "event": source, "payload": {
                "status": "failed", "error": {"code": code, "message": "PRIVATE"}}}
        yield _events([])[-1]

    monkeypatch.setattr(server, "chat_events", ping)
    monkeypatch.setattr(gateway_env, "chat", reject)
    path, body = _request(protocol, stream)

    async def scenario():
        async with _http_client() as http:
            return await http.post(path, json=body)

    response = asyncio.run(scenario())
    assert sends == [True] and not stored and not gateway_env.recorded_continues
    assert "PRIVATE" not in response.text + json.dumps([hist, journal])
    if stream:
        _assert_invalid(protocol, True, response, stored, "PRIVATE")
        assert response.status_code == 200 and "[DONE]" not in response.text
        event, payload = _sse_frames(response.text)[-1]
        if protocol == "responses":
            assert event == "response.failed"
            assert payload["response"]["status"] == "failed"
            assert payload["response"]["output"] == [] and not payload["response"].get("output_text")
            error = payload["response"]["error"]
        else:
            error = payload["error"]
    else:
        assert response.status_code == status
        assert not {"choices", "output", "output_text", "content", "stop_reason"} & response.json().keys()
        error = response.json()["error"]
    if protocol != "responses" or not stream:
        assert error["type"] == category
    if protocol != "anthropic":
        assert error["code"] == code
    else:
        assert error["message"] == f"Falha de compactacao: {code}"
    assert hist[-1]["ok"] is journal[-1]["ok"] is False
    assert hist[-1]["reason"] == journal[-1]["reason"] == code
    if source == "text_http_503":
        # Only the earlier partial counts: the failed delta adds no part.
        assert hist[-1]["chunks"] == 1
        assert hist[-1]["chars"] == len("PRIVATE_PARTIAL")
        assert hist[-1]["outcome"] == journal[-1]["outcome"] == "failure"
        assert hist[-1]["terminal"] == journal[-1]["terminal"] == "incomplete"
    if code in ("cancelled", "interrupted") or source.startswith(("done_", "task_")):
        outcome = "cancelled" if code == "cancelled" else "failure"
        assert hist[-1]["outcome"] == journal[-1]["outcome"] == outcome
        assert hist[-1]["terminal"] == journal[-1]["terminal"] == "incomplete"
    rid = response.headers["x-request-id"]
    assert journal[0]["request_id"] == journal[-1]["request_id"] == rid
    assert hist[-1]["request_id"] == rid
    assert journal[0]["id"] == journal[-1]["id"] == hist[-1]["turn_id"]
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err
    print(protocol, "SSE" if stream else "HTTP", source, response.status_code,
          error.get("type", "-"), error.get("code", "-"), hist[-1]["reason"],
          journal[-1]["reason"], hist[-1]["outcome"], hist[-1]["terminal"], len(stored))


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse-after-ping"])
@pytest.mark.parametrize("reply,valid", [
    (' { "next_step": "PRIVATE" } ', True),
    ('{"next_step": "ok", "extra": "PRIVATE"}', False),
    ('{"next_step": 12}', False),
    ('{"other": "PRIVATE"}', False),
    ('PRIVATE {"next_step":"ok"}', False),
    ('{"next_step":"PRIVATE"}\n{}', False),
    ('{"next_step":12,"next_step":"PRIVATE"}', False),
    ('PRIVATE', False),
], ids=["exact", "extra", "wrong-type", "missing", "prose", "two", "duplicate", "text"])
def test_summary_schema(gateway_env, monkeypatch, protocol, stream, reply, valid):
    schema = {"type": "object", "properties": {"next_step": {"type": "string"}},
              "required": ["next_step"], "additionalProperties": False}
    options = _schema_options(protocol, schema)
    hist = server.state["metrics_history"] = []
    before = server._RESCUE["json_rescue"]
    original = server.chat_events

    async def ping(*args, **kwargs):
        yield "ping", None
        async for item in original(*args, **kwargs):
            yield item

    if stream:
        monkeypatch.setattr(server, "chat_events", ping)
    events = _events([reply[:4], reply[4:]])
    events.insert(1, {"type": "event", "event": "task.status", "payload": {"code": "progress"}})
    events.insert(1, {"type": "event", "event": "task.status",
                      "payload": {"status": "running", "progress": 25,
                                  "message": "insufficient_quota"}})
    events.insert(1, {"type": "event", "event": "task.status",
                      "payload": {"status": "running", "error": None, "progress": 50}})
    response, stored = _run(gateway_env, monkeypatch, protocol, stream, events, **options)
    assert server._RESCUE["json_rescue"] == before
    if valid:
        _assert_valid(protocol, stream, response, stored, reply)
    else:
        _assert_invalid(protocol, stream, response, stored, "PRIVATE")
        assert response.status_code == (200 if stream else 502)
        assert "invalid_summary_format" in response.text and "[DONE]" not in response.text
        assert hist[-1]["reason"] == "invalid_summary_format" and not hist[-1]["ok"]
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert '"required":["next_step"]' in prompt and "Estruture o resumo" not in prompt


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("alias", [False, True], ids=["legacy", "alias-and-kind"])
@pytest.mark.parametrize("kind", ["json_object", "json_schema"])
def test_request_kind_format_policy(gateway_env, monkeypatch, protocol, stream, alias, kind):
    """A generic JSON option cannot opt a legacy caller into the alias contract."""
    fmt = {"type": kind}
    if kind == "json_schema":
        fmt["schema"] = {"type": "object", "properties": {"next_step": {"type": "string"}},
                         "required": ["next_step"]}
    options = {"chat": {"response_format": fmt},
               "responses": {"text": {"format": fmt}},
               "anthropic": {"output_config": {"format": fmt}}}[protocol]
    reply = "Objetivo: validar. Próxima ação: revisar."
    response, stored = _run(
        gateway_env, monkeypatch, protocol, stream, _events([reply]),
        model=ALIAS if alias else "muse", request_kind="compaction", **options)
    prompt = gateway_env.recorded_chats[0]["prompt"]
    if alias:
        assert server.COMPACTAO_GUIA not in prompt
        assert "Retorne somente JSON" in prompt
        assert ('"required":["next_step"]' in prompt) == (kind == "json_schema")
        _assert_invalid(protocol, stream, response, stored, reply)
        assert "invalid_summary_format" in response.text
    else:
        assert prompt.count(server.COMPACTAO_GUIA) == 1
        assert "Retorne somente JSON" not in prompt and "next_step" not in prompt
        _assert_valid(protocol, stream, response, stored, reply)


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("protocol,field", [
    ("responses", "response_format"),
    ("anthropic", "output_format"),
    ("anthropic", "response_format"),
])
def test_legacy_single_format_keeps_guide(gateway_env, monkeypatch, stream, protocol, field):
    reply = "Objetivo: validar. Próxima ação: revisar."
    response, stored = _run(
        gateway_env, monkeypatch, protocol, stream, _events([reply]),
        model="muse", request_kind="compaction", **{field: {"type": "json_object"}})
    _assert_valid(protocol, stream, response, stored, reply)
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert prompt.count(server.COMPACTAO_GUIA) == 1
    assert "Retorne somente JSON" not in prompt


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("model", ["muse", ALIAS], ids=["legacy", "alias"])
@pytest.mark.parametrize("protocol,options,reason", [
    pytest.param("anthropic", {"output_config": []}, "output_config must be an object",
                 id="messages-invalid-config"),
    pytest.param("anthropic", {"output_config": {"format": "json"}}, "must be an object",
                 id="messages-invalid-format"),
    pytest.param("anthropic", {"output_config": {"format": {"type": "text"}},
                               "output_format": {"type": "json_object"}},
                 "conflicting output formats", id="messages-config-and-output"),
    pytest.param("anthropic", {"output_format": {"type": "json_object"},
                               "response_format": {"type": "json_object"}},
                 "conflicting output formats", id="messages-output-and-response"),
    pytest.param("anthropic", {"output_config": {"format": {"type": "json_object"}},
                               "response_format": {"type": "text"}},
                 "conflicting output formats", id="messages-config-and-response"),
    pytest.param("responses", {"text": {"format": {"type": "json_schema"}}},
                 "requires a schema object", id="responses-invalid-native-schema"),
])
def test_compaction_format_rejected_before_generation(
        gateway_env, monkeypatch, stream, model, protocol, options, reason):
    path, body = _request(protocol, stream)
    body.update(options, model=model, request_kind="compaction")
    _assert_rejected_before_generation(gateway_env, monkeypatch, path, body, reason)


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("options,reason", [
    pytest.param({"text": {"format": {"type": "json_object"}},
                  "response_format": {"type": "json_object"}},
                 "conflicting output formats", id="both-formats"),
    pytest.param({"response_format": {"type": "json_schema"}},
                 "requires a schema object", id="invalid-extension"),
])
def test_responses_response_format_requires_alias(gateway_env, monkeypatch, stream,
                                                  options, reason):
    path, body = _request("responses", stream)
    body.update(options, model=ALIAS, request_kind="compaction")
    _assert_rejected_before_generation(gateway_env, monkeypatch, path, body, reason)

    # Same fields without the alias: only text.format belongs to Responses.
    reply = "Objetivo: manter o guia legado."
    response, stored = _run(gateway_env, monkeypatch, "responses", stream,
                            _events([reply]), model="muse", request_kind="compaction",
                            **options)
    _assert_valid("responses", stream, response, stored, reply)
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert prompt.count(server.COMPACTAO_GUIA) == 1
    assert "Retorne somente JSON" not in prompt


def _assert_rejected_before_generation(gateway_env, monkeypatch, path, body, reason):
    opened, stored = [], []
    original = gateway_env.open_session

    async def open_session(self):
        opened.append(True)
        return await original(self)

    monkeypatch.setattr(gateway_env, "open_session", open_session)
    monkeypatch.setattr(server.responses_bridge, "remember_response",
                        lambda *args: stored.append(args))

    async def scenario():
        async with _http_client() as http:
            return await http.post(path, json=body)

    response = asyncio.run(scenario())
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/json")
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert reason in error["message"]
    assert not opened and not gateway_env.recorded_chats
    assert not gateway_env.recorded_continues and not stored


def _schema_options(protocol, schema):
    fmt = {"type": "json_schema", "schema": schema}
    if protocol == "chat":
        return {"response_format": {"type": "json_schema", "json_schema": {
            "name": "summary", "strict": True, "schema": schema}}}
    if protocol == "responses":
        return {"text": {"format": dict(fmt, name="summary")}}
    return {"output_config": {"format": fmt}}


_NULL_CONSTRAINTS = [
    "properties", "required", "type", "enum", "additionalProperties",
    "items", "allOf", "anyOf", "oneOf", "nested",
]


def _null_constraint_schema(keyword):
    if keyword == "nested":
        return {"properties": {"steps": {"items": {"anyOf": [{}, {"required": None}]}}}}
    return {keyword: None}


@pytest.mark.parametrize("protocol", ["chat", "responses"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("keyword", _NULL_CONSTRAINTS)
def test_null_schema_keyword_normal_chat_compatibility(
        gateway_env, monkeypatch, protocol, stream, keyword):
    # Same schema and messages as the summary cases below, without a signal.
    options = _schema_options(protocol, _null_constraint_schema(keyword))
    reply = '{"steps":[{}]}'
    response, stored = _run(gateway_env, monkeypatch, protocol, stream,
                            _events([reply]), model="muse", **options)
    _assert_valid(protocol, stream, response, stored, reply)
    assert server.COMPACTAO_GUIA not in gateway_env.recorded_chats[0]["prompt"]


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("legacy", [True, False], ids=["legacy", "alias"])
@pytest.mark.parametrize("keyword", _NULL_CONSTRAINTS)
def test_null_schema_keyword_rejected_before_generation(
        gateway_env, monkeypatch, protocol, stream, legacy, keyword):
    path, body = _request(protocol, stream)
    if legacy:
        body.update(model="muse", request_kind="compaction")
    body.update(_schema_options(protocol, _null_constraint_schema(keyword)))
    reason = "required" if keyword == "nested" else keyword
    _assert_rejected_before_generation(gateway_env, monkeypatch, path, body, reason)


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
def test_null_schema_data_is_valid(gateway_env, monkeypatch, protocol):
    # Keyword names inside literal data are not schema nodes.
    schema = {"type": "object", "properties": {
        "next": {"type": "null", "const": None, "enum": [None]},
        "data": {"const": {"required": None, "properties": None}},
    }, "required": ["next", "data"]}
    reply = '{"next":null,"data":{"required":null,"properties":null}}'
    response, stored = _run(gateway_env, monkeypatch, protocol, False,
                            _events([reply]), **_schema_options(protocol, schema))
    _assert_valid(protocol, False, response, stored, reply)


def test_summary_json_object_rejects_array(gateway_env, monkeypatch):
    response, stored = _run(gateway_env, monkeypatch, "chat", False,
                            _events(['["PRIVATE"]']), response_format={"type": "json_object"})
    _assert_invalid("chat", False, response, stored, "PRIVATE")


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("overflow", [False, True], ids=["exact", "one-over"])
def test_limite_de_memoria(gateway_env, monkeypatch, protocol, stream, overflow):
    assert server._SUMMARY_MAX_CHARS == 512 * 1024
    prefix = "x" * (server._SUMMARY_MAX_CHARS - 1)
    fragments = [prefix, "á"] + (["!"] if overflow else [])
    response, stored = _run(gateway_env, monkeypatch, protocol, stream, _events(fragments))
    if overflow:
        _assert_invalid(protocol, stream, response, stored, "x" * 32)
        assert "summary_too_large" in response.text
    else:
        _assert_valid(protocol, stream, response, stored, prefix + "á")
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())


def test_reset_antes_do_primeiro_delta_sem_reenvio():
    from test_recuperacao_estabilidade import SID, TransportHarness, _reset
    harness = TransportHarness([[_reset()]])

    async def scenario():
        with pytest.raises(server.MuseError) as error:
            async for _ in harness.client.chat_once(SID, "resumo"):
                pytest.fail("delta inesperado")
        assert error.value.kind == "outcome_unknown"
        assert len(harness.sends) == 1
    asyncio.run(scenario())


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
def test_alias_reset_na_rota_sem_reenvio(gateway_env, monkeypatch, protocol, stream):
    """Keep the real chat_once -> chat -> _send path behind the HTTP adapter."""
    from test_recuperacao_estabilidade import (
        SID, TransportHarness, _reset, _chunk, _text_ev, _done_ev)

    # A retry would consume this second script and turn a reset into success.
    retry = [_chunk(_text_ev("UNEXPECTED_RETRY"), _done_ev())]
    harness = TransportHarness([[_reset()], retry])
    stored = []

    async def open_session():
        return SID

    monkeypatch.setattr(harness.client, "open_session", open_session)
    monkeypatch.setattr(server, "MuseClient", lambda *a, **kw: harness.client)
    monkeypatch.setattr(server.responses_bridge, "remember_response",
                        lambda *args: stored.append(args))
    path, body = _request(protocol, stream)

    async def scenario():
        async with _http_client() as http:
            return await http.post(path, json=body)

    response = asyncio.run(scenario())
    assert len(harness.sends) == 1 and list(harness.scripts) == [retry]
    assert not harness.invoke_posts and not gateway_env.recorded_continues
    _assert_invalid(protocol, stream, response, stored, "UNEXPECTED_RETRY")
    assert "outcome_unknown" in response.text
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
def test_cancelamento_asgi_com_texto_pendente(gateway_env, monkeypatch, protocol, stream):
    """Cancel the caller after a partial delta, before the provider terminal."""
    app, sent, stored, starts, closed = server.app, [], [], [], []
    metrics = server.state["metrics_history"] = []
    path, body = _request(protocol, stream)
    blocked = asyncio.Event()

    async def capture(scope, receive, send):
        async def record(message):
            if message["type"] == "http.response.body":
                sent.append(message.get("body", b""))
            await send(message)
        await app(scope, receive, record)

    async def pause(self, session_id, prompt, items=None):
        starts.append(session_id)
        try:
            yield _events([PARCIAL])[0]
            blocked.set()
            await asyncio.Event().wait()
        finally:
            closed.append(session_id)

    monkeypatch.setattr(server, "app", capture)
    monkeypatch.setattr(gateway_env, "chat", pause)
    monkeypatch.setattr(server.responses_bridge, "remember_response",
                        lambda *args: stored.append(args))

    async def scenario():
        async with _http_client() as http:
            task = asyncio.create_task(http.post(path, json=body))
            try:
                await asyncio.wait_for(blocked.wait(), 5)
            finally:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

    asyncio.run(scenario())
    wire = b"".join(sent).decode()
    assert len(starts) == 1 and closed == starts
    assert not stored and not gateway_env.recorded_continues
    assert PARCIAL not in wire
    for marker in ("[DONE]", "response.completed", "message_stop", "response.output_text.delta",
                   "content_block_delta", '"finish_reason":"stop"'):
        assert marker not in wire
    assert not metrics[-1]["ok"] and metrics[-1]["outcome"] == "cancelled"
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())


def test_cancelamento_na_fila_sem_geracao(gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.02")

    async def scenario():
        _, body = _request("chat", True)
        key = "compact:" + server.compute_conv_key(body, "openai")
        lock = server.state["conv_locks"][key] = asyncio.Lock()
        async with lock:
            stream = server._oa_stream(_FakeRequest(), body, ALIAS, False)
            assert "keepalive" in await asyncio.wait_for(anext(stream), 2)
            await stream.aclose()
            assert lock.locked()
        assert not gateway_env.recorded_chats
    asyncio.run(scenario())


def test_cancelamento_real_antes_do_primeiro_delta(gateway_env, monkeypatch):
    import anyio
    server.state["metrics_history"] = []

    async def scenario():
        started = asyncio.Event()
        closed, forgotten = [], []

        async def blocked(self, sid, *args, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
                yield
            finally:
                await asyncio.sleep(0)
                closed.append(sid)

        monkeypatch.setattr(gateway_env, "chat", blocked)
        monkeypatch.setattr(gateway_env, "forget_session",
                            lambda self, sid: forgotten.append(sid), raising=False)
        _, body = _request("chat", True)
        stream = server._oa_stream(_FakeRequest(), body, ALIAS, False)
        async with anyio.create_task_group() as group:
            async def consume():
                async for _ in stream:
                    pass
            group.start_soon(consume)
            await asyncio.wait_for(started.wait(), 2)
            group.cancel_scope.cancel()
        assert len(closed) == 1 and closed == forgotten
        assert not any(lock.locked() for lock in server.state["conv_locks"].values())
        assert server.state["metrics_history"][-1]["outcome"] == "cancelled"
    asyncio.run(scenario())


def test_cancelamento_durante_envio(gateway_env, monkeypatch):
    hist = server.state["metrics_history"] = []
    costs = []
    monkeypatch.setattr(server, "_record_consumption",
                        lambda *a, **kw: costs.append(a))

    async def scenario():
        gateway_env.chat_script.append(_events(["válido"]))
        _, body = _request("chat", True)
        stream = server._oa_stream(_FakeRequest(), body, ALIAS, False)
        assert "assistant" in await anext(stream)
        await stream.aclose()
        assert not any(lock.locked() for lock in server.state["conv_locks"].values())
        assert hist[-1]["ok"] is False
        assert hist[-1]["outcome"] == "cancelled"
        assert len(costs) == 1 and costs[0][0] > 0
    asyncio.run(scenario())


def test_cancelamento_durante_buffer_libera_sessao(gateway_env, monkeypatch):
    forgotten = []
    journal = []
    monkeypatch.setattr(server, "_journal_append", journal.append)
    hist = server.state["metrics_history"] = []

    async def paused(*args, **kwargs):
        yield "event", _events(["partial"])[0]
        yield "ping", None
        pytest.fail("leitura após cancelamento")

    monkeypatch.setattr(server, "chat_events", paused)
    monkeypatch.setattr(gateway_env, "forget_session",
                        lambda self, sid: forgotten.append(sid), raising=False)

    async def scenario():
        _, body = _request("chat", True)
        request = _FakeRequest()
        request.scope = {"muse.request_id": "0123456789abcdef"}
        stream = server._oa_stream(request, body, ALIAS, False)
        assert "keepalive" in await anext(stream)
        await stream.aclose()
        assert len(forgotten) == 1
        assert not any(lock.locked() for lock in server.state["conv_locks"].values())
        assert hist[-1]["outcome"] == "cancelled"
        assert journal[0]["request_id"] == journal[-1]["request_id"] == "0123456789abcdef"
        assert hist[-1]["request_id"] == "0123456789abcdef"
    asyncio.run(scenario())


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
def test_request_id_correlates_compaction(gateway_env, tmp_path, monkeypatch,
                                          protocol, stream):
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("MUSE_TURNS_JOURNAL", raising=False)
    metrics = tmp_path / "metrics_history.jsonl"
    server.state["metrics_history"] = server._metrics.MetricsHistory(metrics)
    monkeypatch.setattr(server.responses_bridge, "remember_response", lambda *args: None)
    endpoint, body = _request(protocol, stream)
    ids = []

    async def scenario():
        async with _http_client() as http:
            for text in ("Resumo válido.", MSG):
                gateway_env.chat_script.append(_events([text]))
                response = await http.post(endpoint, json=body,
                                           headers={"x-request-id": "PRIVATE_CLIENT"})
                rid = response.headers["x-request-id"]
                assert re.fullmatch("[0-9a-f]{16}", rid)
                ids.append(rid)

    asyncio.run(scenario())
    assert len(set(ids)) == 2
    journal = (tmp_path / "turns_journal.jsonl").read_text(encoding="utf-8")
    history = metrics.read_text(encoding="utf-8")
    assert "PRIVATE_CLIENT" not in journal + history
    records = list(map(json.loads, journal.splitlines()))
    turns = list(map(json.loads, history.splitlines()))
    assert len(records) == 4 and len(turns) == 2
    for i, rid in enumerate(ids):
        start, end = records[2*i:2*i+2]
        assert start["request_id"] == end["request_id"] == turns[i]["request_id"] == rid
        assert start["id"] == end["id"] == turns[i]["turn_id"]
        assert end["ok"] == turns[i]["ok"] == (i == 0)


def test_diagnostico_sem_stdout_e_sem_conteudo(gateway_env, tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("MUSE_TURNS_JOURNAL", raising=False)
    monkeypatch.setattr("builtins.print", lambda *a, **kw: None)
    path = server._state_file("metrics_history.jsonl")
    server.state["metrics_history"] = server._metrics.MetricsHistory(path, max_bytes=1)

    async def scenario():
        async with _http_client() as http:
            for model in (ALIAS, "muse"):
                gateway_env.chat_script.append(_events([MSG]))
                endpoint, body = _request("responses", True)
                body.update(user="PRIVATE_USER", input="PRIVATE_PROMPT", model=model)
                response = await http.post(endpoint, json=body)
                if model == "muse":
                    assert MSG in response.text
                    assert "response.completed" in response.text

    asyncio.run(scenario())
    old = path.with_suffix(".jsonl.old")
    journal = tmp_path / "turns_journal.jsonl"
    for file in (old, path, journal):
        raw = file.read_text(encoding="utf-8")
        assert "PRIVATE" not in raw and MSG not in raw
    summary, normal = [json.loads(p.read_text(encoding="utf-8")) for p in (old, path)]
    assert summary["turn_id"] != normal["turn_id"]
    assert summary["api"] == "responses" and summary["stream"]
    assert summary["signal"] == "model=muse-compaction"
    assert summary["route"] == "compaction" and summary["terminal"] == "completed"
    assert summary["outcome"] == "failure" and summary["reason"] == "provider_failure_text"
    assert summary["client_acceptance"] == "unknown"
    assert summary["chunks"] == 1 and summary["chars"] == len(MSG)
    assert normal["route"] == "normal" and normal["ok"]
    assert normal["reason"] == "suspect_failure_text"
    end = json.loads(journal.read_text(encoding="utf-8").splitlines()[1])
    assert end["id"] == summary["turn_id"] and not end["ok"]


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("failure", ["fragmented", "empty", "interrupted"])
def test_responses_continuity_by_id_after_summary(gateway_env, tmp_path, monkeypatch,
                                                  stream, failure):
    """Exercise the real previous_response_id path without resending the history."""
    from muse.response_store import ResponseStore

    facts = ("OBJ-41", "DEC-53", "changed-77.py", "NEXT-89")
    contract = "Keep these headings in order, verbatim:\n## Decisions\n## Next steps"
    delimiters = "Return only <handoff>...</handoff>. Do not translate the headings."
    summary = ("<handoff>\n## Decisions\nVALID-RESULT-62: OBJ-41 DEC-53\n"
               "## Next steps\nchanged-77.py NEXT-89\n</handoff>")
    invalid = {
        "fragmented": _events([MSG[:19], MSG[19:38], MSG[38:]]),
        "empty": _events([]),
        "interrupted": _events([PARCIAL], status="interrupted"),
    }

    async def scenario():
        async with _http_client() as http:
            async def post(events, **request):
                gateway_env.chat_script.append(events)
                return await http.post("/v1/responses", json=request)

            # The obsolete template and the filler must be trimmed, not the contract.
            history = [{"role": "user", "content": "Plano de trabalho"},
                       {"role": "assistant", "content": "## Obsolete\n" + "x" * 510_000},
                       {"role": "user", "content": " ".join(facts) + "\n" + delimiters}]
            valid = await post(_events([summary]), model=ALIAS, instructions=contract,
                               input=history, stream=stream)
            assert valid.status_code == 200
            if stream:
                event, data = _sse_frames(valid.text)[-1]
                assert event == "response.completed"
                result = data["response"]
            else:
                result = valid.json()
            assert result["status"] == "completed"
            good_id = result["id"]
            saved = store.get(good_id)
            assert saved[-1] == {"role": "assistant", "content": summary}
            original = gateway_env.recorded_chats[0]["prompt"]
            assert "## Obsolete" not in original and "x" * 1000 not in original
            assert original.count(contract) == original.count(delimiters) == 1
            assert original.index(contract) < original.index(delimiters)
            assert server.COMPACTAO_GUIA not in original
            assert all(fact in original for fact in facts)
            assert "VALID-RESULT-62" not in original

            async def follow_up():
                response = await post(_events(["OK"]), model="muse",
                                      previous_response_id=good_id, input="Continuar")
                assert response.status_code == 200
                prompt = gateway_env.recorded_chats[-1]["prompt"]
                assert prompt.count(summary) == 1
                handoff = prompt.split("<handoff>\n", 1)[1].split("\n</handoff>", 1)[0]
                assert all(fact in handoff for fact in facts)
                assert prompt.index(summary) < prompt.rindex("Continuar")
                assert MSG not in prompt and PARCIAL not in prompt

            await follow_up()
            failed = await post(invalid[failure], model=ALIAS, previous_response_id=good_id,
                                input="Compactar de novo", stream=stream)
            assert MSG not in failed.text and PARCIAL not in failed.text
            if stream:
                event, data = _sse_frames(failed.text)[-1]
                assert event == "response.failed"
                bad_id = data["response"]["id"]
                assert store.get(bad_id) is None
                reuse = await http.post("/v1/responses", json={
                    "model": "muse", "previous_response_id": bad_id, "input": "Continuar"})
                assert reuse.status_code == 400
                assert "previous_response_id" in reuse.json()["error"]["message"]
            else:
                assert failed.status_code == 502 and "id" not in failed.json()
            assert store.get(good_id) == saved
            await follow_up()
            assert len(gateway_env.recorded_chats) == 4
            assert not gateway_env.recorded_continues

    store = ResponseStore(tmp_path / "synthetic.db")
    monkeypatch.setattr(server.responses_bridge, "_STORE", store)
    try:
        asyncio.run(scenario())
    finally:
        store.close()


def test_perfil_v2_sintetico_preparo_aplicacao_e_fallback(gateway_env, tmp_path,
                                                          monkeypatch):
    """Emula a escolha documentada do modelo; não executa o Desktop."""
    from scripts import muse_facil
    monkeypatch.setenv("MUSE_API_KEY", "synthetic")
    for key in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"):
        monkeypatch.delenv(key, raising=False)
    path, created = muse_facil.save_config(tmp_path / "profile", 2, tmp_path, 18091)
    assert created
    cfg = json.loads(path.read_text(encoding="utf-8"))
    assert "muse" in cfg["providers"]["muse"]["models"]
    hist = server.state["metrics_history"] = []
    facts = "OBJ-41 DEC-53 changed-77.py NEXT-89"
    history = [{"role": "user", "content": "objetivo da tarefa"},
               {"role": "assistant", "content": "x" * 501000},
               {"role": "user", "content": facts}]

    async def scenario():
        async with _http_client() as http:
            async def ask(profile, messages, reply, *, compact=False):
                # Synthetic client: resolve the saved agent against the catalog.
                model = "muse"
                if compact:
                    ref = profile.get("agents", {}).get("compaction", {}).get("model", "")
                    provider, _, candidate = ref.partition("/")
                    if candidate in profile["providers"].get(provider, {}).get("models", {}):
                        model = candidate
                gateway_env.chat_script.append(_events([reply]))
                return await http.post("/v1/chat/completions", json={
                    "model": model, "messages": messages})

            request = history + [{"role": "user", "content": "Generate summary."}]
            handoff = "Resumo preparado #62: " + facts
            prepared = await ask(cfg, request, handoff, compact=True)
            assert prepared.status_code == 200
            assert prepared.json()["model"] == "muse-compaction"
            assert hist[-1]["signal"] == "model=muse-compaction"
            assert hist[-1]["route"] == "compaction" and hist[-1]["ok"]
            assert hist[-1]["client_acceptance"] == "unknown"
            assert facts in gateway_env.recorded_chats[-1]["prompt"]
            assert handoff not in gateway_env.recorded_chats[-1]["prompt"]
            summary = prepared.json()["choices"][0]["message"]
            assert summary == {"role": "assistant", "content": handoff}
            for agents in ({}, {"compaction": {"model": "muse/missing"}}):
                fallback = dict(cfg, agents=agents)
                normal = await ask(fallback, history, "normal", compact=True)
                assert normal.status_code == 200 and normal.json()["model"] == "muse"
                assert hist[-1]["route"] == "normal"
                assert handoff not in gateway_env.recorded_chats[-1]["prompt"]
            applied = [summary, {"role": "user", "content": "Continuar"}]
            assert (await ask(cfg, applied, "normal")).status_code == 200
            assert hist[-1]["route"] == "normal"
            before_rejection = gateway_env.recorded_chats[-1]["prompt"]
            assert before_rejection.count(handoff) == 1
            rejected = await ask(cfg, applied, MSG, compact=True)
            assert rejected.status_code == 502 and "choices" not in rejected.json()
            assert hist[-1]["signal"] == "model=muse-compaction"
            assert hist[-1]["route"] == "compaction" and not hist[-1]["ok"]
            assert hist[-1]["reason"] == "provider_failure_text"
            assert (await ask(cfg, applied, "normal")).status_code == 200
            assert hist[-1]["route"] == "normal"
            assert gateway_env.recorded_chats[-1]["prompt"] == before_rejection
            assert MSG not in gateway_env.recorded_chats[-1]["prompt"]

    asyncio.run(scenario())


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse-after-ping"])
@pytest.mark.parametrize("source", ["presentation", "resources", "marked"])
@pytest.mark.parametrize("with_text", [False, True], ids=["media-only", "mixed"])
def test_summary_media(gateway_env, monkeypatch, protocol, stream, source, with_text):
    url = "https://media.invalid/PRIVATE_ATTACHMENT.webp"
    variants = {"original": url}
    fragments = ["Resumo ", "exato."] if with_text else []
    events = _events(fragments)
    index = 1 if with_text else 0
    if source == "presentation":
        media = {"type": "event", "event": "delta.presentation",
                 "payload": {"kind": "image", "data": {"images": [
                     {"label": "img", "mime": "image/webp", "variants": variants}]}}}
        assert url in server._presentation_markdown(media)
        events.insert(index, media)
    elif source == "resources":
        events[-1]["payload"]["resources"] = [{
            "kind": "image", "mime_type": "image/webp",
            "metadata": json.dumps({"variants": variants})}]
        assert url in server._resources_markdown(events[-1])
    else:
        events.insert(index, {"type": "event", "event": "delta.text_append",
                              "payload": {"media": True, "message_id": "attachment",
                                          "text": f"![img]({url})"}})

    original = server.chat_events
    async def ping(*args, **kwargs):
        yield "ping", None
        async for item in original(*args, **kwargs):
            yield item

    if stream:
        monkeypatch.setattr(server, "chat_events", ping)
    hist = server.state["metrics_history"] = []
    response, stored = _run(gateway_env, monkeypatch, protocol, stream, events)
    assert "PRIVATE_ATTACHMENT" not in response.text + json.dumps(stored)
    if with_text:
        _assert_valid(protocol, stream, response, stored, "".join(fragments))
        assert hist[-1]["chars"] == len("".join(fragments))
    else:
        _assert_invalid(protocol, stream, response, stored, "PRIVATE_ATTACHMENT")
        assert response.status_code == (200 if stream else 502)
        assert "empty_summary" in response.text and "[DONE]" not in response.text
        assert hist[-1]["reason"] == "empty_summary" and not hist[-1]["ok"]
        assert not hist[-1]["chars"]
        if stream:
            event, data = _sse_frames(response.text)[-1]
            if protocol == "responses":
                assert event == "response.failed"
            else:
                assert data["error"]


@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse-after-ping"])
@pytest.mark.parametrize("keyword,expected,actual,valid", [
    ("const", "1", "1.0000000000000001", False),
    ("const", "1.0000000000000001", "1", False),
    ("enum", "0.1", "0.10000000000000001", False),
    ("enum", "0", "1e-400", False),
    ("const", "1.0000000000000001", "10000000000000001e-16", True),
    ("enum", "0.1", "1e-1", True),
    ("const", "1", "1.0", True),
], ids=["rounded-reply", "rounded-schema", "enum", "underflow", "exact", "exponent", "integer"])
def test_summary_numbers(gateway_env, monkeypatch, protocol, stream, keyword, expected, actual, valid):
    constraint = "NUMBER_LITERAL" if keyword == "const" else ["NUMBER_LITERAL"]
    schema = {"type": "object", "required": ["n"], "properties": {
        "n": {"type": "number", keyword: constraint}}}
    fmt = {"type": "json_schema", "schema": schema}
    options = {"chat": {"response_format": fmt}, "responses": {"text": {"format": fmt}},
               "anthropic": {"output_config": {"format": fmt}}}[protocol]
    original = server.chat_events

    async def ping(*args, **kwargs):
        yield "ping", None
        async for item in original(*args, **kwargs):
            yield item

    if stream:
        monkeypatch.setattr(server, "chat_events", ping)
    reply = '{"n":' + actual + '}'
    hist = server.state["metrics_history"] = []
    response, stored = _run(gateway_env, monkeypatch, protocol, stream, _events([reply]),
                            number_literal=expected, **options)
    if valid:
        _assert_valid(protocol, stream, response, stored, reply)
    else:
        _assert_invalid(protocol, stream, response, stored, reply)
        assert response.status_code == (200 if stream else 502)
        assert "invalid_summary_format" in response.text and "[DONE]" not in response.text
        assert hist[-1]["reason"] == "invalid_summary_format" and not hist[-1]["ok"]
    literal = expected if keyword == "const" else "[" + expected + "]"
    assert f'"{keyword}":{literal}' in gateway_env.recorded_chats[0]["prompt"]
