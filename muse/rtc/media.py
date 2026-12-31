"""Audio-only WebRTC transport for the Muse native voice experiment."""
import asyncio
from fractions import Fraction

import av
from aiortc import (AudioStreamTrack, RTCConfiguration, RTCBundlePolicy,
                    RTCPeerConnection, RTCRtpSender, RTCSessionDescription, sdp)
from aiortc.mediastreams import MediaStreamError


class Source(AudioStreamTrack):
    def __init__(self):
        super().__init__()
        self.blocks = asyncio.Queue(600)
        self.pts = 0
        self.clock = None
        self.active = False

    def write(self, pcm):
        if not pcm or len(pcm) % 2 or len(pcm) > 576000:
            raise ValueError("expected up to 12s mono 24kHz PCM16")
        if self.blocks.qsize() + (len(pcm)+959)//960 > self.blocks.maxsize:
            raise BufferError
        for i in range(0, len(pcm), 960):
            self.blocks.put_nowait(pcm[i:i+960].ljust(960, b"\0"))

    async def recv(self):
        if self.readyState != "live":
            raise MediaStreamError
        now = asyncio.get_running_loop().time
        if self.clock is None or now() > self.clock + .15:
            self.clock = now()
        await asyncio.sleep(max(0, self.clock - now()))
        self.clock += .02
        frame = av.AudioFrame(format="s16", layout="mono", samples=480)
        frame.planes[0].update(self.blocks.get_nowait() if self.active and not self.blocks.empty() else bytes(960))
        frame.sample_rate = 24000
        frame.time_base = Fraction(1, 24000)
        frame.pts = self.pts
        self.pts += 480
        return frame


class Peer:
    def __init__(self, ssrc=100):
        self.pc = RTCPeerConnection(RTCConfiguration(
            iceServers=[], bundlePolicy=RTCBundlePolicy.MAX_BUNDLE))
        self.source = Source()
        self.transceiver = self.pc.addTransceiver(self.source, direction="sendrecv")
        self.transceiver.setCodecPreferences([
            c for c in RTCRtpSender.getCapabilities("audio").codecs
            if c.mimeType.lower() == "audio/opus"])
        self.transceiver.sender._ssrc = ssrc
        self.transceiver.receiver._set_rtcp_ssrc(ssrc)
        self.dismiss = self.pc.createDataChannel("UllcConnectionTerminated") if ssrc == 100 else None
        self.remote = asyncio.Queue(1)
        self.pc.on("track", self.remote.put_nowait)

    async def offer(self):
        parsed = sdp.SessionDescription.parse((await self.pc.createOffer()).sdp)
        audio = parsed.media[0]
        codec, = audio.rtp.codecs
        codec.payloadType = 111
        audio.fmt = [111]
        for extension in audio.rtp.headerExtensions:
            extension.id = 3 if extension.uri.endswith(":mid") else 1
        await self.pc.setLocalDescription(RTCSessionDescription(sdp=str(parsed), type="offer"))
        return self.pc.localDescription

    async def receive(self):
        track = await self.remote.get()
        convert = av.AudioResampler(format="s16", layout="mono", rate=24000)
        while True:
            try:
                frame = await track.recv()
            except MediaStreamError:
                return
            for f in convert.resample(frame):
                yield bytes(f.planes[0])[:2*f.samples]

    async def close(self):
        self.source.stop()
        await self.pc.close()
