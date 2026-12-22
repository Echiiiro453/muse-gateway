"""A08: overflow de tentativa nao apaga chamadas nem sua telemetria."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server
from test_review_overflow import (
    _FakeRequest, _call_adapter, _run_round, gateway_env)
from test_turn_policy_repro import _invoke_events, _text_events, _tool_body


@pytest.mark.parametrize("stream", [False, True])
def test_finalize_rescue_calls_overflow_counts_once(monkeypatch, stream):
    monkeypatch.setattr(server, "_RESCUE", dict(server._RESCUE))
    before = server._RESCUE["review_overflow"]
    call = {"id": "synthetic", "name": "run_tests", "arguments": {}}

    async def rescue(*args, **kwargs):
        out = args[9]
        out.update(text="cut", calls=[call], overflow=True, truncated=False)
        if False:
            yield None

    monkeypatch.setattr(server, "_json_rescue_turn", rescue)
    out = {}

    async def go():
        return [item async for item in server._json_finalize(
            _FakeRequest(), None, "sid", {"type": "json_object"},
            {}, "key", None, set(), None, "", "not JSON", False,
            stream, out)]

    assert asyncio.run(go()) == []
    assert out["calls"] == [call]
    assert out["text"] == ""
    assert out["review_overflow"] is True
    assert out["truncated"] is False  # nenhum texto cortado foi selecionado
    assert server._RESCUE["review_overflow"] == before + 1


@pytest.mark.parametrize("rescue", [False, True])
def test_engine_calls_preserved_and_overflow_visible(gateway_env, rescue):
    body = _tool_body("Entregue JSON ou chame a ferramenta", stream=True)
    body["response_format"] = {"type": "json_object"}
    if rescue:
        gateway_env.chat_script.append(_text_events("not JSON"))
    gateway_env.chat_script.append(
        _text_events("x" * 1000)[:1] + _invoke_events())
    before = server._RESCUE["review_overflow"]
    result, _ = asyncio.run(_run_round(body))
    assert result["calls"] and result["calls"][0]["name"] == "run_tests"
    assert result["review_overflow"] is True
    assert server._RESCUE["review_overflow"] == before + 1


@pytest.mark.parametrize("adapter", ["openai", "anthropic", "responses"])
@pytest.mark.parametrize("stream", [False, True])
def test_adapter_does_not_suppress_tool_call_for_overflow(
        monkeypatch, adapter, stream):
    call = {"id": "synthetic-call", "name": "run_tests", "arguments": {}}

    async def fake(request, body, protocol, result):
        result.update(text="", calls=[call], input_tokens=10,
                      review_overflow=True, truncated=False)
        if False:
            yield None

    monkeypatch.setattr(server, "run_chat_round", fake)
    out = asyncio.run(_call_adapter(adapter, stream))
    if adapter == "openai":
        choices = ([c for event in out for c in event.get("choices", [])]
                   if stream else out["choices"])
        assert choices[-1]["finish_reason"] == "tool_calls"
        calls = ([tc for c in choices for tc in c["delta"].get("tool_calls", [])]
                 if stream else choices[0]["message"]["tool_calls"])
        assert any(c["function"]["name"] == "run_tests" for c in calls)
    elif adapter == "anthropic":
        if stream:
            terminal = [e for e in out if e.get("type") == "message_delta"]
            assert terminal[-1]["delta"]["stop_reason"] == "tool_use"
            assert any(e.get("content_block", {}).get("name") == "run_tests"
                       for e in out)
        else:
            assert out["stop_reason"] == "tool_use"
            assert any(c.get("name") == "run_tests" for c in out["content"])
    else:
        response = ([e["response"] for e in out if e.get("type") in (
            "response.completed", "response.incomplete")][-1] if stream else out)
        assert any(c.get("name") == "run_tests" for c in response["output"])
        # Responses expõe o overflow conservadoramente como incomplete,
        # sem apagar function_call do output.
        assert response["status"] == "incomplete"
