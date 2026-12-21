#!/usr/bin/env python3
"""Probe de aceitação do backend Muse para itens de anexo (FILE/FILE_REF).

Envia itens `file`/`image` DIRETO ao client (bypass do gateway/allowlist) em
sessões novas e verifica se o backend (a) aceita no fio, (b) de fato INGERE o
conteúdo — o modelo reproduz um marcador aleatório que existe só dentro do
arquivo, nunca no prompt. 200 sozinho não prova nada: a distinção central é
REJECTED_* vs ACCEPTED_INGESTED vs ACCEPTED_IGNORED (leitura não comprovada).

Opt-in manual: cria sessões/mensagens reais na conta. `file_ref` é registrado como
NOT_TESTED (o repo não tem fluxo de upload — sondar path inventado só
provaria rejeição; se `path` for caminho na VM, seria leitura arbitrária).

TEST-03 (fixtures locais, só stdlib — sem python-docx/openpyxl/python-pptx;
o Pillow existe no venv mas não é usado): docx/xlsx/pptx mínimos válidos
(zipfile + XML OOXML, marcador só no texto do conteúdo, nunca no filename),
md/csv/json textuais e png2 (PNG >1x1 gerado com zlib/struct, marcador
renderizado só como pixels — os bytes do marcador não estão no arquivo).
MIMEs alinhados à allowlist real do gateway (muse/bridge.py: imagens
png/jpeg/webp/gif/bmp/heic/avif/tiff; arquivos pdf, text/plain,
text/markdown, text/csv, application/json e os três OOXML; svg/zip fora).
Todos cabem folgados no teto inline de 10 MB do gateway. Os demais formatos
de imagem da allowlist (jpeg/webp/gif/bmp/heic/avif/tiff) NÃO são cobertos
neste lote — sem encoder stdlib simples e sem marcador textual, cada um
pediria fixture visual própria; não inferir suporte a partir do png2.
Caso inconclusivo/suspeito: repetir com `--only <cenario> --repeat N`
(marcador novo a cada repetição) e registrar o JSONL (amostra, formato,
resultado). Semântica de parada/exit (TEST-04): AUTH/NETWORK/TIMEOUT e
INCONCLUSIVE_HTTP (429/5xx transitório) / INCONCLUSIVE_PARTIAL (queda
pós-emissão) abortam os cenários seguintes com exit 2 — sinal sistêmico,
continuar só martelaria o backend. INCONCLUSIVE_TOOL / INCONCLUSIVE
puros são do cenário isolado (sessão nova por cenário, turno encerrado):
os seguintes rodam, mas a rodada não é conclusiva e o exit é 2 mesmo
assim. Exit 0 = rodada conclusiva, rejeições (REJECTED_*) incluídas.

Uso:
    python scripts/probe_attachment_acceptance.py --only all
    python scripts/probe_attachment_acceptance.py --only txt --repeat 2
    python scripts/probe_attachment_acceptance.py --only docx --json-out probe.json
    python scripts/probe_attachment_acceptance.py --only png2
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import contextlib
import io
import json
import math
import os
import re
import struct
import sys
import time
import uuid
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape as _escape_xml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from muse.client import MuseClient, MuseError  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_COOKIES = "cookies-muse.txt"
PROMPT = ("The attached file contains exactly one token starting with "
          "PROBE-. Reply with that token and nothing else.")
# PNG 1x1 transparente conhecido-bom (controle de tipo aceito)
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAE"
    "hQGAhKmMIQAAAABJRU5ErkJggg==")

_SCENARIOS = ("txt", "pdf", "docx", "xlsx", "pptx", "md", "csv", "json",
              "unsupported", "malformed", "image", "png2", "file_ref")


def new_marker() -> str:
    return "PROBE-" + uuid.uuid4().hex[:12]


def _minimal_pdf(marker: str) -> bytes:
    """PDF 1 página com o marcador em operador Tj — xref calculado.

    Validado por construção (magic %PDF-, offsets consistentes): se o
    backend rejeitar o pdf mas aceitar o txt, suspeite do fixture, não
    do tipo.
    """
    content = (f"BT /F1 12 Tf 72 720 Td ({marker}) Tj ET").encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (i, body))
    xref_at = out.tell()
    out.write(b"xref\n0 %d\n" % (len(objs) + 1))
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
              % (len(objs) + 1, xref_at))
    return out.getvalue()


def _zip_with(marker: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("probe.txt", marker + "\n")
    return buf.getvalue()


# ---------- TEST-03: fixtures OOXML/texto/PNG só com stdlib ----------
# Marcador SOMENTE no conteúdo (texto da parte principal ou pixels do
# png2), nunca em filename nem em outra parte do pacote.

_DECL_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_NS_REL = ("http://schemas.openxmlformats.org/package/2006/"
           "relationships")
_NS_R = ("http://schemas.openxmlformats.org/officeDocument/2006/"
         "relationships")


def _zip_partes(partes: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in partes.items():
            z.writestr(nome, conteudo)
    return buf.getvalue()


def _tipos_conteudo(overrides: dict[str, str]) -> str:
    itens = ''.join(
        f'<Override PartName="{parte}" ContentType="{tipo}"/>'
        for parte, tipo in overrides.items())
    return (_DECL_XML + f'<Types xmlns="{_NS_CT}">'
            '<Default Extension="rels" ContentType="application/vnd.'
            'openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + itens + '</Types>')


def _relacoes(relacoes: list[tuple[str, str, str]]) -> str:
    itens = ''.join(
        f'<Relationship Id="{rid}" Type="{_NS_R}/{tipo}" '
        f'Target="{alvo}"/>' for rid, tipo, alvo in relacoes)
    return _DECL_XML + f'<Relationships xmlns="{_NS_REL}">{itens}</Relationships>'


def _docx_minimo(marker: str) -> bytes:
    documento = (
        _DECL_XML
        + '<w:document xmlns:w="http://schemas.openxmlformats.org/'
          'wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
        + _escape_xml(marker)
        + '</w:t></w:r></w:p><w:sectPr/></w:body></w:document>')
    return _zip_partes({
        "[Content_Types].xml": _tipos_conteudo({
            "/word/document.xml":
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document.main+xml"}),
        "_rels/.rels": _relacoes(
            [("rId1", "officeDocument", "word/document.xml")]),
        "word/document.xml": documento,
    })


def _xlsx_minimo(marker: str) -> bytes:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    return _zip_partes({
        "[Content_Types].xml": _tipos_conteudo({
            "/xl/workbook.xml":
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet.main+xml",
            "/xl/worksheets/sheet1.xml":
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.worksheet+xml",
            "/xl/sharedStrings.xml":
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sharedStrings+xml"}),
        "_rels/.rels": _relacoes(
            [("rId1", "officeDocument", "xl/workbook.xml")]),
        "xl/workbook.xml": (
            _DECL_XML + f'<workbook xmlns="{ns}" xmlns:r="{_NS_R}">'
            '<sheets><sheet name="Planilha1" sheetId="1" r:id="rId1"/>'
            '</sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": _relacoes([
            ("rId1", "worksheet", "worksheets/sheet1.xml"),
            ("rId2", "sharedStrings", "sharedStrings.xml")]),
        # marcador só aqui; a célula A1 referencia o índice 0 (t="s")
        "xl/sharedStrings.xml": (
            _DECL_XML + f'<sst xmlns="{ns}" count="1" uniqueCount="1">'
            f'<si><t>{_escape_xml(marker)}</t></si></sst>'),
        "xl/worksheets/sheet1.xml": (
            _DECL_XML + f'<worksheet xmlns="{ns}"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
            '</sheetData></worksheet>'),
    })


def _tema_pptx() -> str:
    ns_a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    cores = [
        ("dk1", '<a:sysClr val="windowText" lastClr="000000"/>'),
        ("lt1", '<a:sysClr val="window" lastClr="FFFFFF"/>'),
        ("dk2", '<a:srgbClr val="44546A"/>'),
        ("lt2", '<a:srgbClr val="E7E6E6"/>'),
        ("accent1", '<a:srgbClr val="4472C4"/>'),
        ("accent2", '<a:srgbClr val="ED7D31"/>'),
        ("accent3", '<a:srgbClr val="A5A5A5"/>'),
        ("accent4", '<a:srgbClr val="FFC000"/>'),
        ("accent5", '<a:srgbClr val="5B9BD5"/>'),
        ("accent6", '<a:srgbClr val="70AD47"/>'),
        ("hlink", '<a:srgbClr val="0563C1"/>'),
        ("folHlink", '<a:srgbClr val="954F72"/>'),
    ]
    esquema_cores = ''.join(f"<a:{nome}>{valor}</a:{nome}>"
                           for nome, valor in cores)
    preenchimento = ('<a:solidFill><a:schemeClr val="phClr"/>'
                     '</a:solidFill>')
    linha = ('<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/>'
             '</a:solidFill></a:ln>')
    efeito = '<a:effectStyle><a:effectLst/></a:effectStyle>'
    fonte = '<a:latin typeface="Calibri"/><a:ea typeface=""/>' \
            '<a:cs typeface=""/>'
    return (
        _DECL_XML + f'<a:theme xmlns:a="{ns_a}" name="Office Theme">'
        '<a:themeElements>'
        f'<a:clrScheme name="Office">{esquema_cores}</a:clrScheme>'
        '<a:fontScheme name="Office">'
        f'<a:majorFont>{fonte}</a:majorFont>'
        f'<a:minorFont>{fonte}</a:minorFont></a:fontScheme>'
        '<a:fmtScheme name="Office">'
        f'<a:fillStyleLst>{preenchimento * 3}</a:fillStyleLst>'
        f'<a:lnStyleLst>{linha * 3}</a:lnStyleLst>'
        f'<a:effectStyleLst>{efeito * 3}</a:effectStyleLst>'
        f'<a:bgFillStyleLst>{preenchimento * 3}</a:bgFillStyleLst>'
        '</a:fmtScheme></a:themeElements></a:theme>')


def _pptx_minimo(marker: str) -> bytes:
    ns_p = ("http://schemas.openxmlformats.org/presentationml/2006/main")
    ns_a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    grupo_vazio = (
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
        '<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
        '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
        '</a:xfrm></p:grpSpPr>')
    slide = (
        _DECL_XML
        + f'<p:sld xmlns:a="{ns_a}" xmlns:p="{ns_p}" xmlns:r="{_NS_R}">'
          '<p:cSld><p:spTree>' + grupo_vazio
        + '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Token"/>'
          '<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm>'
          '<a:off x="914400" y="914400"/>'
          '<a:ext cx="7315200" cy="914400"/></a:xfrm>'
          '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
          '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>'
          '<a:rPr lang="en-US"/><a:t>'
        + _escape_xml(marker)
        + '</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>'
          '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
    layout = (
        _DECL_XML
        + f'<p:sldLayout xmlns:a="{ns_a}" xmlns:p="{ns_p}" '
          f'xmlns:r="{_NS_R}" type="blank">'
          '<p:cSld name="Blank"><p:spTree>' + grupo_vazio
        + '</p:spTree></p:cSld>'
          '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
          '</p:sldLayout>')
    estilos = ''.join(
        f'<p:{nome}><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr>'
        f'</p:{nome}>'
        for nome in ("titleStyle", "bodyStyle", "otherStyle"))
    mestre = (
        _DECL_XML
        + f'<p:sldMaster xmlns:a="{ns_a}" xmlns:p="{ns_p}" '
          f'xmlns:r="{_NS_R}">'
          '<p:cSld><p:spTree>' + grupo_vazio + '</p:spTree></p:cSld>'
          '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
          'accent1="accent1" accent2="accent2" accent3="accent3" '
          'accent4="accent4" accent5="accent5" accent6="accent6" '
          'hlink="hlink" folHlink="folHlink"/>'
          '<p:sldLayoutIdLst>'
          '<p:sldLayoutId id="2147483649" r:id="rId1"/>'
          '</p:sldLayoutIdLst>'
        + f'<p:txStyles>{estilos}</p:txStyles></p:sldMaster>')
    apresentacao = (
        _DECL_XML
        + f'<p:presentation xmlns:a="{ns_a}" xmlns:p="{ns_p}" '
          f'xmlns:r="{_NS_R}">'
          '<p:sldMasterIdLst>'
          '<p:sldMasterId id="2147483648" r:id="rId1"/>'
          '</p:sldMasterIdLst><p:sldIdLst>'
          '<p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
          '<p:sldSz cx="9144000" cy="6858000"/>'
          '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    base = "application/vnd.openxmlformats-officedocument."
    return _zip_partes({
        "[Content_Types].xml": _tipos_conteudo({
            "/ppt/presentation.xml": base + "presentationml."
                                       "presentation.main+xml",
            "/ppt/slides/slide1.xml": base + "presentationml.slide+xml",
            "/ppt/slideLayouts/slideLayout1.xml":
                base + "presentationml.slideLayout+xml",
            "/ppt/slideMasters/slideMaster1.xml":
                base + "presentationml.slideMaster+xml",
            "/ppt/theme/theme1.xml": base + "theme+xml"}),
        "_rels/.rels": _relacoes(
            [("rId1", "officeDocument", "ppt/presentation.xml")]),
        "ppt/presentation.xml": apresentacao,
        "ppt/_rels/presentation.xml.rels": _relacoes([
            ("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", "slide", "slides/slide1.xml"),
            ("rId3", "theme", "theme/theme1.xml")]),
        "ppt/slides/slide1.xml": slide,
        "ppt/slides/_rels/slide1.xml.rels": _relacoes(
            [("rId1", "slideLayout",
              "../slideLayouts/slideLayout1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _relacoes(
            [("rId1", "slideMaster",
              "../slideMasters/slideMaster1.xml")]),
        "ppt/slideMasters/slideMaster1.xml": mestre,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _relacoes([
            ("rId1", "slideLayout",
             "../slideLayouts/slideLayout1.xml"),
            ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/theme/theme1.xml": _tema_pptx(),
    })


# Fonte bitmap 5x7 só p/ os caracteres do marcador (PROBE-<hex minúsculo>).
_FONTE_5X7 = {
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    "a": ("00000", "00000", "01110", "00001", "01111", "10001", "01111"),
    "b": ("10000", "10000", "10110", "11001", "10001", "10001", "11110"),
    "c": ("00000", "00000", "01110", "10001", "10000", "10001", "01110"),
    "d": ("00001", "00001", "01101", "10011", "10001", "10001", "01111"),
    "e": ("00000", "00000", "01110", "10001", "11111", "10000", "01110"),
    "f": ("00110", "01001", "01000", "11110", "01000", "01000", "01000"),
}
_PNG2_ESCALA = 6
_PNG2_MARGEM = 12


def _png_visual(marker: str) -> bytes:
    """PNG RGB com o marcador desenhado em pixels (preto no branco).

    Sem chunk de texto: os bytes do marcador não existem no arquivo —
    só a visão do modelo pode lê-lo, que é a prova do cenário png2.
    """
    if not marker or any(c not in _FONTE_5X7 for c in marker):
        raise ValueError("marcador fora da fonte 5x7 do png2")
    escala, margem = _PNG2_ESCALA, _PNG2_MARGEM
    largura = margem * 2 + (len(marker) * 6 - 1) * escala
    altura = margem * 2 + 7 * escala
    pixels = bytearray(b"\xff" * (largura * altura * 3))
    for indice, caractere in enumerate(marker):
        for linha, bits in enumerate(_FONTE_5X7[caractere]):
            for coluna, bit in enumerate(bits):
                if bit != "1":
                    continue
                x0 = margem + (indice * 6 + coluna) * escala
                y0 = margem + linha * escala
                for y in range(y0, y0 + escala):
                    inicio = (y * largura + x0) * 3
                    pixels[inicio:inicio + escala * 3] = \
                        b"\x00" * (escala * 3)
    bruto = b"".join(
        b"\x00" + bytes(pixels[y * largura * 3:(y + 1) * largura * 3])
        for y in range(altura))

    def chunk(tipo: bytes, dados: bytes) -> bytes:
        return (struct.pack(">I", len(dados)) + tipo + dados
                + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bruto, 9))
            + chunk(b"IEND", b""))


def build_item(scenario: str, marker: str) -> dict | None:
    """Item no schema nativo do chat.stream — apenas image/file INLINE.

    Bypass deliberado do gateway (allowlist é camada do gateway, não do
    backend): o probe mede o backend. file_ref não é enviado (NOT_TESTED).
    """
    if scenario == "txt":
        return {"type": "file", "mime_type": "text/plain",
                "data_base64": base64.b64encode(
                    (marker + "\n").encode()).decode(),
                "filename": "probe.txt"}
    if scenario == "pdf":
        return {"type": "file", "mime_type": "application/pdf",
                "data_base64": base64.b64encode(
                    _minimal_pdf(marker)).decode(),
                "filename": "probe.pdf"}
    if scenario == "unsupported":
        return {"type": "file", "mime_type": "application/zip",
                "data_base64": base64.b64encode(
                    _zip_with(marker)).decode(),
                "filename": "probe.zip"}
    if scenario == "malformed":
        return {"type": "file", "mime_type": "application/pdf",
                "data_base64": "!!!not-base64!!!",
                "filename": "probe_bad.pdf"}
    if scenario == "image":
        return {"type": "image", "mime_type": "image/png",
                "data_base64": base64.b64encode(PNG_1X1).decode(),
                "filename": "probe.png"}
    # TEST-03: formatos da allowlist do gateway (muse/bridge.py), com o
    # marcador só no conteúdo. Lambda p/ gerar só a fixture pedida.
    formatos = {
        "docx": lambda: (
            "file",
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document",
            _docx_minimo(marker), "probe.docx"),
        "xlsx": lambda: (
            "file",
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet",
            _xlsx_minimo(marker), "probe.xlsx"),
        "pptx": lambda: (
            "file",
            "application/vnd.openxmlformats-officedocument."
            "presentationml.presentation",
            _pptx_minimo(marker), "probe.pptx"),
        "md": lambda: (
            "file", "text/markdown",
            f"# Probe\n\nToken: {marker}\n".encode(), "probe.md"),
        "csv": lambda: (
            "file", "text/csv",
            f"campo,valor\ntoken,{marker}\n".encode(), "probe.csv"),
        "json": lambda: (
            "file", "application/json",
            json.dumps({"token": marker}).encode(), "probe.json"),
        "png2": lambda: (
            "image", "image/png", _png_visual(marker),
            "probe_visual.png"),
    }
    if scenario in formatos:
        tipo, mime, bruto, nome = formatos[scenario]()
        return {"type": tipo, "mime_type": mime,
                "data_base64": base64.b64encode(bruto).decode(),
                "filename": nome}
    return None  # file_ref


def _sanitize_excerpt(text: str, marker: str | None = None,
                      limit: int = 200) -> str:
    """Recorte de erro seguro: sem base64/base64url longo (pode carregar
    o item), sem cookie-like com separadores, e sem o marcador."""
    cleaned = re.sub(r"[A-Za-z0-9+/=\-_.]{24,}", "<redacted-b64>",
                     text or "")
    if marker:
        cleaned = cleaned.replace(marker, "<marker>")
    return cleaned[:limit]


def classify(error: Exception | None, events: list[str], text: str,
             done_status: str | None, marker: str,
             scenario: str | None = None) -> tuple[str, dict]:
    """-> (classification, extras). Função pura, testável offline.

    REJECTED_HTTP     MuseError (status do fio) — 401/403 => AUTH;
                      429/5xx => INCONCLUSIVE_HTTP (transitório: o status
                      observado vai em http_status, sem concluir nada
                      sobre suporte ao formato), EXCETO 5xx no cenário
                      malformed (controle negativo): ali 5xx é a rejeição
                      esperada => REJECTED_HTTP, sem abortar os seguintes
    REJECTED_EVENT    stream 200 mas evento de erro / message_done != ok
    ACCEPTED_INGESTED 200 + done + marcador no texto (única prova real)
    ACCEPTED_IGNORED  conclusão sem marcador (leitura não comprovada)
    INCONCLUSIVE_TOOL veio client.invoke (sessão nova não deveria)
    INCONCLUSIVE      message_done com status desconhecido/ausente
    INCONCLUSIVE_PARTIAL texto/eventos sem message_done (queda pós-emissão:
                      marker_found é preservado, mas turno incompleto
                      nunca é sucesso)
    TIMEOUT           deadline/idle sem message_done
    """
    if error is not None:
        status = getattr(error, "status", None)
        if status in (401, 403):
            return "AUTH", {"http_status": status}
        if status is None or getattr(error, "kind", None) != "chat_stream":
            # "chat: falhou apos reconexoes" / erro de transporte sem
            # status do fio — NÃO é recusa de item
            return "NETWORK", {"http_status": None}
        if isinstance(status, int) and 500 <= status <= 599 \
                and scenario == "malformed":
            # Controle negativo: o backend responde 500 real ao base64
            # malformado — é a rejeição esperada, não transitório.
            return "REJECTED_HTTP", {"http_status": status}
        if isinstance(status, int) and (status == 429
                                        or 500 <= status <= 599):
            return "INCONCLUSIVE_HTTP", {"http_status": status}
        return "REJECTED_HTTP", {"http_status": status}
    if any("error" in e for e in events):
        return "REJECTED_EVENT", {}
    if done_status in ("failed", "interrupted"):
        return "REJECTED_EVENT", {"message_done_status": done_status}
    if any(e == "client.invoke" for e in events):
        return "INCONCLUSIVE_TOOL", {}
    if done_status == "completed":
        return ("ACCEPTED_INGESTED" if marker in text else "ACCEPTED_IGNORED"), {}
    if "delta.message_done" in events:
        return "INCONCLUSIVE", {}
    if events or text:
        # stream fechou sem message_done (ex.: reset pós-emissão, guard
        # RETRY-01 fecha com o parcial): incompleto, não sucesso nem
        # timeout — marker_found segue registrado à parte no rec
        return "INCONCLUSIVE_PARTIAL", {}
    return "TIMEOUT", {}


async def run_scenario(client: MuseClient, scenario: str, marker: str,
                       timeout: float, idle_timeout: float) -> dict:
    """Uma sessão nova por cenário; _retries=0 pra rejeição HTTP do item
    levantar na hora (retry E do client é pra rede, não pra recusa de
    item). Reconnects de TRANSPORTE (ConnectionClosed/reset) só reenviam
    quando NADA foi emitido no turno; após qualquer emissão o turno fecha
    com o parcial, em qualquer _retries (RETRY-01). O timeout externo
    limita o cenário inteiro."""
    item = build_item(scenario, marker)
    raw = (item or {}).get("data_base64")
    if raw:
        try:
            size = len(base64.b64decode(raw, validate=True))
        except (binascii.Error, ValueError):
            size = None  # bytes decodificados inexistentes no controle negativo
    else:
        size = 0
    rec: dict = {
        "scenario": scenario,
        "item_type": (item or {}).get("type"),
        "mime_type": (item or {}).get("mime_type"),
        "filename": (item or {}).get("filename"),
        "size_bytes": size,
        "session_id": None,
        "classification": None,
        "http_status": None,
        "message_done_status": None,
        "marker_found": False,
        "text_len": 0,
        "text_head": "",
        "events_seen": [],
        "elapsed_s": None,
        "error_excerpt": None,
        # P09: retries de TRANSPORTE observados no probe (POST /chat/stream
        # reenviado = reconnect do chat()). 0 = geracao unica. O contador
        # e do WRAPPER abaixo (probe-local): nao muda o contrato do client.
        "chat_stream_posts": 0,
        "transport_retries": None,
    }
    if scenario == "image":
        # controle: tipo sabidamente aceito, mas o arquivo não tem o
        # marcador — ACCEPTED_IGNORED é o esperado e só prova aceitação
        # no fio, não ingestão
        rec["note"] = ("control: sem marcador no arquivo; ACCEPTED_IGNORED "
                       "esperado (prova aceitacao no fio, nao ingestao)")
    if scenario == "png2":
        # marcador só como pixels: ACCEPTED_INGESTED aqui prova leitura
        # visual, não extração de texto/chunk do PNG
        rec["note"] = ("marcador apenas como pixels no PNG; "
                       "ACCEPTED_INGESTED prova leitura visual")
    if item is None:
        rec["classification"] = "NOT_TESTED"
        rec["error_excerpt"] = (
            "sem fluxo de upload no repo; semantica de path desconhecida")
        return rec
    t0 = time.monotonic()
    error: Exception | None = None
    text_parts: list[str] = []
    events: list[str] = []
    done_status: str | None = None
    # P09: retries e saidas anteriores a falha — posts de /chat/stream
    # contados no proprio client (cada reconnect reenvia o POST; 1 post
    # = geracao unica). events_seen abaixo ja registra o que saiu antes
    # de qualquer excecao. O wrapper e DEFENSIVO: client sem _send
    # (fakes de teste) ou assinatura divergente NUNCA quebram o cenario
    # (probe de diagnostico nao pode virar vítima do proprio contador).
    _orig_send = getattr(client, "_send", None)
    _send_state = {"chat_stream": 0}
    _wraps = callable(_orig_send)

    if _wraps:
        async def _counting_send(method, path, body=b""):
            if path == "/chat/stream":
                _send_state["chat_stream"] += 1
            return await _orig_send(method, path, body=body)

        client._send = _counting_send
    try:
        # Inclui conexão/materialização e todas as tentativas de chat.
        async with asyncio.timeout(timeout):
            sid = await client.open_session()
            rec["session_id"] = sid[:8]
            async for ev in client.chat(sid, PROMPT, items=[item],
                                       timeout=timeout,
                                       idle_timeout=idle_timeout,
                                       _retries=0):
                name = ev.get("event") or ev.get("type") or "?"
                if not isinstance(name, str):
                    name = "unknown"
                events.append(name)
                p = ev.get("payload")
                if not isinstance(p, dict):
                    continue
                if name == "delta.text_append" and isinstance(p.get("text"), str):
                    text_parts.append(p["text"])
                elif name == "delta.message_done":
                    raw_status = p.get("status")
                    done_status = raw_status if isinstance(raw_status, str) else None
    except Exception as e:
        error = e
    finally:
        if _wraps:
            client._send = _orig_send
    elapsed = time.monotonic() - t0
    text = "".join(text_parts)
    cls, extras = classify(error, events, text, done_status, marker,
                           scenario=scenario)
    if isinstance(error, TimeoutError):
        cls = "TIMEOUT"
    known_events = {"delta.text_append", "delta.message_done", "client.invoke",
                    "delta.error", "error", "task.status", "delta.presentation"}
    rec.update({
        "classification": cls,
        "http_status": extras.get("http_status"),
        "message_done_status": (done_status if done_status in
                                (None, "completed", "failed", "interrupted")
                                else "unknown"),
        "marker_found": marker in text,
        "text_len": len(text),
        # Só a constatação (marker_found), nunca texto arbitrário.
        "text_head": "",  # não persistir texto arbitrário do backend
        "events_seen": [e if e in known_events else "unknown"
                        for e in events[:40]],
        "elapsed_s": round(elapsed, 2),
        "error_excerpt": type(error).__name__ if error else None,
        # P09: posts reais de /chat/stream e retries de transporte
        # (posts - 1). None so se o cenario nem abriu sessao.
        "chat_stream_posts": _send_state["chat_stream"],
        "transport_retries": (max(0, _send_state["chat_stream"] - 1)
                              if _send_state["chat_stream"] else None),
    })
    return rec


def _erro_de_args(args) -> str | None:
    """Mensagem ASCII de argumento inválido, ou None. Vale pro CLI e pra
    chamada direta de main_async — antes de abrir arquivo ou client."""
    if getattr(args, "only", None) not in _SCENARIOS + ("all",):
        return ("--only deve ser um de: "
                + ", ".join(_SCENARIOS + ("all",)))
    repeat = getattr(args, "repeat", None)
    if isinstance(repeat, bool) or not isinstance(repeat, int) \
            or not 1 <= repeat <= 5:
        return ("--repeat deve ficar entre 1 e 5 (cenarios reais na "
                "conta - rate-limit/flag)")
    for v in (getattr(args, "timeout", None),
              getattr(args, "idle_timeout", None)):
        # range primeiro: NaN/inf/huge falham na comparação sem OverflowError
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not 0 < v <= 600 or not math.isfinite(v):
            return "timeouts devem ser finitos e ficar entre 0 e 600 segundos"
    return None


async def main_async(args) -> int:
    erro = _erro_de_args(args)
    if erro:
        print(f"[probe] {erro}", file=sys.stderr, flush=True)
        return 2
    cookies = args.cookies or os.environ.get("MUSE_COOKIES") or DEFAULT_COOKIES
    scenarios = ([args.only] if args.only != "all" else list(_SCENARIOS))
    out_f = None
    if args.json_out:
        # recusar escrever por cima/acima do cookie file (append JSON
        # corromperia a credencial)
        if (os.path.normcase(os.path.realpath(args.json_out)) ==
                os.path.normcase(os.path.realpath(cookies)) or
                (os.path.exists(args.json_out) and os.path.exists(cookies)
                 and os.path.samefile(args.json_out, cookies))):
            print(f"[probe] --json-out não pode ser o cookie file",
                  file=sys.stderr, flush=True)
            return 2
        # Novo artefato apenas: impede seguir symlink/hardlink e sobrescrever
        # credenciais ou outro arquivo existente.
        out_f = open(args.json_out, "x", encoding="utf-8")
    client = MuseClient(cookies)
    blocked = False
    inconclusive = False  # INCONCLUSIVE_TOOL/INCONCLUSIVE: nao aborta,
    # mas a rodada nao e conclusiva (exit 2) — ver docstring do modulo
    exit_code = 0
    json_close_failed = False
    try:
        for scenario in scenarios:
            for rep in range(1, args.repeat + 1):
                name = scenario if args.repeat == 1 else f"{scenario}#{rep}"
                marker = new_marker()
                try:
                    # Logs do client podem conter resposta/URL de transporte.
                    # Só os registros estruturados abaixo vão para stdout.
                    with open(os.devnull, "w", encoding="utf-8") as sink:
                        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                            rec = await run_scenario(client, scenario, marker,
                                                     args.timeout, args.idle_timeout)
                except Exception as e:
                    # traceback completo pode embutir a exceção encadeada
                    # original (URL com tokens na query) — imprime só o
                    # tipo + mensagem sanitizada, sem __context__
                    print(f"[probe] {name}: FALHA no probe: "
                          f"{type(e).__name__}",
                          file=sys.stderr, flush=True)
                    blocked = True
                    break
                rec["scenario"] = name
                line = json.dumps(rec, ensure_ascii=False)
                print(line, flush=True)
                if out_f:
                    out_f.write(line + "\n")
                    out_f.flush()
                if rec["classification"] in ("INCONCLUSIVE_TOOL",
                                              "INCONCLUSIVE"):
                    # Cenario isolado (sessao nova, turno encerrado):
                    # nao invalida os seguintes, que continuam rodando;
                    # so marca a rodada como nao conclusiva (exit 2).
                    inconclusive = True
                if rec["classification"] in ("AUTH", "NETWORK", "TIMEOUT",
                                              "INCONCLUSIVE_HTTP",
                                              "INCONCLUSIVE_PARTIAL"):
                    print("[probe] execução inconclusiva; encerrando cenários",
                          file=sys.stderr, flush=True)
                    blocked = True
                    break
            if blocked:
                break
        exit_code = 2 if blocked or inconclusive else 0
    finally:
        # Fechamento nunca derruba o probe nem vaza: só o tipo da exceção,
        # sem mensagem/traceback (pode embutir token/texto bruto). Falha
        # no close do --json-out pode deixar JSON incompleto => exit 2;
        # falha no close do client não muda o exit code.
        if out_f:
            try:
                out_f.close()
            except Exception as e:
                json_close_failed = True
                print(f"[probe] falha ao fechar --json-out: "
                      f"{type(e).__name__}", file=sys.stderr, flush=True)
        try:
            with open(os.devnull, "w", encoding="utf-8") as sink:
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    await client.close()
        except Exception as e:
            print(f"[probe] falha ao fechar client: {type(e).__name__}",
                  file=sys.stderr, flush=True)
    return 2 if json_close_failed else exit_code


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Probe de aceitacao do backend Muse para anexos")
    ap.add_argument("--cookies", default=None,
                    help="path do cookie file (default MUSE_COOKIES ou "
                         "cookies-muse.txt)")
    ap.add_argument("--only", choices=list(_SCENARIOS) + ["all"],
                    default="txt")
    ap.add_argument("--timeout", type=float, default=180.0,
                    help="timeout absoluto do turno (s)")
    ap.add_argument("--idle-timeout", type=float, default=90.0,
                    help="timeout de silencio (s)")
    ap.add_argument("--json-out", default=None,
                    help="novo arquivo JSONL (não pode existir)")
    ap.add_argument("--repeat", type=int, default=1,
                    help="repeticoes por cenario (ACCEPTED_IGNORED "
                         "suspeito)")
    args = ap.parse_args()
    erro = _erro_de_args(args)
    if erro:
        ap.error(erro)
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        # Sem mensagem nem traceback: exceções encadeadas podem conter tokens.
        print(f"[probe] falha: {type(e).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
