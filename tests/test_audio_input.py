"""Testes sintéticos de muse.audio_input (+ amostras reais, se existirem)."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path

from muse.audio_input import AUDIO_MIMES, MAX_AUDIO_BYTES, validate_audio


def make_wav(form: bytes = b"WAVE") -> bytes:
    fmt = struct.pack("<HHIIHH", 1, 1, 22050, 44100, 2, 16)
    payload = b"\x00\x00" * 100
    body = (b"fmt " + struct.pack("<I", len(fmt)) + fmt
            + b"data" + struct.pack("<I", len(payload)) + payload)
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + form + body


def make_id3v2(payload: bytes = b"\x00" * 20) -> bytes:
    size = len(payload)
    synchsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F,
                       (size >> 7) & 0x7F, size & 0x7F])
    return b"ID3\x03\x00\x00" + synchsafe + payload


def make_mp3() -> bytes:
    # MPEG1 Layer III, 128 kbps, 44100 Hz -> frame de 417 bytes.
    frame = b"\xff\xfb\x90\x00" + bytes(417 - 4)
    return make_id3v2() + frame * 3


def make_aac() -> bytes:
    # ADTS: LC, 44100 Hz, 2 canais, frame de 32 bytes.
    frame = bytes([0xFF, 0xF1, 0x50, 0x80, 0x04, 0x1F, 0xFC]) + bytes(25)
    assert len(frame) == 32
    return frame * 3


def box(box_type: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


def make_trak(handler: bytes, codec: bytes) -> bytes:
    hdlr = box(b"hdlr", bytes(8) + handler + bytes(12))
    entry = struct.pack(">I4s", 16, codec) + bytes(8)
    stsd = box(b"stsd", bytes(4) + struct.pack(">I", 1) + entry)
    mdia = box(b"mdia", hdlr + box(b"minf", box(b"stbl", stsd)))
    return box(b"trak", mdia)


def make_m4a(major: bytes = b"M4A ", traks: bytes | None = None) -> bytes:
    ftyp = box(b"ftyp", major + struct.pack(">I", 0) + b"M4A isom")
    if traks is None:
        traks = make_trak(b"soun", b"mp4a")
    return ftyp + box(b"mdat", bytes(64)) + box(b"moov", traks)


def _ogg_crc(page: bytes) -> int:
    crc = 0
    for byte in page:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 \
                else (crc << 1) & 0xFFFFFFFF
    return crc


def ogg_page(seq: int, header_type: int, granule: int,
             segments: list[bytes], serial: int = 0x1234) -> bytes:
    table = bytes(len(s) for s in segments)
    header = struct.pack("<4sBBqIIIB", b"OggS", 0, header_type, granule,
                         serial, seq, 0, len(segments)) + table
    page = header + b"".join(segments)
    crc = _ogg_crc(page)
    return page[:22] + struct.pack("<I", crc) + page[26:]


def make_ogg_vorbis() -> bytes:
    ident = bytearray(30)
    ident[:7] = b"\x01vorbis"
    ident[11] = 2
    struct.pack_into("<I", ident, 12, 44100)
    ident[29] = 1
    return (ogg_page(0, 0x02, 0, [bytes(ident)])
            + ogg_page(1, 0x00, 0, [b"\x03vorbis" + bytes(16),
                                    b"\x05vorbis" + bytes(16)])
            + ogg_page(2, 0x04, 44100, [bytes(100)]))


def make_ogg_opus() -> bytes:
    head = (b"OpusHead" + bytes([1, 2]) + struct.pack("<HIhB", 3840, 48000, 0, 0))
    return (ogg_page(0, 0x02, 0, [head])
            + ogg_page(1, 0x00, 0, [b"OpusTags" + bytes(16)])
            + ogg_page(2, 0x04, 48000, [bytes(100)]))


def make_flac() -> bytes:
    packed = (24000 << 44) | (15 << 36) | 1024
    streaminfo = (struct.pack(">HH", 1024, 1024) + bytes(6)
                  + struct.pack(">Q", packed) + bytes(16))
    assert len(streaminfo) == 34
    metadata = bytes([0x80]) + len(streaminfo).to_bytes(3, "big") + streaminfo
    # One actual 1024-sample mono silence frame, including its CRC-8/CRC-16.
    return b"fLaC" + metadata + bytes.fromhex("fff8a708007c000000fd70")


SYNTHETIC = {
    "audio/wav": make_wav(),
    "audio/mpeg": make_mp3(),
    "audio/mp4": make_m4a(),
    "audio/ogg": make_ogg_vorbis(),
    "audio/flac": make_flac(),
    "audio/aac": make_aac(),
    "audio/opus": make_ogg_opus(),
}

class ContractTest(unittest.TestCase):
    def test_contract(self):
        self.assertIsInstance(AUDIO_MIMES, frozenset)
        self.assertEqual(MAX_AUDIO_BYTES, 10 * 1024 * 1024)
        for mime in SYNTHETIC:
            self.assertIn(mime, AUDIO_MIMES)

    def test_valid_synthetic_each_format(self):
        for mime, data in SYNTHETIC.items():
            with self.subTest(mime=mime):
                self.assertIsNone(validate_audio(data, mime))

    def test_aliases_case_and_parameters(self):
        validate_audio(SYNTHETIC["audio/wav"], "Audio/X-WAV")
        validate_audio(SYNTHETIC["audio/mpeg"], "audio/mp3")
        validate_audio(SYNTHETIC["audio/mp4"], "audio/x-m4a")
        validate_audio(SYNTHETIC["audio/ogg"], "audio/vorbis")
        validate_audio(SYNTHETIC["audio/opus"], "audio/ogg; codecs=opus")
        validate_audio(SYNTHETIC["audio/flac"], "audio/x-flac")

    def test_rejects_empty_oversize_and_bad_types(self):
        for data, mime in [(b"", "audio/wav"),
                           (bytes(MAX_AUDIO_BYTES + 1), "audio/wav"),
                           ("não-bytes", "audio/wav"),
                           (SYNTHETIC["audio/wav"], None),
                           (SYNTHETIC["audio/wav"], "video/mp4"),
                           (SYNTHETIC["audio/opus"], "audio/webm"),
                           (SYNTHETIC["audio/wav"], "application/octet-stream")]:
            with self.subTest(mime=mime):
                with self.assertRaises(ValueError):
                    validate_audio(data, mime)  # type: ignore[arg-type]

    def test_fake_mime_cross_matrix(self):
        for real_mime, data in SYNTHETIC.items():
            for declared in SYNTHETIC:
                if declared == real_mime:
                    continue
                if real_mime == "audio/opus" and declared == "audio/ogg":
                    continue  # Opus em OGG também é audio/ogg válido
                with self.subTest(real=real_mime, declared=declared):
                    with self.assertRaises(ValueError):
                        validate_audio(data, declared)

    def test_garbage_for_each_mime(self):
        for mime in SYNTHETIC:
            with self.subTest(mime=mime):
                with self.assertRaises(ValueError):
                    validate_audio(b"lixo" * 64, mime)


class TruncationTest(unittest.TestCase):
    def test_flac_crc(self):
        data = make_flac()
        for broken in (data[:-1], data[:-2], data[:-1] + b"\xff"):
            with self.assertRaises(ValueError):
                validate_audio(broken, "audio/flac")

    def test_truncated_each_format(self):
        for mime, data in SYNTHETIC.items():
            with self.subTest(mime=mime):
                with self.assertRaises(ValueError):
                    validate_audio(data[:-10], mime)

    def test_header_only(self):
        cases = [
            (b"RIFF" + bytes(40), "audio/wav"),
            (make_id3v2(), "audio/mpeg"),
            (SYNTHETIC["audio/mp4"][:28], "audio/mp4"),
            (SYNTHETIC["audio/flac"][:42], "audio/flac"),  # só metadata
            (SYNTHETIC["audio/aac"][:7], "audio/aac"),
        ]
        for data, mime in cases:
            with self.subTest(mime=mime):
                with self.assertRaises(ValueError):
                    validate_audio(data, mime)

    def test_ogg_without_eos_and_bad_crc(self):
        opus = SYNTHETIC["audio/opus"]
        first_pages = opus[:len(opus) - (27 + 1 + 100)]  # sem página EOS
        with self.assertRaises(ValueError):
            validate_audio(first_pages, "audio/opus")
        corrupted = bytearray(opus)
        corrupted[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            validate_audio(bytes(corrupted), "audio/opus")


class VideoRejectionTest(unittest.TestCase):
    def test_avi_as_wav(self):
        with self.assertRaises(ValueError):
            validate_audio(make_wav(form=b"AVI "), "audio/wav")

    def test_mp4_with_video_track_as_m4a(self):
        traks = make_trak(b"soun", b"mp4a") + make_trak(b"vide", b"avc1")
        with self.assertRaises(ValueError):
            validate_audio(make_m4a(traks=traks), "audio/mp4")

    def test_video_brands_as_m4a(self):
        for brand in (b"M4V ", b"qt  ", b"avc1"):
            with self.subTest(brand=brand):
                with self.assertRaises(ValueError):
                    validate_audio(make_m4a(major=brand), "audio/mp4")

    def test_soun_track_with_video_codec(self):
        with self.assertRaises(ValueError):
            validate_audio(make_m4a(traks=make_trak(b"soun", b"avc1")),
                           "audio/mp4")

    def test_webm_as_opus(self):
        webm = bytes.fromhex("1a45dfa3") + bytes(200)
        for mime in ("audio/opus", "audio/ogg", "audio/mp4"):
            with self.subTest(mime=mime):
                with self.assertRaises(ValueError):
                    validate_audio(webm, mime)

    def test_ogg_theora_as_ogg(self):
        theora = (ogg_page(0, 0x02, 0, [b"\x80theora" + bytes(35)])
                  + ogg_page(1, 0x04, 30, [bytes(100)]))
        with self.assertRaises(ValueError):
            validate_audio(theora, "audio/ogg")
