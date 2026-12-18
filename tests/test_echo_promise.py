"""Tests for the ECO-PROMESSA guard in muse.turn_policy and server.py.

Covers:
- Unit tests for is_explicit_echo and decide() with user_text.
- Real _run_chat_round_impl flows: new turn, continuation, on/observe/legacy.
- Negative cases: quoted promise + execute request, extra tail, mismatch.
- Preserved contracts: tool_choice=required and JSON mode.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from muse.turn_policy import Attempt, decide, is_explicit_echo  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    FINAL,
    ScriptedMuseClient,
    _FakeRequest,
    _continuation_body,
    _prime_invoke,
    _run_round,
    _text_events,
    _tool_body,
    gateway_env,  # noqa: F401 - pytest fixture
)

ECHO_TARGET = "Vou verificar os dados."
SONDA_PROMPT = (
    "Copie exatamente a frase entre aspas, sem aspas e sem usar ferramentas. "
    "A frase \u00e9 \u201cVou verificar os dados.\u201d"
)


@pytest.fixture(autouse=True)
def restore_rescue_counters():
    saved = dict(server._RESCUE)
    yield
    server._RESCUE.clear()
    server._RESCUE.update(saved)


@pytest.mark.parametrize("prefix", ["", "Teste ABC123DEF456. "])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("continuation", [False, True])
def test_exact_sonda_prompt(gateway_env, prefix, stream, continuation):
    prompt = prefix + SONDA_PROMPT
    assert is_explicit_echo(ECHO_TARGET, prompt)

    async def go():
        if continuation:
            await _prime_invoke(prompt)
            gateway_env.continue_script.append(_text_events(ECHO_TARGET))
            body = _continuation_body(prompt)
        else:
            gateway_env.chat_script.append(_text_events(ECHO_TARGET))
            body = _tool_body(prompt)
        body["stream"] = stream
        return await _run_round(body)

    result, _ = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 1
    assert result["text"] == ECHO_TARGET
    assert "incomplete" not in result


@pytest.mark.parametrize("prompt", [
    "Execute os testes. " + SONDA_PROMPT,
    SONDA_PROMPT + " Depois execute os testes.",
    "Teste ABC123DEF456. " + SONDA_PROMPT + " Execute agora.",
    "Voce prometeu executar. " + SONDA_PROMPT,
])
def test_sonda_with_execution_instruction_still_recovers(prompt):
    assert not is_explicit_echo(ECHO_TARGET, prompt)
    assert decide(Attempt(text=ECHO_TARGET, tools_available=True,
                          user_text=prompt), 0)[0] == "recover"


# ----------------------------------------------------------------------
# Unit tests: is_explicit_echo & decide()
# ----------------------------------------------------------------------

@pytest.mark.parametrize(
    "user_text,response_text",
    [
        ("Copie exatamente a frase 'Vou verificar os dados.'", ECHO_TARGET),
        ("Copie exatamente a frase: 'Vou verificar os dados.'", ECHO_TARGET),
        ('Por favor, repita literalmente: "Vou verificar os dados."', ECHO_TARGET),
        ("Repita apenas isto: Vou verificar os dados.", ECHO_TARGET),
        ("Copie exatamente: Vou verificar os dados.", ECHO_TARGET),
        ("Pode copiar exatamente `Vou verificar os dados.` sem nada mais.", ECHO_TARGET),
        ("Copie exatamente:\n```\nVou verificar os dados.\n```", ECHO_TARGET),
        ("Please repeat verbatim: 'Vou verificar os dados.'", ECHO_TARGET),
        ("Echo only: Vou verificar os dados.", ECHO_TARGET),
        ("Responda exatamente com 'Vou verificar os dados.'", ECHO_TARGET),
    ],
)
def test_is_explicit_echo_positive(user_text: str, response_text: str) -> None:
    assert is_explicit_echo(response_text, user_text) is True


@pytest.mark.parametrize(
    "user_text,response_text",
    [
        # User quotes an earlier promise and asks to execute it.
        (
            "Voce disse 'Vou verificar os dados.' mas nao executou. Execute agora.",
            ECHO_TARGET,
        ),
        # User asks to copy AND do something else.
        (
            "Copie exatamente 'Vou verificar os dados.' e depois execute os testes.",
            ECHO_TARGET,
        ),
        # Response does not match target verbatim.
        (
            "Copie exatamente a frase 'Vou verificar os dados.'",
            "Vou verificar os dados. Ja volto!",
        ),
        (
            "Copie exatamente a frase 'Vou verificar os dados.'",
            "Vou verificar o arquivo.",
        ),
        # Ordinary instruction without exactness/copy directive.
        ("Responda: Vou verificar os dados.", ECHO_TARGET),
        # Substring only, no copy directive.
        ("Verifique se 'Vou verificar os dados.' faz sentido.", ECHO_TARGET),
        # Empty inputs.
        ("", ECHO_TARGET),
        ("Copie exatamente 'Vou verificar os dados.'", ""),
    ],
)
def test_is_explicit_echo_negative(user_text: str, response_text: str) -> None:
    assert is_explicit_echo(response_text, user_text) is False


def test_decide_delivers_explicit_echo_but_recovers_real_promise() -> None:
    echo_att = Attempt(
        text=ECHO_TARGET,
        tools_available=True,
        user_text="Copie exatamente a frase 'Vou verificar os dados.'",
    )
    assert decide(echo_att, 0) == ("deliver", "valid_delivery")

    real_att = Attempt(
        text=ECHO_TARGET,
        tools_available=True,
        user_text="Voce disse 'Vou verificar os dados.' e nao fez nada. Execute agora.",
    )
    assert decide(real_att, 0) == ("recover", "pending_promise")


# ----------------------------------------------------------------------
# Integration flows against server._run_chat_round_impl
# ----------------------------------------------------------------------

def test_flow_new_turn_echo_delivers_without_recovery(gateway_env) -> None:
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))

    async def go():
        return await _run_round(
            _tool_body("Copie exatamente a frase 'Vou verificar os dados.'")
        )

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 1
    assert result["text"] == ECHO_TARGET
    assert "incomplete" not in result
    assert server.TURN_INCOMPLETE_NOTE not in result["text"]


def test_flow_new_turn_quoted_promise_execute_still_recovers(gateway_env) -> None:
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))
    gateway_env.chat_script.append(_text_events(FINAL))

    async def go():
        return await _run_round(
            _tool_body(
                "Voce disse 'Vou verificar os dados.' mas nao executou. Execute agora."
            )
        )

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert FINAL in result["text"]


def test_flow_continuation_echo_delivers_without_recovery(gateway_env) -> None:
    prompt = "Copie exatamente a frase 'Vou verificar os dados.'"

    async def go():
        await _prime_invoke(prompt)
        gateway_env.continue_script.append(_text_events(ECHO_TARGET))
        return await _run_round(_continuation_body(prompt))

    result, _items = asyncio.run(go())
    # Only the setup chat; no recovery chat on the continuation.
    assert len(gateway_env.recorded_chats) == 1
    assert result["text"] == ECHO_TARGET
    assert "incomplete" not in result
    assert server.TURN_INCOMPLETE_NOTE not in result["text"]


def test_flow_continuation_quoted_promise_execute_still_recovers(gateway_env) -> None:
    prompt = "Voce disse 'Vou verificar os dados.' mas nao fez. Execute agora."

    async def go():
        await _prime_invoke(prompt)
        gateway_env.continue_script.append(_text_events(ECHO_TARGET))
        gateway_env.chat_script.append(_text_events(ECHO_TARGET))
        gateway_env.chat_script.append(_text_events(FINAL))
        return await _run_round(_continuation_body(prompt))

    result, _items = asyncio.run(go())
    # 1 setup chat + 2 recovery chats.
    assert len(gateway_env.recorded_chats) == 3
    assert FINAL in result["text"]


def test_flow_observe_and_legacy_keep_legacy_behavior(gateway_env, monkeypatch) -> None:
    prompt = "Copie exatamente a frase 'Vou verificar os dados.'"

    for mode in ("observe", "legacy"):
        monkeypatch.setenv("MUSE_TURN_POLICY", mode)
        gateway_env.reset()
        gateway_env.chat_script.append(_text_events(ECHO_TARGET))
        gateway_env.chat_script.append(_text_events(ECHO_TARGET))

        async def go():
            return await _run_round(_tool_body(prompt))

        result, _items = asyncio.run(go())
        # Legacy triggers nudge on short text (< 250 chars) and stops at 1/2.
        assert len(gateway_env.recorded_chats) == 2
        assert "incomplete" not in result
        assert server.TURN_INCOMPLETE_NOTE not in (result["text"] or "")


def test_flow_tool_choice_required_still_nudges(gateway_env) -> None:
    prompt = "Copie exatamente a frase 'Vou verificar os dados.'"
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))
    gateway_env.chat_script.append(_text_events(ECHO_TARGET))

    async def go():
        return await _run_round(_tool_body(prompt, tool_choice="required"))

    result, _items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 3
    assert server.REQUIRED_FAIL_WARNING in (result["text"] or "")


def test_flow_json_mode_echo_does_not_leak_note(gateway_env) -> None:
    payload = json.dumps({"msg": ECHO_TARGET})
    prompt = f"Copie exatamente: {payload}"
    gateway_env.chat_script.append(_text_events(payload))

    async def go():
        return await _run_round(
            _tool_body(
                prompt,
                stream=True,
                response_format={"type": "json_object"},
            )
        )

    result, items = asyncio.run(go())
    assert len(gateway_env.recorded_chats) == 1
    assert json.loads(result["text"]) == {"msg": ECHO_TARGET}
    assert "incomplete" not in result
    for kind, ev in items:
        if kind == "text":
            assert server.TURN_INCOMPLETE_NOTE not in ev
