"""Single-use, audio-only Muse call. No retries or shared chat connection."""
import asyncio
import datetime as dt
import json
import secrets
import socket
import uuid
from array import array
from contextlib import suppress

from ..client import MuseClient
from .media import Peer
from .ullc import Negotiation, public, text


def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def request(client, route, payload=None):
    status, body, complete = await client.request_full(
        "GET" if payload is None else "POST", route,
        b"" if payload is None else text(payload), timeout=16, cap=131072, _retry=False)
    if not complete or status != 200:
        raise RuntimeError("incomplete voice operation")
    data = json.loads(body)
    if data.get("ok") is False:
        raise RuntimeError("rejected voice operation")
    return data.get("result", data)


async def admit(client, peer, endpoint, identity, lifecycle):
    neg = Negotiation(identity["client_session_id"], identity["thread_id"], endpoint)
    offer = await peer.offer()
    body = dict(call_id=identity["call_id"], thread_id=identity["thread_id"],
                device="app-audio", enable_media_to_cosmos=True, call_media_type="audio",
                payload_b64=neg.build(offer))
    lifecycle.set()
    join = await request(client, "/voice/calls/join", body)
    if join.get("call") and join["call"].get("call_id") not in (None, identity["call_id"]):
        raise ValueError
    addresses = neg.accept(join["payload_b64"])
    if not addresses:
        rows = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
            neg.host, neg.port, type=socket.SOCK_DGRAM), 5)
        addresses = list(dict.fromkeys(public(row[4][0]) for row in rows))
    connected = asyncio.Event()

    @peer.pc.on("connectionstatechange")
    def changed():
        if peer.pc.connectionState in ("connected", "failed", "closed"):
            connected.set()

    await peer.pc.setRemoteDescription(neg.description(addresses))
    await asyncio.wait_for(connected.wait(), 18)
    if peer.pc.connectionState != "connected":
        raise RuntimeError("media unavailable")
    for label in ("genai_state_delivery", "genai_session_info"):
        peer.pc.createDataChannel(label)


async def exchange(peer, incoming, outgoing):
    now = asyncio.get_running_loop().time
    began = last = now()
    muted_until = 0
    heard = False
    blocks = peer.receive()
    try:
        async with asyncio.timeout(24):
            async for block in blocks:
                if active(block):
                    last = now()
                if now()-began > 4 and now()-last > 1.4:
                    break
            else:
                raise RuntimeError
        peer.source.active = True
        outgoing.put_nowait(None)

        async def send():
            nonlocal muted_until, heard
            while True:
                data = await incoming.get()
                if peer.source.blocks.qsize() > 20:
                    raise BufferError
                if active(data):
                    muted_until = now() + .18
                    heard = True
                peer.source.write(data)

        async with asyncio.TaskGroup() as group:
            group.create_task(send())
            while True:
                block = await asyncio.wait_for(anext(blocks), 15)
                if heard and now() >= muted_until:
                    outgoing.put_nowait(block)
    finally:
        await blocks.aclose()


def active(block):
    samples = array("h", block)
    return sum(v*v for v in samples) > 68000*len(samples)


async def transport(path, incoming, outgoing):
    client = MuseClient(path)
    peer = Peer()
    lifecycle = asyncio.Event()
    try:
        async with asyncio.timeout(75):
            endpoint = await request(client, "/api/voice/calls/media-endpoint?enable_media_to_cosmos=true")
            identity = dict(call_id=str(uuid.uuid4()), client_session_id=str(secrets.randbits(32)),
                            thread_id=await client.open_session(), call_started_at=timestamp())
            await admit(client, peer, endpoint, identity, lifecycle)
        await exchange(peer, incoming, outgoing)
    finally:
        try:
            if peer.dismiss.readyState == "open":
                with suppress(Exception):
                    peer.dismiss.send('{"topic":"UllcConnectionTerminated","reason":"HANGUP_CALL"}')
            if lifecycle.is_set():
                async with asyncio.timeout(18):
                    await request(client, "/api/voice/end-call", dict(identity, call_ended_at=timestamp()))
        finally:
            try:
                await peer.close()
            finally:
                await client.close()
