"""P08: contrato de erro por protocolo fora do guard (handlers de app).

Rotas inexistentes (404), corpo invalido (422) e excecao nao tratada
(502) respondem no MESMO envelope que o GatewayGuard._deny usa:
- /v1/messages*  -> shape do SDK Anthropic {"type":"error","error":{...}};
- outras rotas   -> envelope generico {"error":{"message","type","code"}}.

Apos headers de SSE enviados NAO ha troca de status (contrato do plano
P08 item 8) — o evento terminal e responsabilidade dos adaptadores
(coberto por tests/test_vistoria_wave2.py).
"""

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import server  # noqa: E402

try:
    import httpx2 as hx
except ImportError:
    hx = pytest.importorskip("httpx", reason="httpx/httpx2 nao instalado")


def _key() -> str:
    # o api_key nasce no startup do python server.py; testes que
    # precisam de requests autenticados semeiam um valor de teste
    # (gateway_env de outros arquivos faz snapshot/restore do state)
    if not server.state.get("api_key"):
        server.state["api_key"] = "k-teste-contrato-erro"
    return server.state["api_key"]


def _client(raise_app_exceptions=True):
    return hx.AsyncClient(
        transport=hx.ASGITransport(app=server.app,
                                   raise_app_exceptions=raise_app_exceptions),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {_key()}"})


def _body(resp) -> dict:
    return json.loads(resp.content)


def test_404_rota_inexistente_envelope_generico():
    async def run():
        async with _client() as c:
            return await c.get("/rota-que-nao-existe")

    r = asyncio_run(run())
    assert r.status_code == 404
    b = _body(r)
    assert "type" not in b
    assert b["error"]["code"] == 404
    assert b["error"]["type"] == "invalid_request_error"


def test_404_sob_messages_usa_shape_anthropic():
    async def run():
        async with _client() as c:
            return await c.post("/v1/messages/count_tokens_xpto",
                                json={"model": "muse"})

    r = asyncio_run(run())
    assert r.status_code == 404
    b = _body(r)
    assert b["type"] == "error"
    assert b["error"]["type"] == "not_found_error"
    assert b["error"]["message"]


def test_400_corpo_invalido_mapeia_msg_e_tipo():
    """As rotas validam o corpo manualmente (sem pydantic): body sem
    messages[] responde 400 no envelope generico com o campo citado —
    nunca AttributeError->500 (S5)."""
    async def run():
        async with _client() as c:
            # /v1/chat/completions exige "messages" (bridge.valida)
            return await c.post("/v1/chat/completions", json={"model": "muse"})

    r = asyncio_run(run())
    assert r.status_code == 400
    b = _body(r)
    # shape do SDK OpenAI (_oa_err): o status HTTP carrega o codigo;
    # "code" fica None para o cliente mapear como invalid_request
    assert b["error"]["type"] == "invalid_request_error"
    assert b["error"]["code"] is None and b["error"]["param"] is None
    # campo faltante citado no texto (sem dumpar o corpo inteiro)
    assert "messages" in b["error"]["message"]


def test_502_excecao_nao_tratada_sanitizada():
    TOKEN = "datr" + "A" * 60  # rodada longa = segredo simulado

    async def boom():
        raise RuntimeError(f"falha interna com segredo {TOKEN}")

    route_added = False

    async def run():
        nonlocal route_added
        server.app.add_api_route("/v1/__boom_teste", boom, methods=["GET"])
        route_added = True
        try:
            # raise_app_exceptions=False: o ServerErrorMiddleware do
            # starlette re-levanta APOS enviar a resposta JSON
            async with _client(raise_app_exceptions=False) as c:
                return await c.get("/v1/__boom_teste")
        finally:
            server.app.router.routes[:] = [
                r_ for r_ in server.app.router.routes
                if getattr(r_, "path", None) != "/v1/__boom_teste"]
            route_added = False

    r = asyncio_run(run())
    assert r.status_code == 502
    b = _body(r)
    assert b["error"]["code"] == 502
    assert b["error"]["type"] == "api_error"
    assert TOKEN not in r.text
    assert "[redacted]" in b["error"]["message"]
    assert route_added is False


def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)
