import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from muse import voice_reply as voice
from muse.transport import Response
from test_realtime_asgi import client, open_ws, START, END


class Native(voice.MuseClient):
    def __init__(self, path):
        super().__init__(path)
        self.prompts = []
        self.posts = []
        self.mode = "ok"
        self.frames = [
            Response("response", 9, status=200, body=b"x"),
            Response("body_chunk", 9, body=b"yza"),
            Response("body_chunk", 9, body=b"bc", end_body=True),
        ]

    async def open_session(self):
        return "synthetic"

    async def chat(self, sid, prompt, **kw):
        assert sid == "synthetic" and kw["_retries"] == 0
        self.prompts.append(prompt)
        if self.mode == "wait":
            await asyncio.Event().wait()
        if self.mode == "invoke":
            yield {"event": "client.invoke"}
        yield {"event": "delta.text_append", "payload": {"text": "Boa viagem!"}}
        if self.mode == "truncated":
            yield {"event": "delta.stream_truncated"}
        if self.mode != "unfinished":
            status = "failed" if self.mode == "failed" else "completed"
            yield {"event": "delta.message_done", "payload": {"status": status}}

    async def _connect_restored(self):
        pass

    async def _send(self, method, path, body):
        assert (method, path) == ("POST", "/api/voice/speak")
        self.posts.append(json.loads(body))
        w, = self._waiters
        for frame in self.frames:
            w.offer(frame)
        return 9


@pytest.fixture
def native(monkeypatch):
    fake = Native("synthetic.txt")
    monkeypatch.setattr(voice, "MuseClient", lambda path: fake)
    return fake


def begin(ws):
    ws.send_json({**START, "reply": "voice"})
    assert ws.receive_json()["type"] == "ready"
    ws.send_bytes(bytes(12))
    assert ws.receive_json() == {"type": "partial", "text": "mala"}


@pytest.mark.parametrize("allow", [True, False])
def test_next_turn(client, native, monkeypatch, allow):
    import server
    opened = []

    async def session():
        opened.append(1)
        return "synthetic"

    monkeypatch.setattr(native, "open_session", session)
    with open_ws(client) as ws:
        ws.send_json({**START, "turns": 2, "reply": "text"})
        for index in range(2):
            if index:
                if not allow:
                    monkeypatch.setattr(server, "_rate_limit_check", lambda *_: 30)
                ws.send_json({"type": "next"})
                if not allow:
                    assert ws.receive_json()["code"] == "invalid_input"
                    assert ws.receive()["code"] == 1008
                    break
            assert ws.receive_json()["type"] == "ready"
            ws.send_bytes(bytes(1280))
            assert ws.receive_json()["type"] == "partial"
            ws.send_json(END)
            for kind in ("final", "reply", "reply_done"):
                assert ws.receive_json()["type"] == kind
        if allow:
            assert ws.receive()["code"] == 1000
    assert opened == [1] and native._closed
    assert len(native.prompts) == len(client.calls) == (2 if allow else 1)
    assert all(c.closed for c in client.calls)


def test_mute_drains_remaining_audio(monkeypatch):
    from scripts import dictation
    from contextlib import nullcontext
    events = iter(['{"type":"reply","text":"OK","encoding":"PCM_24KHZ"}',
                   bytes(3840), bytes(100), '{"type":"audio_done"}'])
    keys = iter([False, True])
    writes = []

    async def recv():
        return next(events)

    output = SimpleNamespace(write=writes.append, abort=lambda: writes.append("stop"))
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(
        RawOutputStream=lambda **kw: nullcontext(output)))
    monkeypatch.setattr(dictation, "_enter_pressed", lambda: next(keys))
    asyncio.run(dictation.play_reply(SimpleNamespace(recv=recv), manual=True))
    assert writes == [bytes(1920), "stop"] and list(events) == []


def test_voice_opt_in(client, native):
    with open_ws(client) as ws:
        begin(ws)
        assert not native.prompts
        ws.send_json(END)
        assert ws.receive_json() == {"type": "final", "text": "mala roxa"}
        assert ws.receive_json() == {"type": "reply", "text": "Boa viagem!",
                                     "encoding": "PCM_24KHZ"}
        assert ws.receive_bytes() == b"xyza"
        assert ws.receive_bytes() == b"bc"
        assert ws.receive_json() == {"type": "audio_done"}
        assert ws.receive()["code"] == 1000
    assert native.posts == [{"text": "Boa viagem!"}]
    assert len(native.prompts) == 1 and native.prompts[0].endswith("mala roxa")
    assert not native._waiters and native._closed


def test_text_reply_does_not_call_speak(client, native):
    with open_ws(client) as ws:
        ws.send_json({**START, "reply": "text"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_bytes(bytes(1280))
        assert ws.receive_json()["type"] == "partial"
        assert not native.prompts
        ws.send_json(END)
        assert ws.receive_json() == {"type": "final", "text": "mala roxa"}
        assert ws.receive_json() == {"type": "reply", "text": "Boa viagem!"}
        assert ws.receive_json() == {"type": "reply_done"}
        assert ws.receive()["code"] == 1000
    assert len(native.prompts) == 1 and not native.posts and native._closed


@pytest.mark.parametrize("value", ["", "invalid", 1, None, [], {}])
def test_invalid_reply_mode(client, native, value):
    with open_ws(client) as ws:
        ws.send_json({**START, "reply": value})
        assert ws.receive_json()["code"] == "invalid_input"
        assert ws.receive()["code"] == 1008
    assert not client.calls and not native.prompts


@pytest.mark.parametrize("value", ["", "  ", "x\0y", "a" * 1201])
def test_reject_local_input(value):
    from scripts.dictation import local_voice
    with pytest.raises(ValueError):
        asyncio.run(local_voice(value))


def test_local_voice_plain_text(monkeypatch):
    from scripts.dictation import _render_local
    flags = []
    class Synth:
        def GetVoices(self, language):
            assert language == "Language=416"
            return SimpleNamespace(Count=1, Item=lambda index: "voice")

        def Speak(self, text, option):
            flags.append((text, option, self.AudioOutputStream.Format.Type))

    def dispatch(name):
        if name == "SAPI.SpVoice":
            return Synth()
        assert name == "SAPI.SpMemoryStream"
        return SimpleNamespace(Format=SimpleNamespace(), GetData=lambda: b"ab")

    monkeypatch.setitem(sys.modules, "win32com.client",
                        SimpleNamespace(dynamic=SimpleNamespace(Dispatch=dispatch)))
    assert _render_local("<test/>") == b"ab"
    assert flags == [("<test/>", 16, 26)]


def test_local_reply_stream(client, native, tmp_path, monkeypatch):
    import wave
    from scripts.dictation import stream
    writes = []

    class Output:
        def __init__(self, **kw):
            assert kw["samplerate"] == 24000

        def __enter__(self):
            return self

        def write(self, data):
            writes.append(data)

        def __exit__(self, *args):
            pass

    class Adapter:
        async def send(self, msg):
            if isinstance(msg, bytes):
                ws.send_bytes(msg)
            else:
                ws.send_text(msg)

        async def recv(self):
            return await asyncio.to_thread(ws.receive_text)

    async def synth(text):
        assert text == "Boa viagem!"
        return b"pcm!"

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawOutputStream=Output))
    path = tmp_path / "test.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(bytes(2600))
    with open_ws(client) as ws:
        asyncio.run(stream(Adapter(), SimpleNamespace(wav=str(path), reply_local=True), synth))
        assert ws.receive()["code"] == 1000
    assert list(map(len, client.calls[0].sent[:-1])) == [1280, 1280, 40]
    assert writes == [b"pcm!"] and not native.posts


def test_short_pause_and_noise_do_not_finish():
    from scripts.dictation import PauseDetector
    detector = PauseDetector(480, -42)
    quiet = bytes(1280)
    loud = b"\x00\x10" * 640
    for block in [quiet] * 12 + [loud] + [quiet] * 20:
        assert not detector.stop(block)
    for block in [loud] * 3 + [quiet] * 11 + [loud] + [quiet] * 11:
        assert not detector.stop(block)
    assert detector.stop(quiet)


@pytest.mark.parametrize("manual,expected", [(True, 5), (False, 15)])
def test_mic_stops_before_limit(monkeypatch, manual, expected):
    from scripts import dictation as cli
    reads = []

    class Mic:
        def __init__(self, **kw):
            assert kw["samplerate"] == 16000

        def __enter__(self):
            return self

        def read(self, size):
            assert size == 640
            reads.append(size)
            return (b"\x00\x10" if len(reads) <= 3 else b"\0\0") * size, False

        def __exit__(self, *args):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=Mic))
    monkeypatch.setattr(cli, "_enter_pressed", lambda: len(reads) >= 5)
    args = SimpleNamespace(wav=None, mic=5, enter=manual, threshold_db=-42,
                           pause_ms=None if manual else 480)

    async def run():
        return [b async for b in cli.chunks(args)]

    assert len(asyncio.run(run())) == len(reads) == expected


@pytest.mark.parametrize("mode", ["failed", "truncated", "unfinished", "invoke"])
def test_incomplete_never_spoken(client, native, mode):
    native.mode = mode
    with open_ws(client) as ws:
        begin(ws)
        ws.send_json(END)
        assert ws.receive_json()["type"] == "final"
        assert ws.receive_json()["type"] == "error"
        assert ws.receive()["code"] == 1011
    assert not native.posts and native._closed


@pytest.mark.parametrize("after", [True, False])
def test_cancel(client, native, after):
    native.mode = "wait"
    with open_ws(client) as ws:
        begin(ws)
        if after:
            ws.send_json(END)
            assert ws.receive_json()["type"] == "final"
        ws.send_json({"type": "cancel"})
        assert ws.receive_json() == {"type": "cancelled"}
        assert ws.receive()["code"] == 1000
    assert not native.posts and native._closed


@pytest.mark.parametrize("frames", [
    [Response("response", 9, status=403, body=b"PRIVATE", end_body=True)],
    [Response("body_chunk", 9, body=b"ab", end_body=True)],
    [Response("response", 9, status=200, end_body=True)],
    [Response("response", 9, status=200, body=b"a", end_body=True)],
    [Response("reset", 9)], [Response("reset", 0, reset_reason="disconnected")],
    [Response("response", 9, status=200)] * 514,
])
def test_invalid_voice(native, frames):
    native.frames = frames
    received = []

    async def send(data):
        received.append(data)

    with pytest.raises(ValueError):
        asyncio.run(voice._speak(native, "Oi", send))
    assert not received and not native._waiters and len(native.posts) == 1


def test_playback_while_streaming(monkeypatch):
    from scripts.dictation import play_reply
    writes = []

    class Output:
        def __init__(self, **kw):
            assert kw == {"samplerate": 24000, "channels": 1, "dtype": "int16"}

        def __enter__(self):
            return self

        def write(self, b):
            writes.append(b)

        def __exit__(self, *args):
            writes.append("closed")

    class Socket:
        frames = iter(['{"type":"reply","encoding":"PCM_24KHZ","text":"Oi"}',
                       b"ab", b"cd", '{"type":"audio_done"}'])

        async def recv(self):
            msg = next(self.frames)
            if msg == b"cd":
                assert writes == [b"ab"]
            return msg

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawOutputStream=Output))
    asyncio.run(play_reply(Socket()))
    assert writes == [b"ab", b"cd", "closed"]
