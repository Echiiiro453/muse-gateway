"""Decision telemetry must include calls already emitted by the attempt."""
import asyncio
import copy

import pytest

import server
from test_turn_policy_repro import (
    _continuation_body, _invoke_events, _prime_invoke, _run_round,
    _tool_body, gateway_env,
)


@pytest.fixture(autouse=True)
def isolate_counters():
    policy = copy.deepcopy(server._TURN_POLICY)
    rescue = dict(server._RESCUE)
    server._TURN_POLICY.clear()
    server._TURN_POLICY.update(
        decisoes={}, observe_diverge=0, incompletos=0)
    try:
        yield
    finally:
        server._TURN_POLICY.clear()
        server._TURN_POLICY.update(policy)
        server._RESCUE.clear()
        server._RESCUE.update(rescue)


@pytest.mark.parametrize("continuation", [False, True])
@pytest.mark.parametrize("mode", ["on", "observe", "legacy"])
def test_tool_call_counts_forward_not_recover(
        gateway_env, monkeypatch, continuation, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    nudges = server._RESCUE["nudges"]
    prompt = "Read the next batch and report its value."

    async def go():
        if continuation:
            await _prime_invoke(prompt)
            server._TURN_POLICY["decisoes"].clear()
            gateway_env.continue_script.append(_invoke_events("next-call"))
            return await _run_round(_continuation_body(prompt))
        gateway_env.chat_script.append(_invoke_events("next-call"))
        return await _run_round(_tool_body(prompt))

    result, _ = asyncio.run(go())
    assert [call["id"] for call in result["calls"]] == ["next-call"]
    assert len(gateway_env.recorded_chats) == 1
    assert len(gateway_env.recorded_continues) == int(continuation)
    assert server._RESCUE["nudges"] == nudges
    assert server._TURN_POLICY["decisoes"] == (
        {} if mode == "legacy" else {"forward": 1})
    assert server._TURN_POLICY["observe_diverge"] == 0


@pytest.mark.parametrize("continuation", [False, True])
def test_pending_media_counts_wait_without_recovery(
        gateway_env, continuation, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    prompt = "Generate the requested image."
    marker = [{"type": "event", "event": "media.commentary", "payload": {}}]
    nudges = server._RESCUE["nudges"]

    async def go():
        if continuation:
            await _prime_invoke(prompt)
            server._TURN_POLICY["decisoes"].clear()
            gateway_env.continue_script.append(marker)
            return await _run_round(_continuation_body(prompt))
        gateway_env.chat_script.append(marker)
        return await _run_round(_tool_body(prompt))

    result, _ = asyncio.run(go())
    assert not result.get("calls")
    assert len(gateway_env.recorded_chats) == 1
    assert server._RESCUE["nudges"] == nudges
    assert server._TURN_POLICY["decisoes"] == {"wait": 1}
