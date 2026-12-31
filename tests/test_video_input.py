"""valid_mp4: fixtures sintéticas de boxes ISOBMFF, sem rede nem arquivos."""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse.video_input import MAX_MP4_BYTES, valid_mp4  # noqa: E402


def box(btype: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), btype) + payload


def largesize_box(btype: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4sQ", 1, btype, 16 + len(payload)) + payload


def ftyp(major: bytes = b"isom", compat=(b"isom", b"iso2", b"avc1", b"mp41")):
    return box(b"ftyp", major + struct.pack(">I", 512) + b"".join(compat))


def hdlr(handler: bytes) -> bytes:
    # version/flags + pre_defined + handler_type + reserved[3] + nome
    return box(b"hdlr", b"\x00" * 8 + handler + b"\x00" * 12 + b"VideoHandler\x00")


def trak(handler: bytes = b"vide") -> bytes:
    mdia = box(b"mdia", box(b"mdhd", b"\x00" * 24) + hdlr(handler)
               + box(b"minf", box(b"stbl", box(b"stsd", b"\x00" * 8))))
    return box(b"trak", box(b"tkhd", b"\x00" * 32) + mdia)


def moov(*handlers: bytes) -> bytes:
    return box(b"moov", box(b"mvhd", b"\x00" * 32)
               + b"".join(trak(h) for h in (handlers or (b"vide",))))


def mp4(major=b"isom", compat=(b"isom", b"iso2", b"avc1", b"mp41"),
        handlers=(b"vide",), mdat_payload=b"\x00\x00\x00\x01\x67fake-h264"):
    return ftyp(major, compat) + moov(*handlers) + box(b"mdat", mdat_payload)


class TestValidMp4Positivos(unittest.TestCase):
    def test_h264_normal_faststart(self):
        self.assertTrue(valid_mp4(mp4()))

    def test_mdat_antes_do_moov(self):
        raw = ftyp() + box(b"mdat", b"dados") + moov()
        self.assertTrue(valid_mp4(raw))

    def test_fragmentado_estilo_ffmpeg(self):
        # ftyp iso6 + moov (com mvex) + moof/mdat repetidos + mfra
        moov_frag = box(b"moov", box(b"mvhd", b"\x00" * 32) + trak()
                        + box(b"mvex", box(b"trex", b"\x00" * 24)))
        raw = (ftyp(b"isom", (b"iso6", b"avc1", b"mp41")) + moov_frag
               + box(b"moof", box(b"mfhd", b"\x00" * 8))
               + box(b"mdat", b"fragmento-1")
               + box(b"moof", box(b"mfhd", b"\x00" * 8))
               + box(b"mdat", b"fragmento-2")
               + box(b"mfra", b"\x00" * 16))
        self.assertTrue(valid_mp4(raw))

    def test_video_com_audio(self):
        self.assertTrue(valid_mp4(mp4(handlers=(b"vide", b"soun"))))

    def test_brands_mp4_variados(self):
        for major, compat in [(b"mp42", (b"mp42", b"avc1")),
                              (b"mp41", ()),
                              (b"dash", (b"dash", b"iso6")),
                              (b"iso5", (b"iso5", b"avc1")),
                              (b"avc1", (b"avc1", b"isom"))]:
            with self.subTest(major=major):
                self.assertTrue(valid_mp4(mp4(major, compat)))

    def test_mdat_largesize(self):
        raw = ftyp() + moov() + largesize_box(b"mdat", b"dados")
        self.assertTrue(valid_mp4(raw))

    def test_mdat_size_zero_no_fim(self):
        raw = ftyp() + moov() + struct.pack(">I4s", 0, b"mdat") + b"dados"
        self.assertTrue(valid_mp4(raw))

    def test_boxes_auxiliares_ignorados(self):
        raw = (ftyp() + box(b"free", b"\x00" * 8) + box(b"skip")
               + moov() + box(b"mdat", b"dados") + box(b"free"))
        self.assertTrue(valid_mp4(raw))

    def test_exatamente_10_mib(self):
        base = ftyp() + moov()
        payload_len = MAX_MP4_BYTES - len(base) - 8
        raw = base + box(b"mdat", b"\x00" * payload_len)
        self.assertEqual(len(raw), MAX_MP4_BYTES)
        self.assertTrue(valid_mp4(raw))

    def test_bytearray_e_memoryview(self):
        self.assertTrue(valid_mp4(bytearray(mp4())))
        self.assertTrue(valid_mp4(memoryview(mp4())))


class TestValidMp4Negativos(unittest.TestCase):
    def test_vazio_e_tipos_errados(self):
        for raw in (b"", None, "mp4", 123, [b"x"]):
            with self.subTest(raw=type(raw).__name__):
                self.assertFalse(valid_mp4(raw))

    def test_acima_de_10_mib(self):
        base = ftyp() + moov()
        payload_len = MAX_MP4_BYTES - len(base) - 8 + 1
        raw = base + box(b"mdat", b"\x00" * payload_len)
        self.assertEqual(len(raw), MAX_MP4_BYTES + 1)
        self.assertFalse(valid_mp4(raw))

    def test_lixo_e_ftyp_fake(self):
        self.assertFalse(valid_mp4(b"\x00" * 64))
        self.assertFalse(valid_mp4(b"isto nao e um mp4 de verdade........"))
        self.assertFalse(valid_mp4(ftyp()))  # só ftyp, sem moov/mdat
        self.assertFalse(valid_mp4(box(b"free", b"x") + mp4()))  # ftyp não é o 1º

    def test_ftyp_malformado_ou_brand_errado(self):
        resto = moov() + box(b"mdat", b"dados")
        self.assertFalse(valid_mp4(box(b"ftyp", b"isom") + resto))  # curto
        self.assertFalse(valid_mp4(box(b"ftyp", b"isom\x00\x00\x02\x00xy") + resto))
        self.assertFalse(valid_mp4(mp4(b"zzzz", (b"zzzz",))))  # brand desconhecido
        self.assertFalse(valid_mp4(mp4(b"qt  ", (b"qt  ",))))  # QuickTime puro
        self.assertFalse(valid_mp4(mp4(b"3gp4", (b"3gp4",))))

    def test_ftyp_excessivo(self):
        # payload do ftyp acima de 4096 bytes (brands demais): rejeita
        # mesmo com major/compatible MP4 e o resto do arquivo válido
        compat = (b"isom",) * 1023  # payload = 8 + 4*1023 = 4100 bytes
        raw = ftyp(b"isom", compat) + moov() + box(b"mdat", b"dados")
        self.assertGreater(len(ftyp(b"isom", compat)) - 8, 4096)
        self.assertFalse(valid_mp4(raw))

    def test_heic_avif_rejeitados(self):
        for major, compat in [(b"heic", (b"heic", b"mif1")),
                              (b"mif1", (b"mif1", b"heic")),
                              (b"avif", (b"avif", b"mif1")),
                              (b"avis", (b"avis",)),
                              (b"isom", (b"isom", b"avif")),
                              (b"isom", (b"isom", b"heic"))]:
            with self.subTest(major=major, compat=compat):
                self.assertFalse(valid_mp4(mp4(major, compat)))

    def test_sem_mdat_ou_mdat_vazio(self):
        self.assertFalse(valid_mp4(ftyp() + moov()))
        self.assertFalse(valid_mp4(ftyp() + moov() + box(b"mdat")))
        self.assertFalse(valid_mp4(ftyp() + moov()
                                   + struct.pack(">I4s", 0, b"mdat")))

    def test_sem_moov_ou_moov_duplicado(self):
        self.assertFalse(valid_mp4(ftyp() + box(b"mdat", b"dados")))
        self.assertFalse(valid_mp4(mp4() + moov()))
        self.assertFalse(valid_mp4(ftyp() + ftyp() + moov()
                                   + box(b"mdat", b"dados")))

    def test_so_audio(self):
        self.assertFalse(valid_mp4(mp4(handlers=(b"soun",))))
        self.assertFalse(valid_mp4(mp4(handlers=(b"soun", b"hint"))))
        self.assertFalse(valid_mp4(mp4(major=b"M4A ",
                                       compat=(b"M4A ", b"mp42"),
                                       handlers=(b"soun",))))

    def test_estrutura_moov_quebrada(self):
        mdat = box(b"mdat", b"dados")
        # hdlr vide solto no moov, sem trak/mdia
        self.assertFalse(valid_mp4(ftyp() + box(b"moov", hdlr(b"vide")) + mdat))
        # trak sem mdia
        self.assertFalse(valid_mp4(
            ftyp() + box(b"moov", box(b"trak", box(b"tkhd", b"\x00" * 8))) + mdat))
        # mdia sem hdlr
        sem_hdlr = box(b"trak", box(b"mdia", box(b"mdhd", b"\x00" * 24)))
        self.assertFalse(valid_mp4(ftyp() + box(b"moov", sem_hdlr) + mdat))
        # hdlr truncado (sem handler_type completo)
        curto = box(b"trak", box(b"mdia", box(b"hdlr", b"\x00" * 10)))
        self.assertFalse(valid_mp4(ftyp() + box(b"moov", curto) + mdat))
        # trak válido + trak quebrado: rejeita em vez de ignorar
        self.assertFalse(valid_mp4(
            ftyp() + box(b"moov", trak() + box(b"trak", b"lixo")) + mdat))

    def test_truncamentos(self):
        inteiro = mp4()
        for corte in (4, 8, 12, len(ftyp()) + 4, len(inteiro) - 1):
            with self.subTest(corte=corte):
                self.assertFalse(valid_mp4(inteiro[:corte]))
        # box declarando mais do que o arquivo tem
        self.assertFalse(valid_mp4(
            ftyp() + moov() + struct.pack(">I4s", 10_000, b"mdat") + b"dados"))
        # size menor que o header
        self.assertFalse(valid_mp4(
            ftyp() + moov() + struct.pack(">I4s", 4, b"mdat") + b"dados"))
        # largesize menor que o header estendido / truncado
        self.assertFalse(valid_mp4(
            ftyp() + moov() + struct.pack(">I4sQ", 1, b"mdat", 12) + b"dados"))
        self.assertFalse(valid_mp4(
            ftyp() + moov() + struct.pack(">I4s", 1, b"mdat") + b"\x00\x00"))
        # lixo após o último box
        self.assertFalse(valid_mp4(inteiro + b"lixo"))
        # tipo de box não imprimível no fim (box desconhecido imprimível
        # é extensão legítima do ISOBMFF e não invalida o arquivo)
        self.assertFalse(valid_mp4(inteiro + b"\x00\x00\x00\x08\x00\x01\x02\x03"))

    def test_child_passando_do_pai(self):
        # trak declara size maior que o moov que o contém
        trak_ruim = struct.pack(">I4s", 10_000, b"trak") + b"\x00" * 16
        raw = ftyp() + box(b"moov", trak_ruim) + box(b"mdat", b"dados")
        self.assertFalse(valid_mp4(raw))

    def test_mdat_size_zero_engolindo_moov(self):
        raw = (ftyp() + struct.pack(">I4s", 0, b"mdat")
               + b"dados" + moov())
        self.assertFalse(valid_mp4(raw))


if __name__ == "__main__":
    unittest.main()
