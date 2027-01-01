import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import server
from muse import realtime as rt

URL = "/v1/realtime"
AUTH = {"authorization": "Bearer synthetic"}
START = {"type": "start", "encoding": "PCM_16KHZ"}
END = {"type": "finish"}


class Fake:
    def __init__(self):
        self.sent = []
        self.closed = False
        self.queue = asyncio.Queue()

    async def send(self, data):
        self.sent.append(data)
        if isinstance(data, str):
            assert json.loads(data) == {"endStream": {}}
            if self.mode == "silent":
                return
            event = {"transcript": {"transcript": "mala roxa", "final": True}}
        elif self.mode == "error":
            event = {"error": {"message": "PRIVATE"}}
        elif self.mode == "early":
            event = {"transcript": {"transcript": "wrong", "final": True}}
        else:
            self.queue.put_nowait('{"audioProgress":{}}')
            event = {"transcript": {"transcript": "mala"}}
        self.queue.put_nowait(json.dumps(event))

    async def recv(self):
        return await self.queue.get()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(server.state, "api_key", "synthetic")
    monkeypatch.setitem(server.state, "cookies_file", "fake.txt")
    monkeypatch.setenv("MUSE_API_KEYS", "extra")
    monkeypatch.setattr(server, "_rate_limit_check", lambda *_: None)
    monkeypatch.setitem(server.state, "port", 18081)

    async def loopback(scope, receive, send):
        await server.app({**scope, "client": (app.peer, 1234)}, receive, send)

    app = TestClient(loopback, base_url="http://localhost")
    app.peer = "127.0.0.1"
    app.calls = []
    app.mode = "normal"

    @asynccontextmanager
    async def provider(path, codec):
        assert path == "fake.txt"
        fake = Fake()
        fake.mode = app.mode
        app.calls.append(fake)
        try:
            yield fake
        finally:
            fake.closed = True
    monkeypatch.setattr(rt, "voyager", provider)
    return app


def open_ws(client, headers=AUTH, suffix=""):
    return client.websocket_connect("ws://127.0.0.1:18081" + URL + suffix, headers=headers)


def ready(ws, encoding="PCM_16KHZ"):
    ws.send_json({"type": "start", "encoding": encoding})
    assert ws.receive_json() == {"type": "ready", "encoding": encoding}


@pytest.mark.parametrize("headers", [
    {}, {"authorization": "Bearer invalid"}, {"authorization": "Basic synthetic"},
    {**AUTH, "origin": "null"}, {**AUTH, "origin": "https://example.org"},
    {**AUTH, "host": "localhost.evil"}, {**AUTH, "host": "localhost:0"},
    {**AUTH, "host": "[::1]:65536"}, {**AUTH, "x-api-key": "extra"},
    {**AUTH, "host": "localhost:invalid"},
    {**AUTH, "host": "localhost:18082"},
])
def test_reject_before_accept(client, headers):
    with pytest.raises(WebSocketDisconnect), open_ws(client, headers):
        pytest.fail("accepted")
    assert not client.calls


def test_query_forbidden(client):
    with pytest.raises(WebSocketDisconnect), open_ws(client, suffix="?key=synthetic"):
        pytest.fail("accepted")


def test_public_peer(client):
    client.peer = "203.0.113.1"
    with pytest.raises(WebSocketDisconnect), open_ws(client):
        pytest.fail("accepted")


def test_cancel_pending_handshake(client, monkeypatch):
    @asynccontextmanager
    async def stalled(*args):
        await asyncio.Event().wait()
        yield
    monkeypatch.setattr(rt, "voyager", stalled)
    with open_ws(client) as ws:
        ws.send_json(START)
        ws.send_json({"type": "cancel"})
        assert ws.receive_json() == {"type": "cancelled"}
        assert ws.receive()["code"] == 1000


@pytest.mark.parametrize("failure", ["bad_ack", "bad_token", "api_error", None])
def test_native_transport(monkeypatch, failure):
    sent, closed = [], []

    def api(self, method, path, retries):
        assert (method, path, retries) == ("POST", "/api/hatch/voice/voyager-token", 1)
        assert self.ws is None and self._shared is None
        if failure == "api_error":
            raise ValueError("synthetic")
        return {"token": "" if failure == "bad_token" else "fake"}

    close = rt.MuseClient.close

    async def cleanup(self):
        await close(self)
        closed.append(self._http_closed)

    @asynccontextmanager
    async def connect(url, **kwargs):
        assert url.startswith("wss://shortwave.meta.ai/voyager/v1/asr/duplex?sessionId=")
        assert kwargs["origin"] == "https://muse.ai"
        sid = url.split("=")[-1]

        class Socket:
            async def send(self, msg):
                sent.append(json.loads(msg))

            async def recv(self):
                return json.dumps({"sessionId": "wrong" if failure else sid})
        yield Socket()

    async def run():
        async with rt.voyager("fake.txt", "PCM_16KHZ"):
            assert failure is None

    monkeypatch.setattr(rt, "connect", connect)
    monkeypatch.setattr(rt.MuseClient, "_api", api)
    monkeypatch.setattr(rt.MuseClient, "close", cleanup)
    if failure:
        from muse.client import MuseError
        with pytest.raises((ValueError, MuseError)):
            asyncio.run(run())
    else:
        asyncio.run(run())
    assert closed == [True]
    if failure in ("bad_token", "api_error"):
        assert not sent
    else:
        assert sent == [{"mode": "DEFAULT", "authorization": {"accessToken": "fake"},
                         "audioEncoding": "PCM_16KHZ", "model": "prod"}]


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(server, "_rate_limit_check", lambda *_: 3)
    with pytest.raises(WebSocketDisconnect), open_ws(client):
        pytest.fail("accepted")


@pytest.mark.parametrize("headers", [AUTH, {"x-api-key": "extra", "host": "[::1]"}])
def test_roundtrip(client, headers):
    with open_ws(client, headers) as ws:
        ready(ws)
        ws.send_bytes(b"\x00\x01")
        assert ws.receive_json() == {"type": "partial", "text": "mala"}
        assert client.calls[0].sent == [b"\x00\x01"]
        ws.send_json(END)
        assert ws.receive_json() == {"type": "final", "text": "mala roxa"}
        assert ws.receive()["code"] == 1000
    assert client.calls[0].closed
    assert len(client.calls[0].sent) == 2


@pytest.mark.parametrize("start", [None, {}, END, {**START, "url": "external"},
                                  {**START, "encoding": "wav"}])
def test_invalid_start(client, start):
    with open_ws(client) as ws:
        ws.send_json(start)
        assert ws.receive_json() == {"type": "error", "code": "invalid_input"}
        assert ws.receive()["code"] == 1008
    assert not client.calls


@pytest.mark.parametrize("msg", [b"", b"x", bytes(32002), END, START, {}, "cancel"])
def test_invalid_frame(client, msg):
    with open_ws(client) as ws:
        ready(ws)
        (ws.send_bytes if isinstance(msg, bytes) else ws.send_json)(msg)
        assert ws.receive_json()["code"] == "invalid_input"
        assert ws.receive()["code"] == 1008
    assert client.calls[0].sent == []


def test_cancel_and_capacity(client):
    with open_ws(client) as a, open_ws(client) as b:
        ready(a)
        ready(b)
        with pytest.raises(WebSocketDisconnect), open_ws(client):
            pytest.fail("accepted")
        a.send_json({"type": "cancel"})
        assert a.receive_json() == {"type": "cancelled"}
        assert a.receive()["code"] == 1000
        b.send_bytes(bytes(4))
        assert b.receive_json()["type"] == "partial"
        b.send_json({"type": "cancel"})
        assert b.receive_json() == {"type": "cancelled"}
        assert b.receive()["code"] == 1000
    assert all(fake.closed for fake in client.calls)
    with open_ws(client) as c:
        ready(c)
        c.send_json({"type": "cancel"})
        assert c.receive_json() == {"type": "cancelled"}
        assert c.receive()["code"] == 1000
    assert len(client.calls) == 3 and all(fake.closed for fake in client.calls)


@pytest.mark.parametrize("partial", [False, True])
def test_disconnect_releases_provider_and_slot(client, partial):
    # Feed disconnect directly: TestClient.__exit__ can cancel its own
    # portal future before the ASGI app finishes handling the disconnect.
    async def run():
        scope = dict(type="websocket", path=URL, scheme="ws", query_string=b"",
                     client=("127.0.0.1", 1234), server=("127.0.0.1", 18081),
                     headers=[(b"host", b"127.0.0.1:18081"),
                              (b"authorization", b"Bearer synthetic")], subprotocols=[])
        for _ in range(3):
            incoming = asyncio.Queue()
            incoming.put_nowait({"type": "websocket.connect"})
            incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(START)})
            events = []

            async def send(message):
                if message["type"] == "websocket.accept":
                    return
                kind = json.loads(message["text"])["type"]
                events.append(kind)
                if partial and kind == "ready":
                    incoming.put_nowait({"type": "websocket.receive", "bytes": bytes(4)})
                else:
                    incoming.put_nowait({"type": "websocket.disconnect", "code": 1001})

            await asyncio.wait_for(server.app(scope.copy(), incoming.get, send), 3)
            assert events == (["ready", "partial"] if partial else ["ready"])
            assert client.calls[-1].closed
    asyncio.run(run())
    assert len(client.calls) == 3


@pytest.mark.parametrize("mode", ["error", "early", "silent"])
def test_no_fake_final(client, monkeypatch, mode):
    client.mode = mode
    monkeypatch.setattr(rt, "FINAL_SECONDS", 0.05)
    with open_ws(client) as ws:
        ready(ws)
        ws.send_bytes(bytes(20))
        if mode == "silent":
            assert ws.receive_json()["type"] == "partial"
            ws.send_json(END)
        code = "timeout" if mode == "silent" else "dictation_unavailable"
        assert ws.receive_json() == {"type": "error", "code": code}
        assert ws.receive()["code"] == 1011
    assert client.calls[0].closed


def page(n, flags, pos, payload):
    raw = (b"OggS\x00" + bytes([flags]) + pos.to_bytes(8, "little")
            + b"abcd" + n.to_bytes(4, "little") + bytes(4)
            + bytes([1, len(payload)]) + payload)
    crc = 0
    for b in raw:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xffffffff
    return raw[:22] + crc.to_bytes(4, "little") + raw[26:]


PAGES = [page(0, 2, 0, b"OpusHead\x01\x01" + bytes(9)),
         page(1, 0, 0, b"OpusTags" + bytes(8)), page(2, 4, 4800, b"\xf8\xff\xfe")]


def test_ogg(client):
    with open_ws(client) as ws:
        ready(ws, "OGG_OPUS")
        for data in PAGES:
            ws.send_bytes(data)
            assert ws.receive_json()["type"] == "partial"
        ws.send_json(END)
        assert ws.receive_json()["type"] == "final"
        assert ws.receive()["code"] == 1000
    assert client.calls[0].sent[:-1] == PAGES


@pytest.mark.parametrize("pages", [[b"bad"], [PAGES[1]], [PAGES[0][:-1]],
                                   [PAGES[0][:22] + bytes(4) + PAGES[0][26:]],
                                   PAGES[:2] + [page(2, 0, 96000, b"x")],
                                   PAGES + [page(3, 0, 5000, b"x")]])
def test_invalid_ogg(pages):
    stream = rt.Audio("OGG_OPUS")
    for data in pages[:-1]:
        stream.add(data)
    with pytest.raises(ValueError):
        stream.add(pages[-1])


def test_pcm_flood():
    stream = rt.Audio("PCM_16KHZ")
    stream.add(bytes(32000))
    stream.add(bytes(32000))
    with pytest.raises(ValueError):
        stream.add(bytes(32000))


def test_example_wav_through_asgi(client, tmp_path, capsys):
    import wave
    from types import SimpleNamespace
    from scripts.dictation import stream

    path = tmp_path / "sample.wav"
    samples = b"\x01\x00" * 3300
    with wave.open(str(path), "wb") as dest:
        dest.setparams((1, 2, 16000, 0, "NONE", ""))
        dest.writeframes(samples)

    class Adapter:
        async def send(self, msg):
            if isinstance(msg, bytes):
                ws.send_bytes(msg)
            else:
                ws.send_text(msg)

        async def recv(self):
            return await asyncio.to_thread(ws.receive_text)

    with open_ws(client) as ws:
        asyncio.run(stream(Adapter(), SimpleNamespace(wav=str(path))))
        assert ws.receive()["code"] == 1000
    captured = capsys.readouterr()
    assert captured.out.strip() == "mala roxa"
    assert captured.err.count("Parcial: mala") == 3
    assert b"".join(client.calls[0].sent[:-1]) == samples


def test_example_mic_simulated(monkeypatch):
    import sys
    from types import SimpleNamespace
    from scripts.dictation import chunks

    class Mic:
        def __init__(self, **kwargs):
            assert kwargs == dict(samplerate=16000, channels=1, dtype="int16")

        def __enter__(self):
            return self

        def read(self, count):
            return bytes(2 * count), False

        def __exit__(self, *args):
            closed.append(True)

    async def capture():
        return [buf async for buf in chunks(SimpleNamespace(wav=None, mic=1))]

    closed = []
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=Mic))
    assert asyncio.run(capture()) == [bytes(3200)] * 10
    assert closed == [True]
