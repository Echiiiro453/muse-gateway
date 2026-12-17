"""Usage estimado: backend nao reporta tokens, gateway estima.

Heuristica documentada em server.estimate_tokens: ceil(chars/4) sobre
prompt efetivo + representacao registrada de tools/anexos na entrada,
e texto/calls emitidos na saida. Todo usage sai estimated=true.
"""

from __future__ import annotations

import asyncio
import sys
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
