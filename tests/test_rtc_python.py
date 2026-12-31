import asyncio
import math
import base64
import json
from array import array
import pytest
pytest.importorskip("aiortc")
pytest.importorskip("thriftpy2")
from muse.rtc.media import Peer
from muse.rtc import call, ullc


def tone(hz):
    return array("h", (int(11000*math.sin(i*math.tau*hz/24000)) for i in range(24000))).tobytes()


async def measure(peer, expected, wrong):
    pcm = bytearray()
    async for chunk in peer.receive():
        pcm.extend(chunk)
        if len(pcm) >= 40000:
            break
    data = array("h", pcm)[4000:18000]
    def strength(freq):
        return abs(sum(x*math.sin(i*math.tau*freq/24000) for i,x in enumerate(data))) + abs(
            sum(x*math.cos(i*math.tau*freq/24000) for i,x in enumerate(data)))
    assert len(data) == 14000 and strength(expected) > 100*max(1,strength(wrong))
    return len(pcm)


async def loopback():
    a,b = Peer(),Peer(200)
    try:
        offer = await a.offer()
        assert "a=ssrc:100 " in offer.sdp and "a=rtpmap:111 opus/48000/2" in offer.sdp
        await b.pc.setRemoteDescription(offer)
        await b.pc.setLocalDescription(await b.pc.createAnswer())
        await a.pc.setRemoteDescription(b.pc.localDescription)
        for p,hz in [(a,440),(b,770)]:
            p.source.write(tone(hz))
            p.source.active=True
        result = await asyncio.gather(measure(a,770,440),measure(b,440,770))
        assert all(p.pc.connectionState=="connected" for p in (a,b))
        print("PCM bytes received:",result)
    finally:
        await asyncio.gather(a.close(),b.close())
    assert a.pc.connectionState==b.pc.connectionState=="closed"


def test_loopback():
    async def timed():
        await asyncio.wait_for(loopback(),12)
    asyncio.run(timed())


ENDPOINT = dict(host="example.org", port=3478, vip_type="HATCH", enable_media_to_cosmos=True)


def test_ullc_compact_fixture():
    assert ullc.pack(ullc.wire.Header(session="A",transaction=1)) == bytes.fromhex("180141250200")


def test_negotiation():
    async def exchange():
        peer = Peer()
        try:
            offer = await peer.offer()
            n = ullc.Negotiation("123","synthetic",ENDPOINT)
            data = base64.b64decode(n.build(offer))
            with pytest.raises(RuntimeError):
                n.build(offer)
            codec = ullc.TCompactProtocol(ullc.TMemoryBuffer(data))
            header, body = ullc.wire.Header(), ullc.wire.Body()
            header.read(codec)
            body.read(codec)
            assert header.session == "123" and header.transaction == n.transaction
            assert body.request.purpose == 26 and body.request.audio == 1
            assert body.request.video == 0 and body.request.dtlsInStun is False
            assert body.request.fingerprint in offer.sdp
            def answer(transaction,ip):
                return base64.b64encode(ullc.pack(
                    ullc.wire.Header(session="123",transaction=transaction),
                    ullc.wire.Body(response=ullc.wire.Answer(ipv4=ip,ssrc=100)))).decode()
            for bad in ("@@@",answer(0,"8.8.8.8"),answer(n.transaction,"127.0.0.1"),
                        answer(n.transaction,"169.254.169.254")):
                with pytest.raises(ValueError):
                    n.accept(bad)
            desc=n.description(n.accept(answer(n.transaction,"8.8.8.8")))
            assert "a=ice-lite" in desc.sdp and "a=ssrc:200 " in desc.sdp
            assert "PRIVATE KEY" not in desc.sdp
        finally:
            await peer.close()
    asyncio.run(exchange())


@pytest.mark.parametrize("failure", ["timeout","partial","bad_response"])
def test_no_repeat_join(monkeypatch,failure):
    requests = []
    closed = []

    class Client:
        async def open_session(self):
            return "synthetic"

        async def request_full(self,method,path,data,**options):
            assert options["_retry"] is False
            requests.append(path)
            if method == "GET":
                return 200,json.dumps({"result":ENDPOINT}).encode(),True
            if path == "/voice/calls/join":
                if failure=="timeout":
                    raise TimeoutError
                return 200,b"{}",failure!="partial"
            return 200,b'{"ok":true}',True

        async def close(self):
            closed.append(True)

    monkeypatch.setattr(call,"MuseClient",lambda path: Client())
    with pytest.raises((TimeoutError,RuntimeError,KeyError)):
        asyncio.run(call.transport("synthetic",None,None))
    assert closed == [True]
    assert requests == ["/api/voice/calls/media-endpoint?enable_media_to_cosmos=true",
                        "/voice/calls/join","/api/voice/end-call"]
