"""Testes de contrato (wire protocol) com os SDKs REAIS OpenAI e Anthropic.

Executa ``openai.AsyncOpenAI`` e ``anthropic.AsyncAnthropic`` contra o app
FastAPI real (``server.app`` — GatewayGuard, roteadores, geradores SSE) com
apenas o ``MuseClient`` mockado (sem rede para a Meta). Valida o protocolo
da perspectiva do cliente — o que os testes unitarios nao cobrem.

Ambientes sem os SDKs (CI enxuto): ``importorskip`` pula graciosamente.

Nota: este venv usa ``httpx2`` (linha 2.x usada por openai>=3/anthropic>=2);
o pacote ``httpx`` classico nao esta instalado. Fallback mantido por seguranca.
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
from server import ConnPool  # noqa: E402

# host TEM que estar no ALLOWED_HOSTS do GatewayGuard (DNS rebinding);
# "testserver" (default do ASGITransport) tomaria 403.
TEST_API_KEY = "k-sdk-contract-test-987654321"
TEST_PORT = 18081
TEST_BASE = "http://127.0.0.1"

# >=400 chars: nao dispara o nudge de continuacao (gatilho: len < 250, ou
# len < 400 com regex de preambulo) na rodada pos tool_result.
FINAL_ANSWER = (
    "O produto ABC-123 custa R$ 49,90 e esta disponivel em estoque para "
    "entrega imediata. O frete para capitais sai gratis acima de R$ 99,00 "
    "e o prazo medio e de tres dias uteis. O pagamento pode ser feito via "
    "Pix com 5% de desconto ou cartao em ate 12x sem juros. Aceitamos "
    "devolucao em ate 30 dias conforme a politica da loja, com etiqueta "
    "de devolucao pre-paga enviada por e-mail assim que a solicitacao e "
    "aprovada. Precisa de mais alguma informacao sobre garantia, nota "
    "fiscal ou troca direta? O catalogo completo com fotos e ficha "
    "tecnica tambem esta disponivel no site oficial da loja online."
)


def _import_httpx():
    """httpx2 (usado por openai>=3 / anthropic>=2) com fallback pra httpx."""
    try:
        import httpx2 as hx  # type: ignore[import-not-found]
        return hx
    except ImportError:
        return pytest.importorskip("httpx", reason="httpx/httpx2 nao instalado")


class ScriptedMuseClient:
    """Stub de MuseClient: reproduz eventos programados, zero rede.

    Tem TODOS os atributos que server.py toca: _closed/_gen (continuacao),
    _reg_lock/_reg_gen/_reg_commands/_last_reg_args (registro de tools),
    ws (adocao da standby via _ws_alive).
    """

    chat_script: deque = deque()
    continue_script: deque = deque()
    recorded_chats: list = []
    recorded_continues: list = []
    recorded_registrations: list = []
    _sid_seq = 0

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self._vm_id = vm_id or "vm-contract-test"
        self._closed = False
        self._gen = 1
        self._reg_lock = asyncio.Lock()
        self._reg_gen = None
        self._reg_commands = None
        self._last_reg_args = None
        # ws "vivo" pro _ws_alive (adocao da standby no pool)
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
        return f"sid-contract-{ScriptedMuseClient._sid_seq}"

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
        events = (
            list(ScriptedMuseClient.chat_script.popleft())
            if ScriptedMuseClient.chat_script
            else [
                {"type": "event", "event": "delta.text_append",
                 "payload": {"text": "ok"}},
                {"type": "event", "event": "delta.message_done",
                 "payload": {"status": "completed"}},
            ]
        )
        for ev in events:
            yield ev

    async def continue_turn(self, session_id: str, invoke_results: list,
                            pre_text: str = ""):
        ScriptedMuseClient.recorded_continues.append(
            {"session_id": session_id,
             "invoke_results": list(invoke_results),
             "pre_text": pre_text})
        events = (
            list(ScriptedMuseClient.continue_script.popleft())
            if ScriptedMuseClient.continue_script
            else [
                {"type": "event", "event": "delta.text_append",
                 "payload": {"text": "resultado"}},
                {"type": "event", "event": "delta.message_done",
                 "payload": {"status": "completed"}},
            ]
        )
        for ev in events:
            yield ev


def _text_events(*chunks: str) -> list[dict]:
    evs = [{"type": "event", "event": "delta.text_append",
            "payload": {"text": c}} for c in chunks]
    evs.append({"type": "event", "event": "delta.message_done",
                "payload": {"status": "completed"}})
    return evs


def _invoke_events(invoke_id: str, command_id: str, params: dict,
                   pre_text: str = "") -> list[dict]:
    evs: list[dict] = []
    if pre_text:
        evs.append({"type": "event", "event": "delta.text_append",
                    "payload": {"text": pre_text}})
    evs.append({
        "type": "event", "event": "client.invoke",
        "payload": {"invoke_id": invoke_id, "command_id": command_id,
                    "params_json": json.dumps(params, ensure_ascii=False)},
    })
    return evs


@pytest.fixture()
def gateway_env(monkeypatch, tmp_path):
    """state isolado + ConnPool com ScriptedMuseClient (MUSE_PREWARM=0)."""
    ScriptedMuseClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setattr(server, "MuseClient", ScriptedMuseClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")

    # IMPORTANTE: mutar IN PLACE (clear/update) — app.add_middleware(
    # GatewayGuard, state=state) guardou a REFERENCIA deste objeto;
    # rebindar server.state deixaria o guard olhando pro dict antigo.
    saved_state = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": TEST_API_KEY,
        "port": TEST_PORT,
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


_QUESTION_SCHEMA = {
    "type": "object", "required": ["questions"],
    "properties": {
        "questions": {"type": "array", "items": {
            "type": "object", "properties": {
                "question": {"type": "string"},
                "options": {"type": "array", "items": {"type": "object"}},
                "multiSelect": {"type": "boolean"},
            }}},
        "metadata": {"type": "object"},
    },
}


@pytest.mark.parametrize("api", ["anthropic", "anthropic-sse", "chat", "responses",
                                 "chat-sse", "responses-sse"])
def test_question_array_roundtrip(gateway_env, api):
    name = "AskUserQuestion" if api.startswith("anthropic") else "question"
    args = {"questions": [
        {"question": "Cor?", "options": [{"label": "Azul"}, {"label": "Verde"}],
         "multiSelect": False},
        {"question": "Itens?", "options": [{"label": "Preço"}, {"label": "Prazo"}],
         "multiSelect": True},
    ]}
    gateway_env.chat_script.append(_invoke_events("inv-list", name.lower(), args))
    messages = [{"role": "user", "content": "Pergunte a cor e os itens."}]

    async def run():
        if api.startswith("anthropic"):
            gateway_env.continue_script.append(_text_events("Resposta recebida."))
            async with _make_anthropic()[1] as client:
                opts = dict(model="muse", max_tokens=256, tools=[
                    {"name": name, "input_schema": _QUESTION_SCHEMA}])
                if api == "anthropic-sse":
                    async with client.messages.stream(messages=messages, **opts) as stream:
                        reply = await stream.get_final_message()
                else:
                    reply = await client.messages.create(messages=messages, **opts)
                block, = [b for b in reply.content if b.type == "tool_use"]
                assert (block.name, block.id, block.input) == (name, "inv-list", args)
                messages.extend([
                    {"role": "assistant", "content": reply.content},
                    {"role": "user", "content": [{"type": "tool_result",
                     "tool_use_id": block.id, "content": "Azul, Prazo"}]},
                ])
                final = await client.messages.create(messages=messages, **opts)
                assert final.content[0].text == "Resposta recebida."
                assert gateway_env.recorded_continues[0]["invoke_results"] == [
                    ("inv-list", "Azul, Prazo")]
        else:
            fn = {"name": name, "parameters": _QUESTION_SCHEMA}
            async with _make_openai()[1] as client:
                if api == "chat-sse":
                    stream = await client.chat.completions.create(
                        model="muse", messages=messages, stream=True,
                        tools=[{"type": "function", "function": fn}])
                    calls = [tc async for chunk in stream for choice in chunk.choices
                             for tc in choice.delta.tool_calls or []]
                    assert [tc.id for tc in calls if tc.id] == ["inv-list"]
                    assert [tc.function.name for tc in calls if tc.function.name] == [name]
                    assert json.loads("".join(tc.function.arguments or "" for tc in calls)) == args
                    return
                if api == "responses-sse":
                    stream = await client.responses.create(
                        model="muse", input=messages, stream=True, store=False,
                        tools=[{"type": "function", **fn}])
                    events = [event async for event in stream]
                    done, = [ev for ev in events if ev.type == "response.completed"]
                    call, = [o for o in done.response.output if o.type == "function_call"]
                    assert call.name == name
                    assert json.loads(call.arguments) == args
                    assert json.loads("".join(ev.delta for ev in events
                        if ev.type == "response.function_call_arguments.delta")) == args
                    return
                if api == "chat":
                    reply = await client.chat.completions.create(
                        model="muse", messages=messages, tools=[{"type": "function", "function": fn}])
                    call, = reply.choices[0].message.tool_calls
                    assert call.id == "inv-list"
                    function = call.function
                else:
                    reply = await client.responses.create(
                        model="muse", input=messages, store=False, tools=[{"type": "function", **fn}])
                    function, = [o for o in reply.output if o.type == "function_call"]
                assert function.name == name
                assert json.loads(function.arguments) == args

    asyncio.run(run())
    cmd = gateway_env.recorded_registrations[0]["wanted"][name]
    assert cmd["required"]["questions"]["type"] == 6
    assert cmd["optional"]["metadata"]["type"] == 5


@pytest.mark.parametrize("bad", [{"0": {}}, [{"options": {"0": {}}}], "[]", None])
def test_invalid_question_arrays_never_pending(gateway_env, bad):
    gateway_env.chat_script.append(_invoke_events("bad", "question", {"questions": bad}))

    async def run():
        async with _make_openai()[1] as client:
            result = await client.chat.completions.create(
                model="muse", messages=[{"role": "user", "content": "Pergunte a cor."}],
                tools=[{"type": "function", "function": {
                    "name": "question", "parameters": _QUESTION_SCHEMA}}])
            message = result.choices[0].message
            assert not message.tool_calls
            assert "invalid_command_params" in message.content
            assert not server.state["pending_invokes"]
            assert len(gateway_env.recorded_chats) == 1

    asyncio.run(run())


def _make_openai(api_key: str = TEST_API_KEY):
    openai = pytest.importorskip("openai", reason="openai SDK nao instalado")
    hx = _import_httpx()
    http_client = hx.AsyncClient(
        transport=hx.ASGITransport(app=server.app))
    client = openai.AsyncOpenAI(
        api_key=api_key,
        base_url=f"{TEST_BASE}/v1",
        http_client=http_client,
        max_retries=0,
    )
    return openai, client


def _make_anthropic(api_key: str = TEST_API_KEY):
    anthropic = pytest.importorskip(
        "anthropic", reason="anthropic SDK nao instalado")
    hx = _import_httpx()
    http_client = hx.AsyncClient(
        transport=hx.ASGITransport(app=server.app))
    client = anthropic.AsyncAnthropic(
        api_key=api_key,
        base_url=TEST_BASE,
        http_client=http_client,
        max_retries=0,
    )
    return anthropic, client


# ======================================================================
# OpenAI SDK
# ======================================================================


def test_documented_tool_example(gateway_env, monkeypatch, capsys):
    """Run the published example through the SDK and ASGI without a network."""
    import runpy
    from fastapi.testclient import TestClient
    openai = pytest.importorskip("openai")
    sdk = openai.OpenAI

    def local_sdk(**kwargs):
        return sdk(http_client=TestClient(server.app), **kwargs)

    monkeypatch.setattr(openai, "OpenAI", local_sdk)
    monkeypatch.setenv("MUSE_API_KEY", TEST_API_KEY)
    gateway_env.chat_script.append(_invoke_events("example", "lookup_price", {"sku": "ABC-123"}))
    gateway_env.continue_script.append(_text_events("The demo price is USD 12.50."))
    script = Path(__file__).resolve().parents[1] / "docs/exemplos/tool_call.py"
    runpy.run_path(str(script), run_name="__main__")
    assert len(gateway_env.recorded_chats) == 1
    assert len(gateway_env.recorded_continues) == 1
    assert gateway_env.recorded_continues[0]["invoke_results"] == [("example", "USD 12.50")]
    assert "The demo price is USD 12.50." in capsys.readouterr().out


def test_openai_models_list(gateway_env):
    _, client = _make_openai()

    async def run():
        async with client:
            page = await client.models.list()
            ids = [m.id for m in page.data]
            assert "muse" in ids

    asyncio.run(run())


def test_openai_chat_non_streaming(gateway_env):
    gateway_env.chat_script.append(_text_events("Ola, ", "mundo!"))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Diga ola"}],
            )
            assert resp.model == "muse"
            assert resp.object == "chat.completion"
            assert len(resp.choices) == 1
            choice = resp.choices[0]
            assert choice.finish_reason == "stop"
            assert choice.message.role == "assistant"
            assert choice.message.content == "Ola, mundo!"
            assert resp.usage is not None
            assert resp.usage.completion_tokens > 0
            # o prompt chegou aplanado no client mockado
            chat = gateway_env.recorded_chats[0]
            assert "Diga ola" in chat["prompt"]

    asyncio.run(run())


def test_openai_chat_streaming(gateway_env):
    gateway_env.chat_script.append(_text_events("Parte 1 ", "Parte 2", "!"))
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Stream de teste"}],
                stream=True,
            )
            pieces: list[str] = []
            finish_reasons: list[str] = []
            roles: list[str] = []
            async for chunk in stream:
                assert chunk.model == "muse"
                if chunk.choices:
                    c = chunk.choices[0]
                    if c.delta.role:
                        roles.append(c.delta.role)
                    if c.delta.content:
                        pieces.append(c.delta.content)
                    if c.finish_reason:
                        finish_reasons.append(c.finish_reason)
            assert "".join(pieces) == "Parte 1 Parte 2!"
            assert roles == ["assistant"]
            assert finish_reasons == ["stop"]

    asyncio.run(run())


def test_openai_tool_calls(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-oa-1",
        command_id="get_weather",
        params={"city": "Belem", "unit": "celsius"},
    ))
    _, client = _make_openai()
    tools = [{
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Consulta o clima de uma cidade",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["city"],
            },
        },
    }]

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "Qual o clima em Belem?"}],
                tools=tools,
            )
            choice = resp.choices[0]
            assert choice.finish_reason == "tool_calls"
            assert choice.message.tool_calls is not None
            assert len(choice.message.tool_calls) == 1
            tc = choice.message.tool_calls[0]
            assert tc.id == "inv-oa-1"
            assert tc.type == "function"
            assert tc.function.name == "get_weather"
            assert json.loads(tc.function.arguments) == {
                "city": "Belem", "unit": "celsius"}
            # a tool foi registrada como device_command na conexao
            assert len(gateway_env.recorded_registrations) == 1

    asyncio.run(run())


def test_openai_attachment_then_tool_result_continues_clean(
        gateway_env, monkeypatch):
    # CONTINUE-TURN-78: turno 1 com anexo + invoke; turno 2 so tool result
    # textual => continuacao NATIVA (invoke-result), sem rodada nova:
    # zero chat novo, zero chamada do resolver de anexos, nenhum anexo
    # reenviado.
    import base64 as b64
    pdf_b64 = b64.b64encode(b"%PDF-1.4 contrato").decode()

    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-oa-anx-1",
        command_id="resumir",
        params={"arquivo": "a.pdf"},
    ))
    gateway_env.continue_script.append(_text_events(FINAL_ANSWER))

    calls = {"resolve": 0}
    real_resolve = server._resolve_attachment_items_with_status

    async def counting_resolve(items):
        calls["resolve"] += 1
        return await real_resolve(items)

    monkeypatch.setattr(server, "_resolve_attachment_items_with_status",
                        counting_resolve)

    _, client = _make_openai()
    tools = [{
        "type": "function",
        "function": {
            "name": "resumir",
            "description": "Resume o anexo",
            "parameters": {"type": "object", "properties": {}},
        },
    }]
    user_content = [
        {"type": "input_file", "filename": "a.pdf",
         "file_data": f"data:application/pdf;base64,{pdf_b64}"},
        {"type": "input_text", "text": "resuma o anexo"},
    ]

    async def run():
        async with client:
            turn1 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[{"role": "user", "content": user_content}],
            )
            choice1 = turn1.choices[0]
            assert choice1.finish_reason == "tool_calls"
            assert choice1.message.tool_calls is not None
            assert len(choice1.message.tool_calls) == 1
            tc = choice1.message.tool_calls[0]
            assert tc.id == "inv-oa-anx-1"
            assert tc.type == "function"
            assert tc.function.name == "resumir"
            assert json.loads(tc.function.arguments) == {"arquivo": "a.pdf"}

            assert calls["resolve"] == 1
            assert len(gateway_env.recorded_chats) == 1
            items1 = gateway_env.recorded_chats[0]["items"]
            assert items1 and items1[0]["mime_type"] == "application/pdf"

            turn2 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[
                    {"role": "user", "content": user_content},
                    {
                        "role": "assistant",
                        "tool_calls": [{
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "resumo feito",
                    },
                ],
            )
            choice2 = turn2.choices[0]
            assert choice2.finish_reason == "stop"
            # conteudo do turno 2 = texto do continue_script (nao so
            # finish_reason; preco nao prova nada, ja esta no script)
            assert choice2.message.content == FINAL_ANSWER
            assert "etiqueta de devolucao pre-paga" in \
                choice2.message.content

    asyncio.run(run())
    assert calls["resolve"] == 1
    assert len(gateway_env.recorded_chats) == 1
    cont = gateway_env.recorded_continues
    assert len(cont) == 1
    assert cont[0]["invoke_results"] == [("inv-oa-anx-1", "resumo feito")]
    assert pdf_b64 not in str(cont[0])


def test_openai_text_turn_after_continuation_skips_old_attachment(
        gateway_env, monkeypatch):
    # TEST-01 item 3: apos turno 1 (anexo + invoke) e turno 2 (tool result
    # via continue_turn), um turno 3 apenas textual na MESMA conversa abre
    # rodada nova (chat) mas NAO resolve nem reenvia o anexo antigo.
    import base64 as b64
    pdf_b64 = b64.b64encode(b"%PDF-1.4 contrato").decode()

    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-oa-anx-t3-1",
        command_id="resumir",
        params={"arquivo": "a.pdf"},
    ))
    gateway_env.continue_script.append(_text_events(FINAL_ANSWER))
    gateway_env.chat_script.append(_text_events(FINAL_ANSWER))

    resolve_calls: list[list] = []
    real_resolve = server._resolve_attachment_items_with_status

    async def tracking_resolve(items):
        resolve_calls.append(list(items or []))
        return await real_resolve(items)

    monkeypatch.setattr(server, "_resolve_attachment_items_with_status",
                        tracking_resolve)

    _, client = _make_openai()
    tools = [{
        "type": "function",
        "function": {
            "name": "resumir",
            "description": "Resume o anexo",
            "parameters": {"type": "object", "properties": {}},
        },
    }]
    user_content = [
        {"type": "input_file", "filename": "a.pdf",
         "file_data": f"data:application/pdf;base64,{pdf_b64}"},
        {"type": "input_text", "text": "resuma o anexo"},
    ]

    async def run():
        async with client:
            turn1 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[{"role": "user", "content": user_content}],
            )
            tc = turn1.choices[0].message.tool_calls[0]
            assert tc.id == "inv-oa-anx-t3-1"

            turn2 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[
                    {"role": "user", "content": user_content},
                    {
                        "role": "assistant",
                        "tool_calls": [{
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "resumo feito",
                    },
                ],
            )
            assert turn2.choices[0].finish_reason == "stop"
            assert turn2.choices[0].message.content == FINAL_ANSWER

            turn3 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[
                    {"role": "user", "content": user_content},
                    {
                        "role": "assistant",
                        "tool_calls": [{
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "resumo feito",
                    },
                    {"role": "assistant", "content": FINAL_ANSWER},
                    {"role": "user", "content": "agora explique o prazo"},
                ],
            )
            assert turn3.choices[0].finish_reason == "stop"
            assert turn3.choices[0].message.content == FINAL_ANSWER

    asyncio.run(run())
    # build_prompt sempre chama _resolve_attachment_items_with_status, mas no
    # turno 3 recebe [] (short-circuit imediato, sem trabalho/rede).
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 2
    nonempty_resolves = [c for c in resolve_calls if c]
    assert len(nonempty_resolves) == 1
    assert resolve_calls[-1] == []
    chat3 = gateway_env.recorded_chats[1]
    assert chat3["items"] == []
    assert pdf_b64 not in str(chat3)
    assert "Delivered natively" not in chat3["prompt"]
    assert "agora explique o prazo" in chat3["prompt"]


def test_openai_new_attachment_after_tool_result_opens_new_round(
        gateway_env, monkeypatch):
    # TEST-01 item 4: nova fala user com NOVO input_file apos tool result
    # abre rodada nova (nao continue_turn), resolve o anexo novo e envia
    # o novo mime/base64 + historico ao backend sem reenviar o anexo antigo.
    import base64 as b64
    pdf1_b64 = b64.b64encode(b"%PDF-1.4 contrato").decode()
    pdf2_b64 = b64.b64encode(b"%PDF-1.4 contrato-v2").decode()

    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-oa-anx-v2-1",
        command_id="resumir",
        params={"arquivo": "a.pdf"},
    ))
    gateway_env.chat_script.append(_text_events(FINAL_ANSWER))

    calls = {"resolve": 0}
    real_resolve = server._resolve_attachment_items_with_status

    async def counting_resolve(items):
        calls["resolve"] += 1
        return await real_resolve(items)

    monkeypatch.setattr(server, "_resolve_attachment_items_with_status",
                        counting_resolve)

    _, client = _make_openai()
    tools = [{
        "type": "function",
        "function": {
            "name": "resumir",
            "description": "Resume o anexo",
            "parameters": {"type": "object", "properties": {}},
        },
    }]
    user_content_v1 = [
        {"type": "input_file", "filename": "a.pdf",
         "file_data": f"data:application/pdf;base64,{pdf1_b64}"},
        {"type": "input_text", "text": "resuma o anexo"},
    ]
    user_content_v2 = [
        {"type": "input_file", "filename": "b.pdf",
         "file_data": f"data:application/pdf;base64,{pdf2_b64}"},
        {"type": "input_text", "text": "compare com a v2"},
    ]

    async def run():
        async with client:
            turn1 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[{"role": "user", "content": user_content_v1}],
            )
            tc = turn1.choices[0].message.tool_calls[0]
            assert tc.id == "inv-oa-anx-v2-1"
            assert calls["resolve"] == 1
            assert len(gateway_env.recorded_chats) == 1

            turn2 = await client.chat.completions.create(
                model="muse",
                tools=tools,
                messages=[
                    {"role": "user", "content": user_content_v1},
                    {
                        "role": "assistant",
                        "tool_calls": [{
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": "resumo feito",
                    },
                    {"role": "user", "content": user_content_v2},
                ],
            )
            assert turn2.choices[0].finish_reason == "stop"
            assert turn2.choices[0].message.content == FINAL_ANSWER

    asyncio.run(run())
    assert calls["resolve"] == 2
    assert len(gateway_env.recorded_continues) == 0
    assert len(gateway_env.recorded_chats) == 2
    chat2 = gateway_env.recorded_chats[1]
    items2 = chat2["items"]
    assert len(items2) == 1
    assert items2[0]["mime_type"] == "application/pdf"
    assert items2[0]["filename"] == "b.pdf"
    assert items2[0]["data_base64"] == pdf2_b64
    assert pdf1_b64 not in str(items2)
    assert pdf1_b64 not in str(chat2)
    assert "Delivered natively: b.pdf (file)." in chat2["prompt"]
    assert "compare com a v2" in chat2["prompt"]


@pytest.mark.parametrize("stream", [False, True])
def test_large_response_image_keeps_previous_id(gateway_env, stream):
    import base64
    import struct
    import zlib
    from muse import responses_bridge

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))

    size = 900
    image = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
             + chunk(b"IDAT", zlib.compress(b"\0" * (size * (1 + 3*size)), 0)) + chunk(b"IEND", b""))
    assert len(image) > 2 * 1024 * 1024
    data = base64.b64encode(image).decode()
    gateway_env.chat_script.extend([_text_events("ok"), _text_events("continued")])

    async def scenario():
        async with _make_openai()[1] as client:
            response = await client.responses.create(model="muse", stream=stream, input=[
                {"role": "user", "content": [{"type": "input_text", "text": "inspect"},
                 {"type": "input_image", "image_url": "data:image/png;base64," + data}]}])
            if stream:
                response, = [e.response async for e in response if e.type == "response.completed"]
            stored = responses_bridge._lookup_response(response.id)
            assert stored and "previous image" in str(stored) and data[:128] not in str(stored)
            after = await client.responses.create(model="muse", previous_response_id=response.id,
                                                  input="continue")
            assert after.output_text == "continued"
    asyncio.run(scenario())


@pytest.mark.parametrize("stream", [False, True])
def test_refused_store_marks_history_unavailable(gateway_env, stream, monkeypatch):
    from muse import responses_bridge
    monkeypatch.setattr(responses_bridge._get_store(), "put", lambda *args: False)
    gateway_env.chat_script.append(_text_events("ok"))

    async def scenario():
        async with _make_openai()[1] as client:
            response = await client.responses.create(model="muse", stream=stream, input="hello")
            if stream:
                response, = [e.response async for e in response if e.type == "response.completed"]
            assert response.output_text == "ok"
            assert response.gateway_history_available is False
    asyncio.run(scenario())


def test_openai_responses_tool_call_round_trip(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-resp-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    gateway_env.continue_script.append(_text_events(FINAL_ANSWER))

    _, client = _make_openai()
    tools = [{
        "type": "function",
        "name": "lookup_price",
        "description": "Consulta preco por SKU",
        "parameters": {
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
        },
    }]

    async def run():
        async with client:
            r1 = await client.responses.create(
                model="muse",
                tools=tools,
                input="Quanto custa ABC-123?",
            )
            fn_calls = [o for o in r1.output if o.type == "function_call"]
            assert len(fn_calls) == 1
            fc = fn_calls[0]
            assert fc.call_id == "inv-resp-1"
            assert fc.name == "lookup_price"
            assert json.loads(fc.arguments) == {"sku": "ABC-123"}

            r2 = await client.responses.create(
                model="muse",
                tools=tools,
                previous_response_id=r1.id,
                input=[{
                    "type": "function_call_output",
                    "call_id": fc.call_id,
                    "output": "R$ 49,90 (em estoque)",
                }],
            )
            assert r2.status == "completed"
            # texto especifico do continue_script — "R$ 49,90" sozinho
            # seria coincidencia (ja esta no FINAL_ANSWER e no output)
            assert r2.output_text == FINAL_ANSWER
            assert "etiqueta de devolucao pre-paga" in r2.output_text
            cont = gateway_env.recorded_continues
            assert len(cont) == 1
            assert cont[0]["invoke_results"] == [
                ("inv-resp-1", "R$ 49,90 (em estoque)")]
            assert cont[0]["session_id"].startswith("sid-contract-")

    asyncio.run(run())


# ======================================================================
# OpenAI Responses: opcoes de tools (built-in, tool_choice, parallel)
# ======================================================================

def _responses_function_tool(name: str) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": f"Ferramenta {name}",
        "parameters": {
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
        },
    }


@pytest.mark.parametrize("tool_type", [
    "web_search",
    "web_search_preview",
    "file_search",
    "code_interpreter",
    "computer_use_preview",
    "image_generation",
])
def test_responses_builtin_tool_rejeitada_400(gateway_env, tool_type):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Use a ferramenta",
                    tools=[{"type": tool_type}],
                )
            assert exc_info.value.status_code == 400
            message = str(exc_info.value)
            assert "unsupported tool type" in message
            assert "function and custom" in message
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


@pytest.mark.parametrize("tool", [
    {"type": "function", "name": "quebrada",
     "parameters": {"type": "object",
                    "properties": {"sku": "string"}}},
    {"type": "function", "name": "quebrada",
     "parameters": {"type": "object",
                    "properties": {"sku": {"type": "string"}},
                    "required": ["ausente"]}},
    {"type": "function",
     "parameters": {"type": "object", "properties": {}}},
])
def test_responses_schema_invalido_rejeitado_400(gateway_env, tool):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Use a ferramenta",
                    tools=[tool],
                )
            assert exc_info.value.status_code == 400
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_responses_tool_choice_required_sem_tools_400(gateway_env):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Chame uma ferramenta",
                    tool_choice="required",
                )
            assert exc_info.value.status_code == 400
            assert "tool_choice=required" in str(exc_info.value)
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_responses_tool_choice_forcado_inexistente_400(gateway_env):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Chame a ferramenta",
                    tools=[_responses_function_tool("lookup_price")],
                    tool_choice={"type": "function", "name": "ausente"},
                )
            assert exc_info.value.status_code == 400
            assert "not declared" in str(exc_info.value)
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_responses_tool_choice_forcado_filtra_registro(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-forced-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Quanto custa ABC-123?",
                tools=[_responses_function_tool("lookup_price"),
                       _responses_function_tool("other_tool")],
                tool_choice={"type": "function",
                             "name": "lookup_price"},
            )
            calls = [o for o in resp.output if o.type == "function_call"]
            assert [c.name for c in calls] == ["lookup_price"]
            registrations = gateway_env.recorded_registrations
            assert len(registrations) == 1
            assert sorted(registrations[0]["wanted"]) == ["lookup_price"]

    asyncio.run(run())


def test_responses_allowed_tools_filtra_registro(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-allowed-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Quanto custa ABC-123?",
                tools=[_responses_function_tool("lookup_price"),
                       _responses_function_tool("other_tool")],
                tool_choice={
                    "type": "allowed_tools",
                    "mode": "required",
                    "tools": [{"type": "function",
                               "name": "lookup_price"}],
                },
            )
            calls = [o for o in resp.output if o.type == "function_call"]
            assert [c.name for c in calls] == ["lookup_price"]
            registrations = gateway_env.recorded_registrations
            assert sorted(registrations[0]["wanted"]) == ["lookup_price"]

    asyncio.run(run())


def test_responses_custom_forcado_continua_suportado(gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-custom-1",
        command_id="apply_patch",
        params={"input": "*** Begin Patch"},
    ))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Aplique o patch",
                tools=[
                    {"type": "custom", "name": "apply_patch",
                     "description": "Aplica patch"},
                    _responses_function_tool("lookup_price"),
                ],
                tool_choice={"type": "custom", "name": "apply_patch"},
            )
            calls = [o for o in resp.output
                     if o.type == "custom_tool_call"]
            assert len(calls) == 1
            assert calls[0].name == "apply_patch"
            registrations = gateway_env.recorded_registrations
            assert sorted(registrations[0]["wanted"]) == ["apply_patch"]

    asyncio.run(run())


def test_responses_required_sem_chamada_marca_unsatisfied(
        gateway_env, capsys):
    # o fluxo required-sem-chamada incrementa _RESCUE global
    # ("tc_sem_chamada"); snapshot/restore para nao vazar (G11)
    saved_rescue = dict(server._RESCUE)
    # turno inicial + 2 nudges do motor, todos so texto (confabulacao)
    for _ in range(3):
        gateway_env.chat_script.append(
            _text_events("O preco e R$ 49,90."))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Quanto custa ABC-123?",
                tools=[_responses_function_tool("lookup_price")],
                tool_choice="required",
            )
            assert [o for o in resp.output
                    if o.type == "function_call"] == []
            assert resp.metadata["gateway_tool_choice"] == "unsatisfied"

    try:
        asyncio.run(run())
    finally:
        server._RESCUE.clear()
        server._RESCUE.update(saved_rescue)
    assert "gateway_tool_choice=unsatisfied" in capsys.readouterr().out


def test_responses_tool_choice_none_remove_registro_e_rejeita_invoke(
        gateway_env):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-none-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Responda sem ferramenta",
                    tools=[_responses_function_tool("lookup_price")],
                    tool_choice="none",
                )
            assert exc_info.value.status_code == 400
            assert "tool_choice=none" in str(exc_info.value)
            assert gateway_env.recorded_registrations == []
            assert server.state["pending_invokes"] == {}

    asyncio.run(run())


def _two_invoke_events():
    return (
        _invoke_events("inv-parallel-1", "lookup_price",
                       {"sku": "ABC-123"})
        + _invoke_events("inv-parallel-2", "lookup_price",
                         {"sku": "XYZ-789"}))


def test_responses_parallel_false_multiplos_invokes_400(gateway_env):
    gateway_env.chat_script.append(_two_invoke_events())
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Consulte os dois precos",
                    tools=[_responses_function_tool("lookup_price")],
                    parallel_tool_calls=False,
                )
            assert exc_info.value.status_code == 400
            assert "parallel_tool_calls=false" in str(exc_info.value)
            assert server.state["pending_invokes"] == {}

    asyncio.run(run())


def test_responses_parallel_false_stream_vira_failed(gateway_env):
    gateway_env.chat_script.append(_two_invoke_events())
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await client.responses.create(
                model="muse",
                input="Consulte os dois precos",
                tools=[_responses_function_tool("lookup_price")],
                parallel_tool_calls=False,
                stream=True,
            )
            events = [ev async for ev in stream]
            failed = [ev for ev in events if ev.type == "response.failed"]
            assert len(failed) == 1
            assert "parallel_tool_calls=false" in \
                failed[0].response.error.message
            delivered_calls = [
                ev for ev in events
                if ev.type == "response.output_item.done"
                and ev.item.type == "function_call"]
            assert delivered_calls == []
            assert server.state["pending_invokes"] == {}

    asyncio.run(run())


def test_responses_parallel_true_multiplos_invokes_noop(gateway_env):
    gateway_env.chat_script.append(_two_invoke_events())
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Consulte os dois precos",
                tools=[_responses_function_tool("lookup_price")],
                parallel_tool_calls=True,
            )
            calls = [o for o in resp.output if o.type == "function_call"]
            assert [c.call_id for c in calls] == [
                "inv-parallel-1", "inv-parallel-2"]

    asyncio.run(run())


def test_responses_max_tool_calls_violado_400(gateway_env):
    gateway_env.chat_script.append(_two_invoke_events())
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.BadRequestError) as exc_info:
                await client.responses.create(
                    model="muse",
                    input="Consulte os dois precos",
                    tools=[_responses_function_tool("lookup_price")],
                    max_tool_calls=1,
                )
            assert exc_info.value.status_code == 400
            assert "max_tool_calls=1" in str(exc_info.value)
            assert server.state["pending_invokes"] == {}

    asyncio.run(run())


def test_responses_strict_e_include_avisam_sem_quebrar(
        gateway_env, capsys):
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-strict-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    _, client = _make_openai()
    tool = _responses_function_tool("lookup_price")
    tool["strict"] = True

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse",
                input="Quanto custa ABC-123?",
                tools=[tool],
                include=["reasoning.encrypted_content"],
            )
            calls = [o for o in resp.output if o.type == "function_call"]
            assert len(calls) == 1

    asyncio.run(run())
    out = capsys.readouterr().out
    assert "strict=true" in out
    assert "include ignorado" in out


# ======================================================================
# Anthropic SDK
# ======================================================================


def test_anthropic_messages_non_streaming(gateway_env):
    gateway_env.chat_script.append(_text_events("Resposta ", "Anthropic."))
    _, client = _make_anthropic()

    async def run():
        async with client:
            msg = await client.messages.create(
                model="muse",
                max_tokens=256,
                messages=[{"role": "user", "content": "Oi Anthropic"}],
            )
            assert msg.role == "assistant"
            assert msg.model == "muse"
            assert msg.stop_reason == "end_turn"
            assert len(msg.content) == 1
            assert msg.content[0].type == "text"
            assert msg.content[0].text == "Resposta Anthropic."

    asyncio.run(run())


def test_anthropic_messages_streaming(gateway_env):
    gateway_env.chat_script.append(_text_events("Alpha ", "Beta ", "Gamma"))
    _, client = _make_anthropic()

    async def run():
        async with client:
            event_types: list[str] = []
            deltas: list[str] = []
            stream = await client.messages.create(
                model="muse",
                max_tokens=256,
                messages=[{"role": "user", "content": "Stream Anthropic"}],
                stream=True,
            )
            async for ev in stream:
                event_types.append(ev.type)
                if ev.type == "content_block_delta" \
                        and ev.delta.type == "text_delta":
                    deltas.append(ev.delta.text)
            assert "".join(deltas) == "Alpha Beta Gamma"
            assert event_types[0] == "message_start"
            assert "content_block_delta" in event_types
            assert event_types[-1] == "message_stop"

    asyncio.run(run())


def test_anthropic_tool_use_round_trip(gateway_env):
    # Turno 1: Muse pede execucao da tool via client.invoke.
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-anth-1",
        command_id="lookup_price",
        params={"sku": "ABC-123"},
    ))
    # Turno 2: continuacao pos tool_result (texto longo => sem nudge).
    gateway_env.continue_script.append(_text_events(FINAL_ANSWER))

    _, client = _make_anthropic()
    tools = [{
        "name": "lookup_price",
        "description": "Consulta preco por SKU",
        "input_schema": {
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
        },
    }]

    async def run():
        async with client:
            turn1 = await client.messages.create(
                model="muse",
                max_tokens=256,
                tools=tools,
                messages=[{"role": "user", "content": "Quanto custa ABC-123?"}],
            )
            assert turn1.stop_reason == "tool_use"
            tool_blocks = [b for b in turn1.content if b.type == "tool_use"]
            assert len(tool_blocks) == 1
            tb = tool_blocks[0]
            assert tb.id == "inv-anth-1"
            assert tb.name == "lookup_price"
            assert tb.input == {"sku": "ABC-123"}

            turn2 = await client.messages.create(
                model="muse",
                max_tokens=256,
                tools=tools,
                messages=[
                    {"role": "user", "content": "Quanto custa ABC-123?"},
                    {
                        "role": "assistant",
                        "content": [{
                            "type": "tool_use",
                            "id": tb.id,
                            "name": tb.name,
                            "input": tb.input,
                        }],
                    },
                    {
                        "role": "user",
                        "content": [{
                            "type": "tool_result",
                            "tool_use_id": tb.id,
                            "content": "R$ 49,90 (em estoque)",
                        }],
                    },
                ],
            )
            assert turn2.stop_reason == "end_turn"
            assert turn2.role == "assistant"
            text_blocks = [b for b in turn2.content if b.type == "text"]
            assert len(text_blocks) == 1
            assert text_blocks[0].text == FINAL_ANSWER
            assert "etiqueta de devolucao pre-paga" in text_blocks[0].text
            # a continuacao levou o result pra MESMA conexao/sessao
            cont = gateway_env.recorded_continues
            assert len(cont) == 1
            assert cont[0]["invoke_results"] == [
                ("inv-anth-1", "R$ 49,90 (em estoque)")]
            assert cont[0]["session_id"].startswith("sid-contract-")

    asyncio.run(run())


def test_anthropic_attachment_then_tool_result_continues_clean(
        gateway_env, monkeypatch):
    # CONTINUE-TURN-78: turno 1 com anexo + invoke; turno 2 só tool_result
    # textual => continuação NATIVA (invoke-result), sem rodada nova:
    # zero chat novo, zero chamada do resolver de anexos, nenhum anexo
    # reenviado (o protocolo de continuação não tem canal de anexo).
    import base64 as b64
    pdf_b64 = b64.b64encode(b"%PDF-1.4 contrato").decode()

    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-anx-1",
        command_id="resumir",
        params={"arquivo": "a.pdf"},
    ))
    gateway_env.continue_script.append(_text_events(FINAL_ANSWER))

    calls = {"resolve": 0}
    real_resolve = server._resolve_attachment_items_with_status

    async def counting_resolve(items):
        calls["resolve"] += 1
        return await real_resolve(items)
    monkeypatch.setattr(server, "_resolve_attachment_items_with_status",
                        counting_resolve)

    _, client = _make_anthropic()
    tools = [{
        "name": "resumir",
        "description": "Resume o anexo",
        "input_schema": {"type": "object", "properties": {}},
    }]

    async def run():
        async with client:
            turn1 = await client.messages.create(
                model="muse",
                max_tokens=256,
                tools=tools,
                messages=[{"role": "user", "content": [
                    {"type": "document", "title": "a.pdf",
                     "source": {"type": "base64",
                                "media_type": "application/pdf",
                                "data": pdf_b64}},
                    {"type": "text", "text": "resuma o anexo"},
                ]}])
            assert turn1.stop_reason == "tool_use"
            tb = next(b for b in turn1.content if b.type == "tool_use")

            # turno novo resolveu o anexo de fato (1 chamada ao resolver)
            assert calls["resolve"] == 1
            assert len(gateway_env.recorded_chats) == 1
            items1 = gateway_env.recorded_chats[0]["items"]
            assert items1 and items1[0]["mime_type"] == "application/pdf"

            turn2 = await client.messages.create(
                model="muse",
                max_tokens=256,
                tools=tools,
                messages=[
                    {"role": "user", "content": [
                        {"type": "document", "title": "a.pdf",
                         "source": {"type": "base64",
                                    "media_type": "application/pdf",
                                    "data": pdf_b64}},
                        {"type": "text", "text": "resuma o anexo"}]},
                    {"role": "assistant", "content": [
                        {"type": "tool_use", "id": tb.id, "name": tb.name,
                         "input": tb.input}]},
                    {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": tb.id,
                         "content": "resumo feito"}]},
                ])
            assert turn2.stop_reason == "end_turn"

    asyncio.run(run())
    # continuação nativa: resolve NÃO rodou de novo no turno 2, chat
    # continua em 1, e o continue levou só o result textual
    assert calls["resolve"] == 1
    assert len(gateway_env.recorded_chats) == 1
    cont = gateway_env.recorded_continues
    assert len(cont) == 1
    assert cont[0]["invoke_results"] == [("inv-anx-1", "resumo feito")]
    assert pdf_b64 not in str(cont[0])


def test_anthropic_count_tokens(gateway_env):
    _, client = _make_anthropic()

    async def run():
        async with client:
            res = await client.messages.count_tokens(
                model="muse",
                system="Voce e um assistente conciso.",
                messages=[{
                    "role": "user",
                    "content": "Conte quantos tokens esta frase consome.",
                }],
            )
            assert res.input_tokens > 0

    asyncio.run(run())


# ======================================================================
# Erros (auth 401 nos dois SDKs + rota desconhecida)
# ======================================================================


def test_openai_wrong_api_key_raises_auth_error(gateway_env):
    openai, client = _make_openai(api_key="chave-errada")

    async def run():
        async with client:
            with pytest.raises(openai.AuthenticationError) as exc_info:
                await client.chat.completions.create(
                    model="muse",
                    messages=[{"role": "user", "content": "ping"}],
                )
            assert exc_info.value.status_code == 401

    asyncio.run(run())


def test_anthropic_wrong_api_key_raises_auth_error(gateway_env):
    anthropic, client = _make_anthropic(api_key="chave-errada")

    async def run():
        async with client:
            with pytest.raises(anthropic.AuthenticationError) as exc_info:
                await client.messages.create(
                    model="muse",
                    max_tokens=64,
                    messages=[{"role": "user", "content": "ping"}],
                )
            assert exc_info.value.status_code == 401

    asyncio.run(run())


def test_openai_sdk_429_rate_limit_error(gateway_env, monkeypatch):
    # P08: saturacao responde 429 no shape por protocolo — o SDK REAL
    # reconhece como RateLimitError (nao APIError generico) e expoe o
    # status; retry-after/shape bruto ja cobertos em test_rate_limit.
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "1")
    monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", "1")
    gateway_env.chat_script.append(_text_events("ok"))
    openai, client = _make_openai()

    async def run():
        async with client:
            r1 = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "ping"}])
            assert r1.choices[0].message.content == "ok"
            with pytest.raises(openai.RateLimitError) as exc_info:
                await client.chat.completions.create(
                    model="muse",
                    messages=[{"role": "user", "content": "ping"}])
            assert exc_info.value.status_code == 429

    asyncio.run(run())


def test_anthropic_sdk_429_rate_limit_error(gateway_env, monkeypatch):
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "1")
    monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", "1")
    gateway_env.chat_script.append(_text_events("ok"))
    anthropic, client = _make_anthropic()

    async def run():
        async with client:
            m1 = await client.messages.create(
                model="muse", max_tokens=64,
                messages=[{"role": "user", "content": "ping"}])
            assert m1.content[0].text == "ok"
            with pytest.raises(anthropic.RateLimitError) as exc_info:
                await client.messages.create(
                    model="muse", max_tokens=64,
                    messages=[{"role": "user", "content": "ping"}])
            assert exc_info.value.status_code == 429

    asyncio.run(run())


def test_unknown_route_returns_404(gateway_env):
    hx = _import_httpx()

    async def run():
        async with hx.AsyncClient(
            transport=hx.ASGITransport(app=server.app),
            base_url=TEST_BASE,
            headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        ) as http:
            resp = await http.get("/v1/rota-inexistente")
            assert resp.status_code == 404

    asyncio.run(run())


def test_fs_upload_not_exposed(gateway_env):
    # FS-UPLOAD-78: o gateway não expõe /fs/upload nem storage local —
    # anexos vão inline (file_data/file_url) na própria mensagem. Crava
    # a ausência da rota pra contrato explícito (404 mesmo autenticado).
    hx = _import_httpx()

    async def run():
        async with hx.AsyncClient(
            transport=hx.ASGITransport(app=server.app),
            base_url=TEST_BASE,
            headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        ) as http:
            resp = await http.post(
                "/fs/upload",
                files={"file": ("x.txt", b"ola", "text/plain")})
            assert resp.status_code == 404

    asyncio.run(run())


def test_empty_messages_rejected_openai(gateway_env):
    # adversarial 14/12: messages:[] ia pro Muse e voltava 200 com texto
    # aleatorio — nao-spec (OpenAI exige messages nao vazio)
    hx = _import_httpx()

    async def run():
        async with hx.AsyncClient(
            transport=hx.ASGITransport(app=server.app),
            base_url=TEST_BASE,
            headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        ) as http:
            resp = await http.post(
                "/v1/chat/completions",
                json={"model": "muse", "messages": [], "max_tokens": 10})
            assert resp.status_code == 400
            assert "messages" in resp.json()["error"]["message"]
            # nada chegou ao Muse
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_empty_messages_rejected_anthropic(gateway_env):
    hx = _import_httpx()

    async def run():
        async with hx.AsyncClient(
            transport=hx.ASGITransport(app=server.app),
            base_url=TEST_BASE,
            headers={"x-api-key": TEST_API_KEY,
                     "anthropic-version": "2023-06-01"},
        ) as http:
            resp = await http.post(
                "/v1/messages",
                json={"model": "muse", "max_tokens": 10, "messages": []})
            assert resp.status_code == 400
            assert "messages" in resp.json()["error"]["message"]
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


# ======================================================================
# response_format (JSON mode / structured outputs)
# ======================================================================

_JSON_SCHEMA = {
    "type": "object",
    "properties": {"nome": {"type": "string"},
                   "preco": {"type": "number"}},
    "required": ["nome", "preco"],
    "additionalProperties": False,
}


def _chat_json(client, response_format, stream=False):
    return client.chat.completions.create(
        model="muse",
        messages=[{"role": "user", "content": "produto ABC em JSON"}],
        response_format=response_format,
        stream=stream,
    )


def test_json_object_limpo_parseia_e_injeta_instrucao(gateway_env):
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await _chat_json(client, {"type": "json_object"})
            choice = resp.choices[0]
            assert choice.finish_reason == "stop"
            assert json.loads(choice.message.content) == {
                "nome": "ABC", "preco": 49.9}
            # instrucao de formato entrou no prompt efetivo (usage)
            assert "SOMENTE com JSON valido" in \
                gateway_env.recorded_chats[0]["prompt"]
            assert len(gateway_env.recorded_chats) == 1

    asyncio.run(run())


def test_json_object_texto_cercado_extraido(gateway_env):
    gateway_env.chat_script.append(_text_events(
        'Claro!\n```json\n{"nome": "ABC", "preco": 49.9}\n```\npronto'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await _chat_json(client, {"type": "json_object"})
            assert json.loads(resp.choices[0].message.content) == {
                "nome": "ABC", "preco": 49.9}
            assert len(gateway_env.recorded_chats) == 1  # sem rescate

    asyncio.run(run())


def test_json_object_lixo_rescate_emite_json(gateway_env):
    gateway_env.chat_script.append(_text_events("desculpe, sem JSON"))
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()
    before = dict(server._RESCUE)

    async def run():
        async with client:
            resp = await _chat_json(client, {"type": "json_object"})
            assert resp.choices[0].finish_reason == "stop"
            assert json.loads(resp.choices[0].message.content) == {
                "nome": "ABC", "preco": 49.9}
            # rescate = turno extra na mesma sessao pedindo reemissao
            assert len(gateway_env.recorded_chats) == 2
            assert "Reemita" in gateway_env.recorded_chats[1]["prompt"]
            assert server._RESCUE["json_rescue"] == \
                before["json_rescue"] + 1
            assert server._RESCUE["json_unsatisfied"] == \
                before["json_unsatisfied"]

    asyncio.run(run())


def test_json_object_lixo_sempre_unsatisfied_finish_stop(gateway_env):
    gateway_env.chat_script.append(_text_events("lixo original"))
    gateway_env.chat_script.append(_text_events("mais lixo"))
    _, client = _make_openai()
    before = dict(server._RESCUE)

    async def run():
        async with client:
            resp = await _chat_json(client, {"type": "json_object"})
            choice = resp.choices[0]
            assert choice.finish_reason == "stop"
            # entrega como veio; JSON nunca e fabricado
            assert choice.message.content == "lixo original"
            # marcador unsatisfied no objeto (SDK real parseia)
            assert resp.metadata == {"gateway_json_unsatisfied": True}
            assert server._RESCUE["json_rescue"] == \
                before["json_rescue"] + 1
            assert server._RESCUE["json_unsatisfied"] == \
                before["json_unsatisfied"] + 1

    asyncio.run(run())


def test_json_schema_required_satisfeito(gateway_env):
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await _chat_json(client, {
                "type": "json_schema",
                "json_schema": {"name": "produto", "strict": True,
                                "schema": _JSON_SCHEMA}})
            assert json.loads(resp.choices[0].message.content) == {
                "nome": "ABC", "preco": 49.9}
            # schema compacto entrou na instrucao do prompt efetivo
            assert '"required":["nome","preco"]' in \
                gateway_env.recorded_chats[0]["prompt"]
            assert len(gateway_env.recorded_chats) == 1

    asyncio.run(run())


def test_json_schema_required_violado_unsatisfied(gateway_env):
    gateway_env.chat_script.append(_text_events('{"nome": "ABC"}'))
    gateway_env.chat_script.append(_text_events('{"nome": "ABC"}'))
    _, client = _make_openai()
    before = dict(server._RESCUE)

    async def run():
        async with client:
            resp = await _chat_json(client, {
                "type": "json_schema",
                "json_schema": {"name": "produto", "strict": True,
                                "schema": _JSON_SCHEMA}})
            choice = resp.choices[0]
            assert choice.finish_reason == "stop"
            assert choice.message.content == '{"nome": "ABC"}'
            assert len(gateway_env.recorded_chats) == 2  # 1 rescate
            assert server._RESCUE["json_unsatisfied"] == \
                before["json_unsatisfied"] + 1

    asyncio.run(run())


def test_json_object_stream_cercado_delta_unico(gateway_env):
    # texto cercado em varios chunks: stream bufferizado entrega UM
    # unico delta com o JSON validado (nada do lixo/cerca vaza)
    gateway_env.chat_script.append(_text_events(
        'Claro!\n```json\n{"nome": ', '"ABC", "preco": 49.9}\n```\npronto'))
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await _chat_json(
                client, {"type": "json_object"}, stream=True)
            pieces, finishes = [], []
            async for chunk in stream:
                if chunk.choices:
                    c = chunk.choices[0]
                    if c.delta.content:
                        pieces.append(c.delta.content)
                    if c.finish_reason:
                        finishes.append(c.finish_reason)
            assert pieces == ['{"nome": "ABC", "preco": 49.9}']
            assert json.loads(pieces[0]) == {
                "nome": "ABC", "preco": 49.9}
            assert finishes == ["stop"]
            assert len(gateway_env.recorded_chats) == 1

    asyncio.run(run())


@pytest.mark.parametrize("response_format", [
    {"type": "bogus"},
    {"type": "json_schema", "json_schema": {"name": "produto"}},
])
def test_response_format_invalido_400_antes_do_backend(
        gateway_env, response_format):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.APIStatusError) as exc:
                await _chat_json(client, response_format)
            assert exc.value.status_code == 400
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_responses_text_format_json_object(gateway_env):
    gateway_env.chat_script.append(_text_events(
        'segue: ```json\n{"nome": "ABC", "preco": 49.9}\n```'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse", input="produto ABC em JSON",
                text={"format": {"type": "json_object"}})
            assert json.loads(resp.output_text) == {
                "nome": "ABC", "preco": 49.9}
            assert "SOMENTE com JSON valido" in \
                gateway_env.recorded_chats[0]["prompt"]

    asyncio.run(run())


def test_responses_text_format_json_schema_achatado(gateway_env):
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse", input="produto ABC em JSON",
                text={"format": {"type": "json_schema",
                                 "name": "produto", "strict": True,
                                 "schema": _JSON_SCHEMA}})
            assert json.loads(resp.output_text) == {
                "nome": "ABC", "preco": 49.9}
            assert len(gateway_env.recorded_chats) == 1

    asyncio.run(run())


def test_responses_text_format_invalido_400(gateway_env):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.APIStatusError) as exc:
                await client.responses.create(
                    model="muse", input="oi",
                    text={"format": {"type": "bogus"}})
            assert exc.value.status_code == 400
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


_JSON_TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Consulta o clima de uma cidade",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}]


def test_tools_json_object_modelo_chama_tool(gateway_env):
    # tools + json_object: tool call e legitima, JSON nao forca texto
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-json-1", command_id="get_weather",
        params={"city": "Belem"}, pre_text="consultando"))
    _, client = _make_openai()
    before = dict(server._RESCUE)

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user",
                           "content": "clima em Belem em JSON"}],
                tools=_JSON_TOOLS,
                response_format={"type": "json_object"})
            choice = resp.choices[0]
            assert choice.finish_reason == "tool_calls"
            assert choice.message.tool_calls[0].function.name == \
                "get_weather"
            assert len(gateway_env.recorded_chats) == 1  # sem rescate
            assert server._RESCUE["json_unsatisfied"] == \
                before["json_unsatisfied"]
            # instrucao condicional entrou (tool calls permitidas)
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert "tool calls" in prompt and "permitidas" in prompt

    asyncio.run(run())


def test_force_call_nao_injeta_instrucao_json(gateway_env):
    # o fluxo force_call incrementa o contador global _RESCUE
    # ("tc_sem_chamada"); snapshot/restore para nao vazar pro
    # test_qos (ordem CLI: sdk_contract pode rodar antes de qos)
    saved_rescue = dict(server._RESCUE)
    gateway_env.chat_script.append(_invoke_events(
        invoke_id="inv-json-2", command_id="get_weather",
        params={"city": "Belem"}))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "clima"}],
                tools=_JSON_TOOLS, tool_choice="required",
                response_format={"type": "json_object"})
            assert resp.choices[0].finish_reason == "tool_calls"
            prompt = gateway_env.recorded_chats[0]["prompt"]
            assert "SOMENTE com JSON valido" not in prompt

    try:
        asyncio.run(run())
    finally:
        server._RESCUE.clear()
        server._RESCUE.update(saved_rescue)


def test_json_stream_include_usage(gateway_env):
    gateway_env.chat_script.append(_text_events(
        'lixo ', '{"nome": "ABC", "preco": 49.9}', ' fim'))
    _, client = _make_openai()

    async def run():
        async with client:
            stream = await client.chat.completions.create(
                model="muse",
                messages=[{"role": "user", "content": "produto"}],
                response_format={"type": "json_object"},
                stream=True, stream_options={"include_usage": True})
            pieces, usage = [], None
            async for chunk in stream:
                if chunk.usage is not None:
                    usage = chunk.usage
                if chunk.choices and chunk.choices[0].delta.content:
                    pieces.append(chunk.choices[0].delta.content)
            assert pieces == ['{"nome": "ABC", "preco": 49.9}']
            assert usage is not None and usage.prompt_tokens > 0
            # output = texto final validado, nao lixo + JSON
            assert usage.completion_tokens == server.estimate_tokens(
                '{"nome": "ABC", "preco": 49.9}')

    asyncio.run(run())


def test_json_object_array_vai_pro_rescate(gateway_env):
    gateway_env.chat_script.append(_text_events('[{"nome": "ABC"}]'))
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await _chat_json(client, {"type": "json_object"})
            assert json.loads(resp.choices[0].message.content) == {
                "nome": "ABC", "preco": 49.9}
            assert len(gateway_env.recorded_chats) == 2  # rescate

    asyncio.run(run())


def test_json_schema_hostil_grande_400(gateway_env):
    openai, client = _make_openai()
    big = {"type": "object", "properties": {
        f"campo_{i}": {"type": "string", "description": "x" * 200}
        for i in range(300)}}

    async def run():
        async with client:
            with pytest.raises(openai.APIStatusError) as exc:
                await _chat_json(client, {
                    "type": "json_schema",
                    "json_schema": {"name": "big", "schema": big}})
            assert exc.value.status_code == 400
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_json_schema_ref_400(gateway_env):
    openai, client = _make_openai()

    async def run():
        async with client:
            with pytest.raises(openai.APIStatusError) as exc:
                await _chat_json(client, {
                    "type": "json_schema",
                    "json_schema": {"name": "x", "schema": {
                        "type": "object",
                        "properties": {"a": {"$ref": "#/$defs/a"}}}}})
            assert exc.value.status_code == 400
            assert "$ref" in str(exc.value)
            assert gateway_env.recorded_chats == []

    asyncio.run(run())


def test_responses_text_verbosity_preservada(gateway_env):
    gateway_env.chat_script.append(
        _text_events('{"nome": "ABC", "preco": 49.9}'))
    _, client = _make_openai()

    async def run():
        async with client:
            resp = await client.responses.create(
                model="muse", input="produto ABC em JSON",
                text={"format": {"type": "json_object"},
                      "verbosity": "low"})
            assert json.loads(resp.output_text) == {
                "nome": "ABC", "preco": 49.9}
            assert resp.text.verbosity == "low"
            assert resp.text.format.type == "json_object"

    asyncio.run(run())

