"""Validação estrutural de anexos de áudio (sem dependências).

`validate_audio` NÃO decodifica o áudio: confere container, headers,
comprimentos declarados e o fechamento do arquivo o bastante para separar
áudio plausível de MIME falso, mídia de vídeo e truncamento óbvio antes de
o anexo seguir para o backend. Formatos: WAV, MP3, M4A (ISOBMFF só com
trilha `soun`), OGG (Vorbis/Opus/FLAC), FLAC nativo, AAC em ADTS e Opus
em OGG. Sem subprocesso e sem libs externas.

Limitações deliberadas: o payload dos frames MP3/AAC/FLAC não é decodificado
(só headers e comprimentos que precisam fechar exatamente no fim do
arquivo); OGG encadeado (chained) ou multiplexado é rejeitado; AAC em
LATM/LOAS e M4A sem `ftyp` não são aceitos; CRC só é conferido no OGG,
que o declara por página. Para FLAC também se confere o resíduo CRC-16
do conjunto de frames.
"""

from __future__ import annotations

import struct

__all__ = ["AUDIO_MIMES", "MAX_AUDIO_BYTES", "validate_audio"]

MAX_AUDIO_BYTES = 10 * 1024 * 1024

# MIME (sem parâmetros, minúsculo) -> formato estrutural esperado.
_MIME_FORMATS = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/vnd.wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/x-mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/m4a": "m4a",
    "audio/ogg": "ogg",
    "audio/x-ogg": "ogg",
    "audio/vorbis": "vorbis",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "audio/aac": "aac",
    "audio/x-aac": "aac",
    "audio/aacp": "aac",
    "audio/opus": "opus",
    "audio/x-opus": "opus",
}

AUDIO_MIMES = frozenset(_MIME_FORMATS)


def _fail(message: str) -> None:
    raise ValueError(message)


def validate_audio(data: bytes, mime: str) -> None:
    """Retorna None se `data` é áudio estruturalmente plausível para `mime`.

    Levanta ValueError para MIME fora de AUDIO_MIMES, tamanho fora de
    1..MAX_AUDIO_BYTES, estrutura inválida/truncada ou conteúdo que não
    corresponde ao MIME declarado (inclui vídeo disfarçado de áudio).
    Parâmetros do MIME (ex.: `audio/ogg; codecs=opus`) são ignorados na
    escolha do formato, mas o conteúdo continua conferido.
    """
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        _fail("áudio deve ser bytes")
    if not data:
        _fail("áudio vazio")
    if len(data) > MAX_AUDIO_BYTES:
        _fail(f"áudio excede {MAX_AUDIO_BYTES} bytes")
    if not isinstance(mime, str):
        _fail("MIME de áudio inválido")
    normalized = mime.split(";", 1)[0].strip().lower()
    fmt = _MIME_FORMATS.get(normalized)
    if fmt is None:
        _fail(f"MIME de áudio não suportado: {normalized or mime!r}")
    if fmt == "wav":
        _validate_wav(data)
    elif fmt == "mp3":
        _validate_mp3(data)
    elif fmt == "m4a":
        _validate_m4a(data)
    elif fmt in ("ogg", "vorbis", "opus"):
        _validate_ogg(data, fmt)
    elif fmt == "flac":
        _validate_flac(data)
    else:  # aac
        _validate_aac(data)


def _id3v2_end(data: bytes, start: int = 0) -> int:
    """Fim da tag ID3v2 em `start` (ou `start` se não houver tag)."""
    if data[start:start + 3] != b"ID3":
        return start
    if len(data) - start < 10:
        _fail("tag ID3v2 truncada")
    major = data[start + 3]
    flags = data[start + 5]
    size_bytes = data[start + 6:start + 10]
    if major not in (2, 3, 4) or any(b & 0x80 for b in size_bytes):
        _fail("tag ID3v2 inválida")
    size = 0
    for b in size_bytes:
        size = (size << 7) | b
    end = start + 10 + size
    if major == 4 and flags & 0x10:  # footer presente
        end += 10
    if end > len(data):
        _fail("tag ID3v2 truncada")
    return end


# ---------------------------------------------------------------- WAV

def _validate_wav(data: bytes) -> None:
    if len(data) < 44:
        _fail("WAV truncado")
    form = data[0:4]
    if form not in (b"RIFF", b"RIFX", b"RF64") or data[8:12] != b"WAVE":
        # RIFF/AVI (vídeo) e qualquer outro form caem aqui.
        _fail("não é WAV (RIFF/WAVE esperado)")
    endian = ">" if form == b"RIFX" else "<"
    riff_size = struct.unpack_from(endian + "I", data, 4)[0]
    if riff_size in (0, 0xFFFFFFFF):  # placeholder de streaming/RF64
        riff_end = len(data)
    else:
        riff_end = 8 + riff_size
        if riff_end > len(data):
            _fail("WAV truncado (RIFF maior que o arquivo)")
        if riff_end < len(data):
            _fail("lixo após o fim do RIFF")
    fmt = None
    seen_data = False
    pos = 12
    while pos < riff_end:
        if riff_end - pos < 8:
            _fail("chunk WAV truncado")
        chunk_type = data[pos:pos + 4]
        chunk_size = struct.unpack_from(endian + "I", data, pos + 4)[0]
        payload_start = pos + 8
        if chunk_size == 0xFFFFFFFF and chunk_type == b"data":
            payload_end = riff_end  # RF64/streaming: data até o fim
            next_pos = riff_end
        else:
            payload_end = payload_start + chunk_size
            if payload_end > riff_end:
                _fail("chunk WAV truncado")
            next_pos = payload_end + (chunk_size & 1)  # chunks são pares
            if next_pos > riff_end:
                _fail("chunk WAV sem padding final")
        if chunk_type == b"fmt ":
            if fmt is not None or chunk_size < 16:
                _fail("chunk fmt WAV inválido")
            fmt = struct.unpack_from(endian + "HHIIHH", data, payload_start)
            audio_format, channels, sample_rate, _byte_rate, block_align, bits = fmt
            if audio_format == 0 or not 1 <= channels <= 64:
                _fail("fmt WAV inválido (formato/canais)")
            if sample_rate == 0 or block_align == 0:
                _fail("fmt WAV inválido (taxa/bloco)")
            if audio_format in (1, 3, 6, 7) and bits > 0:
                if block_align != channels * ((bits + 7) // 8):
                    _fail("fmt WAV inconsistente (block_align)")
        elif chunk_type == b"data":
            if fmt is None:
                _fail("WAV com data antes de fmt")
            if seen_data:
                _fail("WAV com múltiplos chunks data")
            seen_data = True
            payload = payload_end - payload_start
            if payload == 0:
                _fail("WAV sem amostras (data vazio)")
            if fmt[0] in (1, 3, 6, 7) and payload % fmt[4] != 0:
                _fail("WAV truncado no meio de um frame")
        pos = next_pos
    if fmt is None or not seen_data:
        _fail("WAV sem fmt/data")

# ---------------------------------------------------------------- MP3

_MP3_BITRATES_V1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MP3_BITRATES_V2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_MP3_SAMPLE_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000),
                     0: (11025, 12000, 8000)}


def _mp3_frame(data: bytes, pos: int) -> tuple[int, int, int]:
    """(comprimento, versão, sample_rate) do frame Layer III em `pos`."""
    if len(data) - pos < 4:
        _fail("frame MP3 truncado")
    header = struct.unpack_from(">I", data, pos)[0]
    if (header >> 21) & 0x7FF != 0x7FF:
        _fail("não é MP3 (sync ausente)")
    version = (header >> 19) & 0x3
    layer = (header >> 17) & 0x3
    if version == 1 or layer != 1:  # reservado / não é Layer III (ex.: ADTS)
        _fail("não é MP3 Layer III")
    bitrate_index = (header >> 12) & 0xF
    rate_index = (header >> 10) & 0x3
    if bitrate_index in (0, 15) or rate_index == 3:
        _fail("header MP3 inválido")
    padding = (header >> 9) & 0x1
    table = _MP3_BITRATES_V1 if version == 3 else _MP3_BITRATES_V2
    bitrate = table[bitrate_index] * 1000
    sample_rate = _MP3_SAMPLE_RATES[version][rate_index]
    coefficient = 144 if version == 3 else 72
    length = coefficient * bitrate // sample_rate + padding
    if length < 24:
        _fail("frame MP3 curto demais")
    return length, version, sample_rate


def _validate_mp3(data: bytes) -> None:
    start = _id3v2_end(data)
    # Fim candidato: arquivo inteiro ou sem a tag ID3v1 final de 128 bytes.
    ends = [len(data)]
    if len(data) - start > 128 and data[-128:-125] == b"TAG":
        ends.append(len(data) - 128)
    last_error: ValueError | None = None
    for end in ends:
        try:
            _mp3_frames_until(data, start, end)
            return
        except ValueError as exc:
            last_error = exc
    raise last_error if last_error is not None else ValueError("MP3 inválido")


def _mp3_frames_until(data: bytes, start: int, end: int) -> None:
    pos = start
    frames = 0
    stream: tuple[int, int] | None = None
    while pos < end:
        if frames and data[pos:pos + 3] == b"ID3":
            if _id3v2_end(data, pos) == end:  # tag final, sem lixo depois
                break
            _fail("lixo após os frames MP3")
        length, version, sample_rate = _mp3_frame(data, pos)
        if stream is None:
            stream = (version, sample_rate)
        elif stream != (version, sample_rate):
            _fail("MP3 com versão/taxa mudando no meio")
        if pos + length > end:
            _fail("MP3 truncado no meio de um frame")
        pos += length
        frames += 1
    if frames == 0:
        _fail("MP3 sem frames")


# ---------------------------------------------------------------- AAC

def _validate_aac(data: bytes) -> None:
    start = _id3v2_end(data)
    ends = [len(data)]
    if len(data) - start > 128 and data[-128:-125] == b"TAG":
        ends.append(len(data) - 128)
    last_error: ValueError | None = None
    for end in ends:
        try:
            _aac_frames_until(data, start, end)
            return
        except ValueError as exc:
            last_error = exc
    raise last_error if last_error is not None else ValueError("AAC inválido")


def _aac_frames_until(data: bytes, start: int, end: int) -> None:
    pos = start
    frames = 0
    stream: tuple[int, int, int] | None = None
    while pos < end:
        if end - pos < 7:
            _fail("frame AAC truncado")
        b0, b1, b2, b3, b4, b5, b6 = data[pos:pos + 7]
        if b0 != 0xFF or (b1 & 0xF6) != 0xF0:
            # Sync ADTS de 12 bits com layer=00; MP3 (layer!=00) cai fora.
            _fail("não é AAC ADTS (sync/layer)")
        protection_absent = b1 & 0x1
        profile = (b2 >> 6) & 0x3
        rate_index = (b2 >> 2) & 0xF
        channel = ((b2 & 0x1) << 2) | (b3 >> 6)
        if profile == 3 or rate_index > 12:
            _fail("header AAC inválido")
        frame_length = ((b3 & 0x3) << 11) | (b4 << 3) | (b5 >> 5)
        header_length = 7 if protection_absent else 9  # +CRC16 opcional
        if frame_length <= header_length:
            _fail("frame AAC curto demais")
        if stream is None:
            stream = (profile, rate_index, channel)
        elif stream != (profile, rate_index, channel):
            _fail("AAC com perfil/taxa/canais mudando no meio")
        if pos + frame_length > end:
            _fail("AAC truncado no meio de um frame")
        pos += frame_length
        frames += 1
    if frames == 0:
        _fail("AAC sem frames")

# ---------------------------------------------------------------- M4A

_M4A_BRANDS = frozenset({
    b"M4A ", b"M4B ", b"M4P ", b"F4A ", b"F4B ", b"isom", b"iso2",
    b"iso3", b"iso4", b"iso5", b"iso6", b"isoM", b"mp41", b"mp42",
    b"dash",
})
# Brands de vídeo/imagem: presença em qualquer brand rejeita, mesmo com
# trilha de áudio junto (MP4/MOV/HEIC disfarçado de M4A).
_NON_AUDIO_BRANDS = frozenset({
    b"M4V ", b"mp4v", b"avc1", b"avc3", b"hev1", b"hvc1", b"av01",
    b"vp09", b"qt  ", b"heic", b"heix", b"hevc", b"hevx", b"heim",
    b"heis", b"hevm", b"hevs", b"mif1", b"mif2", b"msf1", b"avif",
    b"avis", b"avio",
})
_AUDIO_CODECS = frozenset({
    b"mp4a", b"alac", b"ac-3", b"ec-3", b"Opus", b"fLaC", b".mp3",
    b"samr", b"sawb", b"lpcm", b"sowt", b"twos", b"in24", b"in32",
    b"fl32", b"fl64", b"ulaw", b"alaw", b"g719", b"g726",
})
_MAX_BOXES = 200_000


def _iter_boxes(data: bytes, start: int, end: int, budget: list[int]):
    """Itera boxes em data[start:end] -> (tipo, payload_ini, payload_fim)."""
    pos = start
    while pos < end:
        budget[0] -= 1
        if budget[0] < 0:
            _fail("boxes demais")
        if end - pos < 8:
            _fail("box truncado / lixo no fim")
        size32, box_type = struct.unpack_from(">I4s", data, pos)
        if any(not (0x20 <= c <= 0x7E or c == 0xA9) for c in box_type):
            _fail("tipo de box inválido")
        header = 8
        if size32 == 1:  # largesize de 64 bits
            if end - pos < 16:
                _fail("largesize truncado")
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size32 == 0:  # box até o fim do intervalo
            size = end - pos
        else:
            size = size32
        if size < header or pos + size > end:
            _fail("box fora dos limites (truncado?)")
        yield box_type, pos + header, pos + size
        pos += size


def _child_boxes(data: bytes, start: int, end: int, budget: list[int],
                 wanted: bytes) -> list[tuple[int, int]]:
    return [(i, f) for t, i, f in _iter_boxes(data, start, end, budget)
            if t == wanted]


def _stsd_codec(data: bytes, start: int, end: int) -> bytes:
    """Tipo da primeira sample entry de um stsd (ex.: b'mp4a')."""
    if end - start < 8 + 16:
        _fail("stsd truncado")
    entry_count = struct.unpack_from(">I", data, start + 4)[0]
    if entry_count == 0:
        _fail("stsd sem entries")
    entry_size, entry_type = struct.unpack_from(">I4s", data, start + 8)
    if entry_size < 16 or start + 8 + entry_size > end:
        _fail("sample entry truncada")
    return entry_type


def _validate_m4a(data: bytes) -> None:
    budget = [_MAX_BOXES]
    boxes = list(_iter_boxes(data, 0, len(data), budget))
    if not boxes or boxes[0][0] != b"ftyp":
        _fail("não é M4A (ftyp inicial ausente)")
    if sum(1 for t, _, _ in boxes if t == b"ftyp") != 1:
        _fail("M4A com múltiplos ftyp")
    _type, ftyp_start, ftyp_end = boxes[0]
    payload = ftyp_end - ftyp_start
    if not 8 <= payload <= 4096 or (payload - 8) % 4:
        _fail("ftyp inválido")
    brands = [data[ftyp_start:ftyp_start + 4]]
    brands += [data[i:i + 4] for i in range(ftyp_start + 8, ftyp_end, 4)]
    if any(b in _NON_AUDIO_BRANDS for b in brands):
        _fail("brand de vídeo/imagem, não é M4A")
    if not any(b in _M4A_BRANDS for b in brands):
        _fail("brand não é de áudio MP4/M4A")
    if not any(t == b"mdat" and f > i for t, i, f in boxes):
        _fail("M4A sem mdat com payload")
    moovs = [(i, f) for t, i, f in boxes if t == b"moov"]
    if len(moovs) != 1:
        _fail("M4A sem moov único")
    handlers: list[bytes] = []
    for trak_start, trak_end in _child_boxes(data, *moovs[0], budget, b"trak"):
        mdias = _child_boxes(data, trak_start, trak_end, budget, b"mdia")
        if len(mdias) != 1:
            _fail("trak sem mdia único")
        mdia_start, mdia_end = mdias[0]
        hdlrs = _child_boxes(data, mdia_start, mdia_end, budget, b"hdlr")
        if len(hdlrs) != 1:
            _fail("mdia sem hdlr único")
        h_start, h_end = hdlrs[0]
        if h_end - h_start < 12:
            _fail("hdlr truncado")
        handler = data[h_start + 8:h_start + 12]
        handlers.append(handler)
        if handler == b"soun":
            minfs = _child_boxes(data, mdia_start, mdia_end, budget, b"minf")
            if len(minfs) != 1:
                _fail("trilha de áudio sem minf único")
            stbls = _child_boxes(data, *minfs[0], budget, b"stbl")
            if len(stbls) != 1:
                _fail("trilha de áudio sem stbl único")
            stsds = _child_boxes(data, *stbls[0], budget, b"stsd")
            if len(stsds) != 1:
                _fail("trilha de áudio sem stsd único")
            if _stsd_codec(data, *stsds[0]) not in _AUDIO_CODECS:
                _fail("codec da trilha não é de áudio")
    if b"vide" in handlers:
        _fail("container com trilha de vídeo, não é só áudio")
    if b"soun" not in handlers:
        _fail("M4A sem trilha de áudio (soun)")

# ---------------------------------------------------------------- OGG/Opus

def _make_ogg_crc_table() -> tuple[int, ...]:
    table = []
    for i in range(256):
        crc = i << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 \
                else (crc << 1) & 0xFFFFFFFF
        table.append(crc)
    return tuple(table)


_OGG_CRC_TABLE = _make_ogg_crc_table()


def _ogg_page_crc_ok(data: bytes, start: int, end: int) -> bool:
    stored = struct.unpack_from("<I", data, start + 22)[0]
    crc = 0
    for i in range(start, end):
        byte = 0 if start + 22 <= i < start + 26 else data[i]
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _OGG_CRC_TABLE[((crc >> 24) ^ byte) & 0xFF]
    return crc == stored


def _validate_ogg(data: bytes, expected: str) -> None:
    pos = 0
    serial: int | None = None
    sequence = 0
    pages = 0
    prev_incomplete = False
    last_granule = -1
    packets: list[bytes] = []  # só os 4 primeiros (headers + 1 de áudio)
    packet_count = 0
    current = bytearray()
    while pos < len(data):
        if len(data) - pos < 27:
            _fail("página OGG truncada")
        capture, version, header_type, granule, page_serial, page_seq, \
            _crc, segment_count = struct.unpack_from("<4sBBqIIIB", data, pos)
        if capture != b"OggS" or version != 0:
            _fail("não é OGG (OggS ausente)")
        if header_type & ~0x07:
            _fail("página OGG com flags inválidas")
        table_end = pos + 27 + segment_count
        if table_end > len(data):
            _fail("página OGG truncada (segmentos)")
        segments = data[pos + 27:table_end]
        page_end = table_end + sum(segments)
        if page_end > len(data):
            _fail("OGG truncado no meio de uma página")
        if not _ogg_page_crc_ok(data, pos, page_end):
            _fail("CRC de página OGG não confere")
        is_bos = bool(header_type & 0x02)
        is_eos = bool(header_type & 0x04)
        if pages == 0 and not is_bos:
            _fail("OGG sem página inicial (BOS)")
        if pages > 0 and is_bos:
            _fail("OGG encadeado/multiplexado não suportado")
        if is_eos and page_end != len(data):
            _fail("lixo após o fim do stream OGG")
        if bool(header_type & 0x01) != prev_incomplete:
            _fail("flag de continuação OGG inconsistente")
        if serial is None:
            serial = page_serial
        elif page_serial != serial:
            _fail("OGG multiplexado não suportado")
        if page_seq != sequence & 0xFFFFFFFF:
            _fail("sequência de páginas OGG quebrada")
        sequence += 1
        if pages == 0 and granule != 0:
            _fail("página de header OGG com granule != 0")
        last_granule = granule
        offset = table_end
        for segment in segments:
            if len(packets) < 4:
                current += data[offset:offset + segment]
            offset += segment
            if segment < 255:  # fim de pacote
                packet_count += 1
                if len(packets) < 4:
                    if not current:
                        _fail("pacote OGG vazio")
                    packets.append(bytes(current))
                    current = bytearray()
        prev_incomplete = bool(segments) and segments[-1] == 255
        pages += 1
        pos = page_end
        if is_eos:
            break
    if pages == 0 or pos != len(data):
        _fail("OGG truncado")
    if prev_incomplete:
        _fail("OGG truncado no meio de um pacote")
    # A última página precisa ser EOS: sem ela o arquivo pode ter sido
    # cortado exatamente numa fronteira de página.
    # (is_eos da última página foi conferido pelo break acima; se o loop
    # terminou por pos == len sem EOS, rejeita.)
    if not _ogg_last_page_is_eos(data):
        _fail("OGG sem página final (EOS), truncado?")
    if last_granule <= 0:
        _fail("OGG sem amostras (granule final <= 0)")
    codec = _ogg_codec(packets, packet_count)
    if expected == "opus" and codec != "opus":
        _fail("OGG não contém Opus")
    if expected == "vorbis" and codec != "vorbis":
        _fail("OGG não contém Vorbis")


def _ogg_last_page_is_eos(data: bytes) -> bool:
    # Reanda as páginas só pelos comprimentos (sem CRC) até a última.
    pos = 0
    is_eos = False
    while pos < len(data):
        if len(data) - pos < 27 or data[pos:pos + 4] != b"OggS":
            return False
        segment_count = data[pos + 26]
        table_end = pos + 27 + segment_count
        if table_end > len(data):
            return False
        is_eos = bool(data[pos + 5] & 0x04)
        pos = table_end + sum(data[pos + 27:table_end])
    return pos == len(data) and is_eos


def _ogg_codec(packets: list[bytes], packet_count: int) -> str:
    if not packets:
        _fail("OGG sem pacotes")
    first = packets[0]
    if first.startswith(b"\x01vorbis"):
        if len(first) != 30 or first[7:11] != b"\x00\x00\x00\x00":
            _fail("header Vorbis inválido")
        channels = first[11]
        sample_rate = struct.unpack_from("<I", first, 12)[0]
        if channels == 0 or sample_rate == 0 or not first[29] & 0x01:
            _fail("header Vorbis inválido")
        if packet_count < 4 or len(packets) < 4:
            _fail("Vorbis sem headers completos/áudio")
        if not packets[1].startswith(b"\x03vorbis"):
            _fail("Vorbis sem header de comentário")
        if not packets[2].startswith(b"\x05vorbis"):
            _fail("Vorbis sem header de setup")
        return "vorbis"
    if first.startswith(b"OpusHead"):
        if len(first) < 19 or first[8] >> 4 != 0 or first[8] == 0:
            _fail("header Opus inválido")
        if first[9] == 0:  # canais
            _fail("header Opus sem canais")
        if packet_count < 3 or len(packets) < 3:
            _fail("Opus sem OpusTags/áudio")
        if not packets[1].startswith(b"OpusTags"):
            _fail("Opus sem OpusTags")
        return "opus"
    if first.startswith(b"\x7fFLAC"):
        if packet_count < 2:
            _fail("OGG FLAC sem áudio")
        return "flac"
    # Theora (vídeo), Dirac, Speex etc. caem aqui.
    _fail("codec OGG não é áudio suportado")
    raise AssertionError("unreachable")

# ---------------------------------------------------------------- FLAC

def _flac_crc_entry(n):
    crc = n << 8
    for _ in range(8):
        crc = ((crc << 1) ^ (0x8005 if crc & 0x8000 else 0)) & 65535
    return crc


_FLAC_CRC = tuple(_flac_crc_entry(i) for i in range(256))


def _validate_flac(data: bytes) -> None:
    start = _id3v2_end(data)  # alguns taggers prefixam ID3v2 ao FLAC
    if data[start:start + 4] != b"fLaC":
        _fail("não é FLAC nativo (fLaC ausente)")
    pos = start + 4
    blocks = 0
    while True:
        if len(data) - pos < 4:
            _fail("metadata FLAC truncada")
        header = data[pos]
        is_last = bool(header & 0x80)
        block_type = header & 0x7F
        length = int.from_bytes(data[pos + 1:pos + 4], "big")
        payload_start = pos + 4
        payload_end = payload_start + length
        if payload_end > len(data):
            _fail("metadata FLAC truncada")
        if block_type > 6:  # 7..126 reservados, 127 inválido
            _fail("bloco de metadata FLAC inválido")
        if blocks == 0:
            if block_type != 0 or length != 34:
                _fail("FLAC sem STREAMINFO inicial")
            _validate_streaminfo(data[payload_start:payload_end])
        blocks += 1
        if blocks > 1024:
            _fail("blocos de metadata FLAC demais")
        pos = payload_end
        if is_last:
            break
    # Ao menos um frame: sync de 14 bits + header mínimo plausível.
    if len(data) - pos < 8:
        _fail("FLAC sem frames (truncado após metadata)")
    if data[pos] != 0xFF or data[pos + 1] not in (0xF8, 0xF9):
        _fail("frame FLAC sem sync")
    blocksize_code = data[pos + 2] >> 4
    rate_code = data[pos + 2] & 0x0F
    channel_code = data[pos + 3] >> 4
    bps_code = (data[pos + 3] >> 1) & 0x7
    if blocksize_code == 0 or rate_code == 15:
        _fail("header de frame FLAC inválido")
    if channel_code > 10 or bps_code == 3 or data[pos + 3] & 0x1:
        _fail("header de frame FLAC inválido")
    # Each intact frame including its CRC-16 has residue zero. Check the
    # concatenation in one bounded pass without guessing sync offsets in audio.
    crc = 0
    for byte in memoryview(data)[pos:]:
        crc = ((crc << 8) & 65535) ^ _FLAC_CRC[(crc >> 8) ^ byte]
    if crc:
        _fail("FLAC truncado ou CRC inválido")


def _validate_streaminfo(block: bytes) -> None:
    min_block, max_block = struct.unpack_from(">HH", block, 0)
    if min_block < 16 or max_block < min_block:
        _fail("STREAMINFO FLAC inválido (blocksize)")
    packed = struct.unpack_from(">Q", block, 10)[0]
    sample_rate = packed >> 44
    bits_per_sample = ((packed >> 36) & 0x1F) + 1
    if sample_rate == 0 or not 4 <= bits_per_sample <= 32:
        _fail("STREAMINFO FLAC inválido (taxa/bits)")
