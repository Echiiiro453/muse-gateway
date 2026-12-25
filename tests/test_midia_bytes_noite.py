"""Aceite de bytes e transporte de midia (N07/N08) — fixtures sinteticas
locais, sem rede externa e sem decodificacao de codec externa.

- Imagem: PNG RGB deterministico gerado em memoria; o consumidor pede
  via /v1/images/generations (b64_json) e via GET /media/{token} (url)
  e compara os bytes com o PNG original.
- Video: fixture binaria pequena com origem conhecida; o chat devolve a
  referencia /media/{token} e o GET devolve os bytes com MIME video/mp4.
  Decodificacao de codec NAO e verificada aqui (sem FFmpeg no venv) —
  o que e provado: bytes integros, MIME e cache.
"""
import asyncio
import base64
import struct
import zlib

import server
from test_media_proxy import media_env, VM_URL, _done
from test_turn_policy_repro import gateway_env, _run_round, _tool_body


def png_teste():
    def chunk(tag, dados):
        crc = zlib.crc32(tag + dados) & 0xffffffff
        return struct.pack(">I", len(dados)) + tag + dados + \
            struct.pack(">I", crc)

    largura, altura = 16, 12
    linhas = []
    for y in range(altura):
        linha = bytearray([0])
        for x in range(largura):
            linha.extend((x * 15, y * 20, 160))
        linhas.append(bytes(linha))
    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)
    return (bytes.fromhex("89504e470d0a1a0a") + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(b"".join(linhas)))
            + chunk(b"IEND", b""))


def _im_dimensoes(png: bytes) -> tuple[int, int]:
    assert png[:8] == bytes.fromhex("89504e470d0a1a0a")
    largura, altura = struct.unpack(">II", png[16:24])
    return largura, altura


def test_imagem_url_e_b64_mesmos_bytes(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    png = png_teste()
    largura, altura = _im_dimensoes(png)
    assert (largura, altura) == (16, 12)

    downloads = []

    async def fake_fetch(url):
        downloads.append(url)
        return png, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    evento = {"type": "event", "event": "delta.presentation",
              "payload": {"kind": "image", "data": {"images": [
                  {"mime": "image/png", "label": "quadro",
                   "byte_len": len(png),
                   "variants": {"original": VM_URL.replace(".webp", ".png")}}]}}}
    # round 1: chat de probe (registra o anexo via produtor real);
    # round 2: consumido pelo proprio endpoint Images (b64_json)
    gateway_env.chat_script.append([evento, _done()])
    gateway_env.chat_script.append([evento, _done()])
    corpo = _tool_body("Gere uma imagem de um quadro geometrico", tools=[])
    r, _ = asyncio.run(_run_round(corpo))
    assert "/media/" in r["text"], "chat sem referencia ao proxy"
    token = r["text"].rsplit("/media/", 1)[1].split(")")[0].strip()
    assert len(downloads) == 0, "registro do anexo nao deve baixar bytes"

    class ReqB64:
        headers = {}

        async def is_disconnected(self):
            return False

        async def json(self):
            return {"prompt": "Gere uma imagem de um quadro geometrico",
                    "response_format": "b64_json"}

    resp = asyncio.run(server.oa_images(ReqB64()))
    assert isinstance(resp, dict) and len(resp["data"]) == 1
    b64 = resp["data"][0]["b64_json"]
    # review noite (B#4): padding de b64 e verificado na decodificacao
    # integral abaixo (validate=True + comparacao de bytes)
    got_b64 = base64.b64decode(b64, validate=True)
    assert got_b64 == png, "b64_json divergiu do PNG original"
    assert _im_dimensoes(got_b64) == (16, 12)

    resp_url = asyncio.run(server.media_proxy(token))
    assert resp_url.status_code == 200
    assert resp_url.media_type == "image/png"
    assert bytes(resp_url.body) == png, "GET /media divergiu do PNG original"
    assert len(downloads) == 1, "uma unica busca na fonte (cache serviu o GET)"


def test_video_chat_referencia_e_get_bytes(gateway_env, media_env,
                                           monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    video_fix = b"\x00\x00\x00\x18ftypmp42\x00" + bytes(range(40))
    downloads = []

    async def fake_fetch(url):
        downloads.append(url)
        return video_fix, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    item = {"mime": "video/mp4", "label": "clipe", "byte_len": len(video_fix),
            "variants": {"original": VM_URL.replace(".webp", ".mp4")}}
    evento = {"type": "event", "event": "delta.presentation",
              "payload": {"kind": "video",
                          "data": {"videos": [item]}}}
    gateway_env.chat_script.append([evento, evento, _done()])
    corpo = _tool_body("Crie um video de um cubo", tools=[])
    r, _ = asyncio.run(_run_round(corpo))
    assert r["text"].count("/media/") == 1, "referencia duplicada no chat"
    assert len(server.state["media_map"]) == 1
    token, meta = next(iter(server.state["media_map"].items()))
    assert meta["mime"] == "video/mp4"

    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 200
    assert resp.media_type == "video/mp4"
    assert bytes(resp.body) == video_fix, "GET devolveu bytes corrompidos"
    assert len(downloads) == 1


def test_video_cache_vivo_com_fonte_indisponivel(media_env, monkeypatch):
    # V12: cache preenchido, fonte ja fora do ar — bytes recuperados do
    # cache durante a validade, sem nova geracao e sem 502.
    video_fix = b"CLIPE-VIDEO-BYTES"
    token, m = media_env_token(len(video_fix))
    cache = server._media_cache_path(m[token]["sha"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(video_fix)

    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return b"", False  # fonte indisponivel

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 200
    assert bytes(resp.body) == video_fix
    assert calls == []


def media_env_token(size=1):
    """Registra um anexo de video sintetico e devolve (token, mapa)."""
    url = VM_URL.replace(".webp", ".mp4")
    full = server._media_register(url, "video/mp4", None, size)
    token = str(full).rsplit("/media/", 1)[1]
    return token, server._media_map()
