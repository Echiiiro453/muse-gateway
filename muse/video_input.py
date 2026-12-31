"""Validação estrutural de MP4 para anexo de vídeo (sem dependências).

`valid_mp4` NÃO decodifica o vídeo: confere a estrutura ISOBMFF o bastante
para separar um MP4 plausível de lixo, imagem HEIC/AVIF, áudio puro e
arquivo truncado antes de o anexo seguir para o backend.

Critérios:
  - tamanho entre 1 byte e 10 MiB (teto inline dos anexos);
  - boxes de topo bem-formados (size 32/64 bits e size=0 só no fim),
    sem truncamento nem lixo após o último box;
  - primeiro box `ftyp` com brand compatível com MP4 (isom/mp42/dash/...)
    e nenhum brand HEIC/AVIF;
  - ao menos um `mdat` com bytes de payload;
  - exatamente um `moov`, com ao menos um `trak`/`mdia`/`hdlr` cujo
    handler_type é `vide` (áudio puro, só `soun`, é rejeitado).

MP4 fragmentado (FFmpeg: ftyp + moov com mvex + moof/mdat repetidos) é
aceito: `moof`/`mfra`/`styp`/`sidx` são boxes de topo comuns aqui.
"""

from __future__ import annotations

import struct

__all__ = ["MAX_MP4_BYTES", "valid_mp4"]

MAX_MP4_BYTES = 10 * 1024 * 1024

# Brands que identificam a família MP4 (major ou compatible brands).
_MP4_BRANDS = frozenset({
    b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"iso7",
    b"iso8", b"iso9", b"isoM", b"avc1", b"avc3", b"mp41", b"mp42",
    b"mp4v", b"dash", b"M4V ", b"hev1", b"hvc1", b"av01", b"vp09",
})

# Brands de imagem (HEIF/HEIC/AVIF): mesmo container ISOBMFF, mas não é
# vídeo MP4 — presença em qualquer brand rejeita, mesmo com isom junto.
_IMAGE_BRANDS = frozenset({
    b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm",
    b"hevs", b"mif1", b"mif2", b"msf1", b"avif", b"avis", b"avio",
})

# Teto de boxes examinados: 10 MiB de boxes mínimos de 8 bytes seriam
# ~1,3M iterações; o teto corta esse custo sem afetar MP4 real.
_MAX_BOXES = 200_000


class _Malformed(Exception):
    pass


def _iter_boxes(raw: bytes, start: int, end: int, budget: list[int]):
    """Itera boxes em raw[start:end] -> (tipo, payload_ini, payload_fim).

    Levanta _Malformed em header truncado, size menor que o header,
    largesize inválido ou box passando do fim do intervalo. size=0
    (box até o fim do arquivo) só fecha o intervalo, por construção.
    """
    pos = start
    while pos < end:
        budget[0] -= 1
        if budget[0] < 0:
            raise _Malformed("boxes demais")
        if end - pos < 8:
            raise _Malformed("header truncado / lixo no fim")
        size32, btype = struct.unpack_from(">I4s", raw, pos)
        # Tipo imprimível (0xA9 = © de boxes de metadata tipo ©too).
        if any(not (0x20 <= c <= 0x7E or c == 0xA9) for c in btype):
            raise _Malformed("tipo de box inválido")
        header = 8
        if size32 == 1:  # largesize de 64 bits
            if end - pos < 16:
                raise _Malformed("largesize truncado")
            size = struct.unpack_from(">Q", raw, pos + 8)[0]
            header = 16
        elif size32 == 0:  # box se estende até o fim do intervalo
            size = end - pos
        else:
            size = size32
        if size < header or pos + size > end:
            raise _Malformed("size fora dos limites")
        yield btype, pos + header, pos + size
        pos += size


def _ftyp_ok(raw: bytes, start: int, end: int) -> bool:
    """ftyp: major(4) + minor(4) + compatible brands(4 cada)."""
    payload = end - start
    if not 8 <= payload <= 4096 or (payload - 8) % 4:
        return False
    brands = [raw[start:start + 4]]  # major brand
    brands += [raw[i:i + 4] for i in range(start + 8, end, 4)]
    if any(b in _IMAGE_BRANDS for b in brands):
        return False
    return any(b in _MP4_BRANDS for b in brands)


def _moov_has_video(raw: bytes, start: int, end: int,
                    budget: list[int]) -> bool:
    """True se algum trak/mdia/hdlr declara handler `vide`.

    Todo trak precisa ser bem-formado (exatamente um mdia com exatamente
    um hdlr legível); trak quebrado invalida o arquivo em vez de ser
    ignorado em silêncio.
    """
    has_video = False
    for btype, p_ini, p_fim in _iter_boxes(raw, start, end, budget):
        if btype != b"trak":
            continue
        mdias = [(i, f) for t, i, f in _iter_boxes(raw, p_ini, p_fim, budget)
                 if t == b"mdia"]
        if len(mdias) != 1:
            raise _Malformed("trak sem mdia único")
        hdlrs = [(i, f) for t, i, f in
                 _iter_boxes(raw, mdias[0][0], mdias[0][1], budget)
                 if t == b"hdlr"]
        if len(hdlrs) != 1:
            raise _Malformed("mdia sem hdlr único")
        h_ini, h_fim = hdlrs[0]
        # hdlr: version/flags(4) + pre_defined(4) + handler_type(4) + ...
        if h_fim - h_ini < 12:
            raise _Malformed("hdlr truncado")
        if raw[h_ini + 8:h_ini + 12] == b"vide":
            has_video = True
    return has_video


def valid_mp4(raw: bytes) -> bool:
    """True se `raw` é um MP4 estruturalmente plausível com trilha de vídeo."""
    if isinstance(raw, (bytearray, memoryview)):
        raw = bytes(raw)
    if not isinstance(raw, bytes):
        return False
    if not raw or len(raw) > MAX_MP4_BYTES:
        return False
    budget = [_MAX_BOXES]
    try:
        boxes = list(_iter_boxes(raw, 0, len(raw), budget))
        if not boxes or boxes[0][0] != b"ftyp":
            return False
        if sum(1 for t, _, _ in boxes if t == b"ftyp") != 1:
            return False
        if not _ftyp_ok(raw, boxes[0][1], boxes[0][2]):
            return False
        if not any(t == b"mdat" and f > i for t, i, f in boxes):
            return False
        moovs = [(i, f) for t, i, f in boxes if t == b"moov"]
        if len(moovs) != 1:
            return False
        return _moov_has_video(raw, moovs[0][0], moovs[0][1], budget)
    except _Malformed:
        return False
