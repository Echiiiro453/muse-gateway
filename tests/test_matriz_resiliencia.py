"""Exercita transporte simulado e os três adaptadores ASGI sem provedor externo."""
import asyncio
from types import SimpleNamespace

import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_recuperacao_estabilidade import (
    TransportHarness, _chunk, _done_ev, _event_text, _invoke_ev, _names, _reset,
    _resp, _text_ev,
)
from muse import client as mc


@pytest.mark.parametrize("mode", ["on", "legacy", "observe", "INVALID", None])
@pytest.mark.parametrize("status", [None, 401, 429, 502, 503])
@pytest.mark.parametrize("phase", ["reset", "text", "invoke", "done"])
def test_transporte(monkeypatch, mode, status, phase):
    if mode is None:
        monkeypatch.delenv("MUSE_TURN_POLICY", raising=False)
    else:
        monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    scripts = [[_resp(status)]] if status else []
    scripts.append({
        "reset": [_reset()],
        "text": [_chunk(_text_ev("parcial")), _reset()],
        "invoke": [_chunk(_invoke_ev()), _reset()],
        "done": [_chunk(_text_ev("fim"), _done_ev()), _reset()],
    }[phase])
    scripts.append([_chunk(_text_ev("nova"), _done_ev())])
    h = TransportHarness(scripts)
    replay = phase == "reset" and mode in ("legacy", "observe")
    if phase == "reset" and not replay:
        with pytest.raises(mc.MuseError) as err:
            asyncio.run(h.collect_chat())
        assert err.value.kind == "outcome_unknown"
    else:
        events = asyncio.run(h.collect_chat())
        if phase == "invoke":
            assert _names(events) == ["client.invoke"]
        elif phase == "text":
            assert _event_text(events) == "parcial"
            assert _names(events)[-1] == "delta.stream_truncated"
        else:
            assert _event_text(events) == ("nova" if replay else "fim")
            assert _names(events).count("delta.message_done") == 1
    assert len(h.sends) == 1 + bool(status) + replay
    assert h.disconnects == bool(status) + replay


@pytest.mark.parametrize("failure", [ConnectionResetError, asyncio.TimeoutError])
@pytest.mark.parametrize("index", [1, 2])
def test_ws_send_incerto(failure, index, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    h = TransportHarness([])
    writes = []

    async def send(frame):
        writes.append(frame)
        if len(writes) == index:
            raise failure("simulado")

    c = h.client
    c.ws = SimpleNamespace(send=send)
    c.transport = SimpleNamespace(encrypt_http_request=lambda *a: (1, [b"a", b"b"]))
    c._headers_for = lambda method: {}
    c._send = mc.MuseClient._send.__get__(c)
    with pytest.raises(mc.MuseError) as err:
        asyncio.run(h.collect_chat())
    assert err.value.kind == "outcome_unknown"
    assert writes == [b"a", b"b"][:index]
    assert not h.connects and not h.cancel_calls


@pytest.mark.parametrize("session", [None, 0, 14, 15, 90])
@pytest.mark.parametrize("device", [None, 14, 15])
@pytest.mark.parametrize("tap", [None, -1, 29, 30])
def test_sessao(session, device, tap):
    now = 1800000000
    cookies, expiries = {}, {}
    for key, days in (("hatch_sess", session), (mc.DEVICE_COOKIE, device),
                      (mc.ONE_TAP_COOKIE, tap)):
        if days is not None:
            cookies[key] = "synthetic"
            if days:
                expiries[key] = now + days * 86400
    expected = tap in (29, 30) and (tap == 29 or device == 14 or session in (None, 14))
    assert mc.needs_one_tap_renewal(expiries, now, cookies) is expected


@pytest.fixture(params=[(a, s) for a in t._PATHS for s in (False, True)],
                ids=lambda p: p[0] + ("-sse" if p[1] else "-http"))
def route(request):
    return request.param


async def deliver(route, body):
    api, stream = route
    chunks = await t._post_p0(api, body)
    parts, calls, _, rid = t._public_p0(api, stream, chunks)
    return "".join(parts), calls, rid


def body_for(route, prompt):
    return t._request_p0(*route, prompt, ["read_file", "run_tests", "edit_file"])


def fragments(text, width):
    return [t._text_events(text[i:i+width])[0] for i in range(0, len(text), width)]


@pytest.mark.parametrize("length", [1, 8, 32, 63, 64, 65, 513])
@pytest.mark.parametrize("width", [1, 1024])
def test_interrupcao(p0, route, length, width):
    initial = "x" * length
    final = "Resultado completo."
    p0.chat_script.extend([fragments(initial, width) + t._text_events("", "interrupted")[1:],
                           t._text_events(final)])
    text, calls, _ = asyncio.run(deliver(route, body_for(route, "Rode os testes.")))
    assert not calls and len(p0.recorded_chats) == 2
    if length > 64 and route[1]:
        assert text.startswith(initial) and "Resposta interrompida" in text
        assert text.endswith(final) and text.count(final) == 1
    else:
        assert text == final


@pytest.mark.parametrize("start", ["Auditoria do parser", "Auditando `parser.py`",
                                  "AUDITORIA SOMENTE LEITURA do projeto"])
@pytest.mark.parametrize("intent", ["— vou verificar o código.", "– lendo o arquivo.",
                                    "- agora vou conferir os testes.", "— examinando o erro de permissão."])
@pytest.mark.parametrize("width", [1, 7, 512])
def test_preambulo(p0, route, start, intent, width):
    body = body_for(route, "Audite em modo somente leitura. Não altere nada.")
    p0.chat_script.append(fragments(start + " " + intent, width)
                          + t._invoke_p0([("blocked", "read_file")]))
    text, calls, _ = asyncio.run(deliver(route, body))
    assert not calls and not t.server.state["pending_invokes"]
    assert text == t.server.TURN_READ_ONLY_NOTE


async def after_tool(p0, route, events, name="read_file", value="Arquivo lido."):
    body = body_for(route, "Leia o arquivo e rode os testes.")
    p0.chat_script.append(t._invoke_p0([("first", name)]))
    text, calls, rid = await deliver(route, body)
    assert calls == [("first", name)]
    t._return_p0(route[0], body, text, calls, rid, [("first", value)])
    p0.continue_script.append(events)
    return body


@pytest.mark.parametrize("promise", ["Vou rodar os testes.", "Vou testar.",
                                    "Agora vou verificar.", "Vou conferir.",
                                    "Vou executar os testes.", "Vou validar."])
@pytest.mark.parametrize("outcome", ["call", "second", "exhausted"])
def test_abandono(p0, route, promise, outcome):
    async def scenario():
        body = await after_tool(p0, route, t._text_events(promise))
        if outcome != "call":
            p0.chat_script.append(t._text_events("Vou testar."))
        p0.chat_script.append(t._text_events("Vou conferir.") if outcome == "exhausted"
                              else t._invoke_p0([("next", "run_tests")]))
        return await deliver(route, body)
    text, calls, _ = asyncio.run(scenario())
    assert len(p0.recorded_continues) == 1
    assert len(p0.recorded_chats) == (2 if outcome == "call" else 3)
    if outcome == "exhausted":
        assert text == t.server.TURN_INCOMPLETE_NOTE and not calls
    else:
        assert not text.strip() and calls == [("next", "run_tests")]


@pytest.mark.parametrize("claim", ["Rodei os testes.", "Executei a suíte de testes.",
    "**Rodei os testes**.", "Pronto: rodei os testes.", "Já executei o pytest.",
    "Todos os 12 testes passaram.", "I ran the tests.", "12 tests passed.",
    "Os testes passaram."])
@pytest.mark.parametrize("prefix", ["", "O parser usa UTF-8. "])
def test_prova(p0, route, claim, prefix):
    async def scenario():
        events = fragments(prefix + claim, 2) + t._DONE_ONLY
        body = await after_tool(p0, route, events, value="Erro de leitura." if not prefix else "UTF-8")
        return await deliver(route, body)
    text, calls, _ = asyncio.run(scenario())
    assert text == (prefix.rstrip() + "\n\n" if prefix else "") + t.server._TEST_UNVERIFIED
    assert not calls and not t.server.state["pending_invokes"]


@pytest.mark.parametrize("tool", ["read_file", "run_tests", "edit_file"])
@pytest.mark.parametrize("duplicate", [False, True])
@pytest.mark.parametrize("stage", ["initial", "retry", "continuation"])
def test_ferramentas(p0, route, tool, duplicate, stage):
    async def scenario():
        wanted = [("one", tool)]
        events = t._invoke_p0(wanted + [("one" if duplicate else "two", tool)])
        if stage == "continuation":
            body = await after_tool(p0, route, events)
        else:
            body = body_for(route, "Leia o arquivo, edite e rode os testes.")
            if stage == "retry":
                p0.chat_script.append(t._text_events("Vou verificar."))
            p0.chat_script.append(events)
        _, calls, _ = await deliver(route, body)
        assert calls == (wanted if duplicate else wanted + [("two", tool)])
        assert set(t.server.state["pending_invokes"]) == {i for i, _ in calls}
    asyncio.run(scenario())


@pytest.mark.parametrize("text", [
    "Não rodei os testes.", "Se eu rodar os testes, aviso.", "O log diz: 12 testes passaram.",
    "Exemplo:\nRodei os testes.", "“Rodei os testes.”", "```txt\nRodei os testes.\n```",
    "O arquivo contém `Rodei os testes.`", "Rodei os testes?", "Os testes passaram ontem.",
    "Auditoria concluída — verifiquei o código.", "O relatório cita 12 testes aprovados.",
    "O parser usa UTF-8.", "O usuário disse: “Rodei os testes.”", "A leitura falhou.",
    "Ainda não há prova.", "Sem execução confirmada.", "O arquivo está vazio.",
    "A execução requer permissão.",
])
def test_falsos_positivos(p0, route, text):
    async def scenario():
        body = await after_tool(p0, route, t._text_events(text))
        return await deliver(route, body)
    actual, calls, _ = asyncio.run(scenario())
    assert actual == text and not calls


@pytest.mark.parametrize("case", ["initial", "failed", "confirmed", "late", "quote", "echo"])
def test_prova_adicional(p0, route, case):
    claim = "Rodei os testes. Todos os 12 testes passaram."
    prefix = ("O módulo é local. " * 32) if case == "late" else ""
    if case == "quote":
        prefix = "O log diz:\n"
        claim = "12 testes passaram."

    async def scenario():
        events = fragments(prefix + claim, 5) + t._DONE_ONLY
        if case in ("initial", "echo"):
            body = body_for(route, "Rode os testes." if case == "initial"
                            else f'Copie exatamente: "{claim}"')
            p0.chat_script.append(events)
        elif case in ("failed", "confirmed"):
            value = "Erro: permissão negada." if case == "failed" else "12 testes passaram."
            body = await after_tool(p0, route, events, "run_tests", value)
        else:
            body = await after_tool(p0, route, events)
        return await deliver(route, body)

    actual, calls, _ = asyncio.run(scenario())
    assert not calls
    if case in ("confirmed", "quote", "echo"):
        assert actual == prefix + claim
    else:
        assert actual == (prefix.rstrip() + "\n\n" if prefix else "") + t.server._TEST_UNVERIFIED


def test_replay_mesmo_invoke_apos_resultado(p0, route):
    async def scenario():
        events = t._invoke_p0([("first", "read_file"), ("next", "run_tests")])
        body = await after_tool(p0, route, events)
        return await deliver(route, body)

    _, calls, _ = asyncio.run(scenario())
    assert calls == [("next", "run_tests")]
    assert set(t.server.state["pending_invokes"]) == {"next"}
