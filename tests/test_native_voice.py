import asyncio
from types import SimpleNamespace
import pytest
from starlette.websockets import WebSocketDisconnect

import server
from muse import native_voice as nv
from test_realtime_asgi import client, AUTH

URL = "ws://127.0.0.1:18081/v1/realtime/native"


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setenv("MUSE_NATIVE_VOICE", "1")

    async def transport(path, incoming, outgoing):
        assert path == "fake.txt"
        seen.append("start")
        await outgoing.put(None)
        try:
            while True:
                seen.append(await incoming.get())
                await outgoing.put(bytes(2048))
        finally:
            seen.append("closed")

    monkeypatch.setattr(nv, "_transport", transport)
    return seen


def test_audio(client, calls):
    with client.websocket_connect(URL, headers=AUTH) as ws:
        ws.send_json(nv.START)
        assert ws.receive_json() == {"type": "ready", "encoding": "PCM_24KHZ", "unfiltered": True}
        for b in (1, 2):
            ws.send_bytes(bytes([b])*1920)
            assert ws.receive_bytes() == bytes(2048)
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(URL, headers=AUTH):
            pytest.fail("second call")
        ws.send_json({"type": "cancel"})
        assert ws.receive_json() == {"type": "cancelled"}
        assert ws.receive()["code"] == 1000
    assert calls == ["start", bytes([1])*1920, bytes([2])*1920, "closed"]


@pytest.mark.parametrize("case", ["disabled", "auth", "origin", "remote", "rate", "query"])
def test_reject(client, calls, monkeypatch, case):
    headers = dict(AUTH)
    if case == "disabled":
        monkeypatch.delenv("MUSE_NATIVE_VOICE")
    if case == "auth":
        headers.clear()
    if case == "origin":
        headers["origin"] = "https://example.org"
    if case == "remote":
        client.peer = "192.0.2.1"
    if case == "rate":
        monkeypatch.setattr(server, "_rate_limit_check", lambda *_: 1)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(
            URL + ("?k=1" if case == "query" else ""), headers=headers):
        pytest.fail("unexpected acceptance")
    assert not calls


@pytest.mark.parametrize("start", [{}, {**nv.START, "unfiltered": 1},
                                    {**nv.START, "unfiltered": False},
                                    {**nv.START, "url": "https://example.org"}])
def test_consent(client, calls, start):
    with client.websocket_connect(URL, headers=AUTH) as ws:
        ws.send_json(start)
        assert ws.receive_json()["code"] == "invalid_input"
        assert ws.receive()["code"] == 1008
    assert not calls


@pytest.mark.parametrize("data", [b"", bytes(1919), bytes(1922), bytes(32000)])
def test_wrong_frame(client, calls, data):
    with client.websocket_connect(URL, headers=AUTH) as ws:
        ws.send_json(nv.START)
        assert ws.receive_json()["type"] == "ready"
        ws.send_bytes(data)
        assert ws.receive_json()["code"] == "invalid_input"
        assert ws.receive()["code"] == 1008
    assert calls == ["start", "closed"]


def test_error_hidden(client, calls, monkeypatch):
    async def fail(*_):
        raise RuntimeError("PRIVATE")
    monkeypatch.setattr(nv, "_transport", fail)
    with client.websocket_connect(URL, headers=AUTH) as ws:
        ws.send_json(nv.START)
        assert ws.receive_json() == {"type": "error", "code": "native_unavailable"}
        assert ws.receive()["code"] == 1011


def test_native_past_three_minutes(calls, monkeypatch):
    async def run():
        now = 0
        messages = asyncio.Queue()
        messages.put_nowait({"type": "websocket.receive",
                             "text": '{"type":"start","encoding":"PCM_24KHZ","unfiltered":true}'})
        events = []

        async def emit(event):
            nonlocal now
            events.append(event)
            if isinstance(event, bytes) and now >= 181:
                messages.put_nowait({"type": "websocket.receive", "text": '{"type":"cancel"}'})
            elif isinstance(event, bytes) or event["type"] == "ready":
                now += .04
                messages.put_nowait({"bytes": bytes(1920)})

        async def close(code):
            assert code == 1000

        class Clock:
            def get_running_loop(self):
                return SimpleNamespace(time=lambda: now)

            def __getattr__(self, name):
                return getattr(asyncio, name)

        monkeypatch.setattr(nv, "asyncio", Clock())
        socket = SimpleNamespace(accept=lambda: asyncio.sleep(0), receive=messages.get,
                                 send_bytes=emit, send_json=emit, close=close)
        await nv.serve(socket, "fake.txt", lambda: True)
        assert events[-1] == {"type": "cancelled"}
        assert len(calls) > 4502 and calls[-1] == "closed"

    asyncio.run(run())


@pytest.mark.parametrize("speaking", [True, False])
def test_microphone_simulated(speaking):
    import runpy
    from pathlib import Path
    talk = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/native_call.py"))["talk"]
    writes, sent = [], []
    data = (b"\x00\x10" if speaking else b"\0\0") * 960

    class Socket:
        def __init__(self):
            self.q = asyncio.Queue()

        async def send(self, frame):
            sent.append(frame)
            await self.q.put(bytes(2048) if isinstance(frame, bytes) else '{"type":"cancelled"}')

        async def __aiter__(self):
            while True:
                yield await self.q.get()

    mic = SimpleNamespace(read=lambda count: (data, False))
    asyncio.run(talk(Socket(), mic, SimpleNamespace(write=writes.append), 1))
    assert sent == [data] * 25 + ['{"type":"cancel"}']
    assert writes == ([] if speaking else [bytes(2048)] * 25)
