import base64
import datetime as dt
import ipaddress
import json
import re
import secrets
import string
from pathlib import Path

import thriftpy2
from thriftpy2.protocol.compact import TCompactProtocol
from thriftpy2.transport.memory import TMemoryBuffer
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from aiortc import RTCSessionDescription, sdp

wire = thriftpy2.load(str(Path(__file__).with_suffix(".thrift")), module_name="ullc_thrift")
BOT = "156025504001094"


def pack(*objects):
    buf = TMemoryBuffer()
    codec = TCompactProtocol(buf)
    for item in objects:
        item.write(codec)
    return buf.getvalue()


def text(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def temporary_identity():
    # New, single-call peer identity. Never read a host key or persist it.
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "ullc")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().issuer_name(name).subject_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-dt.timedelta(minutes=1))
            .not_valid_after(now+dt.timedelta(days=1)).sign(key, hashes.SHA256()))
    return key, cert


def random_text(size):
    return "".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(size))


def public(value):
    ip = ipaddress.ip_address(value)
    if not ip.is_global or ip.is_multicast or "%" in str(ip):
        raise ValueError
    return str(ip)


class Negotiation:
    def __init__(self, session, thread, endpoint):
        self.session = session
        self.thread = thread
        self.transaction = secrets.randbelow(2147483647)+1
        self.port = endpoint["port"]
        self.host = endpoint["host"]
        if (endpoint.get("enable_media_to_cosmos") is not True
                or type(self.port) != int or not 1 <= self.port <= 65535
                or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}",self.host)):
            raise ValueError
        self.target = {"HATCH":8, "META_AI":2}[endpoint["vip_type"]]
        self.remote_id = random_text(16)
        self.remote_pwd = random_text(24)
        self.fingerprint = None

    def build(self, offer):
        if self.fingerprint is not None:
            raise RuntimeError("single use")
        audio = sdp.SessionDescription.parse(offer.sdp).media[0]
        fingerprint = next(f for f in audio.dtls.fingerprints if f.algorithm == "sha-256")
        key, cert = temporary_identity()
        self.fingerprint = ":".join(f"{b:02X}" for b in cert.fingerprint(hashes.SHA256()))
        pem = serialization.Encoding.PEM
        identity = wire.Credentials(
            localPwd=audio.ice.password, remotePwd=self.remote_pwd,
            ephemeralKey=key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()).decode())
        meta = dict(entry_point="user_initiated",call_trigger="user_initiated",
                    is_experimental_mode="0",psi_enabled="0",psi_per_query_opt_in_enabled="0",
                    video_embodiment_enabled="0",use_case="26",bot_id=BOT,
                    enable_genai_unified_response="true")
        join = wire.Join(localId=audio.ice.usernameFragment,remoteId=self.remote_id,
                         credentials=identity,fingerprint="sha-256 "+fingerprint.value,
                         certificate=cert.public_bytes(pem).decode(),vip=self.host,
                         messages=[wire.App(topic="joining_context",payload=text(
                             dict(peer_id=BOT,is_meta_ai_call=True))),
                             wire.App(topic="meta_ai_session_metadata",payload=text(meta))],
                         mode=1,audio=1,video=0,target=self.target,dtlsInStun=False,
                         params=pack(wire.Session(purpose=26,bot=BOT,entry="ecto_voice_ai",
                                                  thread=self.thread)), purpose=26)
        buf = pack(wire.Header(session=self.session,transaction=self.transaction),
                   wire.Body(request=join))
        return base64.b64encode(buf).decode()

    def accept(self, payload):
        if not self.fingerprint or not isinstance(payload,str) or not 0<len(payload)<=32768:
            raise ValueError
        buf = TMemoryBuffer(base64.b64decode(payload,validate=True))
        codec = TCompactProtocol(buf)
        header, body = wire.Header(),wire.Body()
        header.read(codec)
        body.read(codec)
        if (header.transaction != self.transaction or header.session not in (None,"",self.session)
                or body.response is None or body.request is not None or buf.read(1)):
            raise ValueError
        answer = body.response
        if answer.ssrc not in (None,100):
            raise ValueError
        if answer.remoteId:
            if not re.fullmatch("[A-Za-z0-9+/]{4,256}",answer.remoteId):
                raise ValueError
            self.remote_id = answer.remoteId
        return [public(ip) for ip in (answer.ipv4,answer.ipv6) if ip]

    def description(self, addresses):
        if not self.fingerprint or not addresses:
            raise ValueError
        candidates = [f"a=candidate:{i} 1 udp 2122252032 {public(ip)} {self.port} typ host"
                      for i,ip in enumerate(addresses,1)]
        common = ["c=IN IP4 0.0.0.0",*candidates,"a=end-of-candidates",
                  "a=ice-ufrag:"+self.remote_id,"a=ice-pwd:"+self.remote_pwd,
                  "a=fingerprint:sha-256 "+self.fingerprint,"a=setup:passive"]
        lines = ["v=0","o=- 1 3 IN IP4 127.0.0.1","s=-","t=0 0","a=group:BUNDLE 0 1",
                 "a=ice-lite",f"m=audio {self.port} UDP/TLS/RTP/SAVPF 111",*common,
                 "a=mid:0","a=sendrecv","a=rtcp-mux","a=rtpmap:111 opus/48000/2",
                 "a=fmtp:111 minptime=10","a=rtcp-fb:111 nack",
                 "a=extmap:1 urn:ietf:params:rtp-hdrext:ssrc-audio-level",
                 "a=extmap:3 urn:ietf:params:rtp-hdrext:sdes:mid",
                 "a=msid:conversation_bot conversation_bot_audio",
                 "a=ssrc:200 cname:conversation_bot_audio",
                 f"m=application {self.port} UDP/DTLS/SCTP webrtc-datachannel",*common,
                 "a=mid:1","a=sctp-port:5000","a=max-message-size:262144"]
        return RTCSessionDescription(sdp="\r\n".join(lines)+"\r\n",type="answer")
