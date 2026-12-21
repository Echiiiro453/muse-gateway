"""Testes de regressão da camada de auth (GatewayGuard).

Fixes motivados pela auditoria de segurança (14/12/2026):
1. FAIL-CLOSED: sem api_key em ``state``, TODA requisição deve ser
   negada com 503. Antes, um app importado direto como ``server:app``
   (sem passar pelo startup do ``python server.py``) rodava aberto —
   o bloco ``if expected:`` simplesmente pulava a checagem.
2. Com api_key configurada, Bearer correto/x-api-key correto passam;
   ausente ou errado negam com 401; host fora do allowlist nega 403.
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import GatewayGuard  # noqa: E402

KEY = "k-teste-1234567890"


def _state(api_key):
    state = {"port": 18081}
    if api_key is not None:
        state["api_key"] = api_key
    return state


def _scope(headers, path=None):
    scope = {"type": "http", "headers": headers}
    if path is not None:
        scope["path"] = path
    return scope


def _invoke(state, headers, path=None):
    """Roda o guard com app de gravação e devolve (eventos, inner_atingido)."""
    events = []
    reached = []

    async def send(event):
        events.append(event)

    async def receive():
        return {"type": "http.request"}

    async def inner(scope, receive2, send2):
        reached.append(True)
        await send2({"type": "http.response.start", "status": 200})
        await send2({"type": "http.response.body", "body": b"ok"})

    guard = GatewayGuard(inner, state)
    asyncio.run(guard(_scope(headers, path), receive, send))
    return events, reached


def _status(events):
    for e in events:
        if e["type"] == "http.response.start":
            return e["status"]
    return None


def _hdr(name, value):
    return (name.encode(), value.encode())


def test_a_fail_closed_sem_api_key_503():
    # REGRESSÃO: antes passava TUDO se state["api_key"] estivesse vazio.
    events, reached = _invoke(_state(None), [_hdr("host", "127.0.0.1:18081")])
    assert reached == []
    assert _status(events) == 503


def test_b_fail_closed_api_key_vazia_503():
    events, reached = _invoke(_state(""), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("authorization", "Bearer qualquer-coisa"),
    ])
    assert reached == []
    assert _status(events) == 503


def test_c_sem_auth_401():
    events, reached = _invoke(_state(KEY), [_hdr("host", "127.0.0.1:18081")])
    assert reached == []
    assert _status(events) == 401


def test_d_bearer_errado_401():
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("authorization", "Bearer chave-errada"),
    ])
    assert reached == []
    assert _status(events) == 401


def test_e_bearer_correto_passa():
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("authorization", f"Bearer {KEY}"),
    ])
    assert reached == [True]
    assert _status(events) == 200


def test_f_x_api_key_correto_passa():
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("x-api-key", KEY),
    ])
    assert reached == [True]
    assert _status(events) == 200


def test_g_host_fora_do_allowlist_403():
    # regressão do comportamento existente (DNS rebinding)
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "evil.example:18081"),
        _hdr("authorization", f"Bearer {KEY}"),
    ])
    assert reached == []
    assert _status(events) == 403


# ---------- P08: shape de erro por protocolo e request ID ----------

def _body(events):
    for e in events:
        if e["type"] == "http.response.body":
            return json.loads(e["body"].decode())
    return None


def _header(events, name):
    for e in events:
        if e["type"] == "http.response.start":
            for k, v in e.get("headers", []):
                if k.decode().lower() == name:
                    return v.decode()
    return None


def test_h_erro_anthropic_no_shape_do_sdk():
    """P08: /v1/messages negado usa o envelope que o SDK Anthropic
    reconhece — {"type":"error","error":{"type","message"}}; o envelope
    generico {"error":{...}} nao e parseado por ele."""
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("x-api-key", "chave-errada"),
    ], path="/v1/messages")
    assert reached == []
    body = _body(events)
    assert body["type"] == "error"
    assert body["error"]["type"] == "authentication_error"
    assert "api key" in body["error"]["message"]


def test_i_envelope_generico_preservado_fora_do_anthropic():
    """P08: fora de /v1/messages o contrato antigo {"error":{message,
    type,code}} segue igual (OpenAI SDK e clientes legados)."""
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("authorization", "Bearer errada"),
    ], path="/v1/chat/completions")
    assert reached == []
    body = _body(events)
    assert "type" not in body  # sem envelope anthropic
    assert body["error"]["type"] == "auth_error"
    assert body["error"]["code"] == 401


def test_j_request_id_em_toda_resposta():
    """P08: x-request-id curto (16 hex) ecoado em resposta de sucesso E
    de negacao — correlacao cliente/gateway sem expor conteudo."""
    events, reached = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
        _hdr("authorization", f"Bearer {KEY}"),
    ], path="/v1/chat/completions")
    assert reached == [True]
    rid_ok = _header(events, "x-request-id")
    assert rid_ok and len(rid_ok) == 16

    events2, _ = _invoke(_state(KEY), [
        _hdr("host", "127.0.0.1:18081"),
    ], path="/v1/chat/completions")
    rid_401 = _header(events2, "x-request-id")
    assert rid_401 and len(rid_401) == 16
    assert rid_401 != rid_ok
