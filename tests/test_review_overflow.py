"""R1 (auditoria 30abacc): overflow do buffer de revisao POR TENTATIVA.

O bug: a validacao do veredito usava
``overflow=json_overflow and not nudge_entregou`` com o overflow das
tentativas de nudge acumulado na MESMA flag da geracao inicial. Se a
recuperacao por nudge era ela mesma truncada pelo teto, entregar o
best limpava o taint e o prefixo truncado (que pode conter um objeto
verdict=done COMPLETO seguido da correcao cortada) era aceito,
concluindo o goal sobre texto sabidamente truncado.

Contrato pos-fix, nas duas pernas (continuacao pos-tool e rodada nova)
e nos dois modos de selecao (turn_policy on e legacy):
- nudge estoura o teto => nota _REVIEW_OVERFLOW_NOTE sem JSON (o juiz
  pausa), contador review_overflow incrementa, result marca
  review_overflow e o finish/stop vira length/max_tokens/incomplete;
- inicial estoura mas o nudge entrega texto limpo e completo =>
  veredito valido aceito, sem taint indevido da inicial;
- direto (sem nudge) estourando => segue nota + pausa (regressao A1).

Harness: ASGI real + FakeClient roteirizado (padrao de
tests/goal_review/testar.py e test_turn_policy_repro), teto do buffer
encurtado via monkeypatch para o corte cair depois do objeto completo.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from muse.turn_policy import Attempt, pick_best  # noqa: E402
from server import ConnPool  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    ScriptedMuseClient, _invoke_events, _text_events, _tool_body)

REVIEWER = ("You are now the reviewer. Decida o veredito do objetivo "
            "com base nas evidencias do executor.")
DONE = '{"verdict":"done","reason":"ok"}'
CONT = ('{"verdict":"continue","reason":"falta verificar",'
        '"next_step":"ler o resultado"}')
BROKEN = '{"verdict":"continue","reason":"Ainda falta ver'
# Objeto done COMPLETO + correcao continue depois do teto: o prefixo
# truncado e exatamente o que o parser do juiz aceitaria.
TAIL = DONE + " " * 200 + CONT
# Inicial que estoura sem conter veredito aceitavel no prefixo.
INITIAL_OVERFLOW = BROKEN + " " * 200 + CONT
# Veredito limpo e COMPLETO abaixo do teto (CONT inteiro estouraria).
CLEAN = '{"verdict":"continue","reason":"x"}'
CAP = len(DONE) + 20
assert len(DONE) < CAP < len(TAIL)
assert len(BROKEN) < CAP < len(INITIAL_OVERFLOW)
assert len(CLEAN) < CAP

API_KEY = "k-review-overflow-test-1234567890"


class _FakeMetricsHistory:
    mem_cheia = False

    def __init__(self):
        self.records = []

    def append(self, record):
        self.records.append(record)

    def tail(self, limit):
        return list(self.records[-limit:])


@pytest.fixture()
def gateway_env(monkeypatch, tmp_path):
    ScriptedMuseClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    monkeypatch.setattr(server, "MuseClient", ScriptedMuseClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    # Teto curto: o corte cai DEPOIS do objeto completo (cenario R1).
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", CAP)
    saved_state = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": API_KEY,
        "port": 18081,
        "session": "auto",
        "cookies_file": "dummy-cookies.txt",
        "sessions": {},
        "pending_invokes": {},
        "command_names": {},
        "conv_locks": {},
        "pool": pool,
        "metrics_history": _FakeMetricsHistory(),
    })
    try:
        yield ScriptedMuseClient
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved_state)

class _FakeRequest:
    headers: dict = {}

    async def is_disconnected(self) -> bool:
        return False


async def _run_round(body: dict) -> tuple[dict, list]:
    result: dict = {}
    items = []
    async for item in server._run_chat_round_impl(
            _FakeRequest(), body, "openai", result):
        items.append(item)
    return result, items


def _review_body() -> dict:
    # stream=True: review_buffer/hold_buf ligados (sem stream o texto
    # nao passa pelo teto e nao ha overflow a propagar). Tools auto:
    # o nudge de recuperacao so existe em request de agente.
    return _tool_body(REVIEWER, stream=True)


def _continuation_review_body() -> dict:
    body = _review_body()
    body["messages"] = [
        {"role": "user", "content": REVIEWER},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": "inv-policy-1", "type": "function",
            "function": {"name": "run_tests", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "inv-policy-1",
         "content": "12 testes passaram"},
    ]
    return body


async def _prime_invoke() -> None:
    ScriptedMuseClient.chat_script.append(_invoke_events())
    result, _items = await _run_round(_tool_body("Rode os testes R1"))
    assert result.get("calls"), "setup round should emit the invoke"


def _streamed_text(items: list) -> str:
    return "".join(v for kind, v in items if kind == "text")


def _assert_overflow_note(result: dict, items: list, before: int) -> None:
    # Nota fixa SEM JSON: o prefixo truncado (DONE completo) nao pode
    # chegar ao juiz, senao ele concluiria o goal sobre texto cortado.
    assert result["text"] == server._REVIEW_OVERFLOW_NOTE
    assert _streamed_text(items) == server._REVIEW_OVERFLOW_NOTE
    assert DONE not in result["text"]
    assert result.get("review_overflow") is True
    assert server._RESCUE["review_overflow"] == before + 1


def _assert_clean_verdict(result: dict, items: list, before: int) -> None:
    assert result["text"] == CLEAN
    assert _streamed_text(items) == CLEAN
    assert not result.get("review_overflow")
    assert server._RESCUE["review_overflow"] == before


# --- (a)/(d) nudge estoura o teto: nao conclui, nas duas pernas ----

@pytest.mark.parametrize("mode", ["on", "legacy"])
def test_new_round_nudge_overflow_does_not_conclude(
        gateway_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    gateway_env.chat_script.append(
        _text_events(BROKEN, status="interrupted"))
    gateway_env.chat_script.append(_text_events(TAIL))
    before = server._RESCUE["review_overflow"]
    result, items = asyncio.run(_run_round(_review_body()))
    _assert_overflow_note(result, items, before)
    assert len(gateway_env.recorded_chats) == 2  # inicial + 1 nudge


@pytest.mark.parametrize("mode", ["on", "legacy"])
def test_continuation_nudge_overflow_does_not_conclude(
        gateway_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    before = server._RESCUE["review_overflow"]

    async def go():
        await _prime_invoke()
        gateway_env.continue_script.append(
            _text_events(BROKEN, status="interrupted"))
        gateway_env.chat_script.append(_text_events(TAIL))
        return await _run_round(_continuation_review_body())

    result, items = asyncio.run(go())
    _assert_overflow_note(result, items, before)
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 2  # setup + 1 nudge


# --- (b)/(d) inicial estoura, nudge limpo: veredito aceito ---------

@pytest.mark.parametrize("mode", ["on", "legacy"])
def test_new_round_initial_overflow_clean_nudge_accepted(
        gateway_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    gateway_env.chat_script.append(
        _text_events(INITIAL_OVERFLOW, status="interrupted"))
    gateway_env.chat_script.append(_text_events(CLEAN))
    before = server._RESCUE["review_overflow"]
    result, items = asyncio.run(_run_round(_review_body()))
    _assert_clean_verdict(result, items, before)
    assert len(gateway_env.recorded_chats) == 2


@pytest.mark.parametrize("mode", ["on", "legacy"])
def test_continuation_initial_overflow_clean_nudge_accepted(
        gateway_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    before = server._RESCUE["review_overflow"]

    async def go():
        await _prime_invoke()
        gateway_env.continue_script.append(
            _text_events(INITIAL_OVERFLOW, status="interrupted"))
        gateway_env.chat_script.append(_text_events(CLEAN))
        return await _run_round(_continuation_review_body())

    result, items = asyncio.run(go())
    _assert_clean_verdict(result, items, before)
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 2


# --- (c) direto sem nudge segue pausando (regressao A1) ------------
# So policy "on": em legacy o gatilho por tamanho (<250) sempre
# nudga um texto truncado no teto curto, entao nao existe "direto".

def test_new_round_direct_overflow_pauses(gateway_env):
    gateway_env.chat_script.append(_text_events(TAIL))
    before = server._RESCUE["review_overflow"]
    result, items = asyncio.run(_run_round(_review_body()))
    _assert_overflow_note(result, items, before)
    assert len(gateway_env.recorded_chats) == 1


def test_continuation_direct_overflow_pauses(gateway_env):
    before = server._RESCUE["review_overflow"]

    async def go():
        await _prime_invoke()
        gateway_env.continue_script.append(_text_events(TAIL))
        return await _run_round(_continuation_review_body())

    result, items = asyncio.run(go())
    _assert_overflow_note(result, items, before)
    assert len(gateway_env.recorded_chats) == 1  # so o setup


def test_pick_best_carries_overflow_with_attempt():
    clean = Attempt(text=CLEAN, status="completed", overflow=False)
    cut = Attempt(text=TAIL[:CAP], status="interrupted", overflow=True)
    # Validade manda: o limpo completo vence o truncado, sem taint.
    assert pick_best(cut, clean) is clean
    assert pick_best(clean, cut) is clean
    # E o flag viaja com a tentativa escolhida quando ela e o best.
    assert pick_best(Attempt(), cut) is cut
    assert pick_best(Attempt(), cut).overflow is True


# --- (e) finish/stop operacional nos 3 protocolos ------------------
def test_asgi_stream_nudge_overflow_finish_length(gateway_env):
    # Ponta a ponta: motor real + adaptador OpenAI SSE.
    gateway_env.chat_script.append(
        _text_events(BROKEN, status="interrupted"))
    gateway_env.chat_script.append(_text_events(TAIL))

    async def go():
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {API_KEY}"}) as http:
            return await http.post("/v1/chat/completions",
                                   json=_review_body())

    resp = asyncio.run(go())
    assert resp.status_code == 200, resp.text
    frames = [line[6:] for line in resp.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    choices = [c for f in frames[:-1]
               for c in json.loads(f).get("choices", [])]
    text = "".join((c["delta"].get("content") or "") for c in choices)
    assert text == server._REVIEW_OVERFLOW_NOTE
    assert choices[-1]["finish_reason"] == "length"


class _ConnectedRequest(Request):
    async def is_disconnected(self) -> bool:
        return False


def _make_request(body: dict, path: str) -> Request:
    raw = json.dumps(body).encode("utf-8")
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw,
                    "more_body": False}
        return {"type": "http.disconnect"}

    return _ConnectedRequest(
        {"type": "http", "method": "POST", "path": path,
         "muse.responses_principal": b"synthetic-review",
         "headers": [(b"content-type", b"application/json")],
         "query_string": b""}, receive)


def _fake_overflow_round(monkeypatch):
    # Adaptador isolado: o motor ja provou que marca review_overflow
    # e entrega a nota; aqui o sujeito e o finish/stop de cada
    # protocolo (inclusive no-stream, onde o teto nao e alcancado
    # pelo caminho de revisao em prosa).
    async def fake(request, body, protocol, result):
        result["text"] = server._REVIEW_OVERFLOW_NOTE
        result["calls"] = None
        result["input_tokens"] = 10
        result["review_overflow"] = True
        yield ("text", server._REVIEW_OVERFLOW_NOTE)

    monkeypatch.setattr(server, "run_chat_round", fake)


async def _call_adapter(adapter: str, stream: bool):
    if adapter == "openai":
        path, handler = "/v1/chat/completions", server.oa_chat
        body = {"model": "muse",
                "messages": [{"role": "user", "content": "oi"}]}
    elif adapter == "anthropic":
        path, handler = "/v1/messages", server.anthropic_messages
        body = {"model": "muse", "max_tokens": 512,
                "messages": [{"role": "user", "content": "oi"}]}
    else:
        path, handler = "/v1/responses", server.responses_api
        body = {"model": "muse", "input": "oi"}
    if stream:
        body["stream"] = True
    resp = await handler(_make_request(body, path))
    if not stream:
        assert isinstance(resp, dict), resp
        return resp
    chunks = []
    async for chunk in resp.body_iterator:
        chunks.append(chunk.decode("utf-8")
                      if isinstance(chunk, bytes) else chunk)
    events = []
    for block in "".join(chunks).split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: ") and line[6:] != "[DONE]":
                events.append(json.loads(line[6:]))
    return events


@pytest.mark.parametrize("adapter", ["openai", "anthropic", "responses"])
@pytest.mark.parametrize("stream", [False, True])
def test_adapter_review_overflow_finish(monkeypatch, adapter, stream):
    _fake_overflow_round(monkeypatch)
    out = asyncio.run(_call_adapter(adapter, stream))
    note = server._REVIEW_OVERFLOW_NOTE
    if adapter == "openai" and not stream:
        assert out["choices"][0]["message"]["content"] == note
        assert out["choices"][0]["finish_reason"] == "length"
    elif adapter == "openai":
        choices = [c for p in out for c in p.get("choices", [])]
        text = "".join((c["delta"].get("content") or "")
                       for c in choices)
        assert text == note
        assert choices[-1]["finish_reason"] == "length"
    elif adapter == "anthropic" and not stream:
        assert out["content"][0]["text"] == note
        assert out["stop_reason"] == "max_tokens"
    elif adapter == "anthropic":
        deltas = [p for p in out if p.get("type") == "message_delta"]
        assert len(deltas) == 1
        assert deltas[0]["delta"]["stop_reason"] == "max_tokens"
    elif not stream:  # responses
        assert out["status"] == "incomplete"
        assert out["incomplete_details"] == {
            "reason": "max_output_tokens"}
    else:  # responses stream
        terminal = [p for p in out if p.get("type") in
                    ("response.completed", "response.incomplete")]
        assert len(terminal) == 1
        assert terminal[0]["type"] == "response.incomplete"
        assert terminal[0]["response"]["status"] == "incomplete"
        assert terminal[0]["response"]["incomplete_details"] == {
            "reason": "max_output_tokens"}


# --- P6: telemetria de overflow (residuos do R1) -------------------

@pytest.mark.parametrize("mode", ["on", "legacy"])
def test_two_nudge_attempts_clean_short_beats_overflow_long(
        gateway_env, monkeypatch, mode):
    # P6.3: 1a tentativa de nudge estoura o teto (prefixo longo no
    # cap), 2a entrega JSON limpo e curto. Antes, o legacy
    # selecionava por tamanho e ficava com o overflow (unsatisfied +
    # truncado); agora a recuperacao limpa vence nos dois modos.
    # (Em revisao o budget de geracoes corta a 2a tentativa, entao o
    # cenario de duas tentativas competindo e o json_object.)
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    gateway_env.chat_script.append(
        _text_events(BROKEN, status="interrupted"))
    gateway_env.chat_script.append(
        _text_events(TAIL, status="interrupted"))
    gateway_env.chat_script.append(_text_events('{"a": 1}'))
    before = server._RESCUE["review_overflow"]
    body = _tool_body("Responda em JSON", stream=True,
                      response_format={"type": "json_object"})
    result, items = asyncio.run(_run_round(body))
    assert result["text"] == '{"a": 1}'
    assert _streamed_text(items) == '{"a": 1}'
    assert not result.get("json_unsatisfied")
    assert not result.get("review_overflow")
    assert server._RESCUE["review_overflow"] == before
    assert len(gateway_env.recorded_chats) == 3  # inicial + 2 nudges


def _json_rescue_overflow_body() -> dict:
    return _tool_body("Responda em JSON", stream=True,
                      response_format={"type": "json_object"})


def _script_json_rescue_overflow(gateway_env) -> None:
    # Inicial invalida (sem JSON) mas completa: sem nudge, cai direto
    # no _json_finalize; o resgate estoura o teto curto do fixture.
    gateway_env.chat_script.append(_text_events("lixo sem json"))
    gateway_env.chat_script.append(_text_events(TAIL))


def test_json_rescue_overflow_counts_and_propagates(gateway_env):
    # P6.1: a base original completa segue entregue com
    # json_unsatisfied, mas o overflow do resgate conta e marca o
    # result (antes: invisivel, finish stop).
    _script_json_rescue_overflow(gateway_env)
    before = server._RESCUE["review_overflow"]
    result, items = asyncio.run(_run_round(_json_rescue_overflow_body()))
    assert result["text"] == "lixo sem json"
    assert _streamed_text(items) == "lixo sem json"
    assert result.get("json_unsatisfied") is True
    assert result.get("review_overflow") is True
    assert result.get("truncated") is True
    assert server._RESCUE["review_overflow"] == before + 1
    assert len(gateway_env.recorded_chats) == 2  # inicial + resgate


def test_asgi_json_rescue_overflow_finish_length(gateway_env):
    # P6.1 ponta a ponta: flag propagado vira finish_reason=length
    # no SSE, com a base original como texto.
    _script_json_rescue_overflow(gateway_env)
    before = server._RESCUE["review_overflow"]

    async def go():
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {API_KEY}"}) as http:
            return await http.post("/v1/chat/completions",
                                   json=_json_rescue_overflow_body())

    resp = asyncio.run(go())
    assert resp.status_code == 200, resp.text
    frames = [line[6:] for line in resp.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    choices = [c for f in frames[:-1]
               for c in json.loads(f).get("choices", [])]
    text = "".join((c["delta"].get("content") or "") for c in choices)
    assert text == "lixo sem json"
    assert choices[-1]["finish_reason"] == "length"
    assert server._RESCUE["review_overflow"] == before + 1


def test_asgi_review_vazio_pos_reann_counts_log_finish_stop(
        gateway_env, capsys):
    # P6.2: continuacao de revisao em que o modelo repete o pre_text
    # inteiro (reann suprime tudo) e os nudges voltam vazios: veredito
    # pulado e finish stop com texto vazio (comportamento mantido),
    # mas contador distinto + log registram o evento.
    pre = "Vou verificar o resultado dos testes."
    gateway_env.chat_script.append(
        _text_events(pre)[:-1] + _invoke_events())
    before = server._RESCUE.get("review_vazio_pos_reann", 0)

    async def go():
        result, _items = await _run_round(_tool_body("Rode os testes"))
        assert result.get("calls"), "setup round should emit the invoke"
        gateway_env.continue_script.append(_text_events(pre))
        gateway_env.chat_script.append(_text_events(""))
        gateway_env.chat_script.append(_text_events(""))
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {API_KEY}"}) as http:
            return await http.post("/v1/chat/completions",
                                   json=_continuation_review_body())

    resp = asyncio.run(go())
    assert resp.status_code == 200, resp.text
    frames = [line[6:] for line in resp.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    choices = [c for f in frames[:-1]
               for c in json.loads(f).get("choices", [])]
    text = "".join((c["delta"].get("content") or "") for c in choices)
    assert text == ""
    assert choices[-1]["finish_reason"] == "stop"
    assert server._RESCUE["review_vazio_pos_reann"] == before + 1
    assert "ev=review_vazio_pos_reann" in capsys.readouterr().out


# --- P7: Anthropic e /v1/responses ponta a ponta (motor real) -----
# Os testes de adaptador acima usam run_chat_round fake (provam o
# consumidor do flag). Aqui o produtor e o motor real: inicial
# interrompida + nudge que estoura o teto (overflow) ou entrega
# veredito limpo (controle), via ASGI nos dois protocolos que so
# tinham cobertura fake.

def _anthropic_review_body() -> dict:
    return {
        "model": "muse", "max_tokens": 512, "stream": True,
        "messages": [{"role": "user", "content": REVIEWER}],
        "tools": [{"name": "run_tests",
                   "description": "Roda os testes",
                   "input_schema": {"type": "object",
                                    "properties": {}}}],
    }


def _responses_review_body() -> dict:
    return {
        "model": "muse", "stream": True, "input": REVIEWER,
        "tools": [{"type": "function", "name": "run_tests",
                   "description": "Roda os testes",
                   "parameters": {"type": "object",
                                  "properties": {}}}],
    }


async def _post_asgi(path: str, body: dict):
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server.app),
            base_url="http://127.0.0.1",
            headers={"Authorization": f"Bearer {API_KEY}"}) as http:
        return await http.post(path, json=body)


def _sse_json_events(resp) -> list:
    events = []
    for line in resp.text.splitlines():
        if line.startswith("data: ") and line[6:] != "[DONE]":
            events.append(json.loads(line[6:]))
    return events


def _script_nudge_cenario(gateway_env, cenario: str) -> None:
    gateway_env.chat_script.append(
        _text_events(BROKEN, status="interrupted"))
    gateway_env.chat_script.append(
        _text_events(TAIL if cenario == "overflow" else CLEAN))


@pytest.mark.parametrize("cenario", ["overflow", "limpo"])
def test_asgi_anthropic_nudge_overflow_e_controle_limpo(
        gateway_env, cenario):
    _script_nudge_cenario(gateway_env, cenario)
    before = server._RESCUE["review_overflow"]
    resp = asyncio.run(_post_asgi("/v1/messages",
                                  _anthropic_review_body()))
    assert resp.status_code == 200, resp.text
    events = _sse_json_events(resp)
    text = "".join(
        e["delta"].get("text") or "" for e in events
        if e.get("type") == "content_block_delta"
        and e["delta"].get("type") == "text_delta")
    deltas = [e for e in events if e.get("type") == "message_delta"]
    assert len(deltas) == 1
    assert events[-1]["type"] == "message_stop"
    assert len(gateway_env.recorded_chats) == 2  # inicial + 1 nudge
    if cenario == "overflow":
        assert text == server._REVIEW_OVERFLOW_NOTE
        assert DONE not in text
        assert deltas[0]["delta"]["stop_reason"] == "max_tokens"
        assert server._RESCUE["review_overflow"] == before + 1
    else:
        assert text == CLEAN
        assert deltas[0]["delta"]["stop_reason"] == "end_turn"
        assert server._RESCUE["review_overflow"] == before


@pytest.mark.parametrize("cenario", ["overflow", "limpo"])
def test_asgi_responses_nudge_overflow_e_controle_limpo(
        gateway_env, cenario):
    _script_nudge_cenario(gateway_env, cenario)
    before = server._RESCUE["review_overflow"]
    resp = asyncio.run(_post_asgi("/v1/responses",
                                  _responses_review_body()))
    assert resp.status_code == 200, resp.text
    events = _sse_json_events(resp)
    text = "".join(e.get("delta") or "" for e in events
                   if e.get("type") == "response.output_text.delta")
    terminal = [e for e in events if e.get("type") in
                ("response.completed", "response.incomplete")]
    assert len(terminal) == 1
    assert len(gateway_env.recorded_chats) == 2  # inicial + 1 nudge
    if cenario == "overflow":
        assert text == server._REVIEW_OVERFLOW_NOTE
        assert DONE not in text
        assert terminal[0]["type"] == "response.incomplete"
        assert terminal[0]["response"]["status"] == "incomplete"
        assert terminal[0]["response"]["incomplete_details"] == {
            "reason": "max_output_tokens"}
        assert server._RESCUE["review_overflow"] == before + 1
    else:
        assert text == CLEAN
        assert terminal[0]["type"] == "response.completed"
        assert terminal[0]["response"]["status"] == "completed"
        assert terminal[0]["response"]["incomplete_details"] is None
        assert server._RESCUE["review_overflow"] == before


# --- P7: json_object + overflow explicito (fail-closed) ------------

def test_asgi_json_object_overflow_nao_entrega_prefixo_parseavel(
        gateway_env):
    # Revisao COM response_format json_object: a tentativa estoura o
    # teto do buffer JSON com um objeto done COMPLETO no prefixo
    # (TAIL). Fail-closed: o cliente recebe a nota fixa sem JSON
    # parseavel — nunca o objeto do prefixo —, finish length,
    # metadata de unsatisfied e os dois contadores incrementam.
    # Sem resgate/nudge: overflow nao gera nova tentativa.
    gateway_env.chat_script.append(_text_events(TAIL))
    before = server._RESCUE["review_overflow"]
    before_unsat = server._RESCUE["json_unsatisfied"]
    body = _tool_body(REVIEWER, stream=True,
                      response_format={"type": "json_object"})
    resp = asyncio.run(_post_asgi("/v1/chat/completions", body))
    assert resp.status_code == 200, resp.text
    frames = [line[6:] for line in resp.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    payloads = [json.loads(f) for f in frames[:-1]]
    choices = [c for p in payloads for c in p.get("choices", [])]
    text = "".join((c["delta"].get("content") or "") for c in choices)
    assert text == server._REVIEW_OVERFLOW_NOTE
    assert DONE not in text
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)
    assert choices[-1]["finish_reason"] == "length"
    assert payloads[-1].get("metadata") == {
        "gateway_json_unsatisfied": True}
    assert server._RESCUE["review_overflow"] == before + 1
    assert server._RESCUE["json_unsatisfied"] == before_unsat + 1
    assert len(gateway_env.recorded_chats) == 1


# --- P7: modos skip/suffix da entrega do nudge (ponta a ponta) -----
# _nudge_delivery ja tem unitario (test_server_nudge/test_qos); aqui o
# comportamento observavel no motor: em legacy o gatilho por tamanho
# (<250) nudga resposta curta legitima ja streamada. skip = nudge
# repetiu o streamado e NADA sai de novo (sem duplicar); suffix =
# nudge estendeu e so o sufixo sai. Contadores por modo conferidos.

_SKIP_SUFFIX_BASE = "Conferi e os 12 testes passaram."
assert len(_SKIP_SUFFIX_BASE) < 250


def test_nudge_skip_nao_duplica_texto_ja_streamado(
        gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    gateway_env.chat_script.append(_text_events(_SKIP_SUFFIX_BASE))
    gateway_env.chat_script.append(_text_events(_SKIP_SUFFIX_BASE))
    before_skip = server._RESCUE["nudge_skip"]
    before_suffix = server._RESCUE["nudge_suffix"]
    result, items = asyncio.run(
        _run_round(_tool_body("Rode os testes", stream=True)))
    assert _streamed_text(items) == _SKIP_SUFFIX_BASE
    assert result["text"] == _SKIP_SUFFIX_BASE
    assert server._RESCUE["nudge_skip"] == before_skip + 1
    assert server._RESCUE["nudge_suffix"] == before_suffix
    assert len(gateway_env.recorded_chats) == 2  # inicial + 1 nudge


def test_nudge_suffix_emite_so_o_sufixo_novo(gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    sufixo = " Detalhe: a suite completa ficou verde."
    gateway_env.chat_script.append(_text_events(_SKIP_SUFFIX_BASE))
    gateway_env.chat_script.append(
        _text_events(_SKIP_SUFFIX_BASE + sufixo))
    before_skip = server._RESCUE["nudge_skip"]
    before_suffix = server._RESCUE["nudge_suffix"]
    result, items = asyncio.run(
        _run_round(_tool_body("Rode os testes", stream=True)))
    textos = [v for kind, v in items if kind == "text"]
    assert textos[-1] == sufixo
    assert _streamed_text(items) == _SKIP_SUFFIX_BASE + sufixo
    assert result["text"] == _SKIP_SUFFIX_BASE + sufixo
    assert server._RESCUE["nudge_suffix"] == before_suffix + 1
    assert server._RESCUE["nudge_skip"] == before_skip
    assert len(gateway_env.recorded_chats) == 2  # inicial + 1 nudge
