import asyncio
import json
from unittest.mock import AsyncMock, Mock
import pytest
import server
from muse import bridge, responses_bridge as rb
from muse.client import MuseClient, MuseError, _ndjson_lines
from muse.transport import Response
from muse.turn_policy import detect_promise
from test_p0_continuidade import p0, gateway_env, route, run, t


@pytest.mark.parametrize("width", [1, 4096])
@pytest.mark.parametrize("answer", [
    "Escrevendo a matriz nova (provedor falso offline) em tests/test_p5_concorrencia_cancelamento.py na cópia 5.",
    "Retomando do ponto salvo: verificando gateway, criando o teste em partes menores, rodando pytest e gravando o relatório.",
    "Gravando o relatório final em `docs/a.md`.",
])
def test_pending_artifact(p0, route, answer, width):
    text, calls = asyncio.run(run(p0, route, answer, width, [t._invoke_p0([("write", "shell")])]))
    assert calls == [("write", "shell")]
    assert not text.strip()


@pytest.mark.parametrize("text", [
    "Retomando do ponto salvo: verificando gateway, encontrei uma falha.",
    "Escrevendo a matriz nova em tests/a.py, encontrei um erro.",
    "Escrevendo a matriz em tests/a.py se você aprovar.",
    "“Escrevendo a matriz nova em tests/a.py.”",
    "Escrevi a matriz em tests/a.py.",
])
def test_controls(text):
    assert not detect_promise(text)


@pytest.mark.parametrize("answer", [
    "Estou gravando o relatório.", "Agora gravando o relatório.",
    "Gravando os relatórios.", "Gravando o relatório detalhado.",
    "Gravando o relatório agora mesmo.", "Gravando o relatório em disco.",
    "Gravando o relatório com os resultados.", "Estou salvando o relatório final agora.",
    "Agora estou gravando o relatório.",
])
def test_preserve_diagnosis(p0, route, answer):
    finding = "O parser falha em UTF-8."
    text, calls = asyncio.run(run(p0, route, finding + " " + answer, 1,
                                  [t._invoke_p0([("write", "shell")])]))
    assert calls == [("write", "shell")]
    assert text.strip() == finding


@pytest.mark.parametrize("revocation", [
    "Revogo a autorização.", "Não autorizo executar.", "Não autorizo mais.",
    "I revoke authorization.", "Authorization revoked.", "Pare. Não continue.",
])
def test_revocation_blocks_actual_tool_calls(p0, route, revocation):
    from test_matriz_resiliencia import deliver
    body = t._request_p0(*route, revocation, ["shell"])
    p0.chat_script.append(t._invoke_p0([("blocked", "shell")]))
    _, calls, _ = asyncio.run(deliver(route, body))
    assert not calls
    for protocol in ("anthropic", "openai"):
        messages = [{"role": "user", "content": s} for s in ("Autorizo editar.", revocation, "ok")]
        assert server.requires_permission(server._last_user_text({"messages": messages}, protocol), "")


def test_replay_keeps_single_copy_and_rejects_empty_turn(monkeypatch):
    msg = {"role": "user", "content": [{"type": "input_image", "image_url": "data:image/png;base64,AAAA"}]}
    saved = rb.messages_for_store([msg], "ok", [])
    next_msg = {"role": "user", "content": "next"}
    assert rb._merge_history(saved, [msg, saved[1], next_msg], True) == [*saved, next_msg]
    call = {"id": "one", "name": "read", "arguments": {"q": "demo"}}
    saved = rb.messages_for_store([next_msg], "", [call])
    replay = json.loads(json.dumps(saved))
    replay[1]["tool_calls"][0]["function"]["arguments"] = '{"q":"demo"}'
    assert rb._merge_history(saved, replay + [next_msg], True) == [*saved, next_msg]
    replay[1]["tool_calls"][0]["function"]["arguments"] = '{"q":"other","q":"demo"}'
    assert rb._merge_history(saved, replay + [next_msg], True) == [*saved, *replay, next_msg]
    monkeypatch.setattr(rb, "_lookup_response", lambda _: saved)
    for extra in ({}, {"input": []}, {"instructions": "different"}):
        with pytest.raises(ValueError, match="nova mensagem"):
            rb.responses_request_to_openai({"previous_response_id": "resp_1", **extra})


def test_large_goal_survives_summary():
    history = [{"role": "user", "text": "GOAL-123 " + "a"*6000},
               {"role": "assistant", "text": "x"*6000},
               {"role": "tool", "text": "PROOF-456", "tool_call_id": "r"},
               {"role": "user", "text": "Summarize"}]
    text = bridge.flatten(history, summary=True, max_chars=3000)
    assert len(text) <= 3000 and "GOAL-123" in text and "PROOF-456" in text and "omitted" in text


def test_orphan_reader_recovers_and_routes_once():
    async def scenario():
        c = MuseClient("dummy")
        ws, transport = AsyncMock(), Mock()
        c.ws, c.transport = ws, transport
        ws.recv.side_effect = [b"1", b"2", b"3", b"4"]
        def frame(payload, stream):
            event = {"type": "event", "event": "client.invoke", "payload": payload}
            return Response("body_chunk", stream, body=(json.dumps(event)+"\n").encode())
        c._orphan_leftovers = {n: b"x" for n in range(64)}
        good = {"invoke_id": "good", "session_id": "a"}
        transport.decrypt_frame.side_effect = [
            frame(["bad"], 70), Response("body_chunk", 71, body=b'{"event":"client.invoke"'),
            frame(good, 72), ValueError()]
        await c._reader_loop()
        assert ws.recv.await_count == 4
        assert await c._drain_orphans("b") == []
        assert len(await c._drain_orphans("a")) == 1
        assert not c._invoke_mine(72, good, "a")
        assert not c._invoke_mine(72, {"invoke_id": ["bad"]}, "a")
    asyncio.run(scenario())


def test_complete_ndjson_line_limit_and_repeated_text():
    with pytest.raises(MuseError):
        _ndjson_lines({}, 1, b"x"*(16*1024**2 + 1) + b"\n")
    line = b'{"event":"delta.text_append","payload":{"text":"ha"}}\n'
    assert len(_ndjson_lines({}, 1, line * 2)) == 2


def test_summary_double_cancel_preserves_both_permits(gateway_env):
    async def scenario():
        pool = server.ConnPool("dummy", max_conns=2)
        entered, closing, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def close():
            closing.set()
            await release.wait()
        async def hold():
            async with pool.acquire("compact:x") as entry:
                entry.client.close = close
                entered.set()
                await asyncio.Event().wait()
        task = asyncio.create_task(hold())
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        await asyncio.wait_for(closing.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        async with pool.acquire("compact:y"):
            assert not pool._summary_reserve.locked()
            async with pool.acquire("compact:z"):
                assert pool._summary_reserve.locked()
        await pool.shutdown()
    asyncio.run(scenario())
