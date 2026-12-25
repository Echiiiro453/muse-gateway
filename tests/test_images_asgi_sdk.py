"""Camada ASGI/SDK para Images e recuperacao de midia (aceite ponta a ponta).

Tudo aqui passa pelo app FastAPI REAL (GatewayGuard + rotas + geradores
SSE) via httpx.ASGITransport in-memory ou pelo SDK oficial OpenAI —
NENHUMA chamada direta a server.oa_images/media_proxy. O backend Muse e
o ScriptedMuseClient (script de eventos, zero rede) e a fonte da midia
e o monkeypatch de server._media_fetch (bytes sinteticos locais).

Cobertura:
1. POST /v1/images/generations (url) -> GET /media/<token>: bytes
   integros do PNG, dims, fetch unico no 1o GET e cache quente;
2. b64_json via SDK oficial (desserializacao pydantic + ASGITransport);
3. url via SDK oficial + GET ASGI (transporte HTTP real);
4. chat completions com presentation de video, stream (SSE cru) e
   nao-stream, mais GET do clipe;
5. citacao de URL externa com /media/ no texto NAO e imagem (502, zero
   download);
6. 401 do middleware ANTES do handler na rota Images;
7. duas geracoes sequenciais com medias distintas, sem contaminacao.

Nota: este venv tem o SDK openai (3.76.1) instalado — import direto,
sem importorskip (que em test_sdk_contract existe so p/ CI enxuto).
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
from pathlib import Path

import openai
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_media_proxy import VM_URL, _done  # noqa: E402
# gateway_env DE test_sdk_contract (api_key = TEST_API_KEY, casando com o
# header usado nos requests daqui; a fixture homonima de
# test_turn_policy_repro usa OUTRA chave e daria 401 nos testes HTTP)
from test_midia_bytes_noite import (  # noqa: E402,F401
    _im_dimensoes,
    media_env,
    png_teste,
)
from test_sdk_contract import (  # noqa: E402,F401
    TEST_API_KEY,
    TEST_BASE,
    _import_httpx,
    gateway_env,
)
from test_turn_policy_repro import _text_events  # noqa: E402

# Fixtures reutilizadas do projeto:
# - gateway_env: state isolado + ScriptedMuseClient como server.MuseClient
#   (chat_script/continue_script/recorded_chats/recorded_continues);
# - media_env: media_map/media_persist/media_proxy/cache dir isolados e
#   dedup sha/locks de midia zerados (media_proxy volta False — cada
#   teste religa via monkeypatch.setitem, como em test_midia_bytes_noite).

_TOKEN_RE = re.compile(r"/media/([A-Za-z0-9_-]{24})")


def _auth(key: str = TEST_API_KEY) -> dict:
    """Header de auth exercido pelo GatewayGuard (Bearer, padrao OpenAI)."""
    return {"Authorization": f"Bearer {key}"}


def _client_asgi():
    """httpx sobre o app ASGI real, in-memory (zero rede externa)."""
    hx = _import_httpx()
    return hx.AsyncClient(transport=hx.ASGITransport(app=server.app),
                          base_url=TEST_BASE)


def _sdk_openai():
    """SDK oficial OpenAI sobre o MESMO app ASGI (mesmo padrao de
    test_sdk_contract._make_openai)."""
    hx = _import_httpx()
    http_client = hx.AsyncClient(transport=hx.ASGITransport(app=server.app))
    return openai.AsyncOpenAI(
        api_key=TEST_API_KEY,
        base_url=f"{TEST_BASE}/v1",
        http_client=http_client,
        max_retries=0,
    )


def _token_no_texto(texto: str) -> str:
    """Primeiro token de 24 chars urlsafe apos /media/ no texto/URL."""
    m = _TOKEN_RE.search(texto)
    assert m is not None, "sem referencia /media/<token> no texto"
    return m.group(1)


def _evento_imagem(png: bytes, url: str | None = None) -> dict:
    """delta.presentation de imagem com byte_len exato (a verdade do
    check de corpo parcial em _media_load)."""
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "image", "data": {"images": [
                {"mime": "image/png", "label": "quadro",
                 "byte_len": len(png),
                 "variants": {"original":
                              url or VM_URL.replace(".webp", ".png")}}]}}}


def _evento_video(video: bytes) -> dict:
    """delta.presentation de video (bucket videos — kind do candidato
    vem do bucket, nao do envelope)."""
    item = {"mime": "video/mp4", "label": "clipe",
            "byte_len": len(video),
            "variants": {"original": VM_URL.replace(".webp", ".mp4")}}
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "video", "data": {"videos": [item]}}}


def _corpo_images() -> dict:
    return {"prompt": "Gere uma imagem de um quadro geometrico",
            "response_format": "url"}


# ======================================================================
# 1. Images url via ASGI cru + GET /media com cache
# ======================================================================

def test_images_url_via_asgi_e_get_bytes(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    png = png_teste()
    vm_png = VM_URL.replace(".webp", ".png")
    downloads: list[str] = []

    async def fake_fetch(url):
        downloads.append(url)
        return png, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    gateway_env.chat_script.append([_evento_imagem(png), _done()])

    async def run():
        async with _client_asgi() as http:
            r = await http.post("/v1/images/generations",
                                json=_corpo_images(), headers=_auth())
            assert r.status_code == 200
            corpo = r.json()
            assert isinstance(corpo["created"], int)
            assert len(corpo["data"]) == 1
            url = corpo["data"][0]["url"]
            assert "/media/" in url
            token = _token_no_texto(url)
            assert len(token) == 24  # capability: token_urlsafe(18)
            # registro foi lazy: nenhuma busca na fonte ate o GET
            assert downloads == []
            # GET SEM api key: o token E a autorizacao (isencao do guard
            # p/ /media/<24 chars> no metodo GET; host allowlist segue)
            g1 = await http.get(f"/media/{token}")
            assert g1.status_code == 200
            assert g1.headers["content-type"] == "image/png"
            assert g1.content == png  # comparacao integral dos bytes
            assert _im_dimensoes(g1.content) == (16, 12)
            assert downloads == [vm_png]  # 1 busca: fetch so no 1o GET
            # cache quente: re-GET nao consulta a fonte de novo
            g2 = await http.get(f"/media/{token}")
            assert g2.status_code == 200
            assert g2.content == png
            assert downloads == [vm_png]

    asyncio.run(run())


# ======================================================================
# 2. Images b64_json via SDK oficial
# ======================================================================

def test_images_b64_via_sdk_oficial(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    png = png_teste()
    vm_png = VM_URL.replace(".webp", ".png")
    downloads: list[str] = []

    async def fake_fetch(url):
        downloads.append(url)
        return png, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    gateway_env.chat_script.append([_evento_imagem(png), _done()])

    async def run():
        # SDK real sobre o app ASGI: prova desserializacao pydantic da
        # resposta {"created": ..., "data": [{"b64_json": ...}]}
        async with _sdk_openai() as client:
            resp = await client.images.generate(
                model="muse",
                prompt="Gere uma imagem de um quadro geometrico",
                response_format="b64_json")
            assert resp.created > 0
            assert len(resp.data) == 1
            b64 = resp.data[0].b64_json
            assert b64 is not None
            got = base64.b64decode(b64, validate=True)
            assert got == png  # bytes integros apos a ida e volta do b64
            assert _im_dimensoes(got) == (16, 12)
            assert downloads == [vm_png]  # b64 veio da fonte (via cache)

    asyncio.run(run())


# ======================================================================
# 3. Images url via SDK oficial + GET ASGI
# ======================================================================

def test_images_url_via_sdk_e_get_asgi(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    png = png_teste()
    downloads: list[str] = []

    async def fake_fetch(url):
        downloads.append(url)
        return png, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    gateway_env.chat_script.append([_evento_imagem(png), _done()])

    async def run():
        async with _sdk_openai() as client:
            resp = await client.images.generate(
                model="muse",
                prompt="Gere uma imagem de um quadro geometrico",
                response_format="url")
            assert len(resp.data) == 1
            url = resp.data[0].url
            assert url is not None and "/media/" in url
        token = _token_no_texto(url)
        # outro cliente httpx, mesmo app in-memory: transporte HTTP real
        async with _client_asgi() as http:
            g = await http.get(f"/media/{token}")
            assert g.status_code == 200
            assert g.headers["content-type"] == "image/png"
            assert g.content == png

    asyncio.run(run())


# ======================================================================
# 4. Chat com presentation de video (stream e nao-stream)
# ======================================================================

@pytest.mark.parametrize("stream", [False, True])
def test_video_chat_asgi_stream_e_nao_stream(gateway_env, media_env,
                                             monkeypatch, stream):
    monkeypatch.setitem(server.state, "media_proxy", True)
    video = b"\x00\x00\x00\x18ftypmp42\x00" + bytes(range(40))
    vm_mp4 = VM_URL.replace(".webp", ".mp4")
    downloads: list[str] = []

    async def fake_fetch(url):
        downloads.append(url)
        return video, True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    gateway_env.chat_script.append([_evento_video(video), _done()])

    async def run():
        corpo = {"model": "muse",
                 "messages": [{"role": "user",
                               "content": "Crie um video de um cubo"}],
                 "stream": stream}
        pedacos: list[str] = []
        async with _client_asgi() as http:
            if stream:
                # leitura SSE crua: acumula delta.content das linhas
                # "data: {...}" ate o "data: [DONE]"
                async with http.stream("POST", "/v1/chat/completions",
                                       json=corpo, headers=_auth()) as resp:
                    assert resp.status_code == 200
                    async for linha in resp.aiter_lines():
                        if not linha.startswith("data: "):
                            continue
                        dados = linha[len("data: "):]
                        if dados.strip() == "[DONE]":
                            break
                        obj = json.loads(dados)
                        for ch in obj.get("choices") or []:
                            delta = ch.get("delta") or {}
                            if delta.get("content"):
                                pedacos.append(delta["content"])
            else:
                r = await http.post("/v1/chat/completions", json=corpo,
                                    headers=_auth())
                assert r.status_code == 200
                pedacos.append(r.json()["choices"][0]["message"]["content"])
            texto = "".join(pedacos)
            assert "/media/" in texto
            token = _token_no_texto(texto)
            assert texto.count(f"/media/{token}") == 1  # referencia unica
            # recuperacao do clipe pelo proxy (sem api key, so o token)
            g = await http.get(f"/media/{token}")
            assert g.status_code == 200
            assert g.headers["content-type"] == "video/mp4"
            assert g.content == video  # bytes integros do clipe
            assert downloads == [vm_mp4]  # 1 busca na fonte (cache serviu)

    asyncio.run(run())


# ======================================================================
# 5. Citacao externa com /media/ no texto nao e imagem
# ======================================================================

def test_citacao_externa_via_asgi_nao_e_imagem(gateway_env, media_env,
                                               monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    fetch_calls: list[str] = []

    async def fake_fetch(url):
        fetch_calls.append(url)
        return b"NAO-DEVERIA-BAIXAR", True

    load_calls: list[dict] = []

    async def fake_load(info):
        load_calls.append(info)
        return b"NAO-DEVERIA-BAIXAR"

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    monkeypatch.setattr(server, "_media_load", fake_load)
    # script com SOMENTE texto citando URL externa com /media/ — nenhum
    # evento estruturado (presentation/resources) nesta tentativa
    gateway_env.chat_script.append(_text_events(
        "Referência anterior: "
        "![rascunho](https://example.invalid/media/rascunho.png)"))

    async def run():
        async with _client_asgi() as http:
            r = await http.post("/v1/images/generations",
                                json=_corpo_images(), headers=_auth())
            # texto citando /media/ nao e origem estruturada -> 502
            assert r.status_code == 502
            err = r.json()["error"]
            assert err["type"] == "api_error"

    asyncio.run(run())
    # zero download: nem _media_fetch nem _media_load foram tocados
    assert fetch_calls == []
    assert load_calls == []


# ======================================================================
# 6. Auth obrigatorio ANTES do handler na rota Images
# ======================================================================

def test_sem_api_key_401_na_rota_images(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    fetch_calls: list[str] = []

    async def fake_fetch(url):
        fetch_calls.append(url)
        return b"X", True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def run():
        async with _client_asgi() as http:
            corpo = {"prompt": "Gere uma imagem de um quadro",
                     "response_format": "url"}
            # sem header de auth: 401 do GatewayGuard (middleware), antes
            # de qualquer trabalho — nada chega ao Muse nem ao handler
            r0 = await http.post("/v1/images/generations", json=corpo)
            assert r0.status_code == 401
            err = r0.json()["error"]
            assert err["type"] == "auth_error"
            assert gateway_env.recorded_chats == []
            assert fetch_calls == []
            # autenticado chega ao handler: script vazio produz o erro
            # controlado do proprio endpoint (502), nunca 500
            r1 = await http.post("/v1/images/generations", json=corpo,
                                 headers=_auth())
            assert r1.status_code == 502
            err1 = r1.json()["error"]
            assert err1["type"] == "api_error"
            assert len(gateway_env.recorded_chats) >= 1  # rodou o turno

    asyncio.run(run())


# ======================================================================
# 7. Geracoes sequenciais com medias distintas: sem contaminacao
# ======================================================================

def test_segunda_geracao_nao_contamina(gateway_env, media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    png1 = png_teste()
    png2 = png_teste() + b"-segunda-geracao"  # bytes distintos por URL
    vm1 = VM_URL.replace(".webp", ".png")
    vm2 = VM_URL.replace("aaa-bbb-ccc", "ddd-eee-fff") \
        .replace(".webp", ".png")
    bytes_por_url = {vm1: png1, vm2: png2}
    downloads: list[str] = []

    async def fake_fetch(url):
        downloads.append(url)
        return bytes_por_url[url], True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def run():
        async with _client_asgi() as http:
            # geracao 1: presentation apontando pra VM_URL
            gateway_env.chat_script.append([_evento_imagem(png1, vm1),
                                            _done()])
            r1 = await http.post("/v1/images/generations",
                                 json=_corpo_images(), headers=_auth())
            assert r1.status_code == 200
            url1 = r1.json()["data"][0]["url"]
            t1 = _token_no_texto(url1)
            # geracao 2: presentation DIFERENTE (outra URL na VM)
            gateway_env.chat_script.append([_evento_imagem(png2, vm2),
                                            _done()])
            r2 = await http.post("/v1/images/generations",
                                 json=_corpo_images(), headers=_auth())
            assert r2.status_code == 200
            url2 = r2.json()["data"][0]["url"]
            t2 = _token_no_texto(url2)
            # cada resposta entrega a URL do SEU token
            assert t1 != t2
            assert url1.endswith(f"/media/{t1}")
            assert url2.endswith(f"/media/{t2}")
            # GETs devolvem os bytes corretos respectivos
            g1 = await http.get(f"/media/{t1}")
            g2 = await http.get(f"/media/{t2}")
            assert g1.status_code == 200 and g2.status_code == 200
            assert g1.content == png1
            assert g2.content == png2
            # re-GET do 1o token apos a 2a geracao: cache intacto
            g1b = await http.get(f"/media/{t1}")
            assert g1b.content == png1

    asyncio.run(run())
    # cada fonte consultada exatamente uma vez (sem refetch cruzado)
    assert len(downloads) == 2
    assert set(downloads) == {vm1, vm2}
