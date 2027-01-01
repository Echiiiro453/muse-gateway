"""One authenticated dictation per WebSocket. No audio or transcript persistence."""
import asyncio
import json
import logging
import threading
import time
import uuid
from contextlib import AsyncExitStack, asynccontextmanager, suppress

from fastapi import WebSocketDisconnect
from websockets.asyncio.client import connect

from .client import MuseClient
from .audio_input import _ogg_page_crc_ok


MAX_SECONDS = 180
IDLE_SECONDS = 15
FINAL_SECONDS = 10
_quiet = logging.Logger("voyager.private")
_quiet.disabled = True  # Even debug frame traces would expose the handshake.
_mint_slots = threading.BoundedSemaphore(2)


def validate_pcm(data: bytes) -> None:
    if not data or len(data) > 32000 or len(data) % 2:
        raise ValueError


def parse_event(raw: str) -> tuple[str, str]:
    if not isinstance(raw, str):
        raise ValueError
    event = json.loads(raw)
    if not isinstance(event, dict) or event.get("error") is not None:
        raise ValueError
    if "transcript" not in event and isinstance(event.get("audioProgress"), dict):
        return "progress", ""
    item = event.get("transcript")
    if not isinstance(item, dict):
        raise ValueError
    text, final = item.get("transcript"), item.get("final", False)
    if not isinstance(text, str) or not isinstance(final, bool) or len(text) > 64000:
        raise ValueError
    text.encode("utf-8")
    return ("final" if final else "partial"), text


class Audio:
    """Bound the input before forwarding. Ogg checks framing, not decoder validity."""

    def __init__(self, codec):
        self.codec = codec
        self.total = self.frames = self.seconds = 0
        self.serial = None
        self.eos = False
        self.start = None

    def add(self, data):
        if self.start is None:
            self.start = time.monotonic()
        self.total += len(data)
        if self.total > 32000 * MAX_SECONDS or self.frames >= 18000:
            raise ValueError
        if self.codec == "PCM_16KHZ":
            validate_pcm(data)
            self.seconds = self.total / 32000
        else:
            self._page(data)
        self.frames += 1
        if self.seconds > min(MAX_SECONDS, time.monotonic() - self.start + 2):
            raise ValueError

    def _page(self, data):
        if (self.eos or not 28 <= len(data) <= 32000 or data[:5] != b"OggS\x00"
                or data[5] not in (0, 2, 4) or not data[26]
                or int.from_bytes(data[18:22], "little") != self.frames):
            raise ValueError
        offset = 27 + data[26]
        if (offset >= len(data) or offset + sum(data[27:offset]) != len(data)
                or data[offset - 1] == 255 or not _ogg_page_crc_ok(data, 0, len(data))):
            raise ValueError
        payload = data[offset:]
        granule = int.from_bytes(data[6:14], "little")
        if not self.frames:
            if (data[5] != 2 or granule or len(payload) != 19
                    or not payload.startswith(b"OpusHead\x01\x01") or payload[-1]):
                raise ValueError
            self.serial = data[14:18]
        elif data[14:18] != self.serial or data[5] == 2:
            raise ValueError
        elif self.frames == 1:
            if data[5] or granule or not payload.startswith(b"OpusTags"):
                raise ValueError
        else:
            seconds = granule / 48000
            if not self.seconds < seconds <= self.seconds + 1.1:
                raise ValueError
            self.seconds = seconds
            self.eos = data[5] == 4


def _mint(cookies_file):
    # The blocking HTTP call and cleanup stay together even on task cancellation.
    if not _mint_slots.acquire(blocking=False):
        raise RuntimeError
    try:
        client = MuseClient(cookies_file)
        try:
            return client.fetch_voyager_token()
        finally:
            asyncio.run(client.close())
    finally:
        _mint_slots.release()


@asynccontextmanager
async def voyager(cookies_file, codec):
    token = await asyncio.to_thread(_mint, cookies_file)
    sid = str(uuid.uuid4())
    url = "wss://shortwave.meta.ai/voyager/v1/asr/duplex?sessionId=" + sid
    async with connect(url, origin="https://muse.ai", open_timeout=10, close_timeout=2,
                       max_size=262144, max_queue=8, logger=_quiet) as upstream:
        await upstream.send(json.dumps({
            "mode": "DEFAULT", "authorization": {"accessToken": token},
            "audioEncoding": codec, "model": "prod",
        }))
        ack = json.loads(await asyncio.wait_for(upstream.recv(), 10))
        if ack.get("error") is not None or ack.get("sessionId") != sid:
            raise ValueError
        yield upstream


class InvalidInput(Exception):
    pass


async def _open(ws, stack, cookies_file, codec):
    # A client may leave while the HTTP request or handshake is pending.
    opening = asyncio.create_task(stack.enter_async_context(voyager(cookies_file, codec)))
    incoming = asyncio.create_task(ws.receive())
    try:
        done, _ = await asyncio.wait((opening, incoming), timeout=42,
                                     return_when=asyncio.FIRST_COMPLETED)
        if not done:
            raise TimeoutError
        if incoming in done:
            msg = incoming.result()
            if msg["type"] == "websocket.disconnect":
                raise WebSocketDisconnect
            if _control(msg) == {"type": "cancel"}:
                return None
            raise InvalidInput
        return opening.result()
    finally:
        opening.cancel()
        incoming.cancel()
        await asyncio.gather(opening, incoming, return_exceptions=True)


def _control(msg):
    text = msg.get("text") or ""
    try:
        return json.loads(text) if len(text) <= 128 else None
    except ValueError:
        raise InvalidInput from None


async def _relay(ws, upstream, codec):
    audio = Audio(codec)
    await ws.send_json({"type": "ready", "encoding": codec})
    deadline = time.monotonic() + IDLE_SECONDS
    finished = False
    local = asyncio.create_task(ws.receive())
    remote = asyncio.create_task(upstream.recv())
    try:
        while True:
            done, _ = await asyncio.wait(
                (local, remote), timeout=max(0, deadline - time.monotonic()),
                return_when=asyncio.FIRST_COMPLETED)
            if not done or time.monotonic() >= deadline:
                raise TimeoutError
            if local in done:
                msg = local.result()
                if msg["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect
                data = msg.get("bytes")
                if data is not None:
                    if finished:
                        raise InvalidInput
                    try:
                        audio.add(data)
                    except ValueError:
                        raise InvalidInput from None
                    await asyncio.wait_for(upstream.send(data), 5)
                    deadline = time.monotonic() + IDLE_SECONDS
                else:
                    cmd = _control(msg)
                    if cmd == {"type": "cancel"}:
                        return {"type": "cancelled"}
                    if cmd != {"type": "finish"} or finished or not audio.seconds:
                        raise InvalidInput
                    finished = True
                    await asyncio.wait_for(upstream.send('{"endStream":{}}'), 5)
                    deadline = time.monotonic() + FINAL_SECONDS
                local = asyncio.create_task(ws.receive())
            if remote in done:
                kind, text = parse_event(remote.result())
                if kind == "final" and not finished:
                    raise ValueError
                if kind == "final":
                    return {"type": kind, "text": text}
                if kind == "partial":
                    await asyncio.wait_for(ws.send_json({"type": kind, "text": text}), 5)
                remote = asyncio.create_task(upstream.recv())
    finally:
        for task in (local, remote):
            task.cancel()
        await asyncio.gather(local, remote, return_exceptions=True)


async def _turns(ws, cookies_file, start, next_allowed):
    count = start.pop("turns", 1) if isinstance(start, dict) else 1
    reply = start.get("reply") if isinstance(start, dict) else None
    if (type(count) is not int or not 1 <= count <= 6 or (count > 1 and not reply)
            or not isinstance(start, dict) or start.get("type") != "start"
            or start.get("encoding") not in ("PCM_16KHZ", "OGG_OPUS")
            or ("reply" in start and reply not in ("voice", "text"))
            or set(start) - {"type", "encoding", "reply"}):
        raise InvalidInput
    codec = start["encoding"]
    async with AsyncExitStack() as lifetime:
        chat = None
        for index in range(count):
            if index:
                msg = await asyncio.wait_for(ws.receive(), 120)
                if msg["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect
                cmd = _control(msg)
                if cmd == {"type": "cancel"}:
                    return {"type": "cancelled"}
                if cmd != {"type": "next"} or not next_allowed():
                    raise InvalidInput
            async with asyncio.timeout(MAX_SECONDS + 55 + (90 if reply else 0)):
                async with AsyncExitStack() as stack:
                    upstream = await _open(ws, stack, cookies_file, codec)
                    if upstream is None:
                        return {"type": "cancelled"}
                    if not reply:
                        return await _relay(ws, upstream, codec)
                    from .voice_reply import chat_session, conversation
                    if chat is None:
                        chat = await lifetime.enter_async_context(chat_session(cookies_file))
                    terminal = await conversation(
                        ws, chat, lambda: _relay(ws, upstream, codec),
                        spoken=reply == "voice")
            if terminal["type"] == "cancelled" or index + 1 == count:
                return terminal
            await asyncio.wait_for(ws.send_json(terminal), 5)


async def dictate(ws, cookies_file, next_allowed):
    await ws.accept()
    code, error = 1000, None
    try:
        async with asyncio.timeout(10):
            first = await ws.receive()
        if first["type"] == "websocket.disconnect":
            return
        async with asyncio.timeout(900):
            terminal = await _turns(ws, cookies_file, _control(first), next_allowed)
    except WebSocketDisconnect:
        return
    except InvalidInput:
        code, error = 1008, "invalid_input"
    except TimeoutError:
        code, error = 1011, "timeout"
    except Exception:
        code, error = 1011, "dictation_unavailable"
    with suppress(WebSocketDisconnect, OSError, RuntimeError, TimeoutError):
        async with asyncio.timeout(3):
            await ws.send_json({"type": "error", "code": error} if error else terminal)
            await ws.close(code)
