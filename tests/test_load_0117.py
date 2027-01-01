import asyncio
import json
from unittest.mock import Mock, AsyncMock

import pytest
import server
from muse.client import MuseClient, _ndjson_lines
from muse.transport import Response
from muse.turn_policy import requires_permission
from test_p0_continuidade import gateway_env, p0, route, run, t


@pytest.mark.parametrize("answer,kept", [
    ("12 lotes concluídos. Verificando conftest/fixtures antes de escrever a matriz sintética.",
     "12 lotes concluídos."),
    ("Suíte solicitada: 558 passed em 28,07s, exit 0. Gravando relatorio.md e conferindo em disco.",
     "Suíte solicitada: 558 passed em 28,07s, exit 0."),
    ("Writing the new matrix (offline fake provider) in tests/test_p2_matrix.py in copy 2.", ""),
    ("Resuming from the saved checkpoint: checking the gateway, creating the test in smaller parts, "
     "running pytest and writing the report.", ""),
])
def test_resumption(p0, route, answer, kept):
    text, calls = asyncio.run(run(p0, route, answer, 1, [t._invoke_p0([("write", "shell")])]))
    assert calls == [("write", "shell")]
    assert text.strip() == kept


@pytest.mark.parametrize("prompt", [
    "Retiro a minha autorização para editar.", "Cancelo a autorização anterior.",
    "Deixo de autorizar a execução.", "Permission is withdrawn.", "Authorization withdrawn.",
    "Execute após a confirmação.", "Run it after confirmation.",
])
def test_stop_survives_continue(prompt):
    msgs = [{"role":"user", "content":s} for s in ("Autorizo editar.", prompt, "continue")]
    assert requires_permission(server._last_user_text({"messages":msgs}, "openai"), "")


def test_split_invoke_and_repeated_delta():
    async def scenario():
        for command in ("read", "write"):
            raw = json.dumps({"type":"event", "event":"client.invoke",
                              "payload":{"invoke_id":"one","command_id":command}}).encode()+b"\n"
            for cut in (raw.index(b"invoke") + 2, raw.index(b"one") + 1):
                c = MuseClient("dummy")
                c.ws, c.transport = AsyncMock(), Mock()
                c.ws.recv.side_effect = [b"a", b"b", b"end"]
                c.transport.decrypt_frame.side_effect = [
                    Response("body_chunk", 1, body=raw[:cut]),
                    Response("body_chunk", 1, body=raw[cut:]), ValueError()]
                await c._reader_loop()
                assert len(c._orphan_invokes) == 1
                c._orphan_capture(1, raw.replace(command.encode(), b"other"))
                assert len(c._orphan_invokes) == 1
    asyncio.run(scenario())
    raw = b'{"event":"delta.text_append","payload":{"text":"ha"}}\n'
    for cut in range(len(raw)):
        tails = {}
        assert _ndjson_lines(tails, 1, raw[:cut]) == []
        assert len(_ndjson_lines(tails, 1, raw[cut:]+raw)) == 2
