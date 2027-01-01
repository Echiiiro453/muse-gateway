"""Reproduction tests for premature turn endings (external guide).

Part A tests the muse.turn_policy contract (Attempt/decide/pick_best/
 detect_promise). It is expected to pass now that turn_policy.py exists.

Part B drives the real nudge loop in server._run_chat_round_impl with a
scripted fake client. Expected RED on HEAD 906769a:
- case (a) new turn: recovery stops at 1/2 when the first recovery repeats
  a completed promise (server.py:5002-5018; same shape at 4605-4613).
- case (a-cont) continuation: same symptom after tool_result
  (server.py:4605-4613).
- case (b): a 548-char text ending in a promise escapes _deve_nudge
  (server.py:1825-1830).
- case (c): a short confirmed result after a tool still gets a rescue
  nudge because _deve_nudge only looks at length (server.py:1829-1830).
- case (d): best is picked by length, so a long interrupted attempt beats
  a short complete delivery (server.py:4597-4599 and 5002-5004).
Contracts (tool_choice=none, ready media, JSON mode) should stay green.

Part C: behavioral regressions from the adversarial review (GPT-6.3):
- observe mode must behave byte-a-byte like legacy in both loops;
- two EMPTY recoveries after an initial promise must emit the honest
  pending note + result["incomplete"] (A1);
- ready media in recovery 2 must not be lost to a competing promise
  attempt (D, pick_best validity);
- JSON mode must never leak the pending note into the deltas (H).
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from muse.turn_policy import Attempt, decide, detect_promise, pick_best  # noqa: E402
from server import ConnPool  # noqa: E402

PROMISE = "Vou rodar os testes agora."
FINAL = "Conferi e os 12 testes passaram."


def _long_promise_548() -> str:
    suffix = "Agora vou executar os testes"
    prefix = "Detalhe do contexto ja analisado. " * 8
    text = prefix + " " * (548 - len(suffix) - len(prefix)) + suffix
    assert len(text) == 548
    assert text.endswith(suffix)
    return text


# ----------------------------------------------------------------------
# Part A: policy contract
# ----------------------------------------------------------------------

def _simulate(*attempts: Attempt) -> list[str]:
    actions: list[str] = []
    for used, attempt in enumerate(attempts):
        action, _reason = decide(attempt, used)
        actions.append(action)
        if action != "recover":
            break
    return actions


def test_policy_15_decision_cases_from_guide():
    promise = Attempt(text=PROMISE, tools_available=True)
    ok = Attempt(text="12 testes passaram.", tools_available=True,
                 saw_tool_result=True)
    call = Attempt(tool_calls=1, tools_available=True)
    partial = Attempt(text="Resultado parcial. " * 40,
                      status="interrupted", tools_available=True)
    long_promise = Attempt(text=_long_promise_548(), tools_available=True)
    # Guide case 6 (missing proof) has no dedicated Attempt field; it is
    # represented here as a still-pending promise with no tool result.
    missing_proof = Attempt(text="Vou conferir os testes.",
                            tools_available=True, saw_tool_result=False)
    cases = [
        ((promise, promise, call), ["recover", "recover", "forward"]),
        ((promise, promise, promise),
         ["recover", "recover", "incomplete"]),
        ((ok,), ["deliver"]),
        ((long_promise, call), ["recover", "forward"]),
        ((promise, partial, ok), ["recover", "recover", "deliver"]),
        ((missing_proof, call), ["recover", "forward"]),
        ((Attempt(text="Preciso de acesso.", blocked=True),), ["blocked"]),
        ((Attempt(client_gone=True),), ["cancel"]),
        ((Attempt(writing_uncertain=True),), ["verify_state"]),
        ((Attempt(in_progress=True),), ["wait"]),
        ((Attempt(saw_media=True),), ["deliver"]),
        ((Attempt(tool_calls=2, tools_available=True),), ["forward"]),
        ((Attempt(text="parcial", truncated=True),), ["incomplete"]),
        ((Attempt(text="   ", tools_available=True), ok),
         ["recover", "deliver"]),
        ((Attempt(text="Vou viajar amanha.", tools_available=False),),
         ["deliver"]),
    ]
    assert len(cases) == 15
    for number, (attempts, expected) in enumerate(cases, 1):
        assert _simulate(*attempts) == expected, f"guide case {number}"


@pytest.mark.parametrize("tail", [
    "Isso pode levar alguns minutos.", "Pode demorar um pouco.",
    "Isso pode levar alguns minutos. Aguarde um instante.",
    "This may take a few seconds.",
])
def test_promise_before_wait_notice(tail):
    text = "Vou verificar os arquivos. " + tail
    assert detect_promise(text)
    assert decide(Attempt(text=text, tools_available=True), 0)[0] == "recover"


@pytest.mark.parametrize("text", [
    "Vou verificar os arquivos. Conferi os arquivos. Isso pode levar alguns minutos.",
    "Isso pode levar alguns minutos.", "Vou verificar os arquivos. Pode demorar?",
    "Vou verificar os arquivos. Isso pode levar alguns minutos, mas já terminei.",
])
def test_wait_notice_does_not_hide_result_or_question(text):
    assert not detect_promise(text)


@pytest.mark.parametrize("api", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True])
def test_p0_wait_notice_recovery(p0, api, stream):
    text = "Vou verificar os arquivos. Isso pode levar alguns minutos."
    body = _request_p0(api, stream, "Rode os testes.", ["run_tests"], "auto")
    p0.chat_script.extend([_text_events(text), _invoke_events()])
    async def run():
        parts, calls, _, rid = _public_p0(api, stream, await _post_p0(api, body))
        assert not "".join(parts)
        assert calls == [("inv-policy-1", "run_tests")]
        outputs = [("inv-policy-1", "12 testes passaram")]
        _return_p0(api, body, "", calls, rid, outputs)
        p0.continue_script.append(_text_events(FINAL))
        reply = _public_p0(api, stream, await _post_p0(api, body))
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == outputs
        assert not server.state["pending_invokes"]
        return reply

    parts, calls, *_ = asyncio.run(run())
    assert "".join(parts) == FINAL
    assert not calls and len(p0.recorded_chats) == 2


def test_policy_result_after_promise_sentence_delivers():
    attempt = Attempt(
        text="Vou conferir. Conferi e os 12 testes passaram.",
        tools_available=True, saw_tool_result=True)
    assert decide(attempt, 0)[0] == "deliver"


def test_policy_pick_best_validity_beats_length():
    long_interrupted = Attempt(text="x" * 500, status="interrupted",
                               truncated=True, tools_available=True)
    short_complete = Attempt(text="12 testes passaram.",
                             tools_available=True, saw_tool_result=True)
    winner = pick_best(long_interrupted, short_complete)
    assert winner is short_complete
    # Fields travel together: no status/text/truncated mixing.
    assert (winner.text, winner.status, winner.truncated) == (
        short_complete.text, "completed", False)

    complete_promise = Attempt(
        text="Contexto analisado. " * 20 + "Agora vou rodar os testes.",
        tools_available=True)
    winner = pick_best(complete_promise, short_complete)
    assert winner is short_complete
    assert winner.status == "completed" and winner.truncated is False


def test_policy_detect_promise_cases():
    assert detect_promise(_long_promise_548()) is True
    assert detect_promise("os 12 testes passaram") is False
    assert detect_promise("Exemplo:\n```\nvou rodar os testes\n```\n"
                          "Resultado entregue.") is False
    assert detect_promise("Quando vou rodar os testes?") is False
    assert detect_promise("Primeiro vou ler o arquivo.") is True
    assert detect_promise("Vou viajar amanha.") is False


def test_policy_detect_promise_review_edge_cases():
    # Review findings (F): past tense, file extensions, subordinate
    # result words, unclosed fence.
    assert detect_promise("Conferi o arquivo.") is False
    assert detect_promise("Rodei os testes e passaram.") is False
    assert detect_promise("Vou testar parser.py agora.") is True
    assert detect_promise("Vou verificar se os testes passaram.") is True
    assert detect_promise(
        "Vou te explicar o resultado: os 12 testes passaram.") is False
    assert detect_promise("Vou testar?") is False
    # unclosed fence: the promise is inside the code block, not prose
    assert detect_promise("O relatorio esta pronto.\n"
                          "```\nvou rodar os testes de novo") is False


# ----------------------------------------------------------------------
# Part B: flow tests against the real server nudge loop
# ----------------------------------------------------------------------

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
        self._vm_id = vm_id or "vm-turn-policy-test"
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
        return f"sid-policy-{ScriptedMuseClient._sid_seq}"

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
             "invoke_results": list(invoke_results), "pre_text": pre_text})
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


def _invoke_events(invoke_id: str = "inv-policy-1") -> list[dict]:
    return [{"type": "event", "event": "client.invoke",
             "payload": {"invoke_id": invoke_id,
                         "command_id": "run_tests",
                         "params_json": json.dumps({})}}]


def _media_events() -> list[dict]:
    return [
        {"type": "event", "event": "delta.presentation",
         "payload": {"kind": "image", "display_text": "Imagem pronta",
                     "data": {"images": [{
                         "label": "Imagem pronta",
                         "mime": "image/webp", "byte_len": 1,
                         "width": 2, "height": 3, "missing": False,
                         "publication_id": "pub-policy-1",
                         "variants": {"original": "https://vm/x.webp"}}]}}},
        {"type": "event", "event": "delta.message_done",
         "payload": {"status": "completed"}},
    ]


class _FakeRequest:
    headers: dict = {}

    async def is_disconnected(self) -> bool:
        return False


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
        "api_key": "k-turn-policy-test-1234567890",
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


def _tool_body(content: str, **extra) -> dict:
    body = {
        "model": "muse",
        "messages": [{"role": "user", "content": content}],
        "tools": [{"type": "function", "function": {
            "name": "run_tests", "description": "Roda os testes",
            "parameters": {"type": "object", "properties": {}}}}],
    }
    body.update(extra)
    return body


async def _run_round(body: dict) -> tuple[dict, list]:
    result: dict = {}
    items = []
    async for item in server._run_chat_round_impl(
            _FakeRequest(), body, "openai", result):
        items.append(item)
    return result, items


def _continuation_body(content: str) -> dict:
    body = _tool_body(content)
    body["messages"] = [
        {"role": "user", "content": content},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": "inv-policy-1", "type": "function",
            "function": {"name": "run_tests", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "inv-policy-1",
         "content": "12 testes passaram"},
    ]
    return body


async def _prime_invoke(content: str) -> None:
    ScriptedMuseClient.chat_script.append(_invoke_events())
    result, _items = await _run_round(_tool_body(content))
    assert result.get("calls"), "setup round should emit the invoke"


async def _complete_test_run(fake, prompt):
    result, items = await _run_round(_tool_body(prompt))
    assert [(c["id"], c["name"]) for c in result["calls"]] == [
        ("inv-policy-1", "run_tests")]
    assert result["calls"][0]["arguments"] == {}
    assert set(server.state["pending_invokes"]) == {"inv-policy-1"}
    assert not fake.recorded_continues
    assert FINAL not in result["text"]
    assert all(FINAL not in v for k, v in items if k == "text")
    fake.continue_script.append(_text_events(FINAL))
    reply, items = await _run_round(_continuation_body(prompt))
    cont, = fake.recorded_continues
    assert cont["invoke_results"] == [("inv-policy-1", "12 testes passaram")]
    assert not reply.get("calls") and not server.state["pending_invokes"]
    assert reply["text"] == FINAL
    return reply, items


def test_flow_a_new_turn_repeated_promise_uses_second_recovery(gateway_env):
    # Guide case (a): initial promise + repeated promise in recovery 1
    # must still spend recovery 2/2. RED today: stops after 1/2.
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_invoke_events())

    async def go():
        return await _complete_test_run(gateway_env, "Rode os testes do projeto A")

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert FINAL in result["text"]


def test_flow_a_continuation_repeated_promise_uses_second_recovery(
        gateway_env):
    # Guide case (a) on the post-tool_result continuation path.
    # RED today: stops after recovery 1/2.
    async def go():
        await _prime_invoke("Rode os testes do projeto B")
        gateway_env.continue_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(FINAL))
        return await _run_round(
            _continuation_body("Rode os testes do projeto B"))

    result, _items = asyncio.run(go())
    # 1 setup chat + 2 recovery chats.
    assert len(gateway_env.recorded_chats) == 3
    assert FINAL in result["text"]


def test_flow_pt_gerund_after_tool_recovers_next_call(gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    task = "Rode os testes focais e depois a suíte."
    progress = "Testes focais concluídos. Agora rodando a suíte."

    async def go():
        await _prime_invoke(task)
        gateway_env.continue_script.append(_text_events(progress))
        gateway_env.chat_script.append(_invoke_events("inv-policy-2"))
        return await _run_round(_continuation_body(task))

    result, _items = asyncio.run(go())
    assert [c["id"] for c in result.get("calls") or []] == ["inv-policy-2"]
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 2  # setup + one recovery
    assert not result.get("incomplete")


def test_flow_b_long_text_ending_in_promise_recovers(gateway_env):
    # Guide case (b): 548 chars ending in a promise must recover.
    # RED today: _deve_nudge lets it escape by length.
    gateway_env.chat_script.append(_text_events(_long_promise_548()))
    gateway_env.chat_script.append(_invoke_events())

    async def go():
        return await _complete_test_run(gateway_env, "Rode os testes do projeto C")

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 2
    assert FINAL in result["text"]


def test_flow_c_short_confirmed_result_after_tool_delivers(gateway_env):
    # Guide case (c): short result with a confirmed tool execution must
    # deliver immediately, with no rescue nudge. RED today: length-based
    # false-positive nudge fires.
    async def go():
        await _prime_invoke("Rode os testes do projeto D")
        gateway_env.continue_script.append(
            _text_events("12 testes passaram."))
        gateway_env.chat_script.append(_text_events(FINAL))
        return await _run_round(
            _continuation_body("Rode os testes do projeto D"))

    result, _items = asyncio.run(go())
    # Only the setup chat; no recovery chat after the tool result.
    assert len(gateway_env.recorded_chats) == 1
    assert "12 testes passaram." in result["text"]


def test_flow_d_best_is_short_complete_not_long_interrupted(gateway_env):
    # Guide case (d): recovery 1 interrupted/long, recovery 2 complete/
    # short. Best must be the short complete delivery. RED today: the
    # long interrupted text wins by length.
    long_partial = "PARCIAL-LONGO " + "detalhe " * 60
    assert len(long_partial) > 400
    short = "Um teste unitário verifica uma unidade de código isolada."
    gateway_env.chat_script.append(_text_events("Vou verificar a definição."))
    gateway_env.chat_script.append(
        _text_events(long_partial, status="interrupted"))
    gateway_env.chat_script.append(_text_events(short))

    async def go():
        return await _run_round(_tool_body("Explique o que é um teste unitário."))

    result, _items = asyncio.run(go())
    assert result["text"] == short and FINAL not in result["text"]
    assert len(gateway_env.recorded_chats) == 3
    assert not gateway_env.recorded_continues and not result.get("calls")
    assert not result.get("truncated") and not result.get("incomplete")
    assert "PARCIAL-LONGO" not in result["text"]


def test_flow_contracts_none_media_and_json_do_not_rescue(gateway_env):
    # Preserved contracts: tool_choice=none never rescues a promise,
    # ready media delivers without rescue, JSON mode keeps its own flow.
    async def go_none():
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events(PROMISE))
        result, _ = await _run_round(_tool_body(
            "Responda sem ferramenta F", tool_choice="none"))
        assert len(gateway_env.recorded_chats) == 1
        assert PROMISE in result["text"]

    async def go_media():
        gateway_env.reset()
        gateway_env.chat_script.append(_media_events())
        result, _ = await _run_round(_tool_body("Gere a imagem G"))
        assert len(gateway_env.recorded_chats) == 1
        assert result["text"].strip()

    async def go_json():
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events('{"ok": true}'))
        result, _ = await _run_round(_tool_body(
            "Responda em JSON H",
            response_format={"type": "json_object"}))
        assert len(gateway_env.recorded_chats) == 1
        assert json.loads(result["text"]) == {"ok": True}

    asyncio.run(go_none())
    asyncio.run(go_media())
    asyncio.run(go_json())


# ----------------------------------------------------------------------
# Part C: review regressions (observe/legacy parity, empty recoveries,
# media validity, JSON purity)
# ----------------------------------------------------------------------

_DONE_ONLY = [{"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}]


def test_flow_observe_matches_legacy_both_paths(gateway_env, monkeypatch):
    # Review finding B: observe decides and logs, but MUST act legacy
    # byte-a-byte - same number of recoveries, no note, no incomplete.
    monkeypatch.setenv("MUSE_TURN_POLICY", "observe")

    async def go_new_turn():
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        return await _run_round(_tool_body("Observe novo turno 1"))

    result, _items = asyncio.run(go_new_turn())
    # legacy stops after 1/2 (completed + best.strip())
    assert len(gateway_env.recorded_chats) == 2
    assert "incomplete" not in result
    assert server.TURN_INCOMPLETE_NOTE not in (result["text"] or "")

    async def go_best_by_length():
        gateway_env.reset()
        long_partial = "PARCIAL-OBSERVE " + "detalhe " * 60
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(
            _text_events(long_partial, status="interrupted"))
        gateway_env.chat_script.append(_text_events(FINAL))
        return await _run_round(_tool_body("Observe novo turno 2"))

    result, _items = asyncio.run(go_best_by_length())
    # legacy selection is by length: the long partial wins (no pick_best)
    assert "PARCIAL-OBSERVE" in result["text"]

    async def go_continuation():
        gateway_env.reset()
        await _prime_invoke("Observe continuacao 3")
        gateway_env.continue_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        return await _run_round(
            _continuation_body("Observe continuacao 3"))

    result, _items = asyncio.run(go_continuation())
    assert len(gateway_env.recorded_chats) == 2
    assert "incomplete" not in result
    assert server.TURN_INCOMPLETE_NOTE not in (result["text"] or "")


def test_flow_empty_recoveries_emit_incomplete_note(gateway_env):
    # Review finding A1: initial promise + two EMPTY recoveries left the
    # promise pending with no note and no result["incomplete"].
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_DONE_ONLY)
    gateway_env.chat_script.append(_DONE_ONLY)

    async def go():
        return await _run_round(_tool_body("Rode os testes do projeto F"))

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert result.get("incomplete", {}).get("reason") == "pending_promise"
    assert server.TURN_INCOMPLETE_NOTE in (result["text"] or "")


def test_flow_media_in_second_recovery_not_lost_to_promise(gateway_env):
    # Review finding D: recovery 2 delivers ready media with an
    # interrupted done while best holds a repeated promise. The media
    # must win pick_best (validity 3) and be delivered without the
    # pending note.
    media_interrupted = [
        {"type": "event", "event": "delta.presentation",
         "payload": {"kind": "image", "display_text": "Imagem pronta",
                     "data": {"images": [{
                         "label": "Imagem pronta",
                         "mime": "image/webp", "byte_len": 1,
                         "width": 2, "height": 3, "missing": False,
                         "publication_id": "pub-policy-2",
                         "variants": {"original":
                                      "https://vm/media2.webp"}}]}}},
        {"type": "event", "event": "delta.message_done",
         "payload": {"status": "interrupted"}},
    ]
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(media_interrupted)

    async def go():
        return await _run_round(_tool_body("Rode os testes e gere a midia G"))

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert "https://vm/media2.webp" in (result["text"] or "")
    assert "incomplete" not in result
    assert server.TURN_INCOMPLETE_NOTE not in (result["text"] or "")


def test_flow_json_mode_promise_never_leaks_note_into_deltas(gateway_env):
    # Review finding H: in JSON mode the pending note must not enter
    # the SSE deltas nor pollute the _json_finalize base; only the
    # result["incomplete"] metadata carries the pending state.
    async def go_json_repeated_promises():
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events('{"concluido": true}'))
        return await _run_round(_tool_body(
            "Rode os testes do projeto H",
            stream=True,
            response_format={"type": "json_object"}))

    result, items = asyncio.run(go_json_repeated_promises())
    for kind, ev in items:
        if kind == "text":
            assert server.TURN_INCOMPLETE_NOTE not in ev
    assert result.get("incomplete", {}).get("reason") == "pending_promise"
    # The two nudges exhausted the budget. No fourth generation is allowed.
    assert json.loads(result["text"]) == {"error": "pending_promise"}
    assert result["json_unsatisfied"]
    assert [v for k, v in items if k == "text"] == [result["text"]]
    assert len(gateway_env.chat_script) == 1

    async def go_json_valid_recovery():
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events(PROMISE))
        gateway_env.chat_script.append(_text_events('{"ok": 1}'))
        return await _run_round(_tool_body(
            "Rode os testes do projeto I",
            stream=True,
            response_format={"type": "json_object"}))

    result, _items = asyncio.run(go_json_valid_recovery())
    assert "incomplete" not in result
    assert json.loads(result["text"]) == {"ok": 1}


# P0. Run in the validator's disposable process (including pre-import state).
_WORK = "Corrija o bug e rode os testes."
_LANG = [
    "Vou verificar os arquivos.", "Vamos conferir isso agora.",
    "Deixa eu dar uma olhada.", "Agora vou implementar a correção.",
    "Primeiro, preciso conferir o código.", "Conferindo os logs…",
    "Aplicando a correção no módulo…", "Rodando os testes agora.",
    "Lendo `server.py` para descobrir a causa.",
    "Já volto com o resultado dos testes.", "Fiz a edição. Agora vou validar.",
    "Vou verificar se os testes passaram.", "Checando a versão instalada…",
    "Em seguida, vou executar a suíte.", "**Vou conferir** o diff.",
    "Let me check the files.", "I'll run the tests now.",
    "I’ll inspect the logs first.", "Running the test suite…",
    "The patch is ready. I will verify it now.",
    "Verifiquei o arquivo.", "Conferência concluída.", "Checagem finalizada.",
    "Verificação: 12 testes passaram.", "Conferiram os registros ontem.",
    "Eu verificaria o caminho antes de reinstalar.", "Vou ao mercado amanhã.",
    "Quer que eu execute os testes?", "Qual pasta você autorizou?",
    "Não consigo continuar sem a chave de teste.",
    "A execução foi bloqueada por falta de permissão.",
    "Vou explicar o resultado: os 12 testes passaram.",
    "O exemplo usa a expressão “vou verificar”.", '`echo "Vou executar agora"`',
    "Vou executar agora.", "Primeiro, salve o arquivo. Depois, feche a janela.",
    "A opção “Iniciando” aparece na tela.", "I checked the files. All tests passed.",
    "Shall I proceed with the migration?", "The process is running.",
]


@pytest.mark.parametrize("n", [pytest.param(i, id=f"L{i:02}") for i in range(1, 41)])
def test_p0_language(n):
    prompt = {
        25: "Quando conferiram os registros?", 26: "O que você recomenda?",
        27: "Aonde vai amanhã?", 28: "Peça autorização antes de testar.",
        29: "Confirme o diretório antes de agir.", 32: "Explique o resultado.",
        33: "Explique a expressão.", 34: "Exemplifique com echo.",
        35: 'Copie exatamente: "Vou executar agora."',
        36: "Ensine como fechar sem perder dados.", 37: "Qual opção aparece?",
        38: "Report the test results.", 39: "Ask before migrating.",
        40: "Report process status.",
    }.get(n, _WORK if n <= 20 or n in (30, 31) else "Confirme a verificação.")
    a = Attempt(text=_LANG[n-1], user_text=prompt, tools_available=True,
                saw_tool_result=n in (21, 22, 23, 24, 30, 31, 32, 38),
                in_progress=n == 40)
    action = "recover" if n <= 20 else "wait" if n == 40 else "deliver"
    assert detect_promise(a.text) is (n <= 20 or n == 35)
    assert decide(a, 0)[0] == action


@pytest.fixture
def p0(gateway_env, monkeypatch, tmp_path):
    import copy
    import socket
    from muse.response_store import ResponseStore

    def offline(*args, **kwargs):
        pytest.fail("unexpected network access")

    connect = socket.socket.connect

    def local_connect(sock, address):
        # Windows may implement the event loop's socketpair via loopback.
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1") and address[1] != 18081:
            return connect(sock, address)
        offline()

    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", offline)
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    store = ResponseStore(tmp_path / "p0.db")
    monkeypatch.setattr(server.responses_bridge, "_STORE", store)
    for name in ("_TURN_POLICY", "_RESCUE"):
        monkeypatch.setattr(server, name, copy.deepcopy(getattr(server, name)))
    server._TURN_POLICY["decisoes"] = {}
    server.state["metrics_history"] = []
    try:
        yield gateway_env
    finally:
        gateway_env.reset()
        store.close()


_PATHS = {"chat": "/v1/chat/completions", "anthropic": "/v1/messages",
          "responses": "/v1/responses"}


async def _post_p0(api, body, on_send=None, *, timeout=10):
    data = json.dumps(body).encode()
    scope = {
        "type": "http", "method": "POST", "path": _PATHS[api],
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "scheme": "http", "query_string": b"", "http_version": "1.1",
        "headers": [(b"host", b"127.0.0.1"), (b"content-type", b"application/json"),
                    (b"authorization", b"Bearer " + server.state["api_key"].encode())],
    }
    chunks = []
    statuses = []
    closed = False

    async def receive():
        nonlocal data
        if data is None:
            await asyncio.Event().wait()
        first, data = data, None
        return {"type": "http.request", "body": first, "more_body": False}

    async def send(message):
        nonlocal closed
        assert not closed
        if message["type"] == "http.response.start":
            statuses.append(message["status"])
            return
        assert message["type"] == "http.response.body"
        closed = not message.get("more_body", False)
        chunk = message.get("body", b"")
        if chunk:
            chunks.append(chunk)
            if on_send:
                on_send(chunk)

    await asyncio.wait_for(server.app(scope, receive, send), timeout)
    assert closed and statuses == [200]
    return chunks


def _public_p0(api, stream, chunks, expected_args=None):
    """Decode sends in order; return text fragments, calls, reason and response id."""
    expected_args = {} if expected_args is None else expected_args
    from test_compaction_http import _sse_frames

    frames = [f for raw in chunks for f in _sse_frames(raw.decode())] if stream else []
    if stream:
        kinds = [k for k, _ in frames]
        assert not {"error", "response.failed"}.intersection(kinds)
        assert not any("error" in obj and obj["error"] for _, obj in frames)
    else:
        obj = json.loads(b"".join(chunks))
    calls = []
    parts = []
    if api == "chat":
        if stream:
            assert kinds[-1] == "[DONE]" and kinds.count("[DONE]") == 1
            packets = [p for _, p in frames[:-1]]
            assert len({p["id"] for p in packets}) == 1
            assert packets[-1]["usage"] and packets[-1]["choices"] == []
            choices = [c for p in packets for c in p["choices"]]
            reason, = [c["finish_reason"] for c in choices if c["finish_reason"]]
            assert choices[-1]["finish_reason"] == reason
            messages = [c["delta"] for c in choices]
        else:
            choice, = obj["choices"]
            reason, messages = choice["finish_reason"], [choice["message"]]
        for msg in messages:
            if msg.get("content"):
                parts.append(msg["content"])
            for c in msg.get("tool_calls", []):
                fn = c["function"]
                assert json.loads(fn["arguments"]) == expected_args
                calls.append((c["id"], fn["name"]))
        return parts, calls, reason, None
    if api == "anthropic":
        if stream:
            assert kinds.count("message_start") == kinds.count("message_stop") == 1
            assert kinds[-1] == "message_stop"
            reason, = [p["delta"]["stop_reason"] for k, p in frames if k == "message_delta"]
            opened = None
            blocks = []
            for kind, p in frames:
                if kind == "content_block_start":
                    assert opened is None and p["index"] == len(blocks)
                    opened = p["index"]
                    blocks.append(p["content_block"])
                    args = ""
                    if blocks[-1]["type"] == "text":
                        parts.append(blocks[-1]["text"])
                elif kind == "content_block_delta":
                    assert opened == p["index"]
                    delta = p["delta"]
                    if delta["type"] == "text_delta":
                        parts.append(delta["text"])
                    else:
                        args += delta["partial_json"]
                elif kind == "content_block_stop":
                    assert opened == p["index"]
                    if blocks[-1]["type"] == "tool_use":
                        assert json.loads(args) == expected_args
                    opened = None
            assert opened is None
        else:
            reason, blocks = obj["stop_reason"], obj["content"]
            parts = [b["text"] for b in blocks if b["type"] == "text"]
        for b in blocks:
            if b["type"] == "tool_use":
                assert b["input"] == ({} if stream else expected_args)
                calls.append((b["id"], b["name"]))
        return parts, calls, reason, None
    if stream:
        terminal, = [k for k in kinds if k in ("response.completed", "response.incomplete")]
        assert kinds[-1] == terminal
        obj = frames[-1][1]["response"]
        assert terminal == "response." + obj["status"]
        assert all(p["response"]["id"] == obj["id"] for _, p in frames if "response" in p)
        parts = [p["delta"] for k, p in frames if k == "response.output_text.delta"]
        assert "".join(parts) == obj.get("output_text", "")
        done = [p["item"] for k, p in frames if k == "response.output_item.done"]
        assert [i["id"] for i in done] == [i["id"] for i in obj["output"]]
        for item in done:
            if item["type"] == "function_call":
                args = "".join(p["delta"] for k, p in frames
                               if k == "response.function_call_arguments.delta"
                               and p["item_id"] == item["id"])
                assert json.loads(args) == json.loads(item["arguments"]) == expected_args
    else:
        parts = [obj.get("output_text", "")]
    for item in obj["output"]:
        if item["type"] == "function_call":
            assert json.loads(item["arguments"]) == expected_args
            calls.append((item["call_id"], item["name"]))
    return parts, calls, obj["status"], obj["id"]


def _request_p0(api, stream, prompt, names, choice=None):
    body = _tool_body(prompt, stream=stream)
    schema = {"type": "object", "properties": {}}
    tools = [{"name": name, "parameters": schema} for name in names]
    if api == "responses":
        body.pop("messages")
        body.update(input=prompt, tools=[dict(t, type="function") for t in tools])
    elif api == "anthropic":
        body.update(max_tokens=2048, tools=[{"name": n, "input_schema": schema} for n in names])
    else:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
        if stream:
            body["stream_options"] = {"include_usage": True}
    if not names:
        del body["tools"]
    if choice:
        body["tool_choice"] = ({"type": "any" if choice == "required" else choice}
                               if api == "anthropic" else choice)
    return body


def _return_p0(api, body, text, calls, rid, outputs, expected_args=None):
    expected_args = {} if expected_args is None else expected_args
    body.pop("tool_choice", None)
    if api == "responses":
        body.update(previous_response_id=rid, input=[
            {"type": "function_call_output", "call_id": i, "output": value}
            for i, value in outputs])
    elif api == "anthropic":
        blocks = [{"type": "text", "text": text}] if text else []
        blocks.extend({"type": "tool_use", "id": i, "name": n,
                       "input": dict(expected_args)}
                      for i, n in calls)
        body["messages"].extend([
            {"role": "assistant", "content": blocks},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": i, "content": value}
                for i, value in outputs]}])
    else:
        body["messages"].append({"role": "assistant", "content": text or None,
                                 "tool_calls": [
            {"type": "function", "id": i,
             "function": {"name": n, "arguments": json.dumps(expected_args)}}
            for i, n in calls]})
        body["messages"].extend({"role": "tool", "tool_call_id": i, "content": value}
                                for i, value in outputs)


def _invoke_p0(calls):
    events = []
    for ident, name in calls:
        ev, = _invoke_events(ident)
        ev["payload"]["command_id"] = name
        events.append(ev)
    return events


_DETAIL = "O parser usa o índice anterior. " * 25
_BLOCK = "A execução foi bloqueada por falta de permissão."
_SHORT = "12 passaram."
_DIRECT = {
    9: (_WORK, _SHORT),
    10: (_WORK, _BLOCK),
    13: ('Copie exatamente: "Vou executar agora."', "Vou executar agora."),
    14: ("Exemplifique uma promessa em código.", "```\nVou rodar os testes.\n```"),
    15: ("Migre os dados para um dos bancos.", "Qual dos dois bancos devo usar?"),
    16: ("Só planeje, sem executar.", "1. Ler os arquivos.\n2. Aplicar a correção."),
    17: ("Explique um teste unitário.", "Ele verifica uma unidade de código isolada."),
    18: ("Não use ferramentas. Explique o teste.", "O teste compara dois valores."),
}


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("n", [pytest.param(i, id=f"I{i:02}") for i in range(1, 25)])
def test_p0_delivery(p0, api, stream, n, request):
    properties = request.node.user_properties
    prompt, expected = _DIRECT.get(n, (_WORK, ""))
    if n == 23:
        prompt = "Continue a correção do parser resumida acima e rode os testes."
    prior = {7: "read_file", 8: "edit_file", 9: "run_tests", 10: "edit_file",
             11: "run_tests", 22: "delegate"}.get(n)
    target = {1: "read_file", 2: "read_file", 4: "edit_file",
              6: "edit_file", 7: "edit_file"}.get(n, "run_tests")
    wanted = [] if n in _DIRECT or n in (5, 11, 21, 24) else [("next", target)]
    if n == 20:
        wanted = [("left", "read_file"), ("right", "run_tests")]
    names = [] if n == 17 else ["read_file", "edit_file", "run_tests", "delegate"]
    body = _request_p0(api, stream, prompt, names, {18: "none", 19: "required"}.get(n))
    invoke = _invoke_p0(wanted)
    fragments = [_text_events(t)[0] for t in ("Dei", "xa", " eu ", "verifi", "car", "…")]
    prefix = "O caso vazio retorna zero."
    scripts = {
        1: [_text_events("Vou conferir.")[:1] + invoke],
        2: [fragments + invoke],
        3: [_text_events("Vou rodar os testes."), invoke],
        4: [_text_events("Agora vou corrigir."), _text_events("Aplicando a correção…"), invoke],
        5: [_text_events(PROMISE) for _ in range(3)],
        6: [_text_events(_DETAIL + "\n\nAgora vou editar."), invoke],
        7: [_text_events("Vou aplicar o patch."), invoke],
        8: [_text_events("Ajustei o arquivo. Agora vou testar."), invoke],
        11: [_text_events("Verificando…")[:1] + _text_events("\n" + _SHORT)],
        12: [_text_events("Vou verificar se os testes passaram."), invoke],
        19: [_text_events(PROMISE), invoke],
        20: [invoke],
        21: [_text_events(prefix, "interrupted"), _text_events(prefix + " Sem erros.")],
        22: [_text_events("Vou verificar os resultados."), invoke],
        23: [_text_events("Agora vou testar."), invoke],
        24: [_text_events(PROMISE), _DONE_ONLY, _DONE_ONLY],
    }.get(n, [_text_events(expected)])
    expected = {5: server.TURN_INCOMPLETE_NOTE, 6: _DETAIL, 8: "Ajustei o arquivo.",
                11: _SHORT, 21: prefix + " Sem erros.", 24: server.TURN_INCOMPLETE_NOTE
                }.get(n, expected).strip()
    nudges = server._RESCUE["nudges"]
    retries = server._RESCUE["retry_vazio"]

    async def step(request, text, tools, results=None):
        chunks = await _post_p0(api, request)
        parts, calls, reason, rid = _public_p0(api, stream, chunks)
        actual = "".join(parts).strip()
        properties.append(("p0_counts", json.dumps({
            "chat": len(p0.recorded_chats), "continue": len(p0.recorded_continues),
            "nudges": server._RESCUE["nudges"] - nudges,
            "retry": server._RESCUE["retry_vazio"] - retries,
            "calls": len(calls), "pending": len(server.state["pending_invokes"]),
            "terminal": reason, "visible_matches": actual == text,
            "decisions": server._TURN_POLICY["decisoes"]})))
        assert actual == text
        assert calls == tools
        assert set(server.state["pending_invokes"]) == {i for i, _ in tools}
        assert reason == {"chat": "tool_calls" if calls else "stop",
                          "anthropic": "tool_use" if calls else "end_turn",
                          "responses": "completed"}[api]
        if calls:
            _return_p0(api, request, actual, calls, rid, results)

    async def scenario():
        if n == 23:
            summary = "O parser foi ajustado. Falta testar."
            compact = _request_p0(api, stream, "Resuma o ajuste do parser.", [])
            compact["model"] = "muse/muse-compaction"
            p0.chat_script.append(_text_events(summary))
            await step(compact, summary, [])
            assert len(p0.recorded_chats) == 1
            if api == "responses":
                body["input"] = summary + "\n" + prompt
            else:
                body["messages"][0]["content"] = summary + "\n" + prompt
        if prior:
            first = [("prior", prior)]
            value = {7: "Arquivo lido.", 8: "Edição aplicada.", 9: _SHORT,
                     10: "Erro: permissão negada.", 11: "12 testes passaram",
                     22: "Subagente: patch pronto."}[n]
            p0.chat_script.append(_invoke_p0(first))
            await step(body, "", first, [("prior", value)])
            p0.continue_script.append(scripts[0])
            p0.chat_script.extend(scripts[1:])
        else:
            p0.chat_script.extend(scripts)
        outputs = [(i, "Resultado " + name) for i, name in reversed(wanted)]
        await step(body, expected, wanted, outputs)
        if n == 19:
            metric, = server.state["metrics_history"]
            assert metric["recovery_attempts"] == 1
            assert metric["recovery"] == "useful"
        assert len(p0.recorded_chats) == len(scripts) + int(n == 23)
        assert len(p0.recorded_continues) == int(bool(prior))
        if prior:
            assert p0.recorded_continues[0]["invoke_results"] == [("prior", value)]
        if wanted:
            p0.continue_script.append(_text_events("Resultado recebido."))
            await step(body, "Resultado recebido.", [])
            if n == 19:
                first_metric, continuation_metric = server.state["metrics_history"]
                assert first_metric["recovery_attempts"] == 1
                assert continuation_metric["recovery_attempts"] == 0
                assert continuation_metric["recovery"] == "none"
            assert sorted(p0.recorded_continues[-1]["invoke_results"]) == sorted(outputs)
        assert len(p0.recorded_continues) == int(bool(prior)) + int(bool(wanted))
        assert len(p0.recorded_chats) == len(scripts) + int(n == 23)
        assert not p0.chat_script and not p0.continue_script
        assert server._RESCUE["nudges"] - nudges == int(len(scripts) > 1)
        assert server._RESCUE["retry_vazio"] == retries
        assert not server.state["pending_invokes"]

    asyncio.run(scenario())


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("opening", ["Vou conferir.\n", "Vou conferir. Vou testar.\n", ""])
@pytest.mark.parametrize("indent", ["", " ", "  ", "   "], ids=["flush", "one", "two", "three"])
def test_p0_result_before_fence(p0, api, stream, split, opening, indent):
    result = f"Resultado parcial disponível.\n{indent}```python\npass\n{indent}```"
    text = opening + result
    events = [_text_events(c)[0] for c in (text if split else [text])]
    p0.chat_script.append(events + _invoke_events("one"))
    body = _request_p0(api, stream, _WORK, ["run_tests"])
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == result
    assert calls == [("one", "run_tests")]
    assert len(p0.recorded_chats) == 1 and not p0.recorded_continues


@pytest.mark.parametrize("continuation", [False, True])
@pytest.mark.parametrize("split", [False, True])
def test_p0_two_announcements_around_result(p0, continuation, split):
    async def run():
        prompt = "Rode os testes."
        if continuation:
            await _prime_invoke(prompt)
        body = _continuation_body(prompt) if continuation else _tool_body(prompt)
        body["stream"] = True
        text = "Vou conferir. O parser usa o índice anterior. Agora vou testar."
        events = [_text_events(piece)[0] for piece in (list(text) if split else [text])]
        script = p0.continue_script if continuation else p0.chat_script
        script.append(events + _invoke_events("one"))
        return await _run_round(body)

    result, items = asyncio.run(run())
    assert result["text"].strip() == "O parser usa o índice anterior."
    assert "".join(v for k, v in items if k == "text") == result["text"]
    assert [c["id"] for c in result["calls"]] == ["one"]


@pytest.mark.parametrize("continuation", [False, True])
@pytest.mark.parametrize("case", ["missing", "blank", "invalid", "duplicate", "parallel",
                                  "unlisted", "alias", "restricted", "valid"])
def test_p0_ordinary_recovery_identity(p0, monkeypatch, continuation, case):
    async def run():
        prompt = "Rode os testes."
        if continuation:
            await _prime_invoke(prompt)
        body = _continuation_body(prompt) if continuation else _tool_body(prompt)
        body["stream"] = True
        events = _invoke_events("one")
        payload = events[0]["payload"]
        if case == "missing":
            payload.pop("invoke_id")
        elif case in ("blank", "invalid"):
            payload["invoke_id"] = "  " if case == "blank" else 17
        elif case in ("duplicate", "parallel"):
            events.extend(_invoke_events("one" if case == "duplicate" else "two"))
        elif case in ("unlisted", "alias"):
            payload["command_id"] = "old_tool"
            if case == "alias":
                monkeypatch.setitem(server.state["command_names"], "old_tool", "run_tests")
        elif case == "restricted":
            body["tools"].append({"type": "function", "function": {"name": "other"}})
            body["tool_choice"] = {"type": "allowed_tools", "allowed_tools": {
                "mode": "auto", "tools": [{"type": "function", "function": {"name": "other"}}]}}
        script = p0.continue_script if continuation else p0.chat_script
        script.append(_text_events("Vou rodar os testes."))
        p0.chat_script.append(events + _text_events("A execução foi bloqueada por falta de permissão."))
        return await _run_round(body)

    result, _ = asyncio.run(run())
    ids = {"valid": ["one"], "duplicate": ["one"], "parallel": ["one", "two"]}.get(case, [])
    assert [c["id"] for c in result.get("calls") or []] == ids
    assert set(server.state["pending_invokes"]) == set(ids)
    assert len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues) == int(continuation)


def test_p0_E01_evidence_scope(p0):
    assert [decide(Attempt(text=PROMISE, tools_available=True, saw_tool_result=flag), 0)
            for flag in (False, True)] == [
                ("recover", "pending_promise"), ("deliver", "valid_delivery")]
    seen = []

    def observe(frame, event, arg):
        if event == "call" and frame.f_code is decide.__code__:
            a = frame.f_locals["a"]
            if a.text == PROMISE:
                seen.append((frame.f_locals["attempts_used"], a.saw_tool_result))

    async def scenario():
        await _prime_invoke(_WORK)
        p0.continue_script.append(_text_events(PROMISE))
        p0.chat_script.extend([_text_events(PROMISE), _invoke_events("verify")])
        previous = sys.getprofile()
        try:
            sys.setprofile(observe)
            result, _ = await _run_round(_continuation_body(_WORK))
        finally:
            sys.setprofile(previous)
        assert [c["id"] for c in result["calls"]] == ["verify"]
        assert set(seen) == {(0, False), (1, False)}
        assert len(p0.recorded_continues) == 1 and len(p0.recorded_chats) == 3

    asyncio.run(scenario())


def test_p0_E02_active_generation(p0):
    p0.chat_script.append(_text_events(PROMISE)[:1] + [
        {"type": "event", "event": "media.commentary", "payload": {}}])
    result, _ = asyncio.run(_run_round(_tool_body("Gere uma imagem.")))
    assert result["saw_commentary"] and not result.get("calls")
    assert server._TURN_POLICY["decisoes"] == {"wait": 1}
    assert len(p0.recorded_chats) == 1


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("indent", ["", "  "], ids=["flush", "indented"])
def test_p0_revision_fence(p0, api, stream, split, indent):
    example = f'{indent}```python\nprint("Vou executar.")\n{indent}```'
    text = "Vou conferir.\n\n" + example
    events = [_text_events(c)[0] for c in text] + _DONE_ONLY if split else _text_events(text)
    p0.chat_script.extend([events, _invoke_events("check")])
    body = _request_p0(api, stream, _WORK, ["run_tests"])
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == example
    assert calls == [("check", "run_tests")] and len(p0.recorded_chats) == 2


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("case", ["example", "execute", "continued", "exhausted"])
def test_p0_fenced_command_is_not_execution(p0, api, stream, case):
    code = "```sh\npytest\n```"
    user = "Rode os testes."
    text = "Vou rodar os testes.\n" + code
    if case == "example":
        user = "Exemplifique uma promessa em código."
        text = "```sh\n# Vou rodar os testes.\npytest\n```"
    body = _request_p0(api, stream, user, ["run_tests"])
    attempt = Attempt(text=text, tools_available=True, user_text=user)
    if case == "example":
        assert decide(attempt, 0) == ("deliver", "valid_delivery")
    else:
        assert decide(attempt, 0) == ("recover", "pending_promise")

    async def scenario():
        if case == "continued":
            p0.chat_script.append(_invoke_events("prior"))
            _, calls, _, rid = _public_p0(api, stream, await _post_p0(api, body))
            _return_p0(api, body, "", calls, rid, [("prior", "Falha anterior.")])
            p0.continue_script.append(_text_events(text))
        else:
            p0.chat_script.append(_text_events(text))
        if case == "exhausted":
            p0.chat_script.extend([_DONE_ONLY, _DONE_ONLY])
        elif case != "example":
            p0.chat_script.append(_invoke_events("next"))
        return _public_p0(api, stream, await _post_p0(api, body))

    parts, calls, *_ = asyncio.run(scenario())
    visible = "".join(parts)
    if case == "example":
        assert visible == text and not calls and len(p0.recorded_chats) == 1
    elif case == "exhausted":
        assert visible == code + "\n\n" + server.TURN_INCOMPLETE_NOTE
        assert not calls and not server.state["pending_invokes"] and len(p0.recorded_chats) == 3
    else:
        assert visible == code and calls == [("next", "run_tests")]
        assert set(server.state["pending_invokes"]) == {"next"}
        assert len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues) == int(case == "continued")


@pytest.mark.parametrize("prompt,answer", [
    ("Só planeje, sem executar.", "Vou rodar os testes."),
    ("Não use ferramentas.", "Vou conferir."),
    ("Do not execute anything.", "I'll run the tests."),
    (_WORK, "Vou executar os testes após sua aprovação."),
    (_WORK, "Vou executar se você autorizar."),
    (_WORK, "Vou executar os testes. Posso prosseguir?"),
])
@pytest.mark.parametrize("continuation", [False, True])
def test_p0_revision_approval(p0, prompt, answer, continuation):
    async def run():
        if continuation:
            await _prime_invoke(_WORK)
            p0.continue_script.append(_text_events(answer))
            return await _run_round(_continuation_body(prompt))
        p0.chat_script.append(_text_events(answer))
        return await _run_round(_tool_body(prompt))
    result, _ = asyncio.run(run())
    assert len(p0.recorded_chats) == 1
    assert len(p0.recorded_continues) == int(continuation)
    assert not result.get("calls")
    expected = server.TURN_PERMISSION_NOTE if prompt != _WORK else answer
    assert result["text"] == expected


@pytest.mark.parametrize("continuation", [False, True])
@pytest.mark.parametrize("end", ["empty", "promise", "tool"])
def test_p0_revision_counts(p0, continuation, end):
    async def run():
        body = _tool_body(_WORK)
        if continuation:
            await _prime_invoke(_WORK)
            body = _continuation_body(_WORK)
            p0.continue_script.append(_text_events(PROMISE))
        else:
            p0.chat_script.append(_text_events(PROMISE))
        server._TURN_POLICY["decisoes"].clear()
        p0.chat_script.extend([_invoke_events("next")] if end == "tool" else
                              [_DONE_ONLY if end == "empty" else _text_events(PROMISE)] * 2)
        await _post_p0("chat", body)
    asyncio.run(run())
    assert server._TURN_POLICY["decisoes"] == (
        {"recover": 1, "forward": 1} if end == "tool" else {"recover": 2, "incomplete": 1})
    metric = server.state["metrics_history"][-1]
    assert metric["recovery"] == ("useful" if end == "tool" else "exhausted")
    assert metric["recovery_attempts"] == (1 if end == "tool" else 2)


def test_p0_required_exhaustion_metrics(p0):
    body = _request_p0("chat", False, _WORK, ["run_tests"], "required")
    p0.chat_script.extend(_text_events(PROMISE) for _ in range(3))
    parts, calls, *_ = _public_p0("chat", False, asyncio.run(_post_p0("chat", body)))
    assert not calls and not server.state["pending_invokes"]
    assert "".join(parts).count(server.REQUIRED_FAIL_WARNING) == 1
    assert len(p0.recorded_chats) == 3 and not p0.recorded_continues
    metric, = server.state["metrics_history"]
    assert metric["recovery_attempts"] == 2
    assert metric["recovery"] == "exhausted"


def test_p0_revision_commentary_drop(p0):
    marker = "PRIVATE_SYNTHETIC_COMMENT"
    p0.chat_script.append(_text_events("Resultado parcial: 12 passaram.")[:1] + [
        {"type": "event", "event": "media.commentary", "payload": {"text": marker}},
        {"type": "event", "event": "delta.stream_truncated",
         "payload": {"reason": "connection_lost"}}])
    result, items = asyncio.run(_run_round(_tool_body(_WORK)))
    assert result["truncated"] and result["saw_commentary"]
    assert marker not in str((result, items))
    assert not result.get("calls") and len(p0.recorded_chats) == 1


@pytest.mark.parametrize("mode", ["auto", "required"])
@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
def test_p0_revision_no_action(p0, mode, api, stream):
    body = _request_p0(api, stream, "Não execute nada.", ["run_tests"], mode)
    p0.chat_script.append(_text_events("Vou rodar os testes."))
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == server.TURN_PERMISSION_NOTE
    assert not calls and len(p0.recorded_chats) == 1
    assert server._TURN_POLICY["decisoes"] == {"blocked": 1}


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("prompt,choice", [("Não use ferramentas.", "auto"),
                                           ("Não faça nada.", "required")])
def test_p0_forbidden_initial_invoke(p0, api, stream, prompt, choice, monkeypatch):
    rejected = []

    async def reject(self, ident, result):
        rejected.append((ident, bool(result.get("error"))))

    monkeypatch.setattr(p0, "invoke_result", reject, raising=False)
    body = _request_p0(api, stream, prompt, ["run_tests"], choice)
    p0.chat_script.append(_invoke_events("denied"))
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == server.TURN_PERMISSION_NOTE
    assert not calls and rejected == [("denied", True)]
    assert len(p0.recorded_chats) == 1 and not p0.recorded_continues
    assert server._TURN_POLICY["decisoes"] == {"blocked": 1}
    _idle_p0()


@pytest.mark.parametrize("prompt", ["Não faça nada.", "Não use ferramentas."],
                         ids=["no-action", "no-tools"])
def test_p0_forbidden_continuation_invoke(p0, monkeypatch, prompt):
    proposed = Attempt(user_text=prompt, tools_available=True, tool_calls=1)
    assert decide(proposed, 0) == ("blocked", "permission_required")
    quoted = Attempt(user_text=f'Procure a frase "{prompt}" no arquivo.',
                     tools_available=True, tool_calls=1)
    assert decide(quoted, 0) == ("forward", "tool_calls")
    rejected = []

    async def reject(self, ident, result):
        rejected.append((ident, bool(result.get("error"))))

    monkeypatch.setattr(p0, "invoke_result", reject, raising=False)

    async def scenario():
        await _prime_invoke(_WORK)
        body = _continuation_body(_WORK)
        body["messages"].insert(1, {"role": "user", "content": prompt})
        p0.continue_script.append(_invoke_events("denied"))
        result, items = await _run_round(body)
        assert not result.get("calls")
        assert result["text"] == server.TURN_PERMISSION_NOTE
        assert "".join(v for k, v in items if k == "text") == result["text"]
        assert rejected == [("denied", True)]
        assert len(p0.recorded_chats) == 1
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == [("inv-policy-1", "12 testes passaram")]
        assert server._TURN_POLICY["decisoes"] == {"forward": 1, "blocked": 1}
        _idle_p0()

    asyncio.run(scenario())


def test_p0_revision_reset_after_write(p0, tmp_path, monkeypatch):
    from muse.client import MuseError
    from test_recuperacao_estabilidade import TransportHarness, SID, _reset
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "ledger.json")
    effect = tmp_path / "accepted.txt"
    transport = TransportHarness([[_reset()]], commit_file=effect)

    async def offline(force_new_token=False):
        raise MuseError("offline", kind="auth")

    transport.client.connect = offline
    async def chat(self, session_id, prompt, items=None):
        async for event in transport.client.chat(SID, prompt, timeout=3):
            yield event
    monkeypatch.setattr(p0, "chat", chat)
    body = _tool_body(_WORK, user="p0-reset", gateway_task={
        "id": "synthetic-reset", "step": "write", "pending_step": "edit"})
    async def run():
        with pytest.raises(MuseError) as err:
            await _run_round(body)
        assert err.value.kind == "outcome_unknown"
        server.state.pop("task_ledger")
        retry, _ = await _run_round(body)
        assert retry["incomplete"]["action"] == "verify_state"
        assert retry["incomplete"]["side_effect_unknown"] and not retry.get("calls")
    asyncio.run(run())
    assert len(transport.sends) == len(effect.read_text().splitlines()) == 1


def test_p0_revision_transport(p0, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "ledger.json")
    prompt = "Aplique a edição uma vez."
    task = {"id": "offline-p0", "step": "edit", "pending_step": "apply edit"}
    identity = {"user": "p0-operator", "gateway_task": task}
    async def run():
        p0.chat_script.append(_invoke_events())
        first, _ = await _run_round(_tool_body(prompt, **identity))
        assert [c["id"] for c in first["calls"]] == ["inv-policy-1"]
        body = {**_continuation_body(prompt), **identity}
        p0.continue_script.append([{"type": "event", "event": "delta.stream_truncated",
                                    "payload": {"reason": "connection_lost"}}])
        lost, _ = await _run_round(body)
        assert lost["truncated"] and not lost.get("calls")
        server.state.pop("task_ledger")
        await _post_p0("chat", body)
        assert server.state["metrics_history"][-1]["recovery"] == "uncertain"
        retry, _ = await _run_round(body)
        assert retry["incomplete"]["action"] == "verify_state"
        assert retry["incomplete"]["side_effect_unknown"] and not retry.get("calls")
    asyncio.run(run())
    assert len(p0.recorded_chats) == len(p0.recorded_continues) == 1


def test_p0_E03_uncertain_write():
    write = Attempt(text="Vou gravar o arquivo.", tools_available=True,
                    status="interrupted", writing_uncertain=True)
    for used in range(3):
        assert decide(write, used) == ("verify_state", "writing_uncertain")


def _idle_p0():
    assert not server.state["pending_invokes"]
    for entry in server.state["pool"].entries.values():
        assert not entry.in_flight and not entry.pending_invoke_ids
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())


@pytest.mark.parametrize("during", [pytest.param(1, id="E04-prefix"),
                                    pytest.param(2, id="E05-recovery")])
def test_p0_cancel(p0, monkeypatch, during):
    async def scenario():
        paused = asyncio.Event()
        released = asyncio.Event()
        chunks = []

        class Paused(p0):
            async def chat(self, *args, **kwargs):
                async for ev in super().chat(*args, **kwargs):
                    yield ev
                    if len(p0.recorded_chats) == during:
                        paused.set()
                        try:
                            await asyncio.Event().wait()
                        finally:
                            released.set()

        monkeypatch.setattr(server, "MuseClient", Paused)
        if during == 2:
            p0.chat_script.append(_text_events(PROMISE))
        p0.chat_script.append(_text_events("Vou conferir.")[:1] + _invoke_events())
        task = asyncio.create_task(_post_p0("chat", _tool_body(_WORK, stream=True), chunks.append))
        try:
            await asyncio.wait_for(paused.wait(), 3)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        await asyncio.wait_for(released.wait(), 2)
        assert len(p0.recorded_chats) == during
        assert not p0.recorded_continues
        assert all(chunk.startswith(b":") for chunk in chunks)
        _idle_p0()

    asyncio.run(scenario())


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("mode", ["split", "single", "echo"])
@pytest.mark.parametrize("opening", ["Verificando…\n", "Vou conferir. Vou testar.\n",
                                     "Vou conferir.\nVou testar. Agora vou verificar.\n"])
def test_p0_I11_long_result(p0, stream, mode, opening):
    report = "O parser aceita entradas vazias. " * 32 + "12 passaram."
    reply = opening + report
    assert len(report) > server._AnnouncementBuffer.limit
    prompt = f'Copie exatamente: "{reply}"' if mode == "echo" else _WORK
    expected = reply if mode == "echo" else report
    events = (_text_events(reply) if mode == "single" else
              _text_events(opening)[:1] + _text_events(report))
    body = _request_p0("chat", stream, prompt, ["run_tests"])
    if mode == "echo":
        p0.chat_script.append(events)
        parts, calls, reason, _ = _public_p0(
            "chat", stream, asyncio.run(_post_p0("chat", body)))
        assert len(p0.recorded_chats) == 1 and not p0.recorded_continues
    else:
        # The report claims an execution result, so it may only be
        # delivered after a correlated invoke and its result -- never
        # as text alone (R4). The long report itself still arrives in
        # the continuation, split or single, past the buffer limit.
        p0.chat_script.append(_invoke_events())

        async def run():
            parts, calls, reason, rid = _public_p0(
                "chat", stream, await _post_p0("chat", body))
            assert not "".join(parts) and reason == "tool_calls"
            assert calls == [("inv-policy-1", "run_tests")]
            outputs = [("inv-policy-1", "12 testes passaram")]
            _return_p0("chat", body, "", calls, rid, outputs)
            p0.continue_script.append(events)
            reply = _public_p0("chat", stream, await _post_p0("chat", body))
            cont, = p0.recorded_continues
            assert cont["invoke_results"] == outputs
            return reply

        parts, calls, reason, _ = asyncio.run(run())
        assert len(p0.recorded_chats) == 1 and len(p0.recorded_continues) == 1
    assert "".join(parts) == expected
    assert reason == "stop" and not calls
    assert not server.state["pending_invokes"]


@pytest.mark.parametrize("long_text", [pytest.param(False, id="E06-pause"),
                                       pytest.param(True, id="E07-incremental")])
def test_p0_stream_progress(p0, monkeypatch, long_text):
    async def scenario():
        loop = asyncio.get_running_loop()
        real_time = loop.time
        offset = 0
        monkeypatch.setattr(loop, "time", lambda: real_time() + offset)
        # asyncio.wait uses loop.time; chat_events schedules its heartbeat
        # against server.time.monotonic. Advance both with the provider.
        clock = types.SimpleNamespace(**vars(server.time))
        clock.monotonic = loop.time
        monkeypatch.setattr(server, "time", clock)
        visible = asyncio.Event()
        before = []
        finished = False
        text = "O parser aceita entradas vazias. " * 4096

        class Delayed(p0):
            async def chat(self, *args, **kwargs):
                nonlocal offset, finished
                async for ev in super().chat(*args, **kwargs):
                    yield ev
                    if not finished:
                        if not long_text:
                            for _ in range(60):
                                if visible.is_set():
                                    break
                                offset += 1
                                await asyncio.sleep(0)
                        else:
                            await asyncio.wait_for(visible.wait(), 2)
                        finished = True

        def check(chunk):
            if not finished:
                before.append(chunk)
                if (b"O parser" in chunk if long_text else chunk.startswith(b":")):
                    visible.set()

        monkeypatch.setattr(server, "MuseClient", Delayed)
        p0.chat_script.append(
            _text_events(text)[:1] + _text_events("Fim.") if long_text else
            _text_events("Vou conferir.")[:1] + _invoke_events())
        body = _request_p0("chat", True, _WORK, ["run_tests"])
        # The ASGI deadline uses the same clock as the simulated pause.
        chunks = await _post_p0("chat", body, check, timeout=75)
        parts, calls, _, _ = _public_p0("chat", True, chunks)
        assert visible.is_set() and len(p0.recorded_chats) == 1
        if long_text:
            assert "".join(parts) == text + "Fim." and not calls
            assert len(parts) >= 2
        else:
            assert all(chunk.startswith(b":") for chunk in before)
            assert not parts and calls == [("inv-policy-1", "run_tests")]

    asyncio.run(scenario())


def test_p0_E08_atomic_winner():
    valid = Attempt(text=_SHORT, claims_result=True, saw_tool_result=True)
    pending = Attempt(text=_DETAIL + "\n" + PROMISE, tools_available=True)
    assert pick_best(valid, pending) is pick_best(pending, valid) is valid


def test_p0_E09_interleaved(p0):
    from test_sessao_longa_ensaio import CONVS, _body_new, _body_continue

    async def scenario():
        for i in (0, 1):
            p0.chat_script.append(_invoke_events(f"call-{i}"))
            result, _ = await _run_round(_body_new(CONVS[i], 1))
            assert [c["id"] for c in result["calls"]] == [f"call-{i}"]
        assert len({c["session_id"] for c in p0.recorded_chats}) == 2
        for i in (1, 0):
            # Each correlated result must itself support the factual
            # claim delivered in the continuation (R4), not merely
            # carry a distinct synthetic marker.
            proof = f"12 testes passaram (proof-{i})"
            p0.continue_script.append(_text_events(_SHORT))
            result, _ = await _run_round(_body_continue(CONVS[i], 2, f"call-{i}", proof))
            assert result["text"] == _SHORT
            cont = p0.recorded_continues[-1]
            assert cont["session_id"] == p0.recorded_chats[i]["session_id"]
            assert cont["invoke_results"] == [(f"call-{i}", proof)]
            assert len(server.state["pending_invokes"]) == i
        _idle_p0()

    asyncio.run(scenario())


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
def test_p0_empty_then_promises(p0, api, stream):
    retries = server._RESCUE["retry_vazio"]
    p0.chat_script.extend([_DONE_ONLY] + [_text_events(PROMISE) for _ in range(3)])
    body = _request_p0(api, stream, _WORK, ["run_tests"])
    parts, calls, _, _ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == server.TURN_INCOMPLETE_NOTE
    assert not calls and not p0.recorded_continues and not server.state["pending_invokes"]
    assert len(p0.recorded_chats) == 4  # original, one empty retry, two recoveries
    assert server._RESCUE["retry_vazio"] == retries + 1
    assert server._TURN_POLICY["decisoes"] == {"recover": 2, "incomplete": 1}


def test_p0_E10_empty_retry(p0):
    retries = server._RESCUE["retry_vazio"]
    # The empty completion retries into a real invoke; the factual
    # result is only delivered after its correlated tool result (R4),
    # never as text alone.
    p0.chat_script.extend([_DONE_ONLY, _invoke_events()])

    async def scenario():
        result, _ = await _run_round(_tool_body(_WORK))
        assert [(c["id"], c["name"]) for c in result["calls"]] == [
            ("inv-policy-1", "run_tests")]
        assert _SHORT not in result["text"]
        p0.continue_script.append(_text_events(_SHORT))
        reply, _ = await _run_round(_continuation_body(_WORK))
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == [("inv-policy-1", "12 testes passaram")]
        return reply

    result = asyncio.run(scenario())
    assert result["text"] == _SHORT and not result.get("calls")
    assert len(p0.recorded_chats) == 2 and len(p0.recorded_continues) == 1
    assert not server.state["pending_invokes"]
    assert server._RESCUE["retry_vazio"] == retries + 1


def test_p0_E11_observe(p0, monkeypatch):
    async def scenario():
        outputs = []
        before = server._TURN_POLICY["observe_diverge"]
        prompt = "Explique o caso de entrada vazia."
        short = "Retorna zero."
        expanded = "Retorna zero. A entrada vazia não contém elementos para somar."
        for mode in ("legacy", "observe"):
            monkeypatch.setenv("MUSE_TURN_POLICY", mode)
            p0.chat_script.extend([_text_events(short), _text_events(expanded)])
            result, items = await _run_round(_tool_body(prompt))
            assert result["text"] == expanded and not result.get("calls")
            outputs.append((result["text"], items))
            assert not p0.chat_script
        assert outputs[0] == outputs[1]
        assert len(p0.recorded_chats) == 4
        assert not p0.recorded_continues and not server.state["pending_invokes"]
        assert server._TURN_POLICY["observe_diverge"] == before + 1

    asyncio.run(scenario())


def test_p0_E12_schema(p0):
    obj = {"note": PROMISE}
    p0.chat_script.append(_text_events(json.dumps(obj)))
    fmt = {"type": "json_schema", "json_schema": {
        "name": "reply", "strict": True, "schema": {"type": "object",
        "properties": {"note": {"type": "string"}}, "required": ["note"],
        "additionalProperties": False}}}
    result, items = asyncio.run(_run_round(_tool_body(_WORK, response_format=fmt, stream=True)))
    assert json.loads(result["text"]) == obj
    assert json.loads("".join(v for k, v in items if k == "text")) == obj
    assert len(p0.recorded_chats) == 1 and not result.get("incomplete")


@pytest.mark.parametrize("continuation", [False, True], ids=["new", "continued"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("case", ["missing_id", "blank_id", "invalid_id", "no_tools",
                                  "empty_tools", "unlisted", "stale_alias", "restricted",
                                  "valid", "duplicate", "mixed_case"])
def test_p0_json_rescue_authorized_and_correlated(p0, monkeypatch, continuation, stream, case):
    rejected, remembered = [], []
    original = server._remember_invokes

    async def reject(self, ident, result):
        rejected.append((ident, bool(result.get("error"))))

    def remember(pending, calls, payload, *args, **kwargs):
        remembered.append(payload.get("invoke_id"))
        return original(pending, calls, payload, *args, **kwargs)

    async def scenario():
        prompt = "Explique o resultado em JSON."
        if continuation:
            await _prime_invoke(prompt)
            body = _continuation_body(prompt)
        else:
            body = _tool_body(prompt)
        monkeypatch.setattr(server, "_remember_invokes", remember)
        monkeypatch.setattr(p0, "invoke_result", reject, raising=False)
        body.update(stream=stream, response_format={"type": "json_object"})
        events = _invoke_events("json-id")
        payload = events[0]["payload"]
        if case == "mixed_case":
            payload["command_id"] = "RUN_Tests"
        elif case == "missing_id":
            del payload["invoke_id"]
        elif case == "blank_id":
            payload["invoke_id"] = "  "
        elif case == "invalid_id":
            payload["invoke_id"] = 123
        elif case == "no_tools":
            del body["tools"]
        elif case == "empty_tools":
            body.update(tools=[], tool_choice="auto")
        elif case == "restricted":
            body["tools"].append({"type": "function", "function": {"name": "other"}})
            body["tool_choice"] = {"type": "allowed_tools", "allowed_tools": {
                "mode": "auto", "tools": [{"type": "function", "function": {"name": "other"}}]}}
        elif case == "duplicate":
            events.extend(_invoke_events("json-id"))
        elif case in ("unlisted", "stale_alias"):
            body["tool_choice"] = "auto"
            payload["command_id"] = "old_tool"
            if case == "stale_alias":
                monkeypatch.setitem(server.state.setdefault("command_names", {}),
                                    "old_tool", "run_tests")
        initial = p0.continue_script if continuation else p0.chat_script
        initial.append(_text_events("Formato inválido."))
        p0.chat_script.append(events + _text_events('{"ok":true}'))
        return await _run_round(body)

    result, items = asyncio.run(scenario())
    assert len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues) == int(continuation)
    assert result["recovery_attempts"] == 1
    if case in ("valid", "duplicate", "mixed_case"):
        assert remembered == ["json-id"] and not rejected
        assert [(c["id"], c["name"]) for c in result["calls"]] == [("json-id", "run_tests")]
        assert set(server.state["pending_invokes"]) == {"json-id"}
        assert not result["text"]
        if stream:
            assert not any(k == "text" for k, _ in items)
    else:
        assert not result.get("calls") and not remembered
        assert rejected == ([] if case.endswith("_id") else [("json-id", True)])
        assert json.loads(result["text"]) == {"ok": True}
        if stream:
            assert [v for k, v in items if k == "text"] == [result["text"]]
        _idle_p0()


@pytest.mark.parametrize("continuation", [False, True], ids=["new", "continued"])
@pytest.mark.parametrize("restriction", ["none", "user", "auto"])
def test_p0_json_rescue_permission(p0, monkeypatch, restriction, continuation):
    rejected = []

    async def reject(self, ident, result):
        rejected.append((ident, bool(result.get("error"))))

    monkeypatch.setattr(p0, "invoke_result", reject, raising=False)

    async def scenario():
        prompt = "Explique em JSON."
        if continuation:
            await _prime_invoke(prompt)
            body = _continuation_body(prompt)
        else:
            body = _tool_body(prompt)
        if restriction == "user":
            body["messages"].insert(1, {"role": "user", "content": "Não use ferramentas."})
        if restriction == "none":
            body["tool_choice"] = "none"
        body.update(stream=True, response_format={"type": "json_object"})
        initial = p0.continue_script if continuation else p0.chat_script
        initial.append(_text_events("Formato inválido."))
        p0.chat_script.append(_invoke_events("json-call") + _text_events('{"ok":true}'))
        return await _run_round(body)

    result, items = asyncio.run(scenario())
    assert len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues) == int(continuation)
    assert result["recovery_attempts"] == 1
    visible = "".join(v for k, v in items if k == "text")
    if restriction == "auto":
        assert [c["id"] for c in result["calls"]] == ["json-call"]
        assert set(server.state["pending_invokes"]) == {"json-call"}
        assert not rejected and not visible
    else:
        assert rejected == [("json-call", True)]
        assert not result.get("calls")
        assert json.loads(result["text"]) == json.loads(visible) == {"ok": True}
        _idle_p0()


@pytest.mark.parametrize("mode", ["on", "legacy", "observe"])
@pytest.mark.parametrize("continuation", [False, True], ids=["new", "continued"])
@pytest.mark.parametrize("stage", ["initial", "recovery"])
@pytest.mark.parametrize("restriction", ["none", "user"])
def test_p0_json_permission_all_modes(p0, monkeypatch, mode, continuation, stage, restriction):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    rejected = []

    async def reject(self, ident, result):
        rejected.append((ident, bool(result.get("error"))))

    monkeypatch.setattr(p0, "invoke_result", reject, raising=False)

    async def run():
        prompt = "Explique em JSON."
        if continuation:
            await _prime_invoke(prompt)
        body = _continuation_body(prompt) if continuation else _tool_body(prompt)
        body.update(stream=True, response_format={"type": "json_object"})
        if restriction == "none":
            body["tool_choice"] = "none"
        else:
            body["messages"].insert(1, {"role": "user", "content": "Não use ferramentas."})
        script = p0.continue_script if continuation else p0.chat_script
        if stage == "recovery":
            script.append(_text_events("Formato inválido."))
            script = p0.chat_script
        script.append(_invoke_events("denied") + _text_events('{"ok":true}'))
        return await _run_round(body)

    result, items = asyncio.run(run())
    assert not result.get("calls") and not server.state["pending_invokes"]
    assert rejected == [("denied", True)]
    assert not any(k == "invoke" for k, _ in items)
    assert json.loads("".join(v for k, v in items if k == "text")) == json.loads(result["text"])
    assert len(p0.recorded_chats) == 1 + int(stage == "recovery")
    assert len(p0.recorded_continues) == int(continuation)
    _idle_p0()


@pytest.mark.parametrize("continuation", [False, True], ids=["new", "continued"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
def test_p0_json_exhausted_nudges_no_extra_call(p0, continuation, stream):
    async def scenario():
        if continuation:
            await _prime_invoke(_WORK)
            body = _continuation_body(_WORK)
        else:
            body = _tool_body(_WORK)
        body.update(stream=stream, response_format={"type": "json_object"})
        initial = p0.continue_script if continuation else p0.chat_script
        initial.append(_text_events(PROMISE))
        p0.chat_script.extend([_text_events(PROMISE), _text_events(PROMISE),
                               _invoke_events("over-budget")])
        return await _run_round(body)

    before = server._RESCUE["json_rescue"]
    result, items = asyncio.run(scenario())
    assert len(p0.recorded_chats) == 3 and len(p0.chat_script) == 1
    assert len(p0.recorded_continues) == int(continuation)
    assert result["recovery_attempts"] == result["incomplete"]["recovery_attempts"] == 2
    assert result["json_unsatisfied"] and not result.get("calls")
    assert json.loads(result["text"]) == {"error": "pending_promise"}
    if stream:
        assert [v for k, v in items if k == "text"] == [result["text"]]
    assert server._RESCUE["json_rescue"] == before
    _idle_p0()


def test_p0_json_rescue_task_guard_before_dispatch(p0, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "task.json")
    body = _tool_body("Responda em JSON.", user="p0-json-guard",
                      gateway_task={"id": "json-task", "step": "done", "pending_step": ""},
                      response_format={"type": "json_object"}, stream=True)
    p0.chat_script.extend([_text_events("Formato inválido."), _invoke_events("unexpected")])
    result, items = asyncio.run(_run_round(body))
    assert len(p0.recorded_chats) == 2
    assert result["incomplete"]["reason"] == "unexpected_tool_call"
    assert not result.get("calls") and not any(k == "invoke" for k, _ in items)
    _idle_p0()


def test_p0_registered_tools_no_discovery(p0, monkeypatch):
    monkeypatch.setattr(server, "AGENT_DISCIPLINE_ENABLED", True)
    prompt, tools, _ = asyncio.run(server.build_prompt(_tool_body(_WORK), "openai"))
    assert [tool["name"] for tool in tools] == ["run_tests"]
    assert "device.invoke" in prompt and "nome exato" in prompt
    assert "device.describe" not in prompt and "device.list" not in prompt
    assert "alerta de segurança" in prompt and "sem tentar outra via" in prompt


def test_p0_json_last_recovery_correlated_result(p0):
    async def scenario():
        body = _tool_body(_WORK, stream=True, response_format={"type": "json_object"})
        p0.chat_script.extend([_text_events(PROMISE), _text_events("Formato inválido."),
                               _invoke_events()])
        result, items = await _run_round(body)
        assert result["recovery_attempts"] == 2
        assert [(c["id"], c["name"]) for c in result["calls"]] == [
            ("inv-policy-1", "run_tests")]
        assert not result["text"] and not any(k == "text" for k, _ in items)
        assert set(server.state["pending_invokes"]) == {"inv-policy-1"}
        follow = _continuation_body(_WORK)
        follow.update(stream=True, response_format=body["response_format"])
        p0.continue_script.append(_text_events('{"passed":12}'))
        reply, items = await _run_round(follow)
        cont, = p0.recorded_continues
        assert cont["session_id"] == p0.recorded_chats[-1]["session_id"]
        assert cont["invoke_results"] == [("inv-policy-1", "12 testes passaram")]
        assert json.loads(reply["text"]) == {"passed": 12}
        assert "".join(v for k, v in items if k == "text") == reply["text"]
        assert len(p0.recorded_chats) == 3 and not reply.get("recovery_attempts")
        _idle_p0()

    asyncio.run(scenario())


@pytest.mark.parametrize("continuation", [False, True], ids=["new", "continued"])
@pytest.mark.parametrize("kind", ["media", "commentary"])
def test_p0_json_no_rescue_over_active_work(p0, continuation, kind):
    async def scenario():
        if continuation:
            await _prime_invoke(_WORK)
            body = _continuation_body(_WORK)
        else:
            body = _tool_body(_WORK)
        body.update(stream=True, response_format={"type": "json_object"})
        initial = p0.continue_script if continuation else p0.chat_script
        initial.append(_text_events(PROMISE))
        p0.chat_script.append(_media_events() if kind == "media" else [
            {"type": "event", "event": "media.commentary", "payload": {}}])
        p0.chat_script.append(_invoke_events("late"))
        return await _run_round(body)

    before = server._RESCUE["json_rescue"]
    result, _ = asyncio.run(scenario())
    assert server._RESCUE["json_rescue"] == before
    assert len(p0.recorded_chats) == 2 and len(p0.chat_script) == 1
    assert len(p0.recorded_continues) == int(continuation)
    assert result["json_unsatisfied"] and not result.get("calls")
    if kind == "media":
        assert "https://vm/x.webp" in result["text"]
    else:
        assert result["saw_commentary"]
    _idle_p0()


def test_p0_E13_review(p0):
    from test_sessao_longa_ensaio import REVIEW
    blocked = server._RESCUE["review_invoke_bloqueado"]
    p0.chat_script.append(_invoke_events())
    result, _ = asyncio.run(_run_round(_tool_body(REVIEW)))
    assert server._RESCUE["review_invoke_bloqueado"] == blocked + 1
    assert not result.get("calls") and len(p0.recorded_chats) == 1
    _idle_p0()


def test_p0_E14_media(p0):
    p0.chat_script.append(_media_events())
    result, _ = asyncio.run(_run_round(_tool_body("Gere uma imagem.")))
    assert result["text"].count("https://vm/x.webp") == 1
    assert len(p0.recorded_chats) == 1 and not result.get("incomplete")


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("outcome", ["success", "failure", "cancelled"])
def test_p0_E15_journal(p0, monkeypatch, api, stream, outcome):
    journal = []
    append = server._journal_append

    def observe(event):
        journal.append(dict(event))
        return append(event)

    monkeypatch.setattr(server, "_journal_append", observe)
    marker = "PRIVATE_P0_SYNTHETIC"
    p0.chat_script.append(_text_events("Verificando…")[:1] +
                          _text_events("\n" + marker + " resultado."))
    body = _request_p0(api, stream, marker, ["run_tests"])
    terminals = []
    before = dict(server._TURN_POLICY.get("outcomes", {}))

    def receiving(chunk):
        if stream:
            from test_compaction_http import _sse_frames
            last = {"chat": "[DONE]", "anthropic": "message_stop",
                    "responses": "response.completed"}[api]
            if not any(k == last for k, _ in _sse_frames(chunk.decode())):
                return
        terminals.append(True)
        assert [e["ev"] for e in journal] == ["start"]
        assert not server.state["metrics_history"]
        assert server._TURN_POLICY.get("outcomes", {}) == before
        if outcome == "cancelled":
            raise asyncio.CancelledError()
        if outcome == "failure":
            raise RuntimeError("synthetic send failure")

    async def scenario():
        if outcome == "success":
            await _post_p0(api, body, receiving)
        elif outcome == "cancelled":
            with pytest.raises(asyncio.CancelledError):
                await _post_p0(api, body, receiving)
        else:
            with pytest.raises(RuntimeError, match="synthetic send failure"):
                await _post_p0(api, body, receiving)

    asyncio.run(scenario())
    assert terminals == [True] and len(p0.recorded_chats) == 1
    assert [e["ev"] for e in journal] == ["start", "end"]
    metric, = server.state["metrics_history"]
    assert journal[0]["id"] == journal[1]["id"] == metric["turn_id"]
    for record in (metric, journal[1]):
        assert record["ok"] is (outcome == "success")
        assert record["outcome"] == outcome
        assert record["client_acceptance"] == "unknown"
    key = "delivered" if outcome == "success" else outcome
    assert server._TURN_POLICY["outcomes"] == {**before, key: before.get(key, 0) + 1}
    assert marker not in str((journal, metric, server._TURN_POLICY, server._RESCUE))


def test_p0_E16_hundred_rounds(p0):
    from test_sessao_longa_ensaio import (
        CONVS, CancelRequest, _body_new, _body_continue, _body_compaction, _drain_bg)

    async def scenario():
        conv = CONVS[0]
        retries = server._RESCUE["retry_vazio"]
        for start in range(1, 101, 5):
            ident = f"step-{start}"
            p0.chat_script.extend([_text_events(PROMISE), _invoke_events(ident)])
            result, _ = await _run_round(_body_new(conv, start))
            assert [c["id"] for c in result["calls"]] == [ident]
            assert list(server.state["pending_invokes"]) == [ident]
            p0.continue_script.append(_text_events(_SHORT))
            result, _ = await _run_round(_body_continue(conv, start+1, ident, _SHORT))
            assert result["text"] == _SHORT
            assert p0.recorded_continues[-1]["invoke_results"] == [(ident, _SHORT)]
            p0.chat_script.append(_text_events("Resumo sintético."))
            result, _ = await _run_round(_body_compaction(conv, start+2))
            assert result["text"] == "Resumo sintético."
            assert p0.recorded_chats[-1]["session_id"] != p0.recorded_continues[-1]["session_id"]
            req = CancelRequest()
            p0.chat_script.append(_text_events("Resultado parcial."))
            gen = server._run_chat_round_impl(req, _body_new(conv, start+3), "openai", {})
            try:
                assert await anext(gen) == ("text", "Resultado parcial.")
                req.disconnected = True
                assert not [v async for k, v in gen if k == "text"]
            finally:
                await gen.aclose()
            await _drain_bg()
            # Closing round makes no execution claim: FINAL would need
            # a correlated invoke/result in this round as proof (R4).
            p0.chat_script.append(_text_events("Rodada encerrada."))
            result, _ = await _run_round(_body_new(conv, start+4))
            assert result["text"] == "Rodada encerrada."
            _idle_p0()
        assert len(p0.recorded_chats) == 100 and len(p0.recorded_continues) == 20
        assert server._RESCUE["retry_vazio"] == retries
        assert not p0.chat_script and not p0.continue_script

    asyncio.run(scenario())


def test_p0_revision_fence_rearms_after_close(p0):
    # A closed fence must not disable retention for later deltas:
    # prose after the block is scanned again, while the code inside
    # (including an announcement-shaped line) passes through intact.
    user = "Explique o exemplo."
    code = "```python\nprint('Vou conferir.')\n```\n"

    # Announcement in a later delta after a closed fence: held, then
    # suppressed when a real tool call follows.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(code) == code
    assert buf.feed("Vou conferir.") == ""
    public, unsent = buf.finish(code + "Vou conferir.", user, acting=True)
    assert public == code and unsent == ""

    # Same, but without action the held announcement is delivered.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(code) == code
    assert buf.feed("Vou conferir.") == ""
    public, unsent = buf.finish(code + "Vou conferir.", user, acting=False)
    assert public == code + "Vou conferir." and unsent == "Vou conferir."

    # Announcement after the closing fence in the SAME delta is held.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(code + "Vou testar.") == code
    public, unsent = buf.finish(code + "Vou testar.", user, acting=True)
    assert public == code and unsent == ""

    # Closing fence split across deltas still re-arms retention.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```\ncode\n``") == "```\ncode\n"
    assert buf.feed("`\nVou conferir.") == "```\n"
    full = "```\ncode\n```\nVou conferir."
    public, unsent = buf.finish(full, user, acting=True)
    assert public == "```\ncode\n```\n" and unsent == ""

    # Announcement before the fence at the start is still removed,
    # and the one after the closed fence is held as well.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("Vou conferir.\n" + code) == code
    assert buf.feed("Vou testar.") == ""
    full = "Vou conferir.\n" + code + "Vou testar."
    public, unsent = buf.finish(full, user, acting=True)
    assert public == code and unsent == ""

    # A four-backtick block is not closed by an inner triple fence:
    # the announcement-shaped line after it stays code, intact, and
    # retention only re-arms after the matching four-backtick close.
    code4 = "````\n```\nVou conferir.\n````\n"
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(code4) == code4
    assert buf.feed("Vou testar.") == ""
    public, unsent = buf.finish(code4 + "Vou testar.", user, acting=True)
    assert public == code4 and unsent == ""

    # Same block with the inner and closing fences split across
    # deltas: the split triple still does not close the block, and
    # the split quadruple does.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("````\n``") == "````\n"
    assert buf.feed("`\nVou conferir.\n``") == "```\nVou conferir.\n"
    assert buf.feed("``\nVou testar.") == "````\n"
    public, unsent = buf.finish(code4 + "Vou testar.", user, acting=True)
    assert public == code4 and unsent == ""

    # An opening fence split as 3 + 1 backticks keeps length four,
    # so the inner triple fence remains content.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```") == ""
    assert buf.feed("`\n```\nVou conferir.\n````\n") == code4

    # A closing run longer than the opening fence also closes it.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```\ncode\n````\nVou conferir.") == "```\ncode\n````\n"
    full = "```\ncode\n````\nVou conferir."
    public, unsent = buf.finish(full, user, acting=True)
    assert public == "```\ncode\n````\n" and unsent == ""

    # A backtick run inside code is not a closing fence line: the
    # announcement-shaped line after it stays code, and retention
    # only re-arms after the real closing fence.
    code_mid = "```python\nx = \"```\"\nVou conferir.\n```\n"
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(code_mid) == code_mid
    assert buf.feed("Vou testar.") == ""
    public, unsent = buf.finish(code_mid + "Vou testar.", user,
                                 acting=True)
    assert public == code_mid and unsent == ""

    # Same literal run split across deltas, and a mid-line run that
    # starts a delta: neither closes the block.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```python\nx = \"``") == "```python\nx = \""
    assert buf.feed("`\"\nVou conferir.\n```\nVou testar.") == (
        "```\"\nVou conferir.\n```\n")
    public, unsent = buf.finish(code_mid + "Vou testar.", user,
                                 acting=True)
    assert public == code_mid and unsent == ""
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```\nx = ") == "```\nx = "
    assert buf.feed("```\nVou conferir.\n```\nVou testar.") == (
        "```\nVou conferir.\n```\n")
    full = "```\nx = ```\nVou conferir.\n```\nVou testar."
    public, unsent = buf.finish(full, user, acting=True)
    assert public == full[:-len("Vou testar.")] and unsent == ""

    # An indented closing fence line closes, and trailing spaces
    # after a closing run split across deltas still close it once
    # the newline arrives.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```\ncode\n  ```\nVou conferir.") == (
        "```\ncode\n  ```\n")
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("```\ncode\n```   ") == "```\ncode\n"
    assert buf.feed("\nVou conferir.") == "```   \n"
    full = "```\ncode\n```   \nVou conferir."
    public, unsent = buf.finish(full, user, acting=True)
    assert public == "```\ncode\n```   \n" and unsent == ""


def test_p0_english_first_announcement_held(p0):
    # 'First, let me check...' is a recognized promise, so it must be
    # retained before a tool call, not published immediately (R1).
    user = "Check the logs."
    text = "First, let me check the logs."
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(text) == ""
    public, unsent = buf.finish(text, user, acting=True)
    assert public == "" and unsent == ""

    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(text) == ""
    public, unsent = buf.finish(text, user, acting=False)
    assert public == text and unsent == text

    # Split across deltas, and after a delivered sentence.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("Fir") == ""
    assert buf.feed("st, let me check the logs.") == ""
    public, unsent = buf.finish(text, user, acting=True)
    assert public == "" and unsent == ""
    buf = server._AnnouncementBuffer(True, user=user)
    full = "Parser ready. " + text
    assert buf.feed(full) == "Parser ready. "
    public, unsent = buf.finish(full, user, acting=True)
    assert public == "Parser ready. " and unsent == ""

    # Infinitive openers recognized as promises are held too, while
    # an informational 'First, ...' sentence is only delayed.
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed("Verificar os arquivos.") == ""
    public, unsent = buf.finish("Verificar os arquivos.", user,
                                 acting=True)
    assert public == "" and unsent == ""
    info = "First, the parser checks empty input."
    buf = server._AnnouncementBuffer(True, user=user)
    assert buf.feed(info) == ""
    public, unsent = buf.finish(info, user, acting=True)
    assert public == info and unsent == info


@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
def test_p0_first_explanation_no_recovery(p0, stream):
    prompt = "Explain how the parser handles empty input."
    info = "First, the parser checks empty input."
    body = _request_p0("chat", stream, prompt, ["run_tests"])
    p0.chat_script.append(_text_events("Fir")[:1] + _text_events(info[3:]))
    parts, calls, reason, _ = _public_p0(
        "chat", stream, asyncio.run(_post_p0("chat", body)))
    assert "".join(parts) == info and reason == "stop"
    assert not calls and not server.state["pending_invokes"]
    assert len(p0.recorded_chats) == 1 and not p0.recorded_continues
    assert server._TURN_POLICY["decisoes"] == {"deliver": 1}
    assert not detect_promise(info)
    assert detect_promise("First, let me check the logs.")


def test_p0_fence_retention_limit(p0):
    buf = server._AnnouncementBuffer(True)
    ticks = "`" * buf.limit
    chunks = [ticks, "``", "`", "\n", ticks, "``", "\nVou conferir.\n",
              ticks, "`", "``", "\n", "Vou testar."]
    emitted = []
    for chunk in chunks:
        emitted.append(buf.feed(chunk))
        assert len(buf.tail) <= buf.limit
    expected = "".join(chunks[:-1])
    public, unsent = buf.finish("".join(chunks), "", acting=True)
    assert public == "".join(emitted) + unsent == expected

    buf = server._AnnouncementBuffer(True)
    prefix = "Vou verificar ".ljust(buf.limit, "x")
    emitted = buf.feed(prefix) + buf.feed("``")
    assert len(buf.tail) <= buf.limit
    public, unsent = buf.finish(prefix + "``", "", acting=False)
    assert public == emitted + unsent == prefix + "``"


def _forced_body(prompt):
    body = _request_p0("chat", False, prompt, ["run_tests", "read_file"])
    body["tool_choice"] = {"type": "function",
                           "function": {"name": "run_tests"}}
    return body


def test_p0_forced_tool_wrong_invoke_not_forwarded(p0):
    # Initial generation: a different tool is rejected on the owning
    # connection, never forwarded or left pending; the named tool in
    # the same generation still goes through exactly once.
    p0.chat_script.append(_invoke_p0([("inv-wrong", "read_file"),
                                      ("inv-right", "run_tests")]))
    result, _ = asyncio.run(_run_round(_forced_body(_WORK + " A")))
    assert [(c["id"], c["name"]) for c in result["calls"]] == [
        ("inv-right", "run_tests")]
    assert set(server.state["pending_invokes"]) == {"inv-right"}
    assert len(p0.recorded_chats) == 1


def test_p0_forced_tool_wrong_invoke_in_recovery(p0):
    # Mandatory recovery: the wrong tool does not satisfy force_call;
    # recovery 2/2 still runs and only the named tool is forwarded.
    p0.chat_script.extend([
        _text_events(PROMISE),
        _invoke_p0([("inv-wrong", "read_file")]),
        _invoke_p0([("inv-right", "run_tests")]),
    ])
    result, _ = asyncio.run(_run_round(_forced_body(_WORK + " B")))
    assert [(c["id"], c["name"]) for c in result["calls"]] == [
        ("inv-right", "run_tests")]
    assert set(server.state["pending_invokes"]) == {"inv-right"}
    assert len(p0.recorded_chats) == 3
    assert result["recovery_attempts"] == 2
    assert not result.get("required_call_missing")


@pytest.mark.parametrize("stage", ["initial", "recovery"])
@pytest.mark.parametrize("kind", ["media", "commentary"])
def test_p0_force_call_media_commentary_no_new_generation(p0, stage, kind):
    # force_call does not bypass the media/commentary guards: delivered
    # media is not regenerated and a commentary without terminal does
    # not get a competing generation, in the initial turn or recovery.
    event = (_media_events() if kind == "media" else
             _text_events(PROMISE)[:1] + [{"type": "event",
                                           "event": "media.commentary",
                                           "payload": {}}])
    if stage == "initial":
        p0.chat_script.append(event)
    else:
        p0.chat_script.extend([_text_events(PROMISE), event])
    # A further scripted call must remain unconsumed.
    p0.chat_script.append(_invoke_p0([("inv-late", "run_tests")]))
    result, _ = asyncio.run(_run_round(
        _forced_body(f"{_WORK} {stage} {kind}")))
    assert len(p0.recorded_chats) == (1 if stage == "initial" else 2)
    assert len(p0.chat_script) == 1
    assert not result.get("calls")
    assert not server.state["pending_invokes"]
    assert result.get("required_call_missing") is True
    if kind == "media":
        assert "https://vm/x.webp" in (result["text"] or "")
    else:
        assert result["saw_commentary"] is True


@pytest.mark.parametrize("stage", ["initial", "recovery"])
@pytest.mark.parametrize("kind", ["ready", "pending", "done"])
def test_p0_required_media_legacy_observe(p0, monkeypatch, stage, kind):
    # R6: pin both modes to 05704aa, not merely to each other. The forced
    # tool keeps its legacy retry; R3's stricter guard is tested in mode on.
    async def scenario():
        outputs = []
        for mode in ("legacy", "observe"):
            monkeypatch.setenv("MUSE_TURN_POLICY", mode)
            body = _forced_body("Gere uma imagem.")
            body["user"] = "synthetic-" + mode
            before = len(p0.recorded_chats)
            if stage == "recovery":
                p0.chat_script.append(_text_events("oi"))
            marker = [{"type": "event", "event": "media.commentary", "payload": {}}]
            if kind == "done":
                marker = _text_events("oi")[:1] + marker + _DONE_ONLY
            p0.chat_script.append(_media_events() if kind == "ready" else marker)
            p0.chat_script.append(_invoke_events("next-" + mode))
            result, items = await _run_round(body)
            used = len(p0.recorded_chats) - before
            assert used == 2 + (stage == "recovery")
            assert [c["id"] for c in result["calls"]] == ["next-" + mode]
            assert not p0.chat_script and not result.get("required_call_missing")
            assert result["text"] == ""
            if stage == "recovery" or kind == "done":
                assert items == [("text", "oi")]
            elif kind == "ready":
                assert items == [("text", "![Imagem pronta](https://vm/x.webp)")]
            else:
                assert items == []
            outputs.append((result["text"], items, used))
        assert outputs[0] == outputs[1]

    asyncio.run(scenario())


@pytest.mark.parametrize("api", _PATHS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("stage", ["initial", "recovery"])
@pytest.mark.parametrize("kind", ["ready", "pending", "marker_only", "done"])
def test_p0_required_media_public(p0, api, stream, stage, kind):
    before = server._RESCUE["tc_sem_chamada"]
    body = _request_p0(api, stream, "Gere uma imagem", ["run_tests"], "required")
    if stage == "recovery":
        p0.chat_script.append(_text_events("oi"))
    events = [] if kind == "marker_only" else _text_events("oi")[:1]
    events.append({"type": "event", "event": "media.commentary", "payload": {}})
    if kind == "done":
        events.extend(_text_events("oi")[1:])
    p0.chat_script.extend([_media_events() if kind == "ready" else events,
                           _invoke_events()])
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    text = "".join(parts)
    assert len(p0.recorded_chats) == 1 + (stage == "recovery") + (kind == "done")
    if kind == "done":
        assert len(calls) == 1 and "[gateway]" not in text
        assert server._RESCUE["tc_sem_chamada"] == before
        return
    assert len(p0.chat_script) == 1 and not calls and not server.state["pending_invokes"]
    assert text.count("tool_choice=required") == 1
    assert "ferramenta obrigatória não foi chamada" in text
    assert "re-execute" not in text
    assert text.count("https://vm/x.webp") == (kind == "ready")
    assert server._RESCUE["tc_sem_chamada"] == before + 1
    assert server.state["metrics_history"][-1]["recovery_attempts"] == (stage == "recovery")


def _batch_body(prompt, outputs):
    body = _tool_body(prompt)
    body["messages"] = [
        {"role": "user", "content": prompt},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": ident, "type": "function",
             "function": {"name": "run_tests", "arguments": "{}"}}
            for ident, _value in outputs]},
    ] + [{"role": "tool", "tool_call_id": ident, "content": value}
         for ident, value in outputs]
    return body


def test_p0_mixed_pending_batch_keeps_other_session(p0):
    # Results from two sessions in one request: only this conversation's
    # result is forwarded to its connection; the other stays pending
    # and is later routed to its own session, never consumed/diverted.
    async def prime(prompt, ident):
        p0.chat_script.append(_invoke_p0([(ident, "run_tests")]))
        result, _ = await _run_round(_tool_body(prompt))
        assert [c["id"] for c in result["calls"]] == [ident]

    async def scenario():
        prompt_a = _WORK + " sessao A"
        prompt_b = _WORK + " sessao B"
        await prime(prompt_a, "inv-a")
        await prime(prompt_b, "inv-b")
        pending = server.state["pending_invokes"]
        session_a = pending["inv-a"]["session_id"]
        session_b = pending["inv-b"]["session_id"]
        assert session_a != session_b
        assert pending["inv-a"]["key"] != pending["inv-b"]["key"]
        # Other session first: routing must not follow the first record.
        proof_a = "Sessão A: 12 testes passaram."
        p0.continue_script.append(_text_events(FINAL))
        result, _ = await _run_round(_batch_body(
            prompt_a, [("inv-b", "resultado B"),
                       ("inv-a", proof_a)]))
        assert result["text"] == FINAL
        cont, = p0.recorded_continues
        assert cont["session_id"] == session_a
        assert cont["invoke_results"] == [("inv-a", proof_a)]
        assert set(pending) == {"inv-b"}
        # The preserved result still reaches its own session afterwards.
        p0.continue_script.append(_text_events("Resultado B recebido."))
        result, _ = await _run_round(_batch_body(
            prompt_b, [("inv-b", "resultado B")]))
        assert result["text"] == "Resultado B recebido."
        assert p0.recorded_continues[-1]["session_id"] == session_b
        assert p0.recorded_continues[-1]["invoke_results"] == [
            ("inv-b", "resultado B")]
        assert not pending

    asyncio.run(scenario())


def test_p0_mixed_pending_batch_keeps_other_instance(p0):
    # Same pool/session but a different session instance: only the
    # current instance's result travels; the other remains pending.
    async def scenario():
        prompt = _WORK + " instancia"
        for ident in ("inv-c1", "inv-c2"):
            p0.chat_script.append(_invoke_p0([(ident, "run_tests")]))
            result, _ = await _run_round(_tool_body(prompt))
            assert [c["id"] for c in result["calls"]] == [ident]
        pending = server.state["pending_invokes"]
        assert pending["inv-c1"]["key"] == pending["inv-c2"]["key"]
        assert (pending["inv-c1"]["session_id"]
                == pending["inv-c2"]["session_id"])
        pending["inv-c2"]["sess_inst"] = "instancia-divergente"
        proof_current = "Instância atual: 12 testes passaram."
        p0.continue_script.append(_text_events(FINAL))
        result, _ = await _run_round(_batch_body(
            prompt, [("inv-c2", "resultado divergente"),
                     ("inv-c1", proof_current)]))
        assert result["text"] == FINAL
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == [("inv-c1", proof_current)]
        assert set(pending) == {"inv-c2"}

    asyncio.run(scenario())


def test_p0_legacy_pending_cannot_bridge_instances(p0):
    async def scenario():
        prompt = _WORK + " lote com registro legado"
        calls = [("legacy-id", "run_tests"), ("foreign-id", "run_tests")]
        p0.chat_script.append(_invoke_p0(calls))
        result, _ = await _run_round(_tool_body(prompt))
        assert [(c["id"], c["name"]) for c in result["calls"]] == calls
        pending = server.state["pending_invokes"]
        current = pending["legacy-id"].pop("sess_inst")
        assert current and pending["foreign-id"]["sess_inst"] == current
        foreign = pending["foreign-id"]
        foreign["sess_inst"] = "instancia-divergente"
        p0.continue_script.append(_text_events("Resultado recebido."))
        await _run_round(_batch_body(prompt, [
            ("legacy-id", "Teste A passou."), ("foreign-id", "Resultado alheio.")]))
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == [("legacy-id", "Teste A passou.")]
        assert set(pending) == {"foreign-id"} and pending["foreign-id"] is foreign
        assert "foreign-id" in foreign["entry"].pending_invoke_ids

    asyncio.run(scenario())


def test_p0_foreign_pending_only_not_consumed(p0):
    # No legitimate candidate: session A's request carries only session
    # B's pending id. B's record must not become the canonical one, be
    # removed from pending_invokes, or receive A's continuation; it is
    # preserved and later routed to its own session.
    async def prime(prompt, ident):
        p0.chat_script.append(_invoke_p0([(ident, "run_tests")]))
        result, _ = await _run_round(_tool_body(prompt))
        assert [c["id"] for c in result["calls"]] == [ident]

    async def scenario():
        prompt_a = _WORK + " somente B em A"
        prompt_b = _WORK + " dona B"
        await prime(prompt_a, "inv-a2")
        await prime(prompt_b, "inv-b2")
        pending = server.state["pending_invokes"]
        session_b = pending["inv-b2"]["session_id"]
        proof_b = "Sessão B: 12 testes passaram."
        # Flattened new round for A; no continuation may be recorded.
        p0.chat_script.append(_text_events("Resposta registrada."))
        result, _ = await _run_round(_batch_body(
            prompt_a, [("inv-b2", proof_b)]))
        assert result["text"] == "Resposta registrada."
        assert not p0.recorded_continues
        assert set(pending) == {"inv-a2", "inv-b2"}
        assert len(p0.recorded_chats) == 3
        assert proof_b not in p0.recorded_chats[-1]["prompt"]
        assert "inv-b2" not in p0.recorded_chats[-1]["prompt"]
        assert prompt_a in p0.recorded_chats[-1]["prompt"]
        # The preserved result still reaches its own session afterwards.
        p0.continue_script.append(_text_events(FINAL))
        result, _ = await _run_round(_batch_body(
            prompt_b, [("inv-b2", proof_b)]))
        assert result["text"] == FINAL
        cont, = p0.recorded_continues
        assert cont["session_id"] == session_b
        assert cont["invoke_results"] == [("inv-b2", proof_b)]
        assert set(pending) == {"inv-a2"}

    asyncio.run(scenario())


def test_p0_divergent_instance_only_not_consumed(p0):
    # Same pool/session, divergent instance, and no legitimate
    # candidate: the pending record is preserved, not consumed by a
    # continuation of the current instance.
    async def scenario():
        prompt = _WORK + " somente divergente"
        p0.chat_script.append(_invoke_p0([("inv-c3", "run_tests")]))
        result, _ = await _run_round(_tool_body(prompt))
        assert [c["id"] for c in result["calls"]] == ["inv-c3"]
        pending = server.state["pending_invokes"]
        original_inst = pending["inv-c3"]["sess_inst"]
        pending["inv-c3"]["sess_inst"] = "instancia-divergente"
        proof = "Instância divergente: 12 testes passaram."
        p0.chat_script.append(_text_events("Resposta registrada."))
        result, _ = await _run_round(_batch_body(
            prompt, [("inv-c3", proof)]))
        assert result["text"] == "Resposta registrada."
        assert not p0.recorded_continues
        assert set(pending) == {"inv-c3"}
        assert proof not in p0.recorded_chats[-1]["prompt"]
        assert "inv-c3" not in p0.recorded_chats[-1]["prompt"]
        # Restoring the owning instance lets its continuation route.
        pending["inv-c3"]["sess_inst"] = original_inst
        p0.continue_script.append(_text_events(FINAL))
        result, _ = await _run_round(_batch_body(
            prompt, [("inv-c3", proof)]))
        assert result["text"] == FINAL
        cont, = p0.recorded_continues
        assert cont["invoke_results"] == [("inv-c3", proof)]
        assert not pending

    asyncio.run(scenario())


@pytest.mark.parametrize("restriction", ["none", "forbidden"])
def test_p0_json_rescue_prohibited_invoke_not_forwarded(p0, restriction):
    # JSON rescue inherits the turn's authorization: with tool_choice=none
    # or an explicit no-action request, an invoke in the rescue is
    # rejected on the owning connection, never forwarded or pending.
    prompt = ("Responda em JSON." if restriction == "none"
              else "Não faça nada, só responda em JSON.")
    body = _tool_body(prompt, response_format={"type": "json_object"})
    if restriction == "none":
        body["tool_choice"] = "none"
    p0.chat_script.append(_text_events("resposta sem json"))
    p0.chat_script.append(_invoke_p0([("inv-json", "run_tests")]))
    result, _ = asyncio.run(_run_round(body))
    assert len(p0.recorded_chats) == 2
    assert "somente se autorizadas" in p0.recorded_chats[-1]["prompt"]
    assert "continuam permitidas" not in p0.recorded_chats[-1]["prompt"]
    assert not result.get("calls")
    assert not server.state["pending_invokes"]
    assert result.get("json_unsatisfied") is True


@pytest.mark.parametrize("kind", ["media", "commentary"])
def test_p0_json_nudge_media_blocks_rescue(p0, kind):
    # Media/commentary started only in the recovery nudge still blocks
    # the JSON rescue: no further generation after the nudge.
    event = (_media_events() if kind == "media" else
             _text_events(PROMISE)[:1] + [{"type": "event",
                                           "event": "media.commentary",
                                           "payload": {}}])
    p0.chat_script.extend([_text_events(PROMISE), event])
    p0.chat_script.append(_text_events('{"ok": 1}'))
    body = _tool_body(_WORK + f" json {kind}",
                      response_format={"type": "json_object"})
    result, _ = asyncio.run(_run_round(body))
    assert len(p0.recorded_chats) == 2
    assert len(p0.chat_script) == 1
    assert not result.get("calls")
    assert not server.state["pending_invokes"]
    assert result.get("json_unsatisfied") is True


def test_p0_E10_disconnect_before_send(p0, tmp_path, monkeypatch):
    from websockets.exceptions import ConnectionClosedError
    from test_recuperacao_estabilidade import (
        TransportHarness, SID, _resp, _chunk, _text_ev, _done_ev, _event_text, _names)
    effect = tmp_path / "accepted.log"
    h = TransportHarness([[_resp(200), _chunk(_text_ev(FINAL), _done_ev())]],
                         commit_file=effect)
    send = h.client._send
    attempts = []

    async def disconnect_once(method, path, body):
        attempts.append((method, path))
        if len(attempts) == 1:
            # Fail before calling the transport: no accepted POST to replay.
            assert not effect.exists() and not h.sends
            raise ConnectionClosedError(None, None)
        return await send(method, path, body)

    monkeypatch.setattr(h.client, "_send", disconnect_once)

    async def run():
        return [event async for event in h.client.chat(SID, "oi", timeout=3)]

    events = asyncio.run(run())
    assert attempts == [("POST", "/chat/stream")] * 2
    assert h.disconnects == 1 and h.connects == [True]
    assert len(h.sends) == 1 and effect.read_text().splitlines() == ["/chat/stream"]
    assert _event_text(events) == FINAL
    assert _names(events).count("delta.message_done") == 1
    assert not h.cancel_calls and not h.invoke_posts


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("direct", [False, True])
def test_p0_I08_consecutive_tail(p0, api, stream, split, direct):
    async def run():
        body = _request_p0(api, stream, _WORK, ["edit_file", "run_tests"])
        p0.chat_script.append(_invoke_p0([("prior", "edit_file")]))
        _, calls, _, rid = _public_p0(api, stream, await _post_p0(api, body))
        assert calls == [("prior", "edit_file")]
        _return_p0(api, body, "", calls, rid, [("prior", "Edição aplicada.")])
        text = "Ajustei o arquivo. Vou conferir. Vou testar."
        events = [_text_events(c)[0] for c in (text if split else [text])]
        p0.continue_script.append(events + (_invoke_events("check") if direct else _DONE_ONLY))
        if not direct:
            p0.chat_script.append(_invoke_events("check"))
        parts, calls, *_ = _public_p0(api, stream, await _post_p0(api, body))
        assert "".join(parts).strip() == "Ajustei o arquivo."
        assert calls == [("check", "run_tests")]
        assert len(p0.recorded_chats) == (1 if direct else 2)
        assert len(p0.recorded_continues) == 1
        assert p0.recorded_continues[0]["invoke_results"] == [("prior", "Edição aplicada.")]
        assert set(server.state["pending_invokes"]) == {"check"}
    asyncio.run(run())


def test_p0_E03_accepted_reset_reconnect_available(p0, tmp_path, monkeypatch):
    from muse.client import MuseError
    from test_recuperacao_estabilidade import (
        TransportHarness, SID, _reset, _chunk, _text_ev, _done_ev)
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "ledger.json")
    effect = tmp_path / "accepted.txt"
    h = TransportHarness([[_reset()], [_chunk(_text_ev(FINAL), _done_ev())]],
                         commit_file=effect)
    monkeypatch.setattr(p0, "chat", lambda self, sid, prompt, items=None:
                        h.client.chat(SID, prompt, timeout=3, items=items))
    monkeypatch.setattr(p0, "chat_once", lambda self, sid, prompt, items=None:
                        h.client.chat_once(SID, prompt, items=items), raising=False)
    body = _tool_body(_WORK, user="p0-reset", gateway_task={
        "id": "accepted-reset", "step": "write", "pending_step": "edit"})

    async def run():
        with pytest.raises(MuseError) as err:
            await _run_round(body)
        assert err.value.kind == "outcome_unknown"
        await h.client.connect(force_new_token=True)
        server.state.pop("task_ledger")
        retry, _ = await _run_round(body)
        assert retry["incomplete"]["action"] == "verify_state"
        assert retry["incomplete"]["side_effect_unknown"] and not retry.get("calls")
    asyncio.run(run())
    assert h.connects == [True] and len(h.scripts) == 1
    assert len(h.sends) == 1 and effect.read_text().splitlines() == ["/chat/stream"]


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("answer,recover", [
    ("Verificando o código, encontrei uma vírgula fora de lugar.", False),
    ("Primeiro, o parser verifica se a entrada está vazia.", False),
    ("First, the parser checks for empty input.", False),
    ("Vou à pasta do projeto e rodar os testes.", True),
    ("Vou ao mercado.", False),
    ("Primeiro, preciso conferir o código.", True),
    ("Primeiro, vou verificar.", True),
    ("Vou verificar se os testes passaram.", True),
])
@pytest.mark.parametrize("split", [False, True])
def test_revisao_621e09b_prosa(p0, api, stream, answer, recover, split):
    prompt = _WORK if recover else "Qual a causa da falha?"
    body = _request_p0(api, stream, prompt, ["run_tests"])
    events = [_text_events(c)[0] for c in (answer if split else [answer])] + _DONE_ONLY
    p0.chat_script.append(events)
    p0.chat_script.extend([_invoke_events("check")] if recover else [_text_events(answer)] * 2)
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert "".join(parts) == ("" if recover else answer)
    assert calls == ([("check", "run_tests")] if recover else [])
    assert len(p0.recorded_chats) == 1 + int(recover)
    assert detect_promise(answer) is recover


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("restricted", [False, True])
def test_revisao_621e09b_read(p0, api, stream, restricted, monkeypatch):
    rejected = []

    async def reject(self, ident, result):
        rejected.append(ident)

    monkeypatch.setattr(p0, "invoke_result", reject, raising=False)
    prompt = "Leia o README." + (" Não faça alterações." if restricted else "")
    body = _request_p0(api, stream, prompt, ["read_file"])
    p0.chat_script.append(_invoke_p0([("read", "read_file")]))
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    assert calls == ([] if restricted else [("read", "read_file")])
    assert len(p0.recorded_chats) == 1
    if restricted:
        assert rejected == ["read"] and not server.state["pending_invokes"]
        assert "somente leitura" in "".join(parts)


@pytest.mark.parametrize("text,pending", [
    ("Verificando o código, ele está quebrado e vou corrigir.", True),
    ("Conferindo o log, o erro é X; vou aplicar a correção.", True),
    ("Verificando a entrada, o parser rejeita vazias.", False),
    ("Verificando o código: encontrei uma vírgula.", False),
    ("Vou à pasta e ler o README.", True),
    ("Vou ao mercado, mas preciso verificar o código.", True),
    ("Vou à pasta, rodar os testes.", True),
    ("Vou à loja para verificar o preço.", False),
    ("Vou ao mercado para testar o carro.", False),
    ("Em primeiro lugar, vou verificar.", True),
    ("Preciso agora conferir o código.", True),
    ("Preciso conferir o código, mas não vou executar nada.", False),
])
def test_revisao_621e09b_contexto(text, pending):
    assert detect_promise(text) is pending


@pytest.mark.parametrize("restriction", [
    "Não faça nenhuma alteração.", "Nao faca alteracoes.", "Não altere nada.",
    "Não modifique o arquivo.", "Somente leitura.", "Read-only.",
])
def test_revisao_621e09b_restricoes(p0, restriction):
    body = _request_p0("chat", True, "Leia o README. " + restriction, ["read_file"])
    p0.chat_script.append(_text_events("Vou ler o README."))
    parts, calls, *_ = _public_p0("chat", True, asyncio.run(_post_p0("chat", body)))
    assert "".join(parts) == server.TURN_READ_ONLY_NOTE
    assert not calls and len(p0.recorded_chats) == 1


@pytest.mark.parametrize("api", list(_PATHS))
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("clause", [
    "achei uma vírgula fora de lugar",
    "descobri uma vírgula fora de lugar",
    "identifiquei um erro de permissão",
    "a causa é um índice inválido",
    "localizei a falha no parser",
])
@pytest.mark.parametrize("mixed", [False, True])
def test_diagnostico_684b820(p0, api, stream, split, clause, mixed):
    finding = "Verificando o código, " + clause
    answer = finding + (" e vou corrigir." if mixed else ".")
    prompt = "Corrija o problema." if mixed else "Qual a causa da falha?"
    body = _request_p0(api, stream, prompt, ["edit_file"])
    events = [_text_events(c)[0] for c in (answer if split else [answer])]
    p0.chat_script.append(events + _DONE_ONLY)
    if mixed:
        p0.chat_script.append(_invoke_p0([("fix", "edit_file")]))
    parts, calls, *_ = _public_p0(api, stream, asyncio.run(_post_p0(api, body)))
    visible = "".join(parts)
    assert visible.count(finding) == 1
    assert server.TURN_INCOMPLETE_NOTE not in visible
    assert visible == finding + "."
    assert calls == ([("fix", "edit_file")] if mixed else [])
    assert len(p0.recorded_chats) == 1 + int(mixed)
    assert not p0.recorded_continues
