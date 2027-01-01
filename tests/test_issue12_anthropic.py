"""Testes ASGI sinteticos da issue #12 (Anthropic /v1/messages).

Sem contas reais: pool/client sao os fakes de tests/test_round_media.py,
o registro de device_commands e um stub em memoria e a chave e sintetica.

Contrato esperado: se o cliente declara uma tool (ex.: ``Bash`` ou um nome
MCP) e o client.invoke chega com o mesmo nome em caixa diferente
(ex.: ``bash``), a resposta JSON/SSE deve devolver ``tool_use.name`` com o
nome EXATO declarado pelo cliente, e a pendencia em
``server.state["pending_invokes"]`` deve guardar esse nome canonico em
``tool_name`` (a continuacao/tool_result casa pelo invoke_id).
"""

import asyncio
import json
import types

import pytest

import test_round_media as harness
import server
from fastapi.testclient import TestClient

API_KEY = "synthetic-issue12"
INPUT = {"value": "synthetic"}

# (nome declarado pelo cliente, command_id do client.invoke)
CASES = [
    pytest.param("Bash", "Bash", id="bash-exato"),
    pytest.param("Bash", "bash", id="bash-declarado-title-invoke-lower"),
    pytest.param("Bash", "BASH", id="bash-declarado-title-invoke-upper"),
    pytest.param("bash", "Bash", id="bash-declarado-lower-invoke-title"),
    pytest.param(
        "mcp__GitHub__Get_Issue",
        "mcp__GitHub__Get_Issue",
        id="mcp-exato",
    ),
    pytest.param(
        "mcp__GitHub__Get_Issue",
        "MCP__github__get_issue",
        id="mcp-caixa-diferente",
    ),
    pytest.param(
        "mcp__github__get_issue",
        "MCP__GitHub__GET_ISSUE",
        id="mcp-declarado-lower-invoke-misto",
    ),
]


async def _register_stub(self, wanted, node_id=None, display_name=None):
    self.registered_commands = dict(wanted)
    self.registered_node_id = node_id
    return {}


@pytest.fixture
def anthropic_env(monkeypatch):
    monkeypatch.setattr(server, "TOOLS_LIST_ENABLED", True)
    monkeypatch.setattr(server, "_save_sessions", lambda: None)
    monkeypatch.setattr(server, "_RESCUE", server._RESCUE.copy())
    for key, value in {
        "api_key": API_KEY,
        "session": "auto",
        "sessions": {},
        "pending_invokes": {},
        "command_names": {"bash": "stale"},
        "conv_locks": {},
        "port": 18081,
    }.items():
        monkeypatch.setitem(server.state, key, value)
    return monkeypatch


def _install_fake(monkeypatch, invoked_name, invoke_id):
    event = {
        "type": "event",
        "event": "client.invoke",
        "payload": {
            "command_id": invoked_name,
            "invoke_id": invoke_id,
            "session_id": harness.SID,
            "params_json": json.dumps(INPUT),
        },
    }
    client = harness.FakeClient([[event, harness._done()]])
    client._reg_lock = asyncio.Lock()
    client._reg_gen = 0
    client._gen = 1
    client._reg_commands = {}
    client.registered_commands = {}
    client._register_device_commands_impl = types.MethodType(
        _register_stub, client
    )
    pool = harness.FakePool(client)
    pool._entry.slot = 0
    pool._entry.node_id = "fake-node-issue12"
    monkeypatch.setitem(server.state, "pool", pool)
    return client, pool._entry


def _post(declared_name, stream, choice=None):
    body = {
        "model": "muse",
        "stream": stream,
        "max_tokens": 200,
        "messages": [{"role": "user", "content": f"Use {declared_name}"}],
        "tools": [
            {
                "name": declared_name,
                "description": "ferramenta sintetica da issue #12",
                "input_schema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                },
            }
        ],
    }
    if choice:
        body["tool_choice"] = choice
    return TestClient(
        server.app, base_url="http://127.0.0.1:18081"
    ).post("/v1/messages", headers={"x-api-key": API_KEY}, json=body)


def _tool_use_blocks(response, stream):
    if not stream:
        payload = response.json()
        assert payload.get("stop_reason") == "tool_use", payload
        return [b for b in payload.get("content", [])
                if b.get("type") == "tool_use"]
    blocks = []
    fragments = []
    stop_reasons = []
    for line in response.text.splitlines():
        if not line.startswith("data: "):
            continue
        data = line[len("data: "):].strip()
        if not data or data == "[DONE]":
            continue
        event = json.loads(data)
        block = event.get("content_block") or {}
        if block.get("type") == "tool_use":
            blocks.append(block)
        delta = event.get("delta") or {}
        if delta.get("type") == "input_json_delta":
            fragments.append(delta["partial_json"])
        if delta.get("stop_reason"):
            stop_reasons.append(delta["stop_reason"])
    assert stop_reasons == ["tool_use"], response.text
    assert json.loads("".join(fragments)) == INPUT
    return blocks


@pytest.mark.parametrize("stream", [False, True], ids=["json", "sse"])
@pytest.mark.parametrize("declared,invoked", CASES)
def test_issue12_tool_use_devolve_nome_exato_e_pendencia_canonica(
    anthropic_env, declared, invoked, stream
):
    invoke_id = (
        f"inv-issue12-{'sse' if stream else 'json'}-"
        f"{declared}-{invoked}"
    )
    client, entry = _install_fake(anthropic_env, invoked, invoke_id)

    response = _post(declared, stream)

    assert response.status_code == 200, response.text
    assert set(client.registered_commands) == {declared}

    blocks = _tool_use_blocks(response, stream)
    assert len(blocks) == 1, blocks
    assert blocks[0]["id"] == invoke_id
    assert blocks[0]["name"] == declared  # nome exato, nao a caixa do invoke
    if not stream:
        assert blocks[0].get("input") == INPUT

    # Confirmacao da pendencia canonica: mesma chave (invoke_id) e
    # tool_name com o nome exato declarado, mesmo se o invoke veio em
    # outra caixa; a entrada dona tambem conhece o invoke pendente.
    pending = server.state["pending_invokes"]
    assert set(pending) == {invoke_id}
    assert pending[invoke_id]["invoke_id"] == invoke_id
    assert pending[invoke_id]["tool_name"] == declared
    assert invoke_id in entry.pending_invoke_ids


@pytest.mark.parametrize("stream", [False, True])
def test_forced_bash_preserves_case(anthropic_env, stream):
    _install_fake(anthropic_env, "bash", "forced")
    response = _post("Bash", stream, {"type": "tool", "name": "Bash"})
    assert response.status_code == 200
    assert [b["name"] for b in _tool_use_blocks(response, stream)] == ["Bash"]


@pytest.mark.parametrize("declared,choice", [("Read", None), ("Bash", {"type": "none"})])
def test_unavailable_bash_never_dispatched(anthropic_env, declared, choice):
    client, entry = _install_fake(anthropic_env, "bash", "denied")
    rejected = []

    async def reject(ident, payload):
        rejected.append((ident, bool(payload.get("error"))))

    client.invoke_result = reject
    response = _post(declared, False, choice)
    assert response.status_code == 200
    assert all(block["type"] != "tool_use" for block in response.json()["content"])
    assert rejected == [("denied", True)]
    assert not server.state["pending_invokes"] and not entry.pending_invoke_ids
