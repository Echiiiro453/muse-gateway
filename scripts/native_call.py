"""Conversa nativa sem filtro; exige autorização explícita para o microfone."""
import argparse
import asyncio
import getpass
import inspect
import json
import logging
import os
import sys
import time
from array import array

from websockets.asyncio.client import connect


async def talk(ws, mic, speaker, seconds):
    muted_until = 0

    async def upload():
        nonlocal muted_until
        frames = 0
        while seconds is None or frames < seconds * 25:
            data, overflow = await asyncio.to_thread(mic.read, 960)
            frame = bytes(data)
            if overflow or len(frame) != 1920:
                raise RuntimeError
            if sum(x*x for x in array("h", frame)) > 68000 * 960:
                muted_until = time.monotonic() + .2
            await ws.send(frame)
            frames += 1
        await ws.send('{"type":"cancel"}')

    async def listen():
        async for block in ws:
            if isinstance(block, str):
                if json.loads(block) == {"type": "cancelled"}:
                    return
                raise RuntimeError
            if not block or len(block) > 3840 or len(block) % 2:
                raise RuntimeError
            if time.monotonic() >= muted_until:
                await asyncio.to_thread(speaker.write, block)
        raise RuntimeError

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(upload())
        tasks.create_task(listen())


async def main(opts):
    import sounddevice as sd
    sd.check_input_settings(channels=1, samplerate=24000, dtype="int16")
    sd.check_output_settings(channels=1, samplerate=24000, dtype="int16")
    key = os.getenv("MUSE_API_KEY") or getpass.getpass("Chave local do Gateway: ")
    logger = logging.Logger("native.private")
    logger.disabled = True
    extra = {"proxy": None} if "proxy" in inspect.signature(connect).parameters else {}
    async with connect(f"ws://127.0.0.1:{opts.port}/v1/realtime/native",
                       additional_headers={"Authorization": "Bearer " + key},
                       logger=logger, close_timeout=3, **extra) as ws:
        try:
            await ws.send(json.dumps({"type": "start", "encoding": "PCM_24KHZ", "unfiltered": True}))
            if json.loads(await asyncio.wait_for(ws.recv(), 110)) != {
                    "type": "ready", "encoding": "PCM_24KHZ", "unfiltered": True}:
                raise RuntimeError
            print("Microfone ligado. Use fones. Ctrl+C encerra.", flush=True)
            async with asyncio.timeout(None if opts.seconds is None else opts.seconds + 20):
                with sd.RawOutputStream(channels=1, samplerate=24000, dtype="int16") as speaker, \
                        sd.RawInputStream(channels=1, samplerate=24000, dtype="int16") as mic:
                    await talk(ws, mic, speaker, opts.seconds)
        except asyncio.CancelledError:
            await ws.send('{"type":"cancel"}')
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mic", action="store_true", required=True,
                        help="Enviar o microfone à Meta durante a chamada")
    parser.add_argument("--unfiltered", action="store_true", required=True,
                        help="Aceitar áudio nativo sem filtro de preâmbulos")
    parser.add_argument("--seconds", type=int, help="Duração opcional; padrão: até Ctrl+C")
    parser.add_argument("--port", type=int, default=18081)
    args = parser.parse_args()
    if (args.seconds is not None and args.seconds < 1) or not 1 <= args.port <= 65535 or sys.byteorder != "little":
        parser.error("Use duração positiva, porta válida e máquina little-endian")
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        sys.exit("Chamada encerrada.")
    except Exception:
        sys.exit("Chamada indisponível. Confira o Gateway, a chave e os dispositivos.")
