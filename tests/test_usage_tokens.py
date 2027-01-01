"""Usage estimado: backend nao reporta tokens, gateway estima.

Heuristica documentada em server.estimate_tokens: ceil(chars/4) sobre
prompt efetivo + representacao registrada de tools/anexos na entrada,
e texto/calls emitidos na saida. Todo usage sai estimated=true.
"""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_sdk_contract import (  # noqa: E402,F401
    _invoke_events,
    _make_anthropic,
    _make_openai,
    _text_events,
    gateway_env,
)


@pytest.mark.parametrize("text,expected", [
    ("", 0),
    ("a", 1),
    ("abcd", 1),
    ("abcde", 2),
    ("a b c d e", 3),  # espacos contam: ceil(9/4), nao ceil(5/4)
    ("linha1\nlinha2", 4),
])
def test_estimate_tokens_chars_4_arredonda_para_cima(text, expected):
    assert server.estimate_tokens(text) == expected


def test_input_estimate_inclui_tools_e_anexo_sem_base64():
    prompt = "descreva o anexo e consulte o preco"
    tools = [{
        "name": "lookup_price",
        "description": "Consulta preco por SKU",
        "parameters": {
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
        },
    }]
    items = [{
        "type": "file",
        "filename": "doc.pdf",
        "mime_type": "application/pdf",
        "data_base64": "A" * 100_000,
    }]
    base = server._input_usage_estimate(prompt)
    completo = server._input_usage_estimate(prompt, tools, items)
    assert completo > base
    # base64 nao entra na conta: so metadados registrados do anexo
    assert completo < base + 200
    # deterministico
    assert completo == server._input_usage_estimate(prompt, tools, items)


def test_output_estimate_inclui_texto_e_calls():
    calls = [{"name": "lookup_price", "arguments": {"sku": "ABC-123"}}]
    assert server._output_usage_estimate("", None) == 0
    assert server._output_usage_estimate("abcd", None) == 1
    assert server._output_usage_estimate("", calls) > 1
    assert server._output_usage_estimate("abcd", calls) > \
        server._output_usage_estimate("", calls)


def test_openai_usage_nao_stream_estimado(gateway_env):
    gateway_env.chat_script.append(_text_events("Ola, ", "mundo!"))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Diga ola"}],
            )
            assert resp.usage is not None
            assert resp.usage.prompt_tokens > 0
            assert resp.usage.completion_tokens == \
                server.estimate_tokens("Ola, mundo!")
            assert resp.usage.total_tokens == (
                resp.usage.prompt_tokens + resp.usage.completion_tokens)
            assert resp.usage.estimated is True
            # entrada = prompt efetivo montado pelo gateway
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert resp.usage.prompt_tokens == \
                server.estimate_tokens(prompt)

    asyncio.run(run())


def test_openai_usage_stream_include_usage(gateway_env):
    gateway_env.chat_script.append(_text_events("Parte 1 ", "Parte 2"))
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Stream"}],
                stream=True,
                stream_options={"include_usage": True},
            )
            usages = []
            async for chunk in stream:
                if chunk.usage is not None:
                    usages.append(chunk.usage)
            assert len(usages) == 1
            usage = usages[0]
            assert usage.prompt_tokens > 0
            assert usage.completion_tokens == \
                server.estimate_tokens("Parte 1 Parte 2")
            assert usage.total_tokens == (
                usage.prompt_tokens + usage.completion_tokens)
            assert usage.estimated is True

    asyncio.run(run())


def test_openai_usage_tool_call_conta_args(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-usage-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    _, client = _make_openai()
    tools = [{
        "type": "function",
        "function": {
            "name": "lookup_price",
            "description": "Consulta preco por SKU",
            "parameters": {
                "type": "object",
                "properties": {"sku": {"type": "string"}},
                "required": ["sku"],
            },
        },
    }]

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Preco?"}],
                tools=tools,
            )
            assert resp.usage.prompt_tokens > 0
            assert resp.usage.completion_tokens > 0
            assert resp.usage.total_tokens == (
                resp.usage.prompt_tokens + resp.usage.completion_tokens)
            assert resp.usage.estimated is True
            # tools registradas entram na estimativa de entrada
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert resp.usage.prompt_tokens > \
                server.estimate_tokens(prompt)

    asyncio.run(run())


def test_anthropic_usage_nao_stream_estimado(gateway_env):
    gateway_env.chat_script.append(_text_events("Resposta ", "Anthropic."))
    _, client = _make_anthropic()

    async def run():
        async with client:
            msg = await client.messages.create(
                model="muse",
                max_tokens=256,
                messages=[{"role": "user", "content": "Oi Anthropic"}],
            )
            assert msg.usage.input_tokens > 0
            assert msg.usage.output_tokens == \
                server.estimate_tokens("Resposta Anthropic.")
            assert msg.usage.estimated is True
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert msg.usage.input_tokens == \
                server.estimate_tokens(prompt)

    asyncio.run(run())


def test_anthropic_usage_stream_estimado(gateway_env):
    gateway_env.chat_script.append(_text_events("Alpha ", "Beta"))
    _, client = _make_anthropic()

    async def run():
        async with client:
            stream = await client.messages.create(
                model="muse",
                max_tokens=256,
                messages=[{"role": "user", "content": "Stream"}],
                stream=True,
            )
            start_usage = None
            delta_usage = None
            async for ev in stream:
                if ev.type == "message_start":
                    start_usage = ev.message.usage
                elif ev.type == "message_delta":
                    delta_usage = ev.usage
            assert start_usage is not None
            assert start_usage.input_tokens > 0
            assert start_usage.estimated is True
            assert delta_usage is not None
            assert delta_usage.input_tokens == start_usage.input_tokens
            assert delta_usage.output_tokens == \
                server.estimate_tokens("Alpha Beta")
            assert delta_usage.estimated is True

    asyncio.run(run())


def test_responses_usage_nao_stream_estimado(gateway_env):
    gateway_env.chat_script.append(_text_events("Resposta Responses."))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Diga algo",
            )
            assert resp.usage is not None
            assert resp.usage.input_tokens > 0
            assert resp.usage.output_tokens > 0
            assert resp.usage.total_tokens == (
                resp.usage.input_tokens + resp.usage.output_tokens)
            assert resp.usage.estimated is True
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert resp.usage.input_tokens == \
                server.estimate_tokens(prompt)

    asyncio.run(run())


def test_responses_usage_stream_estimado(gateway_env):
    gateway_env.chat_script.append(_text_events("Stream Responses."))
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await client.responses.create(
                model="muse",
                input="Diga algo em stream",
                stream=True,
            )
            completed = None
            async for ev in stream:
                if ev.type == "response.completed":
                    completed = ev.response
            assert completed is not None
            assert completed.usage is not None
            assert completed.usage.input_tokens > 0
            assert completed.usage.output_tokens > 0
            assert completed.usage.total_tokens == (
                completed.usage.input_tokens
                + completed.usage.output_tokens)
            assert completed.usage.estimated is True

    asyncio.run(run())


# ---------- estabilidade: rescate JSON com calls + teto do buffer ----

class _FakeRequest:
    async def is_disconnected(self):
        return False


def _run_finalize_calls(monkeypatch, is_stream):
    async def fake_chat_events(request, client, prompt, **kwargs):
        yield ("event", {"type": "event",
                         "event": "delta.text_append",
                         "payload": {"text": "vou consultar o preco"}})
        yield ("event", {"type": "event", "event": "client.invoke",
                         "payload": {
                             "invoke_id": "inv-json-rescue-1",
                             "command_id": "LOOKUP_PRICE",
                             "params_json": '{"sku": "ABC-123"}'}})
    monkeypatch.setattr(server, "chat_events", fake_chat_events)
    entry = types.SimpleNamespace(
        pending_invoke_ids=set(),
        client=types.SimpleNamespace(_gen=1))
    out: dict = {}
    emitted = []

    async def resolve_invoke(owner, event):
        assert owner is entry
        commands = {"lookup_price": "lookup_price"}
        return server._resolve_command(event["payload"]["command_id"], commands, commands)

    async def run():
        async for item in server._json_finalize(
                _FakeRequest(), object(), "sid",
                {"type": "json_object"}, {}, "key", entry, set(),
                "turn", "lixo", "lixo", False, is_stream, out,
                resolve_invoke=resolve_invoke):
            emitted.append(item)
    asyncio.run(run())
    return out, emitted


def test_rescue_json_com_calls_texto_e_usage_iguais_stream_e_nao(
        monkeypatch):
    out_stream, emitted = _run_finalize_calls(monkeypatch, True)
    out_plain, emitted_plain = _run_finalize_calls(monkeypatch, False)
    # preamble descartado nos dois modos: nada emitido no SSE e
    # result["text"] vazio igual ao nao-stream (calls_via_nudge)
    assert emitted == [] and emitted_plain == []
    assert out_stream["text"] == out_plain["text"] == ""
    assert out_stream["calls"] == out_plain["calls"]
    assert out_stream["calls"][0]["name"] == "lookup_price"
    assert out_stream["calls"][0]["arguments"] == {"sku": "ABC-123"}
    # consumption/usage conta o output real entregue: so as calls
    usage_stream = server._output_usage_estimate(
        out_stream["text"], out_stream["calls"])
    usage_plain = server._output_usage_estimate(
        out_plain["text"], out_plain["calls"])
    assert usage_stream == usage_plain > 0
    assert usage_stream == server._output_usage_estimate(
        "", out_stream["calls"])


def test_json_buffer_append_para_no_teto():
    cap = server._JSON_BUFFER_MAX_CHARS
    assert cap == server._JSON_EXTRACT_MAX_CHARS + 4096
    buf, overflow = server._json_buffer_append("", "x" * (cap + 50000))
    assert overflow is True and len(buf) == cap
    buf2, overflow2 = server._json_buffer_append(buf, "y" * 1000)
    assert overflow2 is True and buf2 == buf  # nao cresce mais
    buf3, overflow3 = server._json_buffer_append("abc", "def")
    assert (buf3, overflow3) == ("abcdef", False)


def test_json_stream_payload_acima_do_teto_unsatisfied(gateway_env):
    cap = server._JSON_BUFFER_MAX_CHARS
    gateway_env.chat_script.append(_text_events("x" * (cap + 50000)))
    _, client = _make_openai()
    before = dict(server._RESCUE)

    async def run():
        async with client:
            stream = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "json"}],
                response_format={"type": "json_object"},
                stream=True,
                stream_options={"include_usage": True},
            )
            parts = []
            usage = None
            async for chunk in stream:
                if chunk.usage is not None:
                    usage = chunk.usage
                for choice in chunk.choices:
                    if choice.delta and choice.delta.content:
                        parts.append(choice.delta.content)
            entregue = "".join(parts)
            # buffer entregue nao passa do teto, sem turno de rescate
            assert len(entregue) <= cap
            assert len(gateway_env.recorded_chats) == 1
            assert usage is not None
            assert usage.completion_tokens == \
                server.estimate_tokens(entregue)

    asyncio.run(run())
    assert server._RESCUE["json_unsatisfied"] == \
        before["json_unsatisfied"] + 1
    assert server._RESCUE["json_rescue"] == before["json_rescue"]
