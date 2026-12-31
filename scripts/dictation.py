"""Local dictation example. Reads a PCM WAV or an explicitly selected microphone."""
import argparse
import asyncio
import getpass
import inspect
import json
import logging
import os
import sys
import wave
from contextlib import aclosing
from collections import deque

from websockets.asyncio.client import connect


class PauseDetector:
    """Optional energy endpoint for 40 ms PCM16 blocks, not a speech classifier."""

    def __init__(self, pause_ms, threshold_db):
        self.limit = (pause_ms + 39) // 40
        self.threshold = 32768 ** 2 * 10 ** (threshold_db / 10)
        self.recent = deque(maxlen=6)
        self.started = False
        self.quiet = 0

    def stop(self, data):
        samples = memoryview(data).cast("h")
        active = sum(x * x for x in samples) >= len(samples) * self.threshold
        self.recent.append(active)
        self.started |= sum(self.recent) >= 3
        self.quiet = 0 if active else self.quiet + 1
        return self.started and self.quiet >= self.limit


def _enter_pressed():
    import msvcrt
    return msvcrt.kbhit() and msvcrt.getwch() == "\r"


async def chunks(args):
    pause = getattr(args, "pause_ms", None)
    manual = getattr(args, "enter", False)
    fast = pause or manual or getattr(args, "reply", False) or getattr(args, "reply_local", False)
    frames = 640 if fast else 1600
    if args.wav is not None:
        with wave.open(args.wav, "rb") as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                raise ValueError("Use WAV PCM16 mono a 16000 Hz.")
            if not 0 < audio.getnframes() <= 180 * 16000:
                raise ValueError("Duração inválida (máximo: 180 s).")
            clock = asyncio.get_running_loop().time
            start = clock()
            while data := audio.readframes(frames):
                await asyncio.sleep(max(0, start + audio.tell() / 16000 - clock()))
                yield data
    else:
        import sounddevice

        if sys.byteorder != "little":
            raise ValueError("O exemplo de microfone exige little-endian.")
        detector = PauseDetector(pause, args.threshold_db) if pause else None
        with sounddevice.RawInputStream(samplerate=16000, channels=1, dtype="int16") as mic:
            if manual:
                print("Gravando. Pressione Enter ao terminar.", file=sys.stderr, flush=True)
            for _ in range(args.mic * (16000 // frames)):
                data, overflow = await asyncio.to_thread(mic.read, frames)
                if overflow:
                    raise RuntimeError("Falha na captura.")
                block = bytes(data)
                yield block
                if (manual and _enter_pressed()) or (detector and detector.stop(block)):
                    break


def _render_local(text):
    from win32com.client import dynamic

    voice = dynamic.Dispatch("SAPI.SpVoice")
    voices = voice.GetVoices("Language=416")
    if not voices.Count:
        raise RuntimeError("Instale uma voz pt-BR no Windows.")
    voice.Voice = voices.Item(0)
    audio = dynamic.Dispatch("SAPI.SpMemoryStream")
    audio.Format.Type = 26  # SAFT24kHz16BitMono
    voice.AudioOutputStream = audio
    if text is None:
        return
    voice.Speak(text, 16)  # SVSFIsNotXML: treat provider output as plain text.
    data = bytes(audio.GetData())
    if not data or len(data) % 2 or len(data) > 4194304:
        raise RuntimeError("Falha na síntese local.")
    return data


def _local_pcm(text):
    import pythoncom

    pythoncom.CoInitialize()
    try:
        return _render_local(text)
    finally:
        pythoncom.CoUninitialize()


async def local_voice(text):
    if text is not None and (not text.strip() or len(text) > 1200 or "\0" in text):
        raise ValueError
    return await asyncio.wait_for(asyncio.to_thread(_local_pcm, text), 10)


async def stream(ws, args, synth=None):
    voice = getattr(args, "reply", False)
    start = {"type": "start", "encoding": "PCM_16KHZ"}
    if synth:
        start["reply"] = "text"
    elif voice:
        start["reply"] = "voice"
    count = getattr(args, "turns", 1)
    if count > 1:
        start["turns"] = count
    for index in range(count):
        await ws.send(json.dumps({"type": "next"} if index else start))
        await _turn(ws, args, synth, voice)


async def _turn(ws, args, synth, voice):
    ready = json.loads(await asyncio.wait_for(ws.recv(), 45))
    if ready != {"type": "ready", "encoding": "PCM_16KHZ"}:
        raise RuntimeError("Ditado indisponível.")

    async def upload():
        async with aclosing(chunks(args)) as source:
            async for data in source:
                await ws.send(data)
        await ws.send('{"type":"finish"}')

    async def receive():
        while True:
            event = json.loads(await asyncio.wait_for(ws.recv(), 200))
            if event.get("type") not in ("partial", "final"):
                raise RuntimeError("Ditado interrompido.")
            text = "".join(c if c.isprintable() else " " for c in event["text"])
            if event["type"] == "final":
                print(text, flush=True)
                if voice or synth:
                    await play_reply(ws, synth, manual=getattr(args, "enter", False))
                return
            print("Parcial:", text, file=sys.stderr, flush=True)

    async with asyncio.TaskGroup() as group:
        group.create_task(upload())
        group.create_task(receive())


async def play_reply(ws, synth=None, *, manual=False):
    import sounddevice

    # Open the device while the chat is still generating its answer.
    with sounddevice.RawOutputStream(samplerate=24000, channels=1, dtype="int16") as output:
        muted = False

        async def play(pcm):
            nonlocal muted
            if not manual:
                await asyncio.to_thread(output.write, pcm)
                return
            for pos in range(0, len(pcm), 1920):
                if muted:
                    return
                if _enter_pressed():
                    muted = True
                    output.abort()
                    return
                await asyncio.to_thread(output.write, pcm[pos:pos + 1920])

        reply = json.loads(await asyncio.wait_for(ws.recv(), 95))
        if reply.get("type") != "reply" or reply.get("encoding") != (None if synth else "PCM_24KHZ"):
            raise RuntimeError("Resposta indisponível.")
        print("Muse:", "".join(c if c.isprintable() else " " for c in reply["text"]),
              file=sys.stderr, flush=True)
        if synth:
            pcm = await synth(reply["text"])
            await play(pcm)
            if json.loads(await asyncio.wait_for(ws.recv(), 10)) != {"type": "reply_done"}:
                raise RuntimeError("Resposta interrompida.")
            return
        while True:
            msg = await asyncio.wait_for(ws.recv(), 35)
            if isinstance(msg, bytes) and msg and len(msg) % 2 == 0:
                await play(msg)
            elif isinstance(msg, str) and json.loads(msg) == {"type": "audio_done"}:
                return
            else:
                raise RuntimeError("Áudio interrompido.")


async def main(args):
    if args.reply_local:
        if sys.platform != "win32":
            raise RuntimeError("Voz local disponível apenas no Windows.")
        import pythoncom  # Initialize COM on the main thread before starting workers.
        await local_voice(None)
    if args.reply or args.reply_local:
        import sounddevice
        if sys.byteorder != "little":
            raise ValueError("A reprodução exige little-endian.")
        sounddevice.check_output_settings(samplerate=24000, channels=1, dtype="int16")
    key = os.getenv("MUSE_API_KEY") or getpass.getpass("Chave local do Gateway: ")
    quiet = logging.Logger("dictation.private")
    quiet.disabled = True
    options = {"proxy": None} if "proxy" in inspect.signature(connect).parameters else {}
    async with connect(f"ws://127.0.0.1:{args.port}/v1/realtime",
                       additional_headers={"Authorization": "Bearer " + key},
                       logger=quiet, close_timeout=2, **options) as ws:
        try:
            await stream(ws, args, local_voice if args.reply_local else None)
        except asyncio.CancelledError:
            await ws.send('{"type":"cancel"}')
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18081)
    parser.add_argument("--turns", type=int, default=1, help="1 a 6 turnos no mesmo chat")
    ending = parser.add_mutually_exclusive_group()
    ending.add_argument("--pause-ms", type=int, metavar="MS",
                        help="Encerrar o microfone após pausa de 240 a 3000 ms")
    ending.add_argument("--enter", action="store_true",
                        help="Enviar ao pressionar Enter no console Windows")
    parser.add_argument("--threshold-db", type=int, default=-42, metavar="DBFS",
                        help="Limiar da pausa, de -65 a -15 dBFS (padrão: -42)")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--reply", action="store_true", help="Responder com a voz do Muse")
    output.add_argument("--reply-local", action="store_true",
                        help="Ler a resposta do Muse com uma voz do Windows (pt-BR)")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--wav")
    source.add_argument("--mic", type=int, metavar="SEGUNDOS")
    args = parser.parse_args()
    if not 1 <= args.turns <= 6 or (args.turns > 1 and not (
            args.mic and (args.reply or args.reply_local))):
        parser.error("--turns: 1 a 6; conversa exige --mic e --reply ou --reply-local")
    if args.mic is not None and not 1 <= args.mic <= 180:
        parser.error("--mic: 1 a 180 segundos")
    if args.pause_ms is not None and (not args.mic or not 240 <= args.pause_ms <= 3000):
        parser.error("--pause-ms: 240 a 3000 ms, somente com --mic")
    if args.enter and (not args.mic or sys.platform != "win32" or not sys.stdin.isatty()):
        parser.error("--enter exige --mic e console Windows interativo")
    if not -65 <= args.threshold_db <= -15:
        parser.error("--threshold-db: -65 a -15 dBFS")
    if not 1 <= args.port <= 65535:
        parser.error("porta inválida")
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        sys.exit("Cancelado.")
    except Exception:
        sys.exit("Falha no ditado. Confira Gateway, chave, áudio e sounddevice. "
                 "Para --reply-local use Windows com pywin32 e voz pt-BR.")
