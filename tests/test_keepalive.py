"""Testes A-E (15/12/2026): keepalive de cookies, SSE keepalive,
fail-fast do pool, _drop em sessao invalida e retry do chat.stream.

Tudo com mocks — nenhuma rede real.
"""

import asyncio
import http.client
import io
import json
import os
import sys
import threading
import time
import types
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from muse import client as client_mod  # noqa: E402
from muse.client import (  # noqa: E402
    MuseClient, MuseError, load_cookies, write_cookies_atomic)
from muse.transport import Response  # noqa: E402
from server import ConnPool, PoolBusyError, PoolEntry  # noqa: E402


# ---------- fakes ----------

class FakeResp:
    def __init__(self, status, cookies=None):
        self.status_code = status
        self.cookies = cookies or {}


class FakeHTTP:
    def __init__(self, resp):
        self.resp = resp
        self.headers = {}
        self.cookies = {}
        self.urls = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return self.resp


class FakePoolClient:
    def __init__(self, cookies_file="x", vm_id=None, origin="x", shared=None):
        self.closed = False
        self.dedicated = False
        self.ws = None
        self._vm_id = "vm-1"
        self._closed = False
        self._gen = 0

    async def connect(self, force_new_token=False):
        pass

    async def close(self):
        self.closed = True
        self._closed = True

    async def request(self, method, path, timeout=None):
        return 200, b"{}"


def make_pool(monkeypatch, tmp_path, max_conns=2):
    monkeypatch.setattr(server, "MuseClient", FakePoolClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setitem(server.state, "sessions", {})
    return ConnPool("dummy-cookies.txt", max_conns=max_conns)


def write_cookie_file(path):
    path.write_text(
        "# Netscape HTTP Cookie File\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\tsess\tOLD\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\tother\tKEEP\n",
        encoding="utf-8")


def montar_transporte(client, set_cookies):
    """Mock SO do transporte: sessao/jar requests de verdade, adapter
    devolve Set-Cookie crus — o merge no jar e o do requests real
    (extract_cookies_to_jar), sem rede."""
    from requests.adapters import HTTPAdapter
    from urllib3.response import HTTPResponse

    class Adapter(HTTPAdapter):
        def send(self, request, **kwargs):
            raw = HTTPResponse(
                body=io.BytesIO(b"{}"),
                headers={"Content-Type": "application/json"},
                status=200, preload_content=False,
                request_method="GET", request_url=request.url)
            for cookie in set_cookies:
                raw.headers.add("Set-Cookie", cookie)
            cabecalho = "".join(
                f"Set-Cookie: {c}\r\n" for c in set_cookies)
            cabecalho += "Content-Type: application/json\r\n\r\n"
            raw._original_response = types.SimpleNamespace(
                msg=http.client.parse_headers(
                    io.BytesIO(cabecalho.encode())),
                isclosed=lambda: False)
            return self.build_response(request, raw)

    client._http.mount("https://", Adapter())


# ---------- A. keepalive de cookies ----------

def test_keepalive_rotaciona_merge_e_grava_atomico(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(200, {"sess": "NEW", "fresh": "X"}))
    status, changed = client.renew_session_cookies()
    assert (status, changed) == (200, True)
    assert client._http.urls == ["https://muse.ai/api/session"]
    cookies = load_cookies(str(f))
    assert cookies["sess"] == "NEW"
    assert cookies["other"] == "KEEP"
    assert cookies["fresh"] == "X"
    assert client._cookies["sess"] == "NEW"
    text = f.read_text(encoding="utf-8")
    assert text.startswith("# Netscape")
    assert list(tmp_path.glob("*.tmp")) == []


def test_keepalive_sem_mudanca_nao_regrava(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(200, {"sess": "OLD"}))
    assert client.renew_session_cookies() == (200, False)
    assert f.read_bytes() == before


def test_keepalive_401_nao_crasha_e_conta_falha(tmp_path, capsys,
                                                monkeypatch):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(401))
    assert client.renew_session_cookies() == (401, False)
    assert f.read_bytes() == before
    monkeypatch.setitem(server._KEEPALIVE, "renovacoes", 0)
    monkeypatch.setitem(server._KEEPALIVE, "falhas", 0)
    monkeypatch.setitem(server._KEEPALIVE, "ultimo_ts", None)
    ok = asyncio.run(server._keepalive_once(client))
    assert ok is False
    assert server._KEEPALIVE["falhas"] == 1
    assert server._KEEPALIVE["renovacoes"] == 0
    assert server._KEEPALIVE["ultimo_ts"] is not None
    assert "[keepalive] sessao rejeitada (HTTP 401)" in capsys.readouterr().out


def test_keepalive_loop_zero_desabilita():
    asyncio.run(asyncio.wait_for(server._keepalive_loop(0), timeout=1))
    assert server._env_seconds("MUSE_KEEPALIVE_S_INEXISTENTE_X", 600) == 600


def test_healthz_expoe_keepalive(monkeypatch, tmp_path):
    make_pool(monkeypatch, tmp_path)
    entry = PoolEntry("__control__", FakePoolClient(), None, None,
                      sticky=True)

    class FakePool:
        def stats(self):
            return {"entries": 1}

        @asynccontextmanager
        async def acquire(self, key):
            yield entry

    monkeypatch.setitem(server.state, "pool", FakePool())
    monkeypatch.setitem(server.state, "session", "auto")
    out = asyncio.run(server.healthz())
    assert out["ok"] is True
    assert set(out["keepalive"]) == {"renovacoes", "falhas", "ultimo_ts"}


# ---------- B. SSE keepalive ----------

class FakeRequest:
    async def is_disconnected(self):
        return False


def test_sse_keepalive_so_antes_do_primeiro_token(monkeypatch):
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.03")

    class SlowClient:
        async def chat(self, session_id, prompt, items=None):
            await asyncio.sleep(0.12)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id, "text": "oi"}}
            await asyncio.sleep(0.12)
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"session_id": session_id,
                               "status": "completed"}}

    async def collect():
        return [item async for item in server.chat_events(
            FakeRequest(), SlowClient(), "ola", session_id="sid-123456")]

    items = asyncio.run(collect())
    kinds = [k for k, _ in items]
    first_event = kinds.index("event")
    assert "ping" in kinds[:first_event]
    assert "ping" not in kinds[first_event:]


def test_sse_keepalive_comentario_openai_e_anthropic(monkeypatch):
    async def fake_round(request, body, protocol, result):
        yield ("ping", None)
        yield ("text", "oi")
        result["text"] = "oi"
        result["calls"] = None

    monkeypatch.setattr(server, "run_chat_round", fake_round)

    async def collect(gen):
        return [x async for x in gen]

    oa = asyncio.run(collect(server._oa_stream(None, {}, "muse", False)))
    assert oa[0] == ": keepalive\n\n"
    assert "assistant" in oa[1]
    anth = asyncio.run(collect(
        server._anth_stream(None, {}, "muse", "msg_1")))
    assert anth[0] == ": keepalive\n\n"
    assert "message_start" in anth[1]


# ---------- C. fail-fast do pool ----------

def _saturate(pool, age_s):
    pool._free_slots = []
    for i in range(pool.max_conns):
        e = PoolEntry(f"conv:c{i}", FakePoolClient(), f"node-{i}", i)
        e.in_flight = 1
        e.last_used = time.monotonic() - age_s
        pool.entries[e.key] = e


def test_pool_fail_fast_429_com_motivo(monkeypatch, tmp_path):
    pool = make_pool(monkeypatch, tmp_path, max_conns=2)
    _saturate(pool, age_s=pool.SATURATED_WAIT_S + 60)

    async def attempt():
        async with pool.acquire("conv:nova"):
            pass

    t0 = time.monotonic()
    with pytest.raises(PoolBusyError, match=r"pool ocupado \(2/2") as ei:
        asyncio.run(attempt())
    assert time.monotonic() - t0 < 2
    assert ei.value.status == 429
    assert "conexoes em uso" in str(ei.value)


def test_pool_burst_recente_espera_antes_do_429(monkeypatch, tmp_path):
    pool = make_pool(monkeypatch, tmp_path, max_conns=2)
    pool.SATURATED_WAIT_S = 0.25
    _saturate(pool, age_s=0)

    async def attempt():
        async with pool.acquire("conv:nova"):
            pass

    t0 = time.monotonic()
    with pytest.raises(PoolBusyError):
        asyncio.run(attempt())
    assert time.monotonic() - t0 >= 0.2


# ---------- D. _drop em sessao invalida ----------

def _entry_no_pool(pool, key="conv:abc"):
    e = PoolEntry(key, FakePoolClient(), "node-0", 0)
    pool.entries[key] = e
    pool._free_slots = [1]
    server.state["sessions"]["abc"] = {"sid": "sid-velho",
                                       "created_at": 0, "last_used": 0}
    return e


def test_drop_em_chat_stream_status_invalido(monkeypatch, tmp_path):
    pool = make_pool(monkeypatch, tmp_path)
    entry = _entry_no_pool(pool)

    async def attempt():
        async with pool.acquire("conv:abc",
                                drop_on_session_error=True):
            raise MuseError("chat.stream: 500 b'err'", status=500,
                            kind="chat_stream")

    with pytest.raises(MuseError):
        asyncio.run(attempt())
    assert "conv:abc" not in pool.entries
    assert entry.client.closed is True
    assert "abc" not in server.state["sessions"]
    assert 0 in pool._free_slots


def test_drop_em_falha_de_auth(monkeypatch, tmp_path):
    pool = make_pool(monkeypatch, tmp_path)
    _entry_no_pool(pool)

    async def attempt():
        async with pool.acquire("conv:abc",
                                drop_on_session_error=True):
            raise MuseError("API /api/session falhou: 401: x",
                            status=401, kind="api")

    with pytest.raises(MuseError):
        asyncio.run(attempt())
    assert "conv:abc" not in pool.entries
    assert "abc" not in server.state["sessions"]


def test_erro_generico_nao_dropa(monkeypatch, tmp_path):
    pool = make_pool(monkeypatch, tmp_path)
    entry = _entry_no_pool(pool)

    async def attempt():
        async with pool.acquire("conv:abc",
                                drop_on_session_error=True):
            raise MuseError("boom generico")

    with pytest.raises(MuseError):
        asyncio.run(attempt())
    assert pool.entries["conv:abc"] is entry
    assert "abc" in server.state["sessions"]
    assert entry.in_flight == 0


# ---------- E. retry do chat.stream ----------

class ChatHarness:
    """MuseClient com transporte roteirizado, sem rede/WS."""

    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.sends = 0
        self.connects = []
        self.disconnects = 0
        self.waiter = None
        client = MuseClient("dummy-cookies.txt")
        self.client = client

        async def _noop(*a, **kw):
            return None

        async def _connect(force_new_token=False):
            self.connects.append(force_new_token)

        async def _disconnect(gen=None):
            self.disconnects += 1
            return True

        async def _send(method, path, body):
            self.sends += 1
            sid = self.sends
            for make in self.scripts.pop(0):
                self.waiter.queue.put_nowait(make(sid))
            return sid

        def _register(pred):
            self.waiter = type("W", (), {"queue": asyncio.Queue()})()
            return self.waiter

        client._connect_restored = _noop
        client.subscribe = _noop
        client._after_reconnect = _noop
        client._cancel_chat = _noop
        client.connect = _connect
        client._disconnect = _disconnect
        client._send = _send
        client._register = _register
        client._unregister = lambda w: None

    async def collect(self):
        return [ev async for ev in self.client.chat("sid-123456", "ola")]


def _resp(status):
    return lambda sid: Response(kind="response", stream_id=sid,
                                status=status, body=b"err")


def _chunk(*events):
    body = b"".join(
        (json.dumps({"type": "event", "event": name,
                     "payload": payload}) + "\n").encode()
        for name, payload in events)
    return lambda sid: Response(kind="body_chunk", stream_id=sid, body=body)


_TEXT = ("delta.text_append", {"session_id": "sid-123456", "text": "oi"})
_DONE = ("delta.message_done",
         {"session_id": "sid-123456", "status": "completed"})


def test_chat_stream_retry_sem_emissao():
    h = ChatHarness([
        [_resp(500)],
        [_resp(200), _chunk(_TEXT, _DONE)],
    ])
    events = asyncio.run(h.collect())
    texts = [e["payload"]["text"] for e in events
             if e.get("event") == "delta.text_append"]
    assert texts == ["oi"]
    assert h.sends == 2
    assert h.connects == [True]
    assert h.disconnects == 1


def test_chat_stream_sem_retry_apos_emissao():
    h = ChatHarness([
        [_resp(200), _chunk(_TEXT), _resp(500)],
    ])
    got = []

    async def collect():
        async for ev in h.client.chat("sid-123456", "ola"):
            got.append(ev)

    with pytest.raises(MuseError) as ei:
        asyncio.run(collect())
    assert ei.value.status == 500
    assert ei.value.kind == "chat_stream"
    assert [e.get("event") for e in got] == ["delta.text_append"]
    assert h.sends == 1
    assert h.connects == []


def test_chat_stream_retry_esgota_3_tentativas():
    h = ChatHarness([[_resp(503)], [_resp(503)], [_resp(503)]])
    with pytest.raises(MuseError) as ei:
        asyncio.run(h.collect())
    assert ei.value.status == 503
    assert h.sends == 3
    assert h.connects == [True, True]


def test_sse_keepalive_durante_tail_de_media(monkeypatch):
    # muse B5/M3 (validacao): o tail de media e mudo no SSE (ate 120s) —
    # cliente/proxy idle desconecta e o finally CANCELARIA a geracao.
    # O marcador media.commentary arma o ping pos-output.
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.03")

    class MediaClient:
        async def chat(self, session_id, prompt, items=None):
            await asyncio.sleep(0.09)  # thinking antes do 1o output
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id,
                               "text": "Vou gerar.", "message_id": "m1"}}
            yield {"type": "event", "event": "media.commentary",
                   "payload": {"session_id": session_id}}
            await asyncio.sleep(0.15)  # tail mudo (geracao)
            yield {"type": "event", "event": "delta.presentation",
                   "payload": {"kind": "image", "data": {"images": [{
                       "label": "img", "variants": {
                           "original": "https://v/x.webp"}}]}}}
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"session_id": session_id,
                               "status": "completed"}}

    async def collect():
        return [item async for item in server.chat_events(
            FakeRequest(), MediaClient(), "gere", session_id="sid-123456")]

    items = asyncio.run(collect())
    kinds = [k for k, _ in items]
    first_event = kinds.index("event")
    # ping ANTES do 1o output (thinking) E DURANTE o tail mudo
    assert "ping" in kinds[:first_event]
    assert "ping" in kinds[first_event:]


# ---------- G. GOAL-REVIEW G04: heartbeat de turno bufferizado ----------

def test_sse_keepalive_bufferizado_com_backend_ativo(monkeypatch):
    # G04: em turno bufferizado (revisao/JSON mode) nada sai ao vivo e
    # eventos continuos do backend (task.status) resetam o clock de
    # atividade `last` a cada iteracao — o heartbeat tem de ser regido por
    # um clock PROPRIO de saida ao cliente (ping_clock), senao o SSE fica
    # mudo enquanto o backend trabalha e cliente/proxy derruba a geracao.
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.03")

    class BusyClient:
        async def chat(self, session_id, prompt, items=None):
            for _ in range(20):
                # backend ATIVO: evento a cada ~20ms por 400ms, sem texto
                yield {"type": "event", "event": "task.status",
                       "payload": {"session_id": session_id,
                                   "status": "running"}}
                await asyncio.sleep(0.02)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id, "text": "oi"}}
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"session_id": session_id,
                               "status": "completed"}}

    async def collect():
        return [item async for item in server.chat_events(
            FakeRequest(), BusyClient(), "ola", session_id="sid-123456",
            ping_until_output=True)]

    items = asyncio.run(collect())
    kinds = [k for k, _ in items]
    assert kinds.count("ping") >= 3, kinds


def test_sse_keepalive_bufferizado_continua_apos_texto(monkeypatch):
    # G04: no buffer o texto NAO chega ao cliente (got_output permanece
    # False por design — `got_output = not ping_until_output`) — o ping
    # continua DEPOIS do 1o texto enquanto o turno durar.
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.03")

    class SlowTextClient:
        async def chat(self, session_id, prompt, items=None):
            await asyncio.sleep(0.08)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id, "text": "a"}}
            await asyncio.sleep(0.08)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id, "text": "b"}}
            await asyncio.sleep(0.08)
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"session_id": session_id,
                               "status": "completed"}}

    async def collect():
        return [item async for item in server.chat_events(
            FakeRequest(), SlowTextClient(), "ola", session_id="sid-123456",
            ping_until_output=True)]

    items = asyncio.run(collect())
    kinds = [k for k, _ in items]
    first_event = kinds.index("event")
    assert "ping" in kinds[:first_event]
    assert "ping" in kinds[first_event:]


def test_sse_sem_buffer_backend_ativo_nao_pinge(monkeypatch):
    # G04 (controle negativo): fora do modo bufferizado o heartbeat
    # pre-output continua atado a OCIOSIDADE DO BACKEND — eventos
    # continuos NAO geram ping (o stream real alimenta o cliente; o clock
    # proprio so existe com ping_until_output).
    monkeypatch.setenv("MUSE_SSE_KEEPALIVE_S", "0.03")

    class BusyClient:
        async def chat(self, session_id, prompt, items=None):
            for _ in range(12):
                yield {"type": "event", "event": "task.status",
                       "payload": {"session_id": session_id,
                                   "status": "running"}}
                await asyncio.sleep(0.02)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"session_id": session_id, "text": "oi"}}
            yield {"type": "event", "event": "delta.message_done",
                   "payload": {"session_id": session_id,
                               "status": "completed"}}

    async def collect():
        return [item async for item in server.chat_events(
            FakeRequest(), BusyClient(), "ola", session_id="sid-123456")]

    items = asyncio.run(collect())
    kinds = [k for k, _ in items]
    assert "ping" not in kinds, kinds


# ---------- F. COOKIE-01..04 ----------

@pytest.mark.parametrize("updates", [
    {"sess": "NEW\tX"}, {"sess": "NEW\rX"}, {"sess": "NEW\nX"},
    {"sess": "NEW\x00X"}, {"se\tss": "NEW"}, {"se\nss": "NEW"},
    {"": "NEW"}, {"se ss": "NEW"}, {"se;ss": "NEW"},
    {"se\u2028ss": "NEW"}, {"se\u0085ss": "NEW"},  # nome nao-ASCII
    {"sess\u00e9": "NEW"},
    {"sess": 123}, {"sess": None}, {123: "NEW"},
])
def test_cookie_invalido_rejeitado_arquivo_byte_identico(
        tmp_path, capsys, updates):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    assert write_cookies_atomic(str(f), updates) is False
    assert f.read_bytes() == before
    assert "[cookies] cookie rejeitado" in capsys.readouterr().out
    assert list(tmp_path.glob("*.tmp")) == []


def test_cookie_invalido_pulado_valido_aplicado_no_renew(tmp_path, capsys):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(
        200, {"sess": "NEW\nINJETADO", "fresh": "X", "tipado": 7}))
    assert client.renew_session_cookies() == (200, True)
    cookies = load_cookies(str(f))
    assert cookies["sess"] == "OLD"  # invalido nao mutou jar/arquivo
    assert client._cookies["sess"] == "OLD"
    assert cookies["fresh"] == "X"
    assert "tipado" not in cookies
    # jar real: invalido nao ficou, OLD restaurado canonico, sem dup
    assert client._http.cookies.get_dict() == {
        "sess": "OLD", "other": "KEEP", "fresh": "X"}
    assert [(c.name, c.domain, c.path) for c in client._http.cookies
            if c.name == "sess"] == [("sess", "muse.ai", "/")]
    assert "INJETADO" not in f.read_text(encoding="utf-8")
    assert "[cookies] cookie rejeitado" in capsys.readouterr().out


def test_write_cookies_idempotente_byte_identico(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    assert write_cookies_atomic(str(f), {"sess": "OLD"}) is False
    assert f.read_bytes() == before
    assert write_cookies_atomic(str(f), {"sess": "NEW"}) is True
    gravado = f.read_bytes()
    assert write_cookies_atomic(str(f), {"sess": "NEW"}) is False
    assert f.read_bytes() == gravado
    assert list(tmp_path.glob("*.tmp")) == []


def test_httponly_parseado_e_regravado_com_prefixo(tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text(
        "# comentario normal\n"
        "#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t0\tsess\tOLD\n",
        encoding="utf-8")
    assert load_cookies(str(f)) == {"sess": "OLD"}
    assert write_cookies_atomic(str(f), {"sess": "NEW"}) is True
    assert f.read_text(encoding="utf-8") == (
        "# comentario normal\n"
        "#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t0\tsess\tNEW\n")
    assert load_cookies(str(f)) == {"sess": "NEW"}


def test_dominio_estranho_nao_sobrescreve_nem_entra_no_jar(tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text(
        ".outro.com\tTRUE\t/\tTRUE\t0\tsess\tESTRANGEIRO\n"
        "muse.ai.evil.com\tTRUE\t/\tTRUE\t0\tother\tEVIL\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\tsess\tOLD\n"
        ".outro.com\tTRUE\t/\tTRUE\t0\tso_fora\tFORA\n",
        encoding="utf-8")
    assert load_cookies(str(f)) == {"sess": "OLD"}
    assert write_cookies_atomic(
        str(f), {"sess": "NEW", "so_fora": "DENTRO"}) is True
    linhas = f.read_text(encoding="utf-8").splitlines()
    assert linhas[0].endswith("\tsess\tESTRANGEIRO")  # intocada
    assert linhas[1].endswith("\tother\tEVIL")
    assert linhas[2].endswith("\tsess\tNEW")
    assert linhas[3].endswith("\tso_fora\tFORA")  # intocada
    assert linhas[4] == ".muse.ai\tTRUE\t/\tTRUE\t0\tso_fora\tDENTRO"
    assert load_cookies(str(f)) == {"sess": "NEW", "so_fora": "DENTRO"}


def test_remocao_no_jar_remove_linha_do_arquivo(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    assert write_cookies_atomic(str(f), {}, removals=["other"]) is True
    assert load_cookies(str(f)) == {"sess": "OLD"}
    assert "other" not in f.read_text(encoding="utf-8")
    gravado = f.read_bytes()
    assert write_cookies_atomic(str(f), {}, removals=["other"]) is False
    assert f.read_bytes() == gravado  # remocao idempotente


def test_renew_cookie_removido_no_backend_sai_do_arquivo(tmp_path):
    # Jar requests DE VERDADE + mock so do transporte: a expiracao
    # Domain=muse.ai nao remove sozinha a entrada canonica (o
    # cookiejar normaliza p/ .muse.ai) e nao aparece em resp.cookies
    # — a purga tem que tirar TODAS as variantes dominio/path do jar.
    from requests.cookies import RequestsCookieJar, create_cookie
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))  # sessao requests real
    client._ensure_http()
    assert isinstance(client._http.cookies, RequestsCookieJar)
    # variantes que o merge de Set-Cookies antigos pode ter deixado
    client._http.cookies.set_cookie(create_cookie(
        "sess", "OLD", domain=".muse.ai", path="/api"))
    client._http.cookies.set_cookie(create_cookie(
        "sess", "OLD", domain="www.muse.ai", path="/"))
    client._http.cookies.update({"sess": "OLD"})  # variante ''
    montar_transporte(client, [
        "sess=; Domain=muse.ai; Path=/; "
        "Expires=Thu, 01 Jan 1970 00:00:00 GMT"])
    assert client.renew_session_cookies() == (200, True)
    assert "sess" not in client._cookies
    assert load_cookies(str(f)) == {"other": "KEEP"}
    assert client._http.cookies.get_dict() == {"other": "KEEP"}
    assert [c for c in client._http.cookies if c.name == "sess"] == []


def test_hot_reload_cookie_removido_sai_do_jar_http(tmp_path):
    from requests.cookies import RequestsCookieJar
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))  # sessao/jar requests reais
    client._ensure_http()
    jar_antes = client._http.cookies
    assert isinstance(jar_antes, RequestsCookieJar)
    assert jar_antes.get_dict() == {"sess": "OLD", "other": "KEEP"}
    # dominio/path reais, nunca a variante '' do update(dict)
    assert {(c.domain, c.path) for c in jar_antes} == {("muse.ai", "/")}
    f.write_text(".muse.ai\tTRUE\t/\tTRUE\t0\tsess\tOLD\n",
                 encoding="utf-8")
    ns = f.stat().st_mtime_ns + 1_000_000
    os.utime(f, ns=(ns, ns))
    client._ensure_http()
    assert client._cookies == {"sess": "OLD"}
    assert client._http.cookies.get_dict() == {"sess": "OLD"}
    assert [c.name for c in client._http.cookies] == ["sess"]
    # swap atomico: referencia nova, jar antigo intacto p/ quem ja lia
    assert client._http.cookies is not jar_antes
    assert jar_antes.get_dict() == {"sess": "OLD", "other": "KEEP"}


def test_write_falha_no_replace_limpa_tmp_e_preserva_original(
        tmp_path, monkeypatch):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()

    def replace_que_falha(src, dst):
        raise OSError("falha simulada")

    monkeypatch.setattr(client_mod.os, "replace", replace_que_falha)
    with pytest.raises(OSError, match="falha simulada"):
        write_cookies_atomic(str(f), {"sess": "NEW"})
    assert f.read_bytes() == before
    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.skipif(os.name == "nt", reason="ACL do Windows, sem modo POSIX")
def test_write_cookies_permissao_restrita_posix(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    assert write_cookies_atomic(str(f), {"sess": "NEW"}) is True
    assert f.stat().st_mode & 0o777 == 0o600


def test_valores_legitimos_aceitos(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    valores = {
        "igual": "a=b=c", "barra": "a/b+c:d",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.assinatura",
        "b64": "aGVsbG8rd29ybGQ=", "vazio": "",
        "utf8": "caf\u00e9",  # valor nao-ASCII e permitido
    }
    assert write_cookies_atomic(str(f), valores) is True
    cookies = load_cookies(str(f))
    for name, value in valores.items():
        assert cookies[name] == value
    for linha in f.read_text(encoding="utf-8").splitlines():
        if linha and not linha.startswith("#"):
            assert len(linha.split("\t")) == 7


def test_update_vence_removal_mesmo_nome(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    assert write_cookies_atomic(
        str(f), {"sess": "NEW"}, removals=["sess", "other"]) is True
    assert load_cookies(str(f)) == {"sess": "NEW"}


def test_domain_match_rfc6265_pai_ip_e_host_only(tmp_path):
    f = tmp_path / "cookies.txt"
    f.write_text(
        ".muse.ai\tTRUE\t/\tTRUE\t0\tpai\tPAI\n"
        "www.muse.ai\tFALSE\t/\tTRUE\t0\tsub\tSUB\n"
        "\tFALSE\t/\tTRUE\t0\thostonly\tHOST\n"
        "evil-muse.ai\tTRUE\t/\tTRUE\t0\tevil\tEVIL\n",
        encoding="utf-8")
    # host www: linha do pai (.muse.ai) nao e dropada; campo vazio
    # NAO casa mais (vistoria: vazio casava tudo)
    assert load_cookies(str(f), "www.muse.ai") == {
        "pai": "PAI", "sub": "SUB"}
    # host pai: cookie so-do-sub nao desce
    assert load_cookies(str(f), "muse.ai") == {"pai": "PAI"}
    f.write_text(
        "127.0.0.1\tFALSE\t/\tFALSE\t0\tip\tIP\n"
        "0.0.1\tTRUE\t/\tFALSE\t0\tsufixo\tSUFIXO\n",
        encoding="utf-8")
    assert load_cookies(str(f), "127.0.0.1") == {"ip": "IP"}
    # linha nova p/ origem IP: sem ponto inicial invalido
    assert write_cookies_atomic(
        str(f), {"novo": "X"}, domain="127.0.0.1") is True
    assert "127.0.0.1\tTRUE\t/\tTRUE\t0\tnovo\tX" in \
        f.read_text(encoding="utf-8")


@pytest.mark.parametrize("domain", [
    "muse.ai\tTRUE\t/\tTRUE\t0\tevil\tY", "muse.ai\n.evil.com",
    "muse .ai", "muse.ai/evil", "", "..muse..ai",
])
def test_dominio_invalido_nao_injeta_linha_nova(tmp_path, domain):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    assert write_cookies_atomic(
        str(f), {"fresh": "X"}, domain=domain) is False
    assert f.read_bytes() == before
    assert "evil" not in f.read_text(encoding="utf-8")


def test_nome_hostil_repr_nao_quebra_writer(tmp_path, capsys):
    class Hostil:
        def __repr__(self):
            raise RuntimeError("repr hostil")

    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    assert write_cookies_atomic(
        str(f), {Hostil(): "X", "sess": "NEW"},
        removals=[Hostil()]) is True
    assert load_cookies(str(f))["sess"] == "NEW"
    assert "<repr-falhou>" in capsys.readouterr().out


def test_renew_rotacionado_vazio_remove_existente(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(200, {"sess": ""}))
    assert client.renew_session_cookies() == (200, True)
    assert "sess" not in client._cookies
    assert load_cookies(str(f)) == {"other": "KEEP"}
    assert client._http.cookies.get_dict() == {"other": "KEEP"}


def test_renew_invalido_mergeado_sai_do_jar_real(tmp_path):
    # requests ja mergeou o Set-Cookie invalido no jar durante o get();
    # a purga tira a variante invalida e restaura o OLD canonico.
    from requests.cookies import create_cookie
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)

    class HTTPQueMergeia(FakeHTTP):
        def get(self, url, timeout=None):
            self.cookies.set_cookie(create_cookie(
                "sess", "NEW\nINJETADO", domain=".muse.ai",
                path="/api"))
            return super().get(url, timeout=timeout)

    client = MuseClient(str(f))
    client._http = HTTPQueMergeia(FakeResp(
        200, {"sess": "NEW\nINJETADO", "fresh": "X"}))
    assert client.renew_session_cookies() == (200, True)
    assert client._http.cookies.get_dict() == {
        "sess": "OLD", "other": "KEEP", "fresh": "X"}
    assert all("INJETADO" not in (c.value or "")
               for c in client._http.cookies)
    assert load_cookies(str(f))["sess"] == "OLD"


# ---------- G. menores do review gemini (REVIEW-01) ----------

def test_expirado_path_outro_nao_remove_canonico(tmp_path, capsys):
    # RFC 6265: Max-Age=0 com Path=/outro expira so esse caminho —
    # a entrada canonica Path=/ do jar/arquivo fica intacta.
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    client = MuseClient(str(f))
    client._ensure_http()
    montar_transporte(client, ["sess=; Path=/outro; Max-Age=0"])
    assert client.renew_session_cookies() == (200, False)
    assert f.read_bytes() == before
    assert client._cookies["sess"] == "OLD"
    assert client._http.cookies.get_dict() == {
        "sess": "OLD", "other": "KEEP"}
    assert [(c.name, c.domain, c.path) for c in client._http.cookies
            if c.name == "sess"] == [("sess", "muse.ai", "/")]
    assert "expiracao Set-Cookie ignorada" in capsys.readouterr().out


def test_set_cookie_domain_terceiro_ignorado(tmp_path, capsys):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    before = f.read_bytes()
    client = MuseClient(str(f))
    client._ensure_http()
    montar_transporte(client, [
        "sess=EVIL; Domain=evil.com; Path=/",
        "fresh=EVIL2; Domain=ai; Path=/",  # sufixo sem ponto idem
        "other=; Domain=evil.com; Path=/; Max-Age=0",
    ])
    assert client.renew_session_cookies() == (200, False)
    assert f.read_bytes() == before
    assert client._cookies == {"sess": "OLD", "other": "KEEP"}
    assert client._http.cookies.get_dict() == {
        "sess": "OLD", "other": "KEEP"}
    assert "Set-Cookie ignorado (Domain nao casa)" in \
        capsys.readouterr().out


def test_fallback_set_cookie_unido_dois_headers(capsys):
    # Sem raw.getlist, headers.get une os Set-Cookie com ", ": o 2o
    # nao pode ser absorvido como atributo do 1o (Max-Age=0 alheio
    # expiraria o cookie errado), e a virgula do Expires nao divide.
    resp = types.SimpleNamespace(headers={
        "Set-Cookie": "sess=NEW; Path=/, other=; Path=/; Max-Age=0"})
    pares, expirados, _expiries = client_mod._parse_set_cookies(resp)
    assert pares == {"sess": "NEW", "other": ""}
    assert expirados == {"other"}
    resp = types.SimpleNamespace(headers={"Set-Cookie": (
        "sess=; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Path=/, "
        "fresh=X; Path=/")})
    pares, expirados, _expiries = client_mod._parse_set_cookies(resp)
    assert pares == {"sess": "", "fresh": "X"}
    assert expirados == {"sess"}
    assert "Set-Cookie unido no fallback" in capsys.readouterr().out


# ---------- H. concorrencia de threads (COOKIE-02) ----------

def test_write_concorrente_dois_updates_sem_perda(tmp_path, monkeypatch):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    real_replace = os.replace
    barreira = threading.Barrier(2)

    def replace_sincronizado(src, dst):
        # Forca o overlap do ciclo leitura-merge-escrita: sem lock, os
        # dois escritores leem o mesmo snapshot e chegam juntos aqui;
        # o ultimo replace apagaria o update do outro (last-writer-
        # wins). Com o lock por arquivo, o segundo nunca chega ao
        # replace enquanto o primeiro espera: a barreira quebra por
        # timeout e a escrita segue serializada.
        try:
            barreira.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return real_replace(src, dst)

    monkeypatch.setattr(client_mod.os, "replace", replace_sincronizado)
    resultados, erros = {}, []

    def escrever(nome, updates):
        try:
            resultados[nome] = write_cookies_atomic(str(f), updates)
        except Exception as e:  # noqa: BLE001 - assertado abaixo
            erros.append(e)

    threads = [
        threading.Thread(target=escrever, args=("a", {"sess": "NEW_A"})),
        threading.Thread(target=escrever, args=("b", {"fresh": "B"})),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not any(t.is_alive() for t in threads)
    assert erros == [] and resultados == {"a": True, "b": True}
    # AMBOS os updates sobrevivem, sem perda por snapshot stale
    assert load_cookies(str(f)) == {
        "sess": "NEW_A", "other": "KEEP", "fresh": "B"}
    # lock e por arquivo (caminho real normalizado), nao global
    assert client_mod._cookie_file_lock(str(f)) is \
        client_mod._cookie_file_lock(str(tmp_path / "." / "cookies.txt"))
    assert client_mod._cookie_file_lock(str(f)) is not \
        client_mod._cookie_file_lock(str(tmp_path / "outro.txt"))


def test_renew_e_write_concorrentes_preservam_ambos(tmp_path):
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    entrou, libera = threading.Event(), threading.Event()

    class HTTPLento(FakeHTTP):
        def get(self, url, timeout=None):
            entrou.set()
            assert libera.wait(timeout=10)
            return super().get(url, timeout=timeout)

    client = MuseClient(str(f))
    client._http = HTTPLento(FakeResp(200, {"sess": "NEW"}))
    resultado = {}
    t = threading.Thread(
        target=lambda: resultado.update(
            renew=client.renew_session_cookies()))
    t.start()
    assert entrou.wait(timeout=10)  # renew preso no GET
    try:
        # write concorrente nao espera a rede (lock do arquivo nao e
        # segurado durante o GET) e grava no meio do renew
        assert write_cookies_atomic(str(f), {"extra": "X"}) is True
    finally:
        libera.set()
    t.join(timeout=10)
    assert not t.is_alive()
    assert resultado == {"renew": (200, True)}
    # merge final do renew preserva o update concorrente e vice-versa
    assert load_cookies(str(f)) == {
        "sess": "NEW", "other": "KEEP", "extra": "X"}
    # hot-reload seguinte enxerga o update concorrente nesta instancia
    client._ensure_http()
    assert client._cookies["extra"] == "X"
    assert client._http.cookies.get_dict()["extra"] == "X"


def _renew_preso_no_get(client, resultado):
    """Thread de renew presa no GET; devolve (thread, entrou, libera)."""
    entrou, libera = threading.Event(), threading.Event()
    get_original = client._http.get

    def get_lento(url, timeout=None):
        entrou.set()
        assert libera.wait(timeout=10)
        return get_original(url, timeout=timeout)

    client._http.get = get_lento
    t = threading.Thread(
        target=lambda: resultado.update(
            renew=client.renew_session_cookies()))
    t.start()
    assert entrou.wait(timeout=10)
    return t, libera


def test_renew_write_concorrente_mesmo_cookie_sobrevive(tmp_path, capsys):
    # CAS: write no MESMO cookie durante o GET nao e sobrescrito pelo
    # merge final do renew; update disjunto (fresh) aplica normal
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(200, {"sess": "NEW", "fresh": "X"}))
    resultado = {}
    t, libera = _renew_preso_no_get(client, resultado)
    try:
        assert write_cookies_atomic(
            str(f), {"sess": "CONCORRENTE"}) is True
    finally:
        libera.set()
    t.join(timeout=10)
    assert not t.is_alive()
    assert resultado == {"renew": (200, True)}  # fresh mudou o arquivo
    assert load_cookies(str(f)) == {
        "sess": "CONCORRENTE", "other": "KEEP", "fresh": "X"}
    assert "cookie alterado durante renovacao, preservado" in \
        capsys.readouterr().out
    client._ensure_http()  # hot-reload enxerga o valor preservado
    assert client._cookies["sess"] == "CONCORRENTE"


def test_renew_remocao_concorrente_preserva_cookie(tmp_path, capsys):
    # Backend expira sess (rotacionado vazio = remocao), mas write
    # concorrente gravou valor novo durante o GET: remocao pulada
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    client._http = FakeHTTP(FakeResp(200, {"sess": ""}))
    resultado = {}
    t, libera = _renew_preso_no_get(client, resultado)
    try:
        assert write_cookies_atomic(
            str(f), {"sess": "CONCORRENTE"}) is True
    finally:
        libera.set()
    t.join(timeout=10)
    assert not t.is_alive()
    assert resultado == {"renew": (200, False)}
    assert load_cookies(str(f)) == {"sess": "CONCORRENTE", "other": "KEEP"}
    assert "cookie alterado durante renovacao, preservado" in \
        capsys.readouterr().out
    client._ensure_http()
    assert client._cookies["sess"] == "CONCORRENTE"


def test_renew_cas_skip_resync_in_memory_mesmo_mtime(tmp_path, capsys):
    # Regressao CI windows-3.13: CAS pula a remocao (write concorrente
    # preservado no disco) e o mtime da escrita concorrente colide com
    # o do load inicial (granularidade grossa do FS, forcada aqui via
    # utime): hot-reload por mtime nao detecta e o in-memory stale
    # (sess removido pelo renew) divergia do disco => KeyError.
    # O renew tem que resincronizar do disco ele mesmo.
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    mtime_anotado = f.stat().st_mtime_ns
    client._http = FakeHTTP(FakeResp(200, {"sess": ""}))
    resultado = {}
    t, libera = _renew_preso_no_get(client, resultado)
    try:
        assert write_cookies_atomic(
            str(f), {"sess": "CONCORRENTE"}) is True
        # colisao deterministica: mtime do arquivo == _cookies_mtime
        os.utime(f, ns=(mtime_anotado, mtime_anotado))
    finally:
        libera.set()
    t.join(timeout=10)
    assert not t.is_alive()
    assert resultado == {"renew": (200, False)}
    assert load_cookies(str(f)) == {"sess": "CONCORRENTE", "other": "KEEP"}
    assert "cookie alterado durante renovacao, preservado" in \
        capsys.readouterr().out
    # direto, sem _ensure_http posterior: resync e do proprio renew
    assert client._cookies["sess"] == "CONCORRENTE"


def test_renew_renew_concorrentes_preserva_o_que_gravou(tmp_path):
    # Dois clients (instancias) no mesmo arquivo: B completa o renew
    # enquanto A esta preso no GET; o merge de A (snapshot OLD) nao
    # sobrescreve o sess que B gravou
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client_a = MuseClient(str(f))
    client_a._http = FakeHTTP(FakeResp(200, {"sess": "A_NEW"}))
    resultado = {}
    t, libera = _renew_preso_no_get(client_a, resultado)
    try:
        client_b = MuseClient(str(f))
        client_b._http = FakeHTTP(FakeResp(200, {"sess": "B_NEW"}))
        assert client_b.renew_session_cookies() == (200, True)
    finally:
        libera.set()
    t.join(timeout=10)
    assert not t.is_alive()
    assert resultado == {"renew": (200, False)}
    assert load_cookies(str(f)) == {"sess": "B_NEW", "other": "KEEP"}


def test_ensure_http_mtime_muda_durante_load_recarrega(
        tmp_path, monkeypatch):
    # stat->load->stat: write durante o load invalida o snapshot;
    # _ensure_http recarrega em vez de instalar jar/_cookies stale
    f = tmp_path / "cookies.txt"
    write_cookie_file(f)
    client = MuseClient(str(f))
    load_real = client_mod.load_cookies
    chamadas = []

    def load_com_write_no_meio(path, domain=None):
        snapshot = load_real(path, domain)
        chamadas.append(snapshot)
        if len(chamadas) == 1:
            write_cookies_atomic(str(f), {"extra": "X"})
            ns = f.stat().st_mtime_ns + 1_000_000
            os.utime(f, ns=(ns, ns))  # mtime muda garantido
            return snapshot  # stale: sem o extra
        return snapshot

    monkeypatch.setattr(client_mod, "load_cookies", load_com_write_no_meio)
    client._ensure_http()
    assert len(chamadas) == 2  # recarregou
    assert client._cookies["extra"] == "X"
    assert client._http.cookies.get_dict()["extra"] == "X"
