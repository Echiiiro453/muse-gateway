"""Local, authenticated, opt-in WebSocket for unfiltered Muse audio."""
import asyncio
import json
import sys
from contextlib import suppress

from fastapi import WebSocketDisconnect

START = {"type": "start", "encoding": "PCM_24KHZ", "unfiltered": True}


async def _transport(path, incoming, outgoing):
    from .rtc.call import transport
    await transport(path, incoming, outgoing)


def control(msg):
    if msg["type"] == "websocket.disconnect":
        raise WebSocketDisconnect
    text = msg.get("text") or ""
    if len(text) > 128:
        raise ValueError
    return json.loads(text)


async def serve(ws, path, authorized):
    await ws.accept()
    incoming, outgoing = asyncio.Queue(10), asyncio.Queue(32)
    tasks = []
    status = "invalid_input"
    try:
        start = control(await asyncio.wait_for(ws.receive(), 10))
        if start != START or start["unfiltered"] is not True or not authorized():
            raise ValueError
        status = "native_unavailable"
        if sys.byteorder != "little":
            raise RuntimeError
        worker = asyncio.create_task(_transport(path, incoming, outgoing))
        reader = asyncio.create_task(ws.receive())
        audio = asyncio.create_task(outgoing.get())
        tasks = [worker, reader, audio]
        clock = asyncio.get_running_loop().time
        started = None
        deadline = clock() + 105
        frames = 0
        while clock() < deadline:
            await asyncio.wait(tasks, timeout=1, return_when=asyncio.FIRST_COMPLETED)
            if worker.done() or not authorized():
                break
            if reader.done():
                msg = reader.result()
                data = msg.get("bytes")
                if data is None:
                    status = "invalid_input"
                    if control(msg) == {"type": "cancel"}:
                        status = "cancelled"
                    break
                frames += 1
                if (started is None or len(data) != 1920 or frames > 4500
                        or frames*.04 > clock()-started+.4):
                    status = "invalid_input"
                    break
                incoming.put_nowait(data)
                tasks[1] = reader = asyncio.create_task(ws.receive())
            if audio.done():
                block = audio.result()
                if block is None:
                    started = clock()
                    deadline = started + 180
                    await asyncio.wait_for(ws.send_json({**START, "type": "ready"}), 3)
                else:
                    await asyncio.wait_for(ws.send_bytes(block), 2)
                tasks[2] = audio = asyncio.create_task(outgoing.get())
        else:
            status = "timeout"
    except WebSocketDisconnect:
        return
    except TimeoutError:
        status = "timeout"
    except Exception:
        pass
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            result = await asyncio.gather(*tasks, return_exceptions=True)
            if isinstance(result[0], Exception):
                status = "native_unavailable"
    with suppress(Exception):
        ok = status == "cancelled"
        await ws.send_json({"type": "cancelled"} if ok else {"type": "error", "code": status})
        await ws.close(code=1000 if ok else 1008 if status == "invalid_input" else 1011)
