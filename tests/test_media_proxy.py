"""Proxy de media (fase 2 do backlog #6): reescrita de URL no markdown,
endpoint /media/<token> (lazy fetch + cache content-addressed), fallback
resources[], isencao de api key no guard e /v1/images/generations.

Baseado nos probes 16/12 (exp_media/probe_media_fetch + lifecycle): o
anexo e publico pro tunel (mesmo de conexao NOVA) e o cliente NAO
resolve o host da VM — dai o token/capability no lugar da key.
"""

import asyncio
import base64
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from muse.client import MuseError  # noqa: E402


VM_URL = ("https://4efdd6e7-bd60-4795-94ac-d30778993b99.metaaivm.com"
          "/media/raw/workspace/imagine_media/aaa-bbb-ccc.webp")


# ---------- fakes ----------

class FakeReq:
    """Sem headers (caminho do fallback 127.0.0.1:18081)."""

    async def is_disconnected(self):
        return False


class FakeClient:
    def __init__(self, events):
        self.events = events

    async def chat(self, session_id, prompt, items=None):
        for ev in self.events:
            yield ev


def _ta(text, mid=None):
    p = {"session_id": "sid-a", "text": text}
    if mid:
        p["message_id"] = mid
    return {"type": "event", "event": "delta.text_append", "payload": p}


def _pres(url=VM_URL, mime="image/webp"):
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "image", "data": {"images": [{
                "label": "img", "mime": mime,
                "variants": {"original": url}}]}}}


def _done(status="completed", resources=None):
    p = {"session_id": "sid-a", "status": status}
    if resources is not None:
        p["resources"] = resources
    return {"type": "event", "event": "delta.message_done", "payload": p}


def _resource(url=VM_URL, label="media-x"):
    return {"kind": "image", "label": label, "mime_type": "image/webp",
            "uri": "sandbox://workspace/x.webp",
            "metadata": json.dumps({
                "variants": {"original": url},
                "mime_type": "image/webp"})}


@pytest.fixture
def media_env(monkeypatch, tmp_path):
    monkeypatch.setitem(server.state, "media_map", {})
    monkeypatch.setitem(server.state, "media_persist", False)
    monkeypatch.setitem(server.state, "media_proxy", False)
    monkeypatch.setitem(server.state, "media_map_loaded_ok", True)
    monkeypatch.delenv("MUSE_MEDIA_PUBLIC_BASE", raising=False)
    monkeypatch.setattr(server, "_media_cache_dir",
                        lambda: tmp_path / "cache")
    server._MEDIA_SHA_TOKEN.clear()  # dedup por sha e modulo-level


# ---------- reescrita no markdown ----------

def test_presentation_markdown_com_rewriter_registra_token(media_env):
    def rw(url, item):
        assert item["mime"] == "image/webp"
        return server._media_register(url, item["mime"], FakeReq())

    md = server._presentation_markdown(_pres(), url_rewrite=rw)
    m = server.state["media_map"]
    assert len(m) == 1
    token = next(iter(m))
    assert m[token]["url"] == VM_URL
    assert m[token]["mime"] == "image/webp"
    assert m[token]["sha"] == server._media_sha(VM_URL)
    assert f"/media/{token}" in md
    assert "127.0.0.1:18081/media/" in md  # fallback sem headers
    # 144 bits: token_urlsafe(18) -> 24 chars
    assert len(token) == 24


def test_presentation_markdown_sem_rewriter_mantem_url_original(media_env):
    md = server._presentation_markdown(_pres())
    assert VM_URL in md
    assert server.state["media_map"] == {}


def test_rewriter_so_toca_host_da_vm(media_env):
    rw = server._make_media_rewriter(FakeReq())
    assert rw("https://exemplo.com/foto.webp", {"mime": "x"}) \
        == "https://exemplo.com/foto.webp"
    assert server.state["media_map"] == {}


def test_chat_events_presentation_vira_url_do_proxy(media_env, monkeypatch):
    # round de teste (test_round_media.py) cobre o loop; aqui o alvo e a
    # reescrita ligada por state["media_proxy"]
    monkeypatch.setitem(server.state, "media_proxy", True)
    monkeypatch.setitem(server.state, "session", "auto")
    monkeypatch.setitem(server.state, "sessions", {})

    async def collect():
        c = FakeClient([_ta("Vou gerar.", mid="m1"), _pres(),
                        _done()])
        got = []
        async for kind, ev in server.chat_events(
                FakeReq(), c, "gere", idle=0, session_id="sid-a"):
            if kind == "event" and ev.get("event") == "delta.text_append":
                got.append(ev["payload"]["text"])
        return got

    got = asyncio.run(collect())
    m = server.state["media_map"]
    assert len(m) == 1
    token = next(iter(m))
    full = "".join(got)
    assert f"/media/{token}" in full
    assert VM_URL not in full  # original so no mapa
    # separador: markdown descolado do preambulo
    assert "\n\n![" in full


def test_chat_events_media_proxy_desligado_mantem_original(media_env):
    async def collect():
        c = FakeClient([_pres(), _done()])
        got = []
        async for kind, ev in server.chat_events(
                FakeReq(), c, "gere", idle=0, session_id="sid-a"):
            if kind == "event" and ev.get("event") == "delta.text_append":
                got.append(ev["payload"]["text"])
        return got

    got = asyncio.run(collect())
    assert VM_URL in "".join(got)
    assert server.state["media_map"] == {}


# ---------- fallback resources[] ----------

def test_resources_markdown_extrai_url_do_metadata():
    md = server._resources_markdown(_done(resources=[_resource()]))
    assert VM_URL in md
    assert "media-x" in md


def test_chat_events_resources_fallback_quando_presentation_perdida(
        media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    monkeypatch.setitem(server.state, "session", "auto")
    monkeypatch.setitem(server.state, "sessions", {})

    async def collect():
        c = FakeClient([_ta("Pronto, gerei.", mid="m1"),
                        _done(resources=[_resource()])])
        got = []
        async for kind, ev in server.chat_events(
                FakeReq(), c, "gere", idle=0, session_id="sid-a"):
            if kind == "event":
                if ev.get("event") == "delta.text_append":
                    got.append(ev["payload"]["text"])
                elif ev.get("event") == "delta.message_done":
                    got.append("<done>")
        return got

    got = asyncio.run(collect())
    full = "".join(got)
    m = server.state["media_map"]
    assert len(m) == 1
    token = next(iter(m))
    # synthetic ANTES do done, separado do texto final
    assert full.index(f"/media/{token}") < full.index("<done>")
    assert "\n\n![" in full


def test_chat_events_resources_dedup_contra_presentation(media_env):
    # presentation entregou a URL -> resources do done NAO duplica
    async def collect():
        c = FakeClient([_pres(), _done(resources=[_resource()])])
        got = []
        async for kind, ev in server.chat_events(
                FakeReq(), c, "gere", idle=0, session_id="sid-a"):
            if kind == "event" and ev.get("event") == "delta.text_append":
                got.append(ev["payload"]["text"])
        return got

    got = asyncio.run(collect())
    assert "".join(got).count(VM_URL) == 1


def test_resources_markdown_shape_lixo_nao_explode():
    assert server._resources_markdown(_done(resources=[
        "lixo", 7, {"metadata": 42},
        {"metadata": "{invalido"},
        _resource(),
    ])).count(VM_URL) == 1


# ---------- endpoint /media/<token> ----------

def _register(monkeypatch, url=VM_URL, mime="image/webp"):
    m = {}
    monkeypatch.setitem(server.state, "media_map", m)
    full = server._media_register(url, mime, FakeReq())
    token = full.rsplit("/media/", 1)[1]
    return token, m


def test_media_endpoint_cache_hit_nao_busca_na_vm(media_env, monkeypatch):
    token, m = _register(monkeypatch)
    sha = m[token]["sha"]
    cache = server._media_cache_path(sha)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"RIFF-bytes")

    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return b""

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 200
    assert resp.body == b"RIFF-bytes"
    assert resp.media_type == "image/webp"
    assert "immutable" in resp.headers["cache-control"]
    assert calls == []  # cache serviu tudo


def test_media_endpoint_lazy_fetch_e_materializa_cache(
        media_env, monkeypatch):
    token, m = _register(monkeypatch)
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        assert url == VM_URL
        return b"BYTES-DO-TUNEL"

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 200
    assert resp.body == b"BYTES-DO-TUNEL"
    assert calls == [VM_URL]
    # cache materializado: 2o GET nao refaz o fetch
    resp2 = asyncio.run(server.media_proxy(token))
    assert resp2.status_code == 200
    assert resp2.body == b"BYTES-DO-TUNEL"
    assert calls == [VM_URL]
    assert server._media_cache_path(m[token]["sha"]).exists()


def test_media_endpoint_token_desconhecido_404(media_env):
    resp = asyncio.run(server.media_proxy("nao-existe"))
    assert resp.status_code == 404


def test_media_endpoint_fetch_vazio_502(media_env, monkeypatch):
    token, _ = _register(monkeypatch)

    async def fake_fetch(url):
        return b""

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 502


def test_media_fetch_por_sha_usa_entry_control(monkeypatch):
    # fetch real: pool fake com entry __control__
    class FakeCtl:
        class client:
            @staticmethod
            async def request(method, path, timeout=60):
                assert method == "GET"
                assert path.startswith("/media/raw/")
                return 200, b"x"

    class FakePool:
        def acquire(self, key, drop_on_session_error=False):
            import contextlib

            @contextlib.asynccontextmanager
            async def ctx():
                assert key == "__control__"
                yield FakeCtl
            return ctx()

    monkeypatch.setitem(server.state, "pool", FakePool())
    out = asyncio.run(server._media_fetch(VM_URL))
    assert out == b"x"
    # URL externa nao passa pelo tunel
    assert asyncio.run(server._media_fetch("https://exemplo.com/a")) == b""


# ---------- guard: /media/ isento de api key ----------

TOK24 = "a" * 24  # formato exato de token_urlsafe(18)


def _guard_call(monkeypatch, path, headers, method="GET"):
    from server import GatewayGuard

    monkeypatch.setitem(server.state, "api_key", "sekret")
    seen = {}

    async def app(scope, receive, send):
        seen["reached"] = True

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(msg):
        seen.setdefault("denied", []).append(msg)

    guard = GatewayGuard(app, server.state)
    scope = {"type": "http", "path": path, "method": method,
             "headers": headers, "query_string": b""}
    asyncio.run(guard(scope, receive, send))
    return seen


def test_guard_media_isento_de_api_key(monkeypatch):
    seen = _guard_call(monkeypatch, f"/media/{TOK24}",
                       [(b"host", b"127.0.0.1")])
    assert seen.get("reached") is True  # passou SEM nenhum header de auth
    assert "denied" not in seen


def test_guard_media_head_tambem_isento(monkeypatch):
    seen = _guard_call(monkeypatch, f"/media/{TOK24}",
                       [(b"host", b"127.0.0.1")], method="HEAD")
    assert seen.get("reached") is True


def test_guard_media_continua_exigindo_host_valido(monkeypatch):
    seen = _guard_call(monkeypatch, f"/media/{TOK24}",
                       [(b"host", b"evil.example.com")])
    assert "reached" not in seen
    assert seen["denied"][0]["status"] == 403


def test_guard_rota_normal_continua_exigindo_key(monkeypatch):
    seen = _guard_call(monkeypatch, "/v1/models",
                       [(b"host", b"127.0.0.1")])
    assert "reached" not in seen
    assert seen["denied"][0]["status"] == 401


def test_guard_media_token_malformado_cai_na_key(monkeypatch):
    # muse (baixa, validacao fase 2): isencao so no formato exato
    # /media/<24 chars urlsafe> — subpath/metodo/token torto exige key
    for path in ("/media/abc", f"/media/{TOK24}/extra", "/media/"):
        seen = _guard_call(monkeypatch, path, [(b"host", b"127.0.0.1")])
        assert "reached" not in seen, path
        assert seen["denied"][0]["status"] == 401, path


def test_guard_media_metodo_post_cai_na_key(monkeypatch):
    seen = _guard_call(monkeypatch, f"/media/{TOK24}",
                       [(b"host", b"127.0.0.1")], method="POST")
    assert "reached" not in seen
    assert seen["denied"][0]["status"] == 401


# ---------- /v1/images/generations ----------

def _req():
    class R:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse", "prompt": "um gato"}
    return R()


def test_images_generations_retorno_url_e_b64(media_env, monkeypatch):
    token, m = _register(monkeypatch)

    async def fake_round(request, body, protocol, result):
        result["text"] = (f"![img](http://127.0.0.1:18081/media/{token})")
        return
        yield  # generator

    monkeypatch.setattr(server, "run_chat_round", fake_round)

    # formato url (200 = dict puro — JSONResponse so nos erros)
    resp = asyncio.run(server.oa_images(_req()))
    import json as _json
    payload = _json.loads(_json.dumps(resp)) if isinstance(resp, dict) \
        else _json.loads(resp.body)
    assert payload["data"][0]["url"] == \
        f"http://127.0.0.1:18081/media/{token}"

    # formato b64_json: bytes do cache
    cache = server._media_cache_path(m[token]["sha"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"IMG-BYTES")

    class ReqB64:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse", "prompt": "um gato",
                    "response_format": "b64_json"}

    resp2 = asyncio.run(server.oa_images(ReqB64()))
    payload2 = _json.loads(_json.dumps(resp2)) if isinstance(resp2, dict) \
        else _json.loads(resp2.body)
    assert base64.b64decode(payload2["data"][0]["b64_json"]) == b"IMG-BYTES"


def test_images_generations_sem_prompt_400(media_env):
    class R:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse"}

    resp = asyncio.run(server.oa_images(R()))
    assert resp.status_code == 400


def test_images_generations_sem_media_502(media_env, monkeypatch):
    async def fake_round(request, body, protocol, result):
        result["text"] = "sem anexo aqui"
        return
        yield  # generator

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert resp.status_code == 502


def test_images_generations_erro_de_pool_429(media_env, monkeypatch):
    from server import PoolBusyError

    async def fake_round(request, body, protocol, result):
        raise PoolBusyError("pool cheio")
        yield  # generator

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert resp.status_code == 429


# ---------- validacao de URL da VM (muse A2 / gemini M3) ----------

def test_vm_media_path_aceita_url_real_e_rejeita_forjada():
    real = ("https://4efdd6e7-bd60-4795-94ac-d30778993b99.metaaivm.com"
            "/media/raw/workspace/imagine_media/x.webp")
    assert server._vm_media_path(real) == \
        "/media/raw/workspace/imagine_media/x.webp"
    forjadas = [
        "https://evil.example.com/x/.metaaivm.com/identity",
        "https://evil.example/.metaaivm.com/identity",
        "https://metaaivm.com/media/x",  # sem subdominio
        "https://user:pass@v.metaaivm.com/media/x",
        "https://v.metaaivm.com/identity",  # path fora de /media/
        "https://v.metaaivm.com/media/../etc/x",
        "ftp://v.metaaivm.com/media/x",
        "not a url",
        "",
        42,
    ]
    for u in forjadas:
        assert server._vm_media_path(u) is None, u


def test_vm_media_path_descarta_querystring():
    u = "https://v.metaaivm.com/media/raw/x.webp?sig=1&exp=2"
    assert server._vm_media_path(u) == "/media/raw/x.webp"


def test_rewriter_ignora_url_forjada(media_env):
    rw = server._make_media_rewriter(FakeReq())
    evil = "https://evil.example.com/x/.metaaivm.com/identity"
    assert rw(evil, {"mime": "x"}) == evil
    assert server.state["media_map"] == {}


def test_media_fetch_url_forjada_nem_aloca_pool(media_env, monkeypatch):
    calls = []

    class NoPool:
        def acquire(self, *a, **kw):
            calls.append("acquire")
            raise AssertionError("nao deveria chegar no pool")

    monkeypatch.setitem(server.state, "pool", NoPool())
    evil = "https://evil.example.com/x/.metaaivm.com/identity"
    assert asyncio.run(server._media_fetch(evil)) == b""
    assert calls == []


def test_media_fetch_path_sem_querystring(media_env, monkeypatch):
    got = {}

    class FakeClientCtl:
        @staticmethod
        async def request(method, path, timeout=60):
            got["path"] = path
            got["method"] = method
            return 200, b"x"

    class FakeCtl:
        client = FakeClientCtl

    class FakePool:
        def acquire(self, key, drop_on_session_error=False):
            import contextlib

            @contextlib.asynccontextmanager
            async def ctx():
                yield FakeCtl
            return ctx()

    monkeypatch.setitem(server.state, "pool", FakePool())
    u = "https://v.metaaivm.com/media/raw/x.webp?sig=1"
    out = asyncio.run(server._media_fetch(u))
    assert out == b"x"
    assert got["path"] == "/media/raw/x.webp"
    assert got["method"] == "GET"


# ---------- registro com dedup por sha (muse M7) ----------

def test_register_mesma_url_reusa_token(media_env):
    r = server._make_media_rewriter(FakeReq())
    u1 = r(VM_URL, {"mime": "image/webp"})
    u2 = r(VM_URL, {"mime": "image/webp"})
    assert u1 == u2  # mesmo token
    assert len(server.state["media_map"]) == 1


def test_register_guarda_byte_len(media_env):
    r = server._make_media_rewriter(FakeReq())
    r(VM_URL, {"mime": "image/webp", "byte_len": 734580})
    info = next(iter(server.state["media_map"].values()))
    assert info["bytes"] == 734580


# ---------- corpo parcial nunca vira cache (muse A3) ----------

def test_media_load_corpo_parcial_descartado(media_env, monkeypatch):
    token, m = _register(monkeypatch)
    m[token]["bytes"] = 100

    async def fake_fetch(url):
        return b"curto"  # timeout no meio do body

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    out = asyncio.run(server._media_load(m[token]))
    assert out == b""
    assert not server._media_cache_path(m[token]["sha"]).exists()


def test_media_load_cache_errado_refetcha(media_env, monkeypatch):
    # cache com tamanho != byte_len do evento = velho/truncado -> refetch
    token, m = _register(monkeypatch)
    m[token]["bytes"] = 10
    cache = server._media_cache_path(m[token]["sha"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"velho!")

    async def fake_fetch(url):
        return b"0123456789"

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    out = asyncio.run(server._media_load(m[token]))
    assert out == b"0123456789"
    assert cache.read_bytes() == b"0123456789"


def test_media_endpoint_concorrencia_um_fetch(media_env, monkeypatch):
    # muse M2/gemini M1: 2 GETs simultaneos no miss -> 1 fetch, 2 respostas
    token, m = _register(monkeypatch)
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        await asyncio.sleep(0.05)  # janela de corrida
        return b"BYTES"

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def go():
        r1, r2 = await asyncio.gather(server.media_proxy(token),
                                      server.media_proxy(token))
        return r1, r2

    r1, r2 = asyncio.run(go())
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.body == r2.body == b"BYTES"
    assert calls == [VM_URL]  # UMA chamada


# ---------- mime do fallback resources (muse M3/gemini M2) ----------

def test_chat_events_resources_registra_mime_certo(media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    monkeypatch.setitem(server.state, "session", "auto")
    monkeypatch.setitem(server.state, "sessions", {})

    async def collect():
        c = FakeClient([_ta("Pronto.", mid="m1"),
                        _done(resources=[_resource()])])
        got = []
        async for kind, ev in server.chat_events(
                FakeReq(), c, "gere", idle=0, session_id="sid-a"):
            if kind == "event" and ev.get("event") == "delta.text_append":
                got.append(ev["payload"]["text"])
        return got

    asyncio.run(collect())
    m = server.state["media_map"]
    assert len(m) == 1
    info = next(iter(m.values()))
    assert info["mime"] == "image/webp"  # nao octet-stream


def test_resources_markdown_ignora_resource_nao_media():
    # muse (baixa): resource de arquivo/codigo nao vira anexo de chat
    file_res = {"kind": "file", "label": "dump.json",
                "metadata": json.dumps({"variants": {
                    "original": "https://v.metaaivm.com/media/x.json"}})}
    md = server._resources_markdown(_done(resources=[file_res, _resource()]))
    assert "x.json" not in md
    assert VM_URL in md


# ---------- cleanup / TTL (muse M7) ----------

def test_cleanup_ttl_zero_desligado(media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    token, m = _register(monkeypatch)
    cache = server._media_cache_path(m[token]["sha"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"x")
    server._media_cleanup(0)
    assert cache.exists()
    assert len(server.state["media_map"]) == 1


def test_cleanup_mapa_corrompido_preserva_cache(media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    token, m = _register(monkeypatch)
    cache = server._media_cache_path(m[token]["sha"])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"x")
    monkeypatch.setitem(server.state, "media_map_loaded_ok", False)
    server._media_cleanup(3600)
    assert cache.exists()  # NAO apagou: mapa nao confiavel


def test_cleanup_ts_lixo_descarta_entrada_sem_abortar(media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    m = server.state["media_map"]
    m["t1"] = {"url": VM_URL, "sha": "a" * 64, "ts": "abc"}
    m["t2"] = {"url": VM_URL, "sha": "b" * 64, "ts": time.time()}
    server._media_cleanup(3600)
    assert "t1" not in server.state["media_map"]
    assert "t2" in server.state["media_map"]


def test_cleanup_remove_tmp_orfao(media_env, monkeypatch):
    monkeypatch.setitem(server.state, "media_proxy", True)
    cache = server._media_cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    junk = cache / "deadbeef.00112233.tmp"
    junk.write_bytes(b"x")
    server._media_cleanup(3600)
    assert not junk.exists()


def test_map_load_valida_entradas(monkeypatch, tmp_path):
    f = tmp_path / "media_map.json"
    good = {"tokgood": {"url": "https://v.metaaivm.com/media/a.webp",
                        "mime": "image/webp", "sha": "c" * 64,
                        "ts": 123.0}}
    bad = {"tokbad": {"url": "x", "sha": "../evil", "ts": 1},
           "tokbad2": {"url": "x", "sha": "d" * 64, "ts": "lixo"}}
    f.write_text(json.dumps({**good, **bad}), encoding="utf-8")
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", f)
    n = server._media_map_load()
    assert n == 1
    assert list(server.state["media_map"]) == ["tokgood"]


def test_map_load_corrompido_devolve_menos_um(monkeypatch, tmp_path):
    f = tmp_path / "media_map.json"
    f.write_text("{corrompido", encoding="utf-8")
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", f)
    assert server._media_map_load() == -1


# ---------- public base (muse M8) ----------

def test_public_base_host_sem_porta_ganha_porta_do_state(media_env):
    class R:
        headers = {"host": "localhost"}
    monkey = pytest.MonkeyPatch()
    monkey.setitem(server.state, "port", 18081)
    try:
        assert server._media_public_base(R()) == "http://localhost:18081"
    finally:
        monkey.undo()


def test_public_base_host_com_porta_intacto(media_env):
    class R:
        headers = {"host": "127.0.0.1:18081"}
    assert server._media_public_base(R()) == "http://127.0.0.1:18081"


# ---------- images endpoint: validacoes (muse M5) ----------

def test_images_n_fora_do_intervalo_400(media_env):
    class R:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse", "prompt": "um gato", "n": 0}

    assert asyncio.run(server.oa_images(R())).status_code == 400

    class R11:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse", "prompt": "um gato", "n": 11}

    assert asyncio.run(server.oa_images(R11())).status_code == 400


def test_images_user_unico_por_geracao(media_env, monkeypatch):
    users = []

    async def fake_round(request, body, protocol, result):
        users.append(body.get("user"))
        result["text"] = "sem anexo"
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req_n2()))
    assert resp.status_code == 502  # sem media, mas rodou 2 rounds
    assert len(users) == 2
    assert users[0] != users[1]


def _req_n2():
    class R:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse", "prompt": "um gato", "n": 2}
    return R()


def test_images_sucesso_parcial_nao_descarta_o_que_gerou(
        media_env, monkeypatch):
    from muse.client import MuseError as ME

    token, m = _register(monkeypatch)
    rounds = {"n": 0}

    async def fake_round(request, body, protocol, result):
        rounds["n"] += 1
        if rounds["n"] == 1:
            result["text"] = f"![img](http://127.0.0.1:18081/media/{token})"
        else:
            raise ME("backend caiu")
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    import json as _json
    resp = asyncio.run(server.oa_images(_req_n2()))
    payload = _json.loads(_json.dumps(resp)) if isinstance(resp, dict) \
        else _json.loads(resp.body)
    assert len(payload["data"]) == 1  # a 1a imagem NAO foi descartada


def test_images_turno_virando_tool_call_502(media_env, monkeypatch):
    async def fake_round(request, body, protocol, result):
        result["text"] = ""
        result["calls"] = [{"id": "inv-1"}]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert resp.status_code == 502
    assert "tool call" in str(resp.body)


def test_images_prompt_sem_verbo_ganha_prefixo_de_geracao(
        media_env, monkeypatch):
    prompts = []

    async def fake_round(request, body, protocol, result):
        prompts.append(body["messages"][0]["content"])
        result["text"] = "sem anexo"
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    asyncio.run(server.oa_images(_req()))
    assert prompts[0].startswith("Gere uma imagem:")

    class RVerbo:
        async def is_disconnected(self):
            return False

        async def json(self):
            return {"model": "muse",
                    "prompt": "gere uma imagem de um gato"}

    asyncio.run(server.oa_images(RVerbo()))
    assert prompts[1] == "gere uma imagem de um gato"  # verbatim


# ---------- regex do markdown (muse M6) ----------

def test_md_img_regex_aceita_label_com_colchete_escapado():
    md = r"![a\]b](http://127.0.0.1:18081/media/abc)"
    m = server._MD_IMG_RE.findall(md)
    assert m == ["http://127.0.0.1:18081/media/abc"]


def test_md_img_regex_aceita_url_wrap():
    md = "![x](<http://127.0.0.1:18081/media/abc>)"
    assert server._MD_IMG_RE.findall(md) == \
        ["http://127.0.0.1:18081/media/abc"]
