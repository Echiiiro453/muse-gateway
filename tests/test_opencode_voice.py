import asyncio
import base64
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from muse import opencode_voice as voice
from test_native_voice import calls
from test_realtime_asgi import AUTH, client

POST = "/v1/opencode/realtime/client_secrets"
WS = "ws://127.0.0.1:18081/v1/opencode/realtime?model=muse-voice"
BODY = {"session": {"model": "muse-voice"}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(voice, "_pending", {})


def mint(client):
    r = client.post(POST, headers=AUTH, json=BODY)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert 0 < r.json()["expires_at"] - time.time() <= 60
    return r.json()["value"]


def bearer(token):
    return {"Authorization": "Bearer " + token}


def reject(client, token, url=WS, **headers):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(url, headers={**bearer(token), **headers}):
            pytest.fail("accepted")
    assert exc.value.code == 1008


def test_local(client, calls, monkeypatch):
    assert client.post(POST, json=BODY).status_code in (401, 403)
    assert client.post(POST, headers=AUTH, json={}).status_code == 400
    assert client.post(POST, headers={**AUTH, "origin": "null"}, json=BODY).status_code == 403
    token = mint(client)
    reject(client, "synthetic")
    reject(client, token, origin="null")
    reject(client, token, WS+"&extra=1")
    client.peer = "192.0.2.5"
    reject(client, token)
    client.peer = "127.0.0.1"
    monkeypatch.setattr(voice, "time", type("Clock", (), {"monotonic": lambda: float("inf")}))
    reject(client, token)
    assert not calls


@pytest.mark.parametrize("protocol", [True, False])
def test_session_and_audio(client, calls, monkeypatch, protocol):
    token = mint(client)
    kwargs = (dict(subprotocols=["realtime", "openai-insecure-api-key."+token])
              if protocol else dict(headers=bearer(token)))
    frame = b"\x00\x10"*960

    async def echo(path, incoming, outgoing):
        await outgoing.put(None)
        calls.append(await incoming.get())
        await outgoing.put(frame)
        await asyncio.Future()

    monkeypatch.setattr(voice.native_voice, "_transport", echo)
    with client.websocket_connect(WS, **kwargs) as ws:
        assert ws.receive_json()["type"] == "session.created"
        ws.send_json({"type": "session.update", "session": {"instructions": "private"}})
        assert ws.receive_json()["type"] == "session.updated"
        for part in (frame[:480], frame[480:]):
            ws.send_json({"type": "input_audio_buffer.append", "audio": base64.b64encode(part).decode()})
        for kind in ("input_audio_buffer.speech_started", "input_audio_buffer.speech_stopped",
                     "response.created", "response.output_item.added", "response.content_part.added",
                     "response.output_audio.delta"):
            event = ws.receive_json()
            assert event["type"] == kind
        assert base64.b64decode(event["delta"]) == frame
        ws.send_json({"type": "response.cancel"})
        assert ws.receive_json()["type"] == "response.output_audio.done"
        assert ws.receive_json()["type"] == "response.output_item.done"
        assert ws.receive_json()["response"]["status"] == "cancelled"
        ws.send_json({"type": "input_audio_buffer.append", "audio": "!"})
        assert ws.receive_json()["error"]["code"] == "voice_unavailable"
        assert ws.receive()["code"] == 1011
    reject(client, token)
    assert calls == [frame]
