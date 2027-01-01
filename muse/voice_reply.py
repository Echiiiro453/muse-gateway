"""One conversational reply to a final transcript, on a dedicated Muse session."""
import asyncio
import json
from contextlib import aclosing, asynccontextmanager

from .client import MuseClient, detect_promise, _done_is_commentary
from .turn_policy import pending_file_work


async def _speak(client, text, send):
    """Forward aligned PCM16 as soon as available. Never repeat a voice POST."""
    await client._connect_restored()
    stream = None
    waiter = client._register(lambda r: stream is None or r.stream_id in (0, stream))
    started = False
    tail = b""
    total = 0
    try:
        async with asyncio.timeout(30):
            stream = await client._send("POST", "/api/voice/speak",
                                        json.dumps({"text": text}).encode())
            while True:
                frame = await waiter.queue.get()
                if waiter.dropped or (frame.kind == "reset" and frame.stream_id in (0, stream)):
                    raise ValueError
                if frame.stream_id != stream:
                    continue
                if not started:
                    if frame.kind != "response" or frame.status != 200:
                        raise ValueError
                    started = True
                elif frame.kind != "body_chunk":
                    raise ValueError
                total += len(frame.body)
                if total > 4194304 or (frame.end_body and (not total or total % 2)):
                    raise ValueError
                data = tail + frame.body
                size = len(data) - len(data) % 2
                tail = data[size:]
                for offset in range(0, size, 24000):
                    await asyncio.wait_for(send(data[offset:min(size, offset + 24000)]), 5)
                if frame.end_body:
                    return
    finally:
        client._unregister(waiter)


async def _answer(ws, client, session, transcript, spoken):
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 4000:
        raise ValueError
    sid = await session
    prompt = ("Voz: responda direto no idioma da pessoa, de preferência em até oito "
              "palavras. Sem introdução, emojis, ferramentas ou ações externas.\n"
              + transcript)
    text = ""
    completed = False
    async with aclosing(client.chat(sid, prompt, timeout=50, idle_timeout=30,
                                    _retries=0)) as events:
        async for event in events:
            kind = event.get("event")
            payload = event.get("payload") or {}
            if kind in ("client.invoke", "delta.stream_truncated", "error", "delta.error"):
                raise ValueError
            if kind == "delta.text_append":
                if completed or not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
                    raise ValueError
                text += payload.get("text", "")
                if len(text) > 1200:
                    raise ValueError
            if kind == "delta.message_done":
                if completed or payload.get("status") != "completed" or _done_is_commentary(event):
                    raise ValueError
                completed = True
    text = text.strip()
    if not completed or not text or detect_promise(text) or pending_file_work(text):
        raise ValueError
    if not spoken:
        await ws.send_json({"type": "reply", "text": text})
        return {"type": "reply_done"}
    await ws.send_json({"type": "reply", "text": text, "encoding": "PCM_24KHZ"})
    await _speak(client, text, ws.send_bytes)
    return {"type": "audio_done"}


@asynccontextmanager
async def chat_session(cookies_file):
    """Keep a single chat private to this authenticated WebSocket."""
    client = MuseClient(cookies_file)
    session = asyncio.create_task(client.open_session())
    try:
        yield client, session
    finally:
        session.cancel()
        await asyncio.gather(session, return_exceptions=True)
        await client.close()


async def conversation(ws, chat, relay, *, spoken=True):
    client, session = chat
    tasks = []
    try:
        result = await relay()
        if result["type"] != "final":
            return result
        await ws.send_json(result)
        incoming = asyncio.create_task(ws.receive())
        answer = asyncio.create_task(_answer(ws, client, session, result["text"], spoken))
        tasks.extend((incoming, answer))
        done, _ = await asyncio.wait((incoming, answer), timeout=90,
                                     return_when=asyncio.FIRST_COMPLETED)
        if incoming in done:
            message = incoming.result()
            if message["type"] == "websocket.disconnect":
                from fastapi import WebSocketDisconnect
                raise WebSocketDisconnect
            raw = message.get("text") or ""
            if len(raw) <= 128 and json.loads(raw) == {"type": "cancel"}:
                return {"type": "cancelled"}
            raise ValueError
        if answer not in done:
            raise TimeoutError
        return answer.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
