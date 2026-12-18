"""Onda 2: GPT-1 gate cancel cruzado + GPT-2 parcial truncado."""
from __future__ import annotations
import asyncio, inspect, json, sys, time, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from starlette.requests import Request

def _req(body=None, path="/v1/chat/completions"):
    raw = json.dumps(body or {}).encode(); sent = False
    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}
    return Request({"type": "http", "method": "POST", "path": path,
                    "headers": [(b"content-type", b"application/json")],
                    "query_string": b""}, receive)

class _Stub:
    def __init__(self, seq): self._seq = list(seq)
    async def is_disconnected(self):
        return self._seq.pop(0) if len(self._seq) > 1 else self._seq[0]

class _Fake:
    def __init__(self, events, hang=False):
        self._events, self._hang, self.cancel_calls = events, hang, []
    async def chat(self, session_id, prompt, items=None):
        for ev in self._events: yield ev
        if self._hang: await asyncio.sleep(30)
    async def _cancel_chat(self, session_id): self.cancel_calls.append(session_id)

def test_gpt1_sem_evento_nao_cancela():
    async def go():
        c = _Fake([], hang=True)
        got = [i async for i in server.chat_events(_Stub([True]), c, "oi", session_id="sid-gpt1-a")]
        await asyncio.sleep(0.05)
        assert got == [] and c.cancel_calls == []
    asyncio.run(go())

def test_gpt1_com_evento_cancela():
    async def go():
        ev = {"type": "event", "event": "delta.text_append", "payload": {"text": "oi"}}
        c = _Fake([ev], hang=True)
        got = [i async for i in server.chat_events(_Stub([False, True]), c, "oi", session_id="sid-gpt1-b")]
        await asyncio.sleep(0.05)
        assert ("event", ev) in got and c.cancel_calls == ["sid-gpt1-b"]
    asyncio.run(go())

def test_gpt2_reset_apos_texto_emite_marcador():
    from muse.client import MuseClient
    async def go():
        c = MuseClient("dummy"); c._subscribed = {"sid-a"}; c.dedicated = True
        c._gen = 1; c.INVOKE_GRACE_S = 0.05; c.send_calls = []; c.cancel_calls = []
        async def noop(*a, **k): pass
        async def fake_send(m, p, b, timeout=30): c.send_calls.append(p); return 7
        async def fake_cancel(s): c.cancel_calls.append(s)
        c._connect_restored = noop; c.subscribe = noop; c._send = fake_send
        c._disconnect = noop; c.connect = noop; c._after_reconnect = noop
        c._cancel_chat = fake_cancel
        holder = {}; orig = c._register
        def spy(pred):
            w = orig(pred); holder["w"] = w; return w
        c._register = spy; got = []
        async def consume():
            async for ev in c.chat("sid-a", "oi"): got.append(ev)
        task = asyncio.create_task(consume())
        dl = time.monotonic() + 2
        while "w" not in holder:
            assert time.monotonic() < dl; await asyncio.sleep(0.005)
        w = holder["w"]
        body = (json.dumps({"type": "event", "event": "delta.text_append", "payload": {"text": "parcial "}}) + "\n").encode()
        await w.queue.put(types.SimpleNamespace(kind="body_chunk", stream_id=7, body=body))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        assert [e.get("event") for e in got] == ["delta.text_append", "delta.stream_truncated"]
        assert got[-1]["payload"] == {"session_id": "sid-a", "reason": "connection_lost"}
        assert c.send_calls.count("/chat/stream") == 1 and c.cancel_calls == []
    asyncio.run(go())

def test_gpt2_chat_events_kind_truncated():
    async def go():
        ev = {"type": "event", "event": "delta.stream_truncated", "payload": {"session_id": "sid-gpt2", "reason": "connection_lost"}}
        got = [i async for i in server.chat_events(_Stub([False]), _Fake([ev]), "oi", session_id="sid-gpt2")]
        assert got == [("event", ev), ("truncated", None)]
    asyncio.run(go())

def test_gpt2_impl_grava_result_truncated():
    src = inspect.getsource(server._run_chat_round_impl)
    assert src.count('result["truncated"] = truncated') == 2
    assert src.count('kind == "truncated"') >= 4

def _trunc(monkeypatch):
    async def fake(request, body, protocol, result):
        yield ("text", "parcial")
        result["text"] = "parcial"; result["calls"] = None; result["truncated"] = True
    monkeypatch.setattr(server, "run_chat_round", fake)

def test_gpt2_openai_nao_stream_length(monkeypatch):
    _trunc(monkeypatch)
    resp = asyncio.run(server.oa_chat(_req({"model": "muse", "messages": [{"role": "user", "content": "oi"}]})))
    data = json.loads(resp.body.decode()) if hasattr(resp, "body") else resp
    assert data["choices"][0]["finish_reason"] == "length"

def test_gpt2_openai_stream_length(monkeypatch):
    _trunc(monkeypatch)
    async def run(): return [c async for c in server._oa_stream(_req(), {}, "muse", False)]
    chunks = [json.loads(c.split("data: ", 1)[1]) for c in asyncio.run(run()) if c.startswith("data: {")]
    fin = [ch["choices"][0]["finish_reason"] for ch in chunks if ch.get("choices")]
    assert fin[-1] == "length"

def test_gpt2_anthropic_nao_stream_max_tokens(monkeypatch):
    _trunc(monkeypatch)
    resp = asyncio.run(server.anthropic_messages(_req({"model": "muse", "messages": [{"role": "user", "content": "oi"}]}, path="/v1/messages")))
    data = json.loads(resp.body.decode()) if hasattr(resp, "body") else resp
    assert data["stop_reason"] == "max_tokens"

def test_gpt2_anthropic_stream_max_tokens(monkeypatch):
    _trunc(monkeypatch)
    async def run(): return [c async for c in server._anth_stream(_req(), {}, "muse", "msg_w2")]
    stops = []
    for chunk in asyncio.run(run()):
        for line in chunk.strip().splitlines():
            if line.startswith("data: "):
                d = json.loads(line[6:])
                if d.get("type") == "message_delta": stops.append(d["delta"]["stop_reason"])
    assert stops == ["max_tokens"]

def test_gpt2_responses_incomplete():
    r = {"status": "completed", "incomplete_details": None}
    assert server._mark_responses_truncated(r, {"truncated": True}) is True
    assert r["status"] == "incomplete" and r["incomplete_details"] == {"reason": "max_output_tokens"}
    limpo = {"status": "completed", "incomplete_details": None}
    assert server._mark_responses_truncated(limpo, {"truncated": False}) is False
    assert limpo["status"] == "completed"
