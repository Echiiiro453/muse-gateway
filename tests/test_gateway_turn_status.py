"""Formatting contract for the optional top-level gateway_turn field.

These tests mock server.run_chat_round only: the recovery engine already has
real end-to-end regression coverage in test_bateria_api_adapters.py. Here the
subject is how each adapter formats a finished result dict:

- result["incomplete"] present -> gateway_turn={status: "incomplete",
  **result["incomplete"]} on the final response object (non-stream body,
  last Chat Completions SSE chunk, response.completed.response for
  Responses, message_delta event for Anthropic), with the normal
  finish/stop/status values preserved.
- result["incomplete"] absent -> gateway_turn absent everywhere (compat).

No network, no credentials.
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest
from starlette.requests import Request
from starlette.responses import StreamingResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

TEXT = "Resposta parcial."
JSON_TEXT = '{"ok":true}'
INCOMPLETE = {
    "reason": "pending_promise",
    "recovery_attempts": 2,
    "pending_tool_calls": [],
    "side_effect_unknown": False,
}
EXPECTED_TURN = {"status": "incomplete", **INCOMPLETE}

ADAPTERS = ["openai", "anthropic", "responses"]
# Protocol name each handler passes to run_chat_round (Responses converts
# to the Chat Completions shape and runs the engine as "openai").
EXPECTED_PROTOCOL = {
    "openai": "openai",
    "anthropic": "anthropic",
    "responses": "openai",
}
EXPECTED_FINISH = {
    "openai": "stop",
    "anthropic": "end_turn",
    "responses": "completed",
}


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
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}

    scope = {
        "muse.responses_principal": b"synthetic-turn",
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": [(b"content-type", b"application/json")],
        "query_string": b"",
    }
    return _ConnectedRequest(scope, receive)


@pytest.fixture()
def round_env(monkeypatch):
    """Replace run_chat_round with a scripted result; holder is mutable."""
    holder = {"text": TEXT, "incomplete": None, "protocols": []}

    async def fake_run_chat_round(request, body, protocol, result):
        holder["protocols"].append(protocol)
        result["text"] = holder["text"]
        result["calls"] = None
        result["input_tokens"] = 10
        if holder["incomplete"] is not None:
            result["incomplete"] = copy.deepcopy(holder["incomplete"])
        yield ("text", holder["text"])

    monkeypatch.setattr(server, "run_chat_round", fake_run_chat_round)
    return holder


def _endpoint_for(adapter: str):
    if adapter == "openai":
        return "/v1/chat/completions", server.oa_chat
    if adapter == "anthropic":
        return "/v1/messages", server.anthropic_messages
    if adapter == "responses":
        return "/v1/responses", server.responses_api
    raise ValueError(f"unknown adapter: {adapter}")


def _make_body(adapter: str, stream: bool,
               json_mode: bool = False) -> dict:
    if adapter == "openai":
        body = {
            "model": "muse",
            "messages": [{"role": "user", "content": "oi"}],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
    elif adapter == "anthropic":
        body = {
            "model": "muse",
            "max_tokens": 512,
            "messages": [{"role": "user", "content": "oi"}],
        }
    elif adapter == "responses":
        body = {"model": "muse", "input": "oi"}
        if json_mode:
            body["text"] = {"format": {"type": "json_object"}}
    else:
        raise ValueError(f"unknown adapter: {adapter}")
    if stream:
        body["stream"] = True
    return body


def _extract_text(adapter: str, data: dict) -> str:
    if adapter == "openai":
        return data["choices"][0]["message"].get("content") or ""
    if adapter == "anthropic":
        return "".join(
            blk.get("text", "")
            for blk in data.get("content", [])
            if blk.get("type") == "text"
        )
    if adapter == "responses":
        parts = []
        for item in data.get("output", []):
            if item.get("type") == "message":
                for blk in item.get("content", []):
                    if blk.get("type") == "output_text":
                        parts.append(blk.get("text", ""))
        return "".join(parts)
    raise ValueError(f"unknown adapter: {adapter}")


def _extract_finish(adapter: str, data: dict) -> str:
    if adapter == "openai":
        return data["choices"][0]["finish_reason"]
    if adapter == "anthropic":
        return data["stop_reason"]
    if adapter == "responses":
        return data["status"]
    raise ValueError(f"unknown adapter: {adapter}")


def _assert_turn(container: dict, incomplete: bool) -> None:
    if incomplete:
        turn = container.get("gateway_turn")
        assert turn == EXPECTED_TURN
        assert turn["status"] == "incomplete"
        assert turn["reason"] == "pending_promise"
        assert turn["recovery_attempts"] == 2
    else:
        assert "gateway_turn" not in container


async def _call_json(adapter: str, body: dict) -> dict:
    path, handler = _endpoint_for(adapter)
    resp = await handler(_make_request(body, path))
    assert isinstance(resp, dict), f"expected dict 200, got {type(resp)!r}"
    return resp


async def _collect_sse(adapter: str, body: dict):
    """Return (events, saw_done); events are (event_name, payload)."""
    path, handler = _endpoint_for(adapter)
    resp = await handler(_make_request(body, path))
    assert isinstance(resp, StreamingResponse)
    raw_chunks = []
    async for chunk in resp.body_iterator:
        if isinstance(chunk, bytes):
            raw_chunks.append(chunk.decode("utf-8"))
        else:
            raw_chunks.append(chunk)
    events = []
    saw_done = False
    for block in "".join(raw_chunks).split("\n\n"):
        block = block.strip()
        if not block or block.startswith(":"):
            continue
        name = None
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        data = "\n".join(data_lines)
        if data == "[DONE]":
            saw_done = True
            continue
        events.append((name, json.loads(data)))
    return events, saw_done


def _check_stream(adapter: str, events, saw_done: bool,
                  incomplete: bool, expected_text: str) -> None:
    payloads = [payload for _name, payload in events]
    if adapter == "openai":
        assert saw_done is True
        text = "".join(
            choice.get("delta", {}).get("content") or ""
            for payload in payloads
            for choice in payload.get("choices", [])
        )
        assert text == expected_text
        # gateway_turn only on the last chunk, which is the terminal one.
        for payload in payloads[:-1]:
            assert "gateway_turn" not in payload
        last = payloads[-1]
        _assert_turn(last, incomplete)
        assert last["choices"][0]["finish_reason"] == "stop"
    elif adapter == "anthropic":
        text = "".join(
            payload["delta"].get("text", "")
            for name, payload in events
            if name == "content_block_delta"
            and payload.get("delta", {}).get("type") == "text_delta"
        )
        assert text == expected_text
        names = [name for name, _payload in events]
        assert names[-1] == "message_stop"
        for name, payload in events:
            if name != "message_delta":
                assert "gateway_turn" not in payload
        deltas = [p for n, p in events if n == "message_delta"]
        assert len(deltas) == 1
        _assert_turn(deltas[0], incomplete)
        assert deltas[0]["delta"]["stop_reason"] == "end_turn"
    elif adapter == "responses":
        for payload in payloads:
            assert "gateway_turn" not in payload
            response = payload.get("response")
            if isinstance(response, dict) and \
                    payload.get("type") != "response.completed":
                assert "gateway_turn" not in response
        completed = [p for p in payloads
                     if p.get("type") == "response.completed"]
        assert len(completed) == 1
        response = completed[0]["response"]
        _assert_turn(response, incomplete)
        assert response["status"] == "completed"
        assert _extract_text("responses", response) == expected_text
    else:
        raise ValueError(f"unknown adapter: {adapter}")


@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("incomplete", [False, True])
def test_gateway_turn_contract(round_env, adapter, stream, incomplete):
    if incomplete:
        round_env["incomplete"] = INCOMPLETE
    body = _make_body(adapter, stream)
    if stream:
        events, saw_done = asyncio.run(_collect_sse(adapter, body))
        _check_stream(adapter, events, saw_done, incomplete, TEXT)
    else:
        data = asyncio.run(_call_json(adapter, body))
        _assert_turn(data, incomplete)
        # Normal terminal values are preserved either way.
        assert _extract_finish(adapter, data) == EXPECTED_FINISH[adapter]
        assert _extract_text(adapter, data) == TEXT
    assert round_env["protocols"] == [EXPECTED_PROTOCOL[adapter]]


@pytest.mark.parametrize("adapter", ["openai", "responses"])
@pytest.mark.parametrize("stream", [False, True])
def test_gateway_turn_json_mode_signal_outside_content(
        round_env, adapter, stream):
    # JSON mode: content stays exactly the JSON text (no extra note);
    # the incomplete signal lives outside it, in gateway_turn.
    round_env["text"] = JSON_TEXT
    round_env["incomplete"] = INCOMPLETE
    body = _make_body(adapter, stream, json_mode=True)
    if stream:
        events, saw_done = asyncio.run(_collect_sse(adapter, body))
        _check_stream(adapter, events, saw_done, True, JSON_TEXT)
    else:
        data = asyncio.run(_call_json(adapter, body))
        _assert_turn(data, True)
        assert _extract_finish(adapter, data) == EXPECTED_FINISH[adapter]
        content = _extract_text(adapter, data)
        assert content == JSON_TEXT
        assert json.loads(content) == {"ok": True}
