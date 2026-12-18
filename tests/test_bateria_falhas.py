"""Failure battery F01-F16 (external battery section 4), real turn engine.

Flow tests drive server._run_chat_round_impl with a scripted fake client
(zero network/credentials), reusing the test_turn_policy_repro harness by
import. Recovery budget (initial + at most 2 recoveries, never a 4th
request) is proven by recorded chat/continue counters in rescue tests.

Flow: F01 (new + post-tool_result start, stream True/False), F02, F03, F04,
F05 (quote/fence/plan), F06, F07, F08, F09, F10, F11, F12, F13 (none/required),
F14 (commentary gate unit + post-gate flow + useful-text variant), F15
(JSON valid/invalid, media delivered, media commentary), F16 (3 parallel
conversations, per-session scripts).
Unit (muse.turn_policy.decide): F09 writing_uncertain, F12 blocked.
F09/F12 flows use explicit gateway_task reports from the executor.
They do not infer unknown writes or permission denial from model prose.
Controlled clock: not applicable outside the
CommentaryGate hold (MUSE_COMMENTARY_HOLD_S, shortened in F14); ping
timing uses short MUSE_SSE_KEEPALIVE_S plus a scripted fake delay.
"""
import asyncio
import json
import sys
import time
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from muse.client import _CommentaryGate  # noqa: E402
from muse.turn_policy import Attempt, decide  # noqa: E402
from server import ConnPool  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    FINAL, PROMISE, _DONE_ONLY, _invoke_events, _media_events, _text_events,
    _tool_body)
from test_turn_policy_repro import ScriptedMuseClient as _BaseClient  # noqa: E402


class FakeClient(_BaseClient):
    """Scripted client + delay, disconnect flip, per-session scripts."""

    session_chat_scripts: dict = {}
    session_continue_scripts: dict = {}
    on_gone = None

    @classmethod
    def reset(cls):
        super().reset()
        cls.session_chat_scripts.clear()
        cls.session_continue_scripts.clear()
        cls.on_gone = None

    async def _replay(self, events):
        for ev in events:
            kind = ev.get("type") if isinstance(ev, dict) else None
            if kind == "_delay":
                await asyncio.sleep(float(ev.get("seconds", 0.05)))
            elif kind == "_set_gone":
                if FakeClient.on_gone is not None:
                    FakeClient.on_gone()
            else:
                yield ev

    def _pick(self, per_session, shared, session_id):
        queue = per_session.get(session_id)
        if queue:
            return list(queue.popleft())
        if shared:
            return list(shared.popleft())
        return _text_events(FINAL)

    async def chat(self, session_id, prompt, items=None):
        FakeClient.recorded_chats.append(
            {"session_id": session_id, "prompt": prompt, "items": items})
        events = self._pick(FakeClient.session_chat_scripts,
                            FakeClient.chat_script, session_id)
        async for ev in self._replay(events):
            yield ev

    async def continue_turn(self, session_id, invoke_results, pre_text=""):
        FakeClient.recorded_continues.append(
            {"session_id": session_id, "invoke_results": list(invoke_results),
             "pre_text": pre_text})
        events = self._pick(FakeClient.session_continue_scripts,
                            FakeClient.continue_script, session_id)
        async for ev in self._replay(events):
            yield ev


class _FakeRequest:
    def __init__(self, gone=False):
        self.headers = {}
        self.gone = gone

    async def is_disconnected(self):
        return self.gone


@pytest.fixture()
def gateway_env(monkeypatch, tmp_path):
    FakeClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    monkeypatch.setattr(server, "MuseClient", FakeClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    saved = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": "k-bateria-test-1234567890", "port": 18081,
        "session": "auto", "cookies_file": "dummy-cookies.txt",
        "sessions": {}, "pending_invokes": {}, "command_names": {},
        "conv_locks": {}, "pool": pool})
    try:
        yield FakeClient
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved)


def _cont(content, call_ids, results, **extra):
    body = _tool_body(content, **extra)
    body["messages"] = [
        {"role": "user", "content": content},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": cid, "type": "function",
            "function": {"name": "run_tests", "arguments": "{}"}}
            for cid in call_ids]},
    ] + [{"role": "tool", "tool_call_id": cid, "content": text}
         for cid, text in results]
    return body


async def _run(body, request=None):
    result, items = {}, []
    async for item in server._run_chat_round_impl(
            request or _FakeRequest(), body, "openai", result):
        items.append(item)
    return result, items


async def _prime(content, invoke_id="inv-prime"):
    FakeClient.chat_script.append(_invoke_events(invoke_id))
    result, _ = await _run(_tool_body(content))
    assert [c["id"] for c in (result.get("calls") or [])] == [invoke_id]


def _marker():
    return {"type": "event", "event": "media.commentary", "payload": {}}


def _delay(seconds=0.05):
    return {"type": "_delay", "seconds": seconds}


def _streamed(items):
    return "".join(ev for kind, ev in items if kind == "text")


# F01: promise -> promise (recovery 1) -> call t1 -> continuation -> final.
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("start", ["new", "continuation"])
def test_f01_promise_promise_call_then_short_final(gateway_env, start, stream):
    content = f"Rode os testes F01 {start} stream={stream}"

    async def go():
        if start == "continuation":
            await _prime(content)
            gateway_env.continue_script.append(_text_events(PROMISE))
            body1 = _cont(content, ["inv-prime"],
                          [("inv-prime", "saida inicial")], stream=stream)
        else:
            gateway_env.chat_script.append(_text_events(PROMISE))
            body1 = _tool_body(content, stream=stream)
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_invoke_events("t1"))
        result1, _ = await _run(body1)
        chats1 = len(gateway_env.recorded_chats)
        conts1 = len(gateway_env.recorded_continues)
        gateway_env.continue_script.append(_text_events("12 passaram"))
        result2, _ = await _run(_cont(
            content, ["t1"], [("t1", "12 testes passaram")], stream=stream))
        return result1, result2, chats1, conts1

    result1, result2, chats1, conts1 = asyncio.run(go())
    assert [c["id"] for c in (result1.get("calls") or [])] == ["t1"]
    assert chats1 == 3  # initial/setup + 2 recoveries
    assert conts1 == (1 if start == "continuation" else 0)
    assert len(gateway_env.recorded_chats) == chats1  # no nudge in round 2
    assert len(gateway_env.recorded_continues) == conts1 + 1
    assert "12 passaram" in (result2["text"] or "")
    assert "incomplete" not in result2
    assert server.TURN_INCOMPLETE_NOTE not in (result2["text"] or "")


def test_f02_three_promises_exhaust_budget_with_note(gateway_env):
    for _ in range(3):
        gateway_env.chat_script.append(_text_events(PROMISE))
    result, _ = asyncio.run(_run(_tool_body("Rode os testes F02")))
    assert len(gateway_env.recorded_chats) == 3  # never a 4th request
    assert not result.get("calls")
    inc = result.get("incomplete") or {}
    assert inc.get("recovery_attempts") == 2
    assert inc.get("pending_tool_calls") == 0
    assert inc.get("side_effect_unknown") is False
    assert server.TURN_INCOMPLETE_NOTE in (result["text"] or "")


def test_f03_long_text_ending_in_promise_recovers(gateway_env):
    long_promise = ("Detalhe do contexto ja analisado. " * 16
                    + "Agora vou executar os testes")
    assert len(long_promise) > 500
    gateway_env.chat_script.append(_text_events(long_promise))
    gateway_env.chat_script.append(_text_events(FINAL))
    result, _ = asyncio.run(_run(_tool_body("Rode os testes F03")))
    assert len(gateway_env.recorded_chats) == 2
    assert FINAL in (result["text"] or "")
    assert "incomplete" not in result


def test_f04_short_result_after_tool_no_rescue_no_duplication(gateway_env):
    content = "Rode os testes F04"

    async def go():
        await _prime(content)
        gateway_env.continue_script.append(_text_events("12 testes passaram."))
        return await _run(_cont(content, ["inv-prime"],
                                [("inv-prime", "12 testes passaram")]))

    result, items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 1  # setup only, no nudge
    assert len(gateway_env.recorded_continues) == 1
    assert result["text"] == "12 testes passaram."
    assert _streamed(items).count("12 testes passaram.") == 1


@pytest.mark.parametrize("text", [
    'O relatorio cita "vou verificar" como exemplo de anuncio. '
    "Resultado entregue e conferido.",
    "Exemplo de anuncio:\n```\nvou verificar\n```\n"
    "Resultado entregue e conferido.",
    "Plano: 1) vou verificar os logs. 2) vou verificar os testes. "
    "3) entrego o relatorio final conferido.",
], ids=["quote", "fence", "plan"])
def test_f05_quoted_fenced_planned_promise_no_rescue(gateway_env, text):
    gateway_env.chat_script.append(_text_events(text))
    result, _ = asyncio.run(_run(_tool_body("Explique o relatorio F05")))
    assert len(gateway_env.recorded_chats) == 1
    assert not result.get("calls")
    assert "incomplete" not in result


def test_f06_complete_delivery_beats_long_interrupted_partial(gateway_env):
    long_partial = "PARCIAL-F06 " + "detalhe " * 60
    assert len(long_partial) > 400
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(
        _text_events(long_partial, status="interrupted"))
    gateway_env.chat_script.append(_text_events(FINAL))
    result, _ = asyncio.run(_run(_tool_body("Rode os testes F06")))
    assert len(gateway_env.recorded_chats) == 3
    assert (result["text"] or "").count(FINAL) == 1
    assert "PARCIAL-F06" not in (result["text"] or "")


def test_f07_blank_reply_recovers_into_call(gateway_env):
    gateway_env.chat_script.append(list(_DONE_ONLY))
    gateway_env.chat_script.append(_invoke_events("inv-f07"))
    result, _ = asyncio.run(_run(_tool_body("Rode os testes F07")))
    assert len(gateway_env.recorded_chats) == 2  # blank + 1 recovery
    assert [c["id"] for c in (result.get("calls") or [])] == ["inv-f07"]
    assert (result["text"] or "").strip() or result.get("calls")


def test_f08_parallel_calls_results_reverse_order(gateway_env):
    content = "Rode as duas verificacoes F08"
    gateway_env.chat_script.append(
        _invoke_events("inv-1") + _invoke_events("inv-2")
        + [{"type": "event", "event": "delta.message_done",
            "payload": {"status": "completed"}}])

    async def go():
        result1, _ = await _run(_tool_body(content))
        assert [c["id"] for c in (result1.get("calls") or [])] == [
            "inv-1", "inv-2"]
        gateway_env.continue_script.append(
            _text_events("Resultados conferidos: alfa e beta."))
        return await _run(_cont(
            content, ["inv-1", "inv-2"],
            [("inv-2", "resultado-beta"), ("inv-1", "resultado-alfa")]))

    result, _ = asyncio.run(go())
    assert len(gateway_env.recorded_continues) == 1
    sent = gateway_env.recorded_continues[0]["invoke_results"]
    assert len(sent) == 2
    assert dict(sent) == {"inv-1": "resultado-alfa",
                          "inv-2": "resultado-beta"}
    assert "alfa e beta" in (result["text"] or "")


def test_f09_unit_writing_uncertain_verify_state():
    assert decide(Attempt(writing_uncertain=True), 0)[0] == "verify_state"


def test_f09_flow_writing_uncertain_verify_state(gateway_env, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "tasks.json")
    result, _ = asyncio.run(_run(_tool_body(
        "Check the uncertain write",
        user="executor-f09",
        gateway_task={"id": "f09", "step": "edit", "writing_uncertain": True})))
    assert not gateway_env.recorded_chats
    assert result["incomplete"]["action"] == "verify_state"
    assert result["incomplete"]["side_effect_unknown"] is True


def test_f10_commentary_and_pings_no_concurrent_nudge(gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.01")
    gateway_env.chat_script.append([_marker(), _delay(0.06), _marker()])
    result, items = asyncio.run(_run(_tool_body("Gere a imagem F10")))
    assert len(gateway_env.recorded_chats) == 1
    assert not result.get("calls")
    assert any(kind == "ping" for kind, _ in items)


def test_f11_client_gone_during_recovery_stops(gateway_env):
    request = _FakeRequest()
    gateway_env.on_gone = lambda: setattr(request, "gone", True)
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append([
        {"type": "event", "event": "delta.text_append",
         "payload": {"text": FINAL}},
        {"type": "_set_gone"},
        {"type": "event", "event": "delta.message_done",
         "payload": {"status": "completed"}}])
    gateway_env.chat_script.append(_text_events("NAO DEVE SER PEDIDO"))
    result, items = asyncio.run(
        _run(_tool_body("Rode os testes F11"), request))
    assert request.gone is True
    assert len(gateway_env.recorded_chats) == 2  # counter stops at cancel
    assert server.TURN_INCOMPLETE_NOTE not in (result["text"] or "")
    assert server.TURN_INCOMPLETE_NOTE not in _streamed(items)
    assert "NAO DEVE SER PEDIDO" not in (result["text"] or "")


def test_f12_unit_blocked():
    assert decide(Attempt(blocked=True), 0)[0] == "blocked"


def test_f12_flow_blocked(gateway_env, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "tasks.json")
    result, _ = asyncio.run(_run(_tool_body(
        "Permission denied",
        user="executor-f12",
        gateway_task={"id": "f12", "step": "read", "blocked": True})))
    assert not gateway_env.recorded_chats
    assert result["incomplete"]["action"] == "blocked"


def test_f13a_tool_choice_none_promise_no_nudge(gateway_env):
    gateway_env.chat_script.append(_text_events(PROMISE))
    result, _ = asyncio.run(_run(_tool_body(
        "Responda sem ferramenta F13", tool_choice="none")))
    assert len(gateway_env.recorded_chats) == 1
    assert not result.get("calls")
    assert PROMISE in (result["text"] or "")


def test_f13b_tool_choice_required_no_call_warns(gateway_env):
    # o fluxo force_call incrementa o contador global _RESCUE
    # ("tc_sem_chamada"); snapshot/restore para nao vaziar no test_qos
    saved_rescue = dict(server._RESCUE)
    try:
        for text in ("Os testes foram executados e todos passaram sem erros.",
                     "Confirmo a execucao completa dos testes com sucesso.",
                     "Relatorio final: suite inteira verde, nenhum erro."):
            gateway_env.chat_script.append(_text_events(text))
        result, _ = asyncio.run(_run(_tool_body(
            "Rode os testes F13 required", tool_choice="required")))
        assert len(gateway_env.recorded_chats) == 3
        assert not result.get("calls")
        assert server.REQUIRED_FAIL_WARNING in (result["text"] or "")
    finally:
        server._RESCUE.clear()
        server._RESCUE.update(saved_rescue)


def _ta(text):
    return {"type": "event", "event": "delta.text_append",
            "payload": {"text": text}}


def test_f14_fragments_ping_invoke_narration_dropped(monkeypatch, gateway_env):
    # F14 em duas camadas: (1) o gate REAL (muse.client) descarta os
    # fragmentos de narracao na borda de invoke — o fake scripted bypassa
    # o gate, entao (2) o fluxo do motor recebe o stream pos-gate: a
    # chamada chega uma unica vez e nenhuma narracao vira entregavel.
    monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
    monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
    g = _CommentaryGate("sid-f14")

    def offer(text):
        return g.offer({"type": "event", "event": "delta.text_append",
                        "payload": {"session_id": "sid-f14", "text": text}},
                       text)

    assert offer("Vou") == []
    assert offer(" testar") == []
    g.invoke_edge()
    assert g.end_flush(got_text=False) == []

    gateway_env.chat_script.append(
        [_delay(0.05)] + _invoke_events("inv-f14"))
    result, items = asyncio.run(_run(_tool_body("Rode os testes F14")))
    assert len(gateway_env.recorded_chats) == 1
    assert [c["id"] for c in result.get("calls") or []] == ["inv-f14"]
    streamed = _streamed(items)
    assert "Vou testar" not in (result["text"] or "") + streamed


def test_f14b_fragments_plus_useful_text_not_lost(gateway_env, monkeypatch):
    # camada gate: narracao fragmentada + texto util sem borda — o
    # final_done descarrega o buffer e o texto util sai uma vez.
    monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
    monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
    g = _CommentaryGate("sid-f14b")

    def offer(text):
        return g.offer({"type": "event", "event": "delta.text_append",
                        "payload": {"session_id": "sid-f14b", "text": text}},
                       text)

    offer("Vou")
    offer(" testar ")
    offer("Resultado util: 12 testes passaram.")
    out = g.final_done()
    flushed = "".join(e["payload"]["text"] for e in out)
    assert flushed.count("Resultado util: 12 testes passaram.") == 1

    # camada motor: appends fragmentados entregam o texto util uma vez
    gateway_env.chat_script.append(
        [_ta("Vou"), _ta(" testar "),
         _ta("Resultado util: 12 testes passaram."),
         {"type": "event", "event": "delta.message_done",
          "payload": {"status": "completed"}}])
    result, _items = asyncio.run(_run(_tool_body("Rode os testes F14b")))
    assert (result["text"] or "").count("Resultado util") == 1


def test_f15a_json_valid_tool_choice_none_preserved(gateway_env):
    gateway_env.chat_script.append(_text_events('{"ok": true}'))
    result, _items = asyncio.run(_run(_tool_body(
        "Rode F15a", tool_choice="none",
        response_format={"type": "json_object"})))
    assert len(gateway_env.recorded_chats) == 1
    assert json.loads(result["text"]) == {"ok": True}
    assert result.get("json_unsatisfied") is not True


def test_f15b_json_invalid_own_rescue_flow(gateway_env):
    gateway_env.chat_script.append(
        _text_events("resultado ainda sem formato json"))
    gateway_env.chat_script.append(_text_events('{"ok": true}'))
    result, _items = asyncio.run(_run(_tool_body(
        "Rode F15b", response_format={"type": "json_object"})))
    assert len(gateway_env.recorded_chats) == 2
    try:
        assert json.loads(result["text"]) == {"ok": True}
    except (ValueError, TypeError):
        # fluxo proprio do JSON: sem crash, sinaliza insatisfeito
        assert result.get("json_unsatisfied") is True


def test_f15c_media_delivered_no_regeneration(gateway_env):
    gateway_env.chat_script.append(_media_events())
    result, _items = asyncio.run(_run(_tool_body("Rode F15c")))
    assert len(gateway_env.recorded_chats) == 1
    assert "https://vm/x.webp" in (result["text"] or "")
    assert "incomplete" not in result


def test_f15d_media_commentary_no_concurrent_nudge(gateway_env):
    gateway_env.chat_script.append([_marker()])
    result, _items = asyncio.run(_run(_tool_body("Rode F15d")))
    assert len(gateway_env.recorded_chats) == 1
    assert not result.get("calls")


def test_f16_three_parallel_conversations_isolated(gateway_env):
    now = time.time()
    FakeClient.session_chat_scripts.update({
        "sid-f16-1": deque([
            _text_events("PARCIAL-ALFA interrompido no meio.",
                         status="interrupted"),
            _text_events("PARCIAL-ALFA interrompido de novo.",
                         status="interrupted"),
            _text_events("PARCIAL-ALFA interrompido terceira vez.",
                         status="interrupted"),
        ]),
        "sid-f16-2": deque(
            [_text_events("Entrega BETA completa e conferida.")]),
        "sid-f16-3": deque([[_delay(0.05)]
                            + _text_events("Entrega GAMA que nao deve sair.")]),
    })
    bodies, reqs = [], []
    for sid, content in (("sid-f16-1", "Conteudo f16 ALFA"),
                         ("sid-f16-2", "Conteudo f16 BETA"),
                         ("sid-f16-3", "Conteudo f16 GAMA")):
        body = _tool_body(content)
        key = server.compute_conv_key(body, "openai")
        server.state["sessions"][key] = {"sid": sid, "created_at": now,
                                         "last_used": now}
        bodies.append(body)
        reqs.append(_FakeRequest(gone=(sid == "sid-f16-3")))

    async def go():
        return await asyncio.gather(*[_run(b, r) for b, r in
                                      zip(bodies, reqs)])

    results = asyncio.run(go())

    def text_of(i):
        return results[i][0].get("text") or ""

    # isolamento: cada rodada so contem o proprio marcador
    assert "ALFA" in text_of(0)
    assert "BETA" not in text_of(0) and "GAMA" not in text_of(0)
    assert text_of(1) == "Entrega BETA completa e conferida."
    assert "GAMA" not in text_of(2)
    for txt in (text_of(0), text_of(1)):
        assert "GAMA" not in txt

    # contadores independentes por sessao; sid-3 desconectou ANTES do
    # pedido: o motor nao abre nenhuma chamada nova apos o cancelamento
    counts = {}
    for rec in gateway_env.recorded_chats:
        counts[rec["session_id"]] = counts.get(rec["session_id"], 0) + 1
    assert counts == {"sid-f16-1": 3, "sid-f16-2": 1}
    assert "sid-f16-3" not in counts
    assert gateway_env.recorded_continues == []
