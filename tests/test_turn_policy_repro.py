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


def test_flow_a_new_turn_repeated_promise_uses_second_recovery(gateway_env):
    # Guide case (a): initial promise + repeated promise in recovery 1
    # must still spend recovery 2/2. RED today: stops after 1/2.
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(_text_events(FINAL))

    async def go():
        return await _run_round(_tool_body("Rode os testes do projeto A"))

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
    gateway_env.chat_script.append(_text_events(FINAL))

    async def go():
        return await _run_round(_tool_body("Rode os testes do projeto C"))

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
    gateway_env.chat_script.append(_text_events(PROMISE))
    gateway_env.chat_script.append(
        _text_events(long_partial, status="interrupted"))
    gateway_env.chat_script.append(_text_events(FINAL))

    async def go():
        return await _run_round(_tool_body("Rode os testes do projeto E"))

    result, _items = asyncio.run(go())
    assert FINAL in result["text"]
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
    # the JSON rescue chat ran and the final text is clean JSON
    json.loads(result["text"])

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
