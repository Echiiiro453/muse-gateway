"""OpenCode V2 voice bridge: local, audio only, server-side turn detection."""
import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import sys
import threading
import time
from array import array
from collections import deque
from contextlib import suppress

from fastapi import WebSocketDisconnect

from . import native_voice

MODEL = "muse-voice"
_pending = {}
_lock = threading.Lock()


def _digest(value):
    return hashlib.sha256(value.encode()).digest()


def issue(key):
    with _lock:
        now = time.monotonic()
        for k, (expiry, _) in list(_pending.items()):
            if expiry <= now:
                del _pending[k]
        if len(_pending) >= 64:
            return None
        token = "ek_" + secrets.token_urlsafe(32)
        _pending[_digest(token)] = (now + 60, _digest(key))
        return {"value": token, "expires_at": int(time.time()) + 60}


def redeem(ws, keys):
    auth = ws.headers.getlist("authorization")
    protocols = ws.scope.get("subprotocols", [])
    prefix = "openai-insecure-api-key."
    tokens = [p[len(prefix):] for p in protocols if p.startswith(prefix)]
    if auth:
        if len(auth) != 1 or not auth[0].lower().startswith("bearer "):
            return None, None
        tokens.append(auth[0][7:].strip())
    if len(tokens) != 1 or not tokens[0].startswith("ek_") or len(tokens[0]) > 128:
        return None, None
    with _lock:
        item = _pending.pop(_digest(tokens[0]), None)
    if item and item[0] > time.monotonic():
        for key in keys:
            if hmac.compare_digest(item[1], _digest(key)):
                return key, "realtime" if "realtime" in protocols else None
    return None, None


def uid(prefix):
    return prefix + "_" + secrets.token_hex(12)


def active(data):
    samples = array("h", data)
    return sum(v*v for v in samples) > 68000 * len(samples)


class Stream:
    def __init__(self, ws):
        self.ws = ws
        self.session = {"id": uid("sess"), "object": "realtime.session", "type": "realtime",
                        "model": MODEL, "output_modalities": ["audio"],
                        "audio": {side: {"format": {"type": "audio/pcm", "rate": 24000}}
                                  for side in ("input", "output")}}
        self.response = None
        self.silence = 0
        self.user = None
        self.input_silence = 0
        self.samples = 0
        self.muted = False
        self.preroll = deque(maxlen=4)

    async def emit(self, kind, **fields):
        await asyncio.wait_for(self.ws.send_json(
            {"type": kind, "event_id": uid("event"), **fields}), 3)

    async def finish(self, status):
        if self.response is None:
            return
        ref = self.response
        self.response = None
        item = {"id": ref["item_id"], "type": "message", "role": "assistant",
                "status": "completed" if status == "completed" else "incomplete",
                "content": [{"type": "audio", "transcript": None}]}
        await self.emit("response.output_audio.done", **ref)
        await self.emit("response.output_item.done", response_id=ref["response_id"],
                        output_index=0, item=item)
        await self.emit("response.done", response={"id": ref["response_id"],
                        "object": "realtime.response", "status": status, "output": [item]})
        self.preroll.clear()

    async def speech(self, pcm):
        self.samples += len(pcm)//2
        if active(pcm):
            self.input_silence = 0
            if self.user is None:
                self.user = uid("item")
                await self.emit("input_audio_buffer.speech_started", item_id=self.user,
                                audio_start_ms=(self.samples-len(pcm)//2)//24)
                await self.finish("cancelled")
            self.muted = False
        elif self.user:
            self.input_silence += len(pcm)
            if self.input_silence >= 19200:
                await self.stop_speech()

    async def stop_speech(self):
        if self.user:
            await self.emit("input_audio_buffer.speech_stopped", item_id=self.user,
                            audio_end_ms=self.samples//24)
            self.user = None

    async def audio(self, pcm):
        if self.muted:
            return
        loud = active(pcm)
        if not self.response:
            if not loud:
                self.preroll.append(pcm)
                return
            await self.stop_speech()
            rid, item = uid("resp"), uid("item")
            self.response = dict(response_id=rid, item_id=item, output_index=0, content_index=0)
            await self.emit("response.created", response={"id": rid, "object": "realtime.response",
                            "status": "in_progress", "output": []})
            await self.emit("response.output_item.added", response_id=rid, output_index=0,
                            item={"id": item, "type": "message", "role": "assistant",
                                  "status": "in_progress", "content": []})
            await self.emit("response.content_part.added", **self.response,
                            part={"type": "audio", "transcript": None})
            pcm = b"".join(self.preroll) + pcm
            self.preroll.clear()
        self.silence = 0 if loud else self.silence + len(pcm)
        await self.emit("response.output_audio.delta", **self.response,
                        delta=base64.b64encode(pcm).decode())
        if self.silence >= 48000:
            await self.finish("completed")


async def relay(ws, stream, incoming, outgoing, authorized):
    clock = asyncio.get_running_loop().time
    buffer = bytearray()
    ready = False
    pending_update = False
    started = clock()
    due = 0
    reader = asyncio.create_task(ws.receive())
    audio = asyncio.create_task(outgoing.get())
    try:
        while authorized():
            if not ready and clock()-started > 105:
                raise TimeoutError
            done, _ = await asyncio.wait((reader, audio), timeout=1,
                                         return_when=asyncio.FIRST_COMPLETED)
            if audio in done:
                block = audio.result()
                if block is None:
                    ready = True
                    await stream.emit("session.created", session=stream.session)
                    if pending_update:
                        await stream.emit("session.updated", session=stream.session)
                else:
                    await stream.audio(block)
                audio = asyncio.create_task(outgoing.get())
            if reader not in done:
                continue
            message = reader.result()
            if message["type"] == "websocket.disconnect":
                return
            raw = message.get("text")
            if not raw or len(raw) > 262144:
                raise ValueError
            data = json.loads(raw)
            kind = data["type"]
            if kind == "session.update":
                if ready:
                    await stream.emit("session.updated", session=stream.session)
                else:
                    pending_update = True
            elif kind == "input_audio_buffer.append":
                if not ready:
                    # Drop pre-admission audio once; do not spin on a completed task.
                    reader = asyncio.create_task(ws.receive())
                    continue
                pcm = base64.b64decode(data["audio"], validate=True)
                if not pcm or len(pcm) % 2 or len(pcm) > 19200:
                    raise ValueError
                now = clock()
                due = max(now, due) + len(pcm)/48000
                if due > now + .6:
                    raise ValueError
                buffer.extend(pcm)
                while len(buffer) >= 1920:
                    frame = bytes(buffer[:1920])
                    del buffer[:1920]
                    await stream.speech(frame)
                    incoming.put_nowait(frame)
            elif kind == "input_audio_buffer.clear":
                buffer.clear()
                await stream.emit("input_audio_buffer.cleared")
            elif kind == "input_audio_buffer.commit":
                if buffer:
                    frame = bytes(buffer).ljust(1920, b"\0")
                    buffer.clear()
                    await stream.speech(frame)
                    incoming.put_nowait(frame)
                await stream.stop_speech()
            elif kind == "response.cancel":
                if stream.response:
                    stream.muted = True
                    await stream.finish("cancelled")
            # Text, instructions and tools from the host are never forwarded.
            reader = asyncio.create_task(ws.receive())
    finally:
        reader.cancel()
        audio.cancel()
        await asyncio.gather(reader, audio, return_exceptions=True)


async def serve(ws, path, protocol, authorized):
    await ws.accept(subprotocol=protocol)
    incoming, outgoing = asyncio.Queue(16), asyncio.Queue(32)
    stream = Stream(ws)
    if sys.byteorder != "little":
        await ws.close(code=1011)
        return
    worker = asyncio.create_task(native_voice._transport(path, incoming, outgoing))
    bridge = asyncio.create_task(relay(ws, stream, incoming, outgoing, authorized))
    try:
        await asyncio.wait((worker, bridge), return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (worker, bridge):
            task.cancel()
        errors = await asyncio.gather(worker, bridge, return_exceptions=True)
    with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
        if any(isinstance(e, Exception) for e in errors):
            await stream.emit("error", error={"type": "server_error", "code": "voice_unavailable",
                                               "message": "Muse voice unavailable"})
            await ws.close(code=1011)
        else:
            await ws.close()
