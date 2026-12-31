"""TEST-03 (parte local): matriz de fixtures de formato, sem rede.

Separa as duas perguntas que a sondagem real não pode confundir:
(a) validação local da fixture — magic bytes, parse (zip/XML/JSON/CSV/
    PNG) e marcador recuperável do conteúdo por extração;
(b) o item que o gateway montaria — tipo/MIME/filename dentro da
    allowlist real de muse/bridge.py e aceito por
    validate_attachment_bytes (magic + estrutura OOXML) sem alteração.
Aceitação no fio e leitura comprovada pelo backend ficam para a
sondagem do orquestrador (probe --only <cenario>); nada aqui prova isso.
"""

import base64
import binascii
import csv
import importlib.util
import io
import json
import posixpath
import struct
import sys
import zipfile
import zlib
from collections import namedtuple
from pathlib import Path
from xml.etree import ElementTree

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse import bridge  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "probe_attachment_acceptance",
    Path(__file__).resolve().parents[1] / "scripts"
    / "probe_attachment_acceptance.py")
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

MARCADOR = "PROBE-0123456789ab"

Caso = namedtuple("Caso", "cenario tipo mime filename parte_marcador")
# parte_marcador: parte do pacote OOXML que carrega o marcador (None =
# fixture textual ou png2, onde o marcador vai no corpo/pixels)
CASOS = (
    Caso("docx", "file",
         "application/vnd.openxmlformats-officedocument."
         "wordprocessingml.document", "probe.docx", "word/document.xml"),
    Caso("xlsx", "file",
         "application/vnd.openxmlformats-officedocument."
         "spreadsheetml.sheet", "probe.xlsx", "xl/sharedStrings.xml"),
    Caso("pptx", "file",
         "application/vnd.openxmlformats-officedocument."
         "presentationml.presentation", "probe.pptx",
         "ppt/slides/slide1.xml"),
    Caso("md", "file", "text/markdown", "probe.md", None),
    Caso("csv", "file", "text/csv", "probe.csv", None),
    Caso("json", "file", "application/json", "probe.json", None),
    Caso("png2", "image", "image/png", "probe_visual.png", None),
)
_PARTE_PRINCIPAL = {
    "docx": "word/document.xml",
    "xlsx": "xl/workbook.xml",
    "pptx": "ppt/presentation.xml",
}


def _item_e_bruto(caso, marcador=MARCADOR):
    item = probe.build_item(caso.cenario, marcador)
    assert item is not None
    return item, base64.b64decode(item["data_base64"], validate=True)


def _texto_da_parte(pacote, parte):
    raiz = ElementTree.fromstring(pacote.read(parte))
    return "".join(raiz.itertext())


def _ler_png_visual(bruto, n_caracteres):
    """OCR por template: relê os glifos 5x7 dos pixels decodificados."""
    largura, altura = struct.unpack(">II", bruto[16:24])
    idat = b""
    pos = 8
    while pos < len(bruto):
        tamanho = struct.unpack(">I", bruto[pos:pos + 4])[0]
        if bruto[pos + 4:pos + 8] == b"IDAT":
            idat += bruto[pos + 8:pos + 8 + tamanho]
        pos += 12 + tamanho
    scanlines = zlib.decompress(idat)
    passo = 1 + largura * 3

    def preto(x, y):
        return scanlines[y * passo + 1 + x * 3] == 0

    escala, margem = probe._PNG2_ESCALA, probe._PNG2_MARGEM
    inverso = {glifo: caractere
               for caractere, glifo in probe._FONTE_5X7.items()}
    lido = ""
    for indice in range(n_caracteres):
        glifo = tuple(
            "".join(
                "1" if preto(margem + (indice * 6 + coluna) * escala
                             + escala // 2,
                             margem + linha * escala + escala // 2)
                else "0"
                for coluna in range(5))
            for linha in range(7))
        lido += inverso[glifo]
    return lido


def _extrair_conteudo(caso, bruto, marcador):
    """Texto recuperável do conteúdo — onde o marcador tem que estar."""
    if caso.parte_marcador is not None:
        with zipfile.ZipFile(io.BytesIO(bruto)) as pacote:
            return _texto_da_parte(pacote, caso.parte_marcador)
    if caso.cenario == "png2":
        return _ler_png_visual(bruto, len(marcador))
    return bruto.decode("utf-8")


def _validar_ooxml_local(caso, bruto, marcador):
    assert bruto.startswith(b"PK\x03\x04")  # magic zip/OOXML
    with zipfile.ZipFile(io.BytesIO(bruto)) as pacote:
        assert pacote.testzip() is None
        nomes = set(pacote.namelist())
        assert "[Content_Types].xml" in nomes
        assert "_rels/.rels" in nomes
        assert _PARTE_PRINCIPAL[caso.cenario] in nomes
        # toda parte XML/rels é bem-formada
        for nome in nomes:
            if nome.endswith((".xml", ".rels")):
                ElementTree.fromstring(pacote.read(nome))
        # overrides do [Content_Types] apontam para partes existentes
        tipos = ElementTree.fromstring(pacote.read("[Content_Types].xml"))
        for elemento in tipos.iter():
            if elemento.tag.endswith("Override"):
                parte = elemento.attrib["PartName"].lstrip("/")
                assert parte in nomes
        # relações internas resolvem; nenhuma externa (TargetMode)
        for nome in nomes:
            if not nome.endswith(".rels"):
                continue
            base = posixpath.dirname(posixpath.dirname(nome))
            relacoes = ElementTree.fromstring(pacote.read(nome))
            for elemento in relacoes.iter():
                if not elemento.tag.endswith("Relationship"):
                    continue
                assert elemento.attrib.get("TargetMode") != "External"
                alvo = posixpath.normpath(posixpath.join(
                    base, elemento.attrib["Target"]))
                assert alvo in nomes, f"{nome} -> {alvo}"
        # marcador somente na parte de conteúdo, em nenhuma outra
        for nome in nomes:
            contem = marcador.encode() in pacote.read(nome)
            assert contem == (nome == caso.parte_marcador), nome
    if caso.cenario == "xlsx":
        # a célula A1 referencia a shared string do marcador (t="s", 0)
        with zipfile.ZipFile(io.BytesIO(bruto)) as pacote:
            planilha = pacote.read("xl/worksheets/sheet1.xml")
        assert b't="s"' in planilha and b"<v>0</v>" in planilha


def _validar_textual_local(caso, bruto, marcador):
    assert b"\x00" not in bruto
    texto = bruto.decode("utf-8")  # _is_text do gateway exige UTF-8
    if caso.cenario == "json":
        assert json.loads(texto) == {"token": marcador}
    elif caso.cenario == "csv":
        linhas = list(csv.reader(io.StringIO(texto)))
        assert linhas == [["campo", "valor"], ["token", marcador]]
    elif caso.cenario == "md":
        assert texto.startswith("# Probe")
        assert f"Token: {marcador}" in texto


def _validar_png2_local(bruto, marcador):
    assert bruto.startswith(b"\x89PNG\r\n\x1a\n")
    assert marcador.encode() not in bruto  # só pixels, sem chunk texto
    tipos = []
    idat = b""
    pos = 8
    while pos < len(bruto):
        tamanho = struct.unpack(">I", bruto[pos:pos + 4])[0]
        tipo = bruto[pos + 4:pos + 8]
        dados = bruto[pos + 8:pos + 8 + tamanho]
        crc = struct.unpack(
            ">I", bruto[pos + 8 + tamanho:pos + 12 + tamanho])[0]
        assert crc == binascii.crc32(tipo + dados) & 0xFFFFFFFF
        tipos.append(tipo)
        if tipo == b"IHDR":
            largura, altura, profundidade, cor = struct.unpack(
                ">IIBB", dados[:10])
        if tipo == b"IDAT":
            idat += dados
        pos += 12 + tamanho
    assert tipos == [b"IHDR", b"IDAT", b"IEND"]
    assert largura > 1 and altura > 1
    assert (profundidade, cor) == (8, 2)  # RGB 8 bits
    scanlines = zlib.decompress(idat)
    assert len(scanlines) == altura * (1 + largura * 3)
    assert all(scanlines[y * (1 + largura * 3)] == 0
               for y in range(altura))  # filtro None em toda linha
    cores = {tuple(scanlines[y * (1 + largura * 3) + 1 + x * 3:
                             y * (1 + largura * 3) + 4 + x * 3])
             for y in range(altura) for x in range(largura)}
    assert cores == {(0, 0, 0), (255, 255, 255)}


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.cenario)
def test_matriz_a_validacao_local_da_fixture(caso):
    _, bruto = _item_e_bruto(caso)
    if caso.parte_marcador is not None:
        _validar_ooxml_local(caso, bruto, MARCADOR)
    elif caso.cenario == "png2":
        _validar_png2_local(bruto, MARCADOR)
    else:
        _validar_textual_local(caso, bruto, MARCADOR)
    # marcador recuperável do conteúdo por extração (não do filename)
    assert MARCADOR in _extrair_conteudo(caso, bruto, MARCADOR)


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.cenario)
def test_matriz_b_item_que_o_gateway_montaria(caso):
    item, bruto = _item_e_bruto(caso)
    assert set(item) == {"type", "mime_type", "data_base64", "filename"}
    assert (item["type"], item["mime_type"], item["filename"]) == (
        caso.tipo, caso.mime, caso.filename)
    assert MARCADOR not in item["filename"]
    permitidos = (bridge.IMAGE_MIMES if caso.tipo == "image"
                  else bridge.FILE_MIMES)
    assert caso.mime in permitidos
    assert len(bruto) <= bridge.MAX_ATTACHMENT_BYTES
    # o gateway aceitaria e montaria exatamente este item (magic +
    # estrutura OOXML validados por validate_attachment_bytes)
    montado = bridge.validate_attachment_bytes(
        caso.tipo, caso.mime, bruto, filename=caso.filename)
    assert montado == item


def test_cenarios_test03_registrados_e_allowlist_real():
    assert {c.cenario for c in CASOS} <= set(probe._SCENARIOS)
    assert {c.mime for c in CASOS} <= bridge.ATTACHMENT_MIMES
    # contraste: o controle unsupported continua FORA da allowlist
    assert "application/zip" not in bridge.ATTACHMENT_MIMES
    # allowlist completa registrada p/ a matriz não inventar MIME:
    # imagens png/jpeg/webp/gif/bmp/heic/avif/tiff + arquivos abaixo
    assert bridge.FILE_MIMES == {
        "video/mp4",
        "application/pdf", "text/plain", "text/markdown", "text/csv",
        "application/json",
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument."
        "presentationml.presentation"}


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.cenario)
def test_marcador_novo_gera_fixture_nova_recuperavel(caso):
    # repetição de caso inconclusivo: marcador novo, fixture nova, e o
    # marcador da rodada é o que se recupera do conteúdo
    outro = "PROBE-fedcba987654"
    _, bruto_a = _item_e_bruto(caso, MARCADOR)
    _, bruto_b = _item_e_bruto(caso, outro)
    assert bruto_a != bruto_b
    assert outro in _extrair_conteudo(caso, bruto_b, outro)
    assert MARCADOR not in _extrair_conteudo(caso, bruto_b, outro)


def test_fonte_png2_cobre_marcador_com_glifos_distintos():
    assert set(probe._FONTE_5X7) == set("PROBE-0123456789abcdef")
    for glifo in probe._FONTE_5X7.values():
        assert len(glifo) == 7
        assert all(len(linha) == 5 and set(linha) <= {"0", "1"}
                   for linha in glifo)
    assert len(set(probe._FONTE_5X7.values())) == len(probe._FONTE_5X7)
    todos = "PROBE-0123456789abcdef"
    assert _ler_png_visual(probe._png_visual(todos), len(todos)) == todos
    with pytest.raises(ValueError):
        probe._png_visual("PROBE-xyz")


def test_png2_alem_do_controle_1x1():
    _, bruto = _item_e_bruto(CASOS[-1])
    largura, altura = struct.unpack(">II", bruto[16:24])
    assert (largura, altura) == (
        probe._PNG2_MARGEM * 2
        + (len(MARCADOR) * 6 - 1) * probe._PNG2_ESCALA,
        probe._PNG2_MARGEM * 2 + 7 * probe._PNG2_ESCALA)
    assert len(bruto) > len(probe.PNG_1X1)
