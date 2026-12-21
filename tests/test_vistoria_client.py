"""Regressao da vistoria do muse/client.py (18/12/2026). Sem rede real."""

import asyncio
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from muse import client as client_mod  # noqa: E402
from muse import metrics  # noqa: E402
from muse.client import (  # noqa: E402
    MuseClient, MuseError, _Waiter, _dominio_corresponde,
    load_cookies, write_cookies_atomic)
from muse.transport import Response  # noqa: E402


# ---------- BLOQUEADOR: _send serializado (ordem de nonce) ----------

def test_send_concorrente_agrupa_frames_em_ordem():
    enviados = []

    class FakeWS:
        async def send(self, frame):
            await asyncio.sleep(0.01)  # janela p/ intercalar sem lock
            enviados.append(frame.decode())

    class FakeTransport:
        def __init__(self):
            self.nonce = 0
            self.stream = 0

        def encrypt_http_request(self, method, path, headers, body):
            # nonce incrementa na cifra, como no noise.py
            self.stream += 1
            frames = []
            for _ in range(3):
                self.nonce += 1
                frames.append(f"{path}:{self.nonce}".encode())
            return self.stream, frames

    client = MuseClient("dummy-cookies.txt")
    client.ws = FakeWS()
    client.transport = FakeTransport()

    async def run():
        await asyncio.gather(
            client._send("POST", "/a", b"{}"),
            client._send("POST", "/b", b"{}"))

    asyncio.run(run())
    # frames agrupados por request e nonces crescentes na ordem de envio
    prefixos = [f.split(":")[0] for f in enviados]
    assert prefixos in (["/a"] * 3 + ["/b"] * 3, ["/b"] * 3 + ["/a"] * 3)
    nonces = [int(f.split(":")[1]) for f in enviados]
    assert nonces == sorted(nonces)


# ---------- GUARD: _cancel_chat sem geracao ativa nao envia ----------

def test_cancel_chat_guard_sem_e_com_geracao_ativa():
    client = MuseClient("dummy-cookies.txt")
    chamadas = []

    async def fake_request(method, path, body=b"", timeout=60.0,
                           _retry=True):
        chamadas.append((method, path))
        return 200, b"{}"

    client.request = fake_request

    async def run():
        await client._cancel_chat("sid-sem-geracao")
        assert chamadas == []  # cancel cruzado: nao manda POST
        client._active_start("sid-ativa")
        await client._cancel_chat("sid-ativa")
        assert chamadas == [("POST", "/chat/cancel")]
        # token consumido: segundo cancel sem geracao nova nao envia
        await client._cancel_chat("sid-ativa")
        assert len(chamadas) == 1

    asyncio.run(run())


# ---------- MEDIO 5/6: cookie expirado e domain-match ----------

def test_cookie_expirado_nao_entra_session_e_futuro_entram(tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text(
        ".muse.ai\tTRUE\t/\tTRUE\t1000000000\tmorto\tX\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\tsessao\tY\n"
        ".muse.ai\tTRUE\t/\tTRUE\t4102444800\tfuturo\tZ\n",
        encoding="utf-8")
    assert load_cookies(str(f)) == {"sessao": "Y", "futuro": "Z"}


def test_dominio_corresponde_sufixo_publico_e_vazio():
    assert _dominio_corresponde("ai", "muse.ai") is False
    assert _dominio_corresponde("", "muse.ai") is False
    assert _dominio_corresponde("muse.ai", "muse.ai") is True
    assert _dominio_corresponde(".muse.ai", "sub.muse.ai") is True
    assert _dominio_corresponde("evil-muse.ai", "muse.ai") is False


# ---------- MEDIO 4: waiter com teto ----------

def test_waiter_fila_limitada_e_reset_garantido():
    w = _Waiter(lambda r: True)
    for _ in range(_Waiter.QUEUE_MAX + 88):
        w.offer(Response(kind="body_chunk", stream_id=1, body=b"x"))
    assert w.queue.qsize() == _Waiter.QUEUE_MAX
    assert w.dropped == 88
    # reset disconnected expulsa o mais velho e entra mesmo com fila cheia
    assert w.offer(Response("reset", 0, reset_reason="disconnected"))
    assert w.queue.qsize() == _Waiter.QUEUE_MAX
    itens = [w.queue.get_nowait() for _ in range(w.queue.qsize())]
    assert itens[-1].reset_reason == "disconnected"


# ---------- MEDIO 3: POST nao reenvia em reset; GET reenvia ----------

def _client_request_full(scripts):
    client = MuseClient("dummy-cookies.txt")
    sends = []

    async def noop(*a, **kw):
        return None

    async def fake_send(method, path, body=b""):
        sends.append((method, path))
        sid = len(sends)
        for resp in scripts.pop(0):
            client._waiters[-1].offer(resp(sid))
        return sid

    client._connect_restored = noop
    client._send = fake_send
    return client, sends


def _reset(sid):
    return Response("reset", 0, reset_reason="disconnected")


def test_post_reset_nao_reenvia_levanta_muse_error():
    client, sends = _client_request_full([[_reset]])
    with pytest.raises(MuseError):
        asyncio.run(client.request_full(
            "POST", "/client/invoke-result", b"{}", timeout=5))
    assert sends == [("POST", "/client/invoke-result")]


def test_get_reset_reenvia_uma_vez():
    def ok(sid):
        return Response(kind="response", stream_id=sid, status=200,
                        body=b"ok", end_body=True)
    client, sends = _client_request_full([[_reset], [ok]])
    status, body, complete = asyncio.run(
        client.request_full("GET", "/api/session/list", timeout=5))
    assert (status, body, complete) == (200, b"ok", True)
    assert len(sends) == 2


# ---------- MEDIO 7: _api nao retenta 4xx; 429 respeita Retry-After ----------

class _FakeApiResp:
    def __init__(self, status, headers=None):
        self.status_code = status
        self.headers = headers or {"content-type": "application/json"}
        self.text = "erro"

    def json(self):
        return {"ok": True}


def _client_api(monkeypatch, respostas):
    client = MuseClient("dummy-cookies.txt")
    client._ensure_http = lambda: None
    chamadas = []
    sleeps = []

    class FakeHTTP:
        def request(self, method, url, json=None, timeout=None):
            chamadas.append((method, url))
            return respostas.pop(0)

    client._http = FakeHTTP()
    monkeypatch.setattr(client_mod.time, "sleep", sleeps.append)
    return client, chamadas, sleeps


def test_api_401_falha_imediata(monkeypatch):
    client, chamadas, sleeps = _client_api(monkeypatch, [_FakeApiResp(401)])
    monkeypatch.setattr(metrics, "AUTH_REJEITADA", {"ultimo_ts": 0.0})
    with pytest.raises(MuseError) as ei:
        client._api("GET", "/api/session")
    assert ei.value.status == 401
    assert len(chamadas) == 1
    assert sleeps == []
    # SESSAO-VISIVEL: 401 observado fora do probe sinaliza o watchdog
    # (o probe pode ver so TimeoutError e perder o 401 no texto)
    assert metrics.AUTH_REJEITADA["ultimo_ts"] > 0.0


def test_api_404_nao_sinaliza_auth_rejeitada(monkeypatch):
    monkeypatch.setattr(metrics, "AUTH_REJEITADA", {"ultimo_ts": 0.0})
    client, _, _ = _client_api(monkeypatch, [_FakeApiResp(404)])
    with pytest.raises(MuseError):
        client._api("GET", "/api/session")
    assert metrics.AUTH_REJEITADA["ultimo_ts"] == 0.0


def test_api_500_retenta_5_sem_sleep_final(monkeypatch):
    client, chamadas, sleeps = _client_api(
        monkeypatch, [_FakeApiResp(500) for _ in range(5)])
    with pytest.raises(MuseError) as ei:
        client._api("GET", "/api/session")
    assert ei.value.status == 500
    assert len(chamadas) == 5
    assert sleeps == [2, 4, 6, 8]  # sem sleep apos a ultima


def test_api_429_respeita_retry_after(monkeypatch):
    client, chamadas, sleeps = _client_api(monkeypatch, [
        _FakeApiResp(429, {"Retry-After": "1",
                           "content-type": "application/json"}),
        _FakeApiResp(200)])
    assert client._api("GET", "/api/session") == {"ok": True}
    assert len(chamadas) == 2
    assert sleeps == [1.0]


# ---------- MEDIO 2: close durante handshake nao ressuscita ----------

def test_close_durante_handshake_nada_ressuscita(monkeypatch):
    client = MuseClient("dummy-cookies.txt")
    client._vm_id = "vm-1"
    client._token = "tok"
    client._token_at = time.time()
    fechou_http = []

    class FakeSession:
        def close(self):
            fechou_http.append(True)

    client._http = FakeSession()

    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()
        ws_fechado = []

        class FakeWS:
            async def send(self, data):
                return None

            async def recv(self):
                entered.set()
                await release.wait()
                return b"msg2"

            async def close(self):
                ws_fechado.append(True)

        async def fake_connect(*a, **kw):
            return FakeWS()

        monkeypatch.setattr(client_mod.websockets, "connect", fake_connect)
        task_connect = asyncio.create_task(client.connect())
        await asyncio.wait_for(entered.wait(), timeout=5)
        task_close = asyncio.create_task(client.close())
        await asyncio.sleep(0.05)  # close seta _closed e espera o lock
        assert client._closed is True
        release.set()
        with pytest.raises(MuseError, match="fechado"):
            await task_connect
        await asyncio.wait_for(task_close, timeout=5)
        assert ws_fechado == [True]

    asyncio.run(run())
    assert client.ws is None
    assert client.transport is None
    assert client._reader_task is None
    assert client._heartbeat_task is None
    assert fechou_http == [True]


# ---------- MENOR 19: valor com \\x0b nao quebra linha no writer ----------

def test_write_cookies_valor_com_vt_nao_quebra_linha(tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text(
        ".muse.ai\tTRUE\t/\tTRUE\t0\tsess\tA\x0bB\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\tother\tOLD\n",
        encoding="utf-8")
    assert write_cookies_atomic(str(f), {"other": "NEW"}) is True
    linhas = f.read_text(encoding="utf-8").split("\n")
    assert linhas[0].endswith("\tsess\tA\x0bB")
    assert linhas[1].endswith("\tother\tNEW")
    assert linhas[2] == ""
