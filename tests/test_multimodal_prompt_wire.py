"""Wire multimodal do MuseClient.chat: corpo do POST /chat/stream.

Sintético e sem rede: equivalente ao _fake_client_chat de
test_pool_prewarm, mas o _send interceptado captura o corpo e aborta
com exceção própria não recuperável, antes de qualquer resposta.
"""

import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from muse.client import MuseClient  # noqa: E402


class _AbortWire(Exception):
    """Aborta o turno no _send: não é erro de transporte recuperável."""


def _fake_client_chat():
    c = MuseClient("dummy")
    c._subscribed = {"sid-a"}
    c.dedicated = True
    c._gen = 1
    c.send_calls = []

    async def noop(*args, **kwargs):
        pass

    async def fake_send(method, path, body=b"", timeout=30):
        c.send_calls.append((method, path, body))
        raise _AbortWire(path)

    c._connect_restored = noop
    c.subscribe = noop
    c._send = fake_send
    c._disconnect = noop
    c.connect = noop
    c._after_reconnect = noop
    c._cancel_chat = noop
    return c


def _capture_payload(message, items=None):
    async def go():
        c = _fake_client_chat()
        with pytest.raises(_AbortWire):
            async for _ev in c.chat("sid-a", message, items=items,
                                    _retries=0):
                pass
        assert len(c.send_calls) == 1
        method, path, body = c.send_calls[0]
        assert (method, path) == ("POST", "/chat/stream")
        return json.loads(body)

    return asyncio.run(go())


def test_retry_antes_do_envio_mantem_mesmo_corpo():
    async def go():
        client = _fake_client_chat()
        items = [{"type": "file", "filename": "original.mp4"}]
        bodies = []

        async def send(method, path, body):
            bodies.append(body)
            if len(bodies) == 1:
                items[0]["filename"] = "changed.mp4"
                raise websockets.ConnectionClosed(None, None)
            raise _AbortWire

        client._send = send
        with pytest.raises(_AbortWire):
            async for _ in client.chat("sid-a", "Edit", items=items):
                pass
        assert len(bodies) == 2 and bodies[0] == bodies[1]
        assert json.loads(bodies[1])["items"] == [
            {"type": "file", "filename": "original.mp4"}, {"type": "text", "text": "Edit"}]
    asyncio.run(go())


@pytest.mark.parametrize("item", [
    {"type": "image", "mime_type": "image/png",
     "data_base64": "iVBORw0KGgo=", "filename": "foto.png"},
    {"type": "file", "mime_type": "application/pdf",
     "data_base64": "JVBERi0xLjQ=", "filename": "doc.pdf"},
    {"type": "file", "mime_type": "video/mp4",
     "data_base64": "AAAAIGZ0eXBpc29t", "filename": "clipe.mp4"},
], ids=["imagem", "arquivo", "mp4"])
def test_com_item_texto_vira_item_final_sem_message_irmao(item):
    items = [item]
    antes = copy.deepcopy(items)
    payload = _capture_payload("descreva o anexo", items=items)
    assert "message" not in payload
    assert payload["items"] == antes + [
        {"type": "text", "text": "descreva o anexo"}]
    assert items == antes  # lista do chamador não é mutada


def test_com_varios_itens_ordem_preservada_e_texto_no_fim():
    items = [
        {"type": "image", "mime_type": "image/png",
         "data_base64": "iVBORw0KGgo=", "filename": "a.png"},
        {"type": "file", "mime_type": "video/mp4",
         "data_base64": "AAAAIGZ0eXBpc29t", "filename": "b.mp4"},
    ]
    antes = copy.deepcopy(items)
    payload = _capture_payload("compare os dois", items=items)
    assert "message" not in payload
    assert payload["items"][:-1] == antes
    assert payload["items"][-1] == {"type": "text", "text": "compare os dois"}
    assert items == antes


def test_com_item_e_texto_vazio_nao_acrescenta_item_text():
    items = [{"type": "file", "mime_type": "video/mp4",
              "data_base64": "AAAAIGZ0eXBpc29t", "filename": "clipe.mp4"}]
    payload = _capture_payload("", items=items)
    assert "message" not in payload
    assert payload["items"] == items


@pytest.mark.parametrize("items", [None, []], ids=["none", "vazia"])
def test_sem_items_preserva_message(items):
    payload = _capture_payload("só texto", items=items)
    assert payload["message"] == "só texto"
    assert "items" not in payload
