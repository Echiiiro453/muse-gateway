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
    server._MEDIA_FETCH_LOCKS.clear()
    server._MEDIA_LOCK_REFS.clear()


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
        return b"", False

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
        return b"BYTES-DO-TUNEL", True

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
        return b"", False

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 502


def test_media_fetch_por_sha_usa_entry_control(monkeypatch):
    # fetch real: pool fake com entry __control__
    class FakeCtl:
        class client:
            @staticmethod
            async def request_full(method, path, timeout=60, cap=0):
                assert method == "GET"
                assert path.startswith("/media/raw/")
                return 200, b"x", True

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
    assert out == (b"x", True)
    # URL externa nao passa pelo tunel
    assert asyncio.run(server._media_fetch(
        "https://exemplo.com/a")) == (b"", False)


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


def _cand_img(token: str) -> dict:
    """Candidato estruturado (N06): replica o que o produtor real
    (chat_events -> _presentation_markdown com rewriter) registra para
    um anexo de imagem emitido pela presentation do turno."""
    return {"kind": "image", "mime": "image/webp", "label": "img",
            "url_vm": VM_URL,
            "url_proxy": f"http://127.0.0.1:18081/media/{token}",
            "source": "presentation"}


def test_images_generations_retorno_url_e_b64(media_env, monkeypatch):
    token, m = _register(monkeypatch)

    async def fake_round(request, body, protocol, result):
        result["text"] = (f"![img](http://127.0.0.1:18081/media/{token})")
        result["media_generated"] = [_cand_img(token)]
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
    assert asyncio.run(server._media_fetch(evil)) == (b"", False)
    assert calls == []


def test_media_fetch_path_sem_querystring(media_env, monkeypatch):
    got = {}

    class FakeClientCtl:
        @staticmethod
        async def request_full(method, path, timeout=60, cap=0):
            got["path"] = path
            got["method"] = method
            return 200, b"x", True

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
    assert out == (b"x", True)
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
        return b"curto", True  # completo pelo tunnel, mas curto vs bytes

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
        return b"0123456789", True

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
        return b"BYTES", True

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
    T = "t" * 24  # formato do guard (muse M10 r6)
    U = "u" * 24
    good = {T: {"url": "https://v.metaaivm.com/media/a.webp",
                "mime": "image/webp", "sha": "c" * 64,
                "ts": 123.0}}
    bad = {U: {"url": "x", "sha": "../evil", "ts": 1},
           "v" * 24: {"url": "x", "sha": "d" * 64, "ts": "lixo"},
           "curto": {"url": "x", "sha": "e" * 64, "ts": 1.0}}
    f.write_text(json.dumps({**good, **bad}), encoding="utf-8")
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", f)
    n = server._media_map_load()
    assert n == 1
    assert list(server.state["media_map"]) == [T]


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
            result["media_generated"] = [_cand_img(token)]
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


# ---------- rodada 6 (review-6: fixes dos fixes) ----------

def test_vm_media_path_traversal_percent_encoded_rejeitado():
    # muse A1 (r6): '..' codificado passava no check literal
    for u in ("https://v.metaaivm.com/media/%2e%2e/identity",
              "https://v.metaaivm.com/media/%2E%2E%2fidentity",
              "https://v.metaaivm.com/media/%2e%2e%5cidentity",
              "https://v.metaaivm.com/media/x%252e",
              "https://@v.metaaivm.com/media/x",  # userinfo vazio
              "https://v.metaaivm.com/media/x%0a",
              "https://v.metaaivm.com/media/x y",
              "https://v.metaaivm.com/media/"):
        assert server._vm_media_path(u) is None, u


def test_vm_media_path_decodifica_e_canoniza():
    u = "https://v.metaaivm.com/media/raw/x%20y.webp"
    # espaco codificado vira espaco literal -> rejeitado (nao canonico)
    assert server._vm_media_path(u) is None
    u2 = "https://v.metaaivm.com/media/raw/workspace/imagine_media/a.webp"
    assert server._vm_media_path(u2) == \
        "/media/raw/workspace/imagine_media/a.webp"


def test_media_load_lanca_locks_pos_uso(media_env, monkeypatch):
    # muse M1 (r6): refcount — lock nao sobrevive idle (nem entre loops)
    token, m = _register(monkeypatch)

    async def fake_fetch(url):
        return b"BYTES", True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    asyncio.run(server._media_load(m[token]))
    assert server._MEDIA_FETCH_LOCKS == {}
    assert server._MEDIA_LOCK_REFS == {}
    # reuso em OUTRO loop (asyncio.run novo) nao explode
    asyncio.run(server._media_load(m[token]))
    assert server._MEDIA_FETCH_LOCKS == {}


def test_register_refresh_persiste_e_nao_envenena_bytes(
        media_env, monkeypatch, tmp_path):
    # muse M2 (r6): renovação do token reusado agora persiste; bytes
    # so preenchidos quando AUSENTES (size tardio errado nao envenena)
    f = tmp_path / "media_map.json"
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", f)
    monkeypatch.setitem(server.state, "media_persist", True)
    r = server._make_media_rewriter(FakeReq())
    u1 = r(VM_URL, {"mime": "image/webp", "byte_len": 100})
    token = u1.rsplit("/media/", 1)[1]
    m = server.state["media_map"]
    assert m[token]["bytes"] == 100
    # reemissao com size ERRADO: primeiro vence
    u2 = r(VM_URL, {"mime": "image/webp", "byte_len": 999})
    assert u2 == u1
    assert m[token]["bytes"] == 100
    # persistiu: arquivo no disco tem a renovacao
    on_disk = json.loads(f.read_text(encoding="utf-8"))
    assert token in on_disk


def test_item_mime_size_fallthrough_por_valor():
    # muse M3 (r6): get(k, default) nao caia no default com valor vazio
    assert server._item_mime({"mime": ""}, {"mime_type": "image/webp"}) \
        == "image/webp"
    assert server._item_mime({"mime": None}, {"mime_type": "image/webp"}) \
        == "image/webp"
    assert server._item_size({"byte_len": 0}, {"size_bytes": 42}) == 42
    assert server._item_size({"byte_len": None}, {"size_bytes": 42}) == 42
    # r6/B7: bool e inf nao sao tamanho
    assert server._item_size({"byte_len": True}) is None
    assert server._item_size({"byte_len": float("inf")}) is None


def test_resources_merge_topo_vence_metadata(media_env):
    # muse M1 (r7)/gemini M1 (r7): o merge anunciado no commit r6 NUNCA
    # foi aplicado ({**r, **mv}) e este teste era vacuo (sem rewriter).
    # Agora captura o item entregue ao rewriter: topo valido vence
    # metadata degradado; None/vazio do topo NAO apaga o metadata.
    captured = []

    def rw(url, item):
        captured.append(item)
        return server._media_register(url, server._item_mime(item),
                                      FakeReq(),
                                      server._item_size(item))

    res = {"kind": "image", "mime_type": "image/webp", "byte_len": 100,
           "metadata": json.dumps({"mime_type": None, "byte_len": 7,
                                   "variants": {"original": VM_URL}})}
    md = server._resources_markdown(_done(resources=[res]),
                                    url_rewrite=rw)
    assert "/media/" in md and VM_URL not in md  # reescreveu mesmo
    item = captured[0]
    assert server._item_mime(item) == "image/webp"  # topo, nao None
    assert server._item_size(item) == 100  # topo, nao 7

    captured.clear()
    res2 = {"kind": "image", "mime_type": None, "byte_len": None,
            "metadata": json.dumps({"mime": "image/webp",
                                    "size_bytes": 42,
                                    "variants": {"original": VM_URL}})}
    server._resources_markdown(_done(resources=[res2]), url_rewrite=rw)
    item2 = captured[0]
    # None/vazio no topo cai no metadata (fallthrough por valor)
    assert server._item_mime(item2) == "image/webp"
    assert server._item_size(item2) == 42


def test_media_load_incompleto_sem_byte_len_nao_cacheia(
        media_env, monkeypatch):
    # muse M6 (r6): sem byte_len, corpo sem end_body nao e cacheado
    token, m = _register(monkeypatch)

    async def fake_fetch(url):
        return b"talvez-parcial", False

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    out = asyncio.run(server._media_load(m[token]))
    assert out == b""
    assert not server._media_cache_path(m[token]["sha"]).exists()


def test_media_mime_fora_da_allowlist_vira_octet(media_env):
    # muse M9 (r6): text/html na origem do gateway = content-type
    # spoofing; CRLF quebra o h11
    assert server._media_mime_clean("text/html") \
        == "application/octet-stream"
    assert server._media_mime_clean("image/webp") == "image/webp"
    assert server._media_mime_clean("image/webp\r\nx-evil: 1") \
        == "application/octet-stream"
    assert server._media_mime_clean("video/mp4") == "video/mp4"
    assert server._media_mime_clean(None) == "application/octet-stream"
    # register limpa
    r = server._make_media_rewriter(FakeReq())
    r(VM_URL, {"mime": "text/html"})
    info = next(iter(server.state["media_map"].values()))
    assert info["mime"] == "application/octet-stream"


def test_map_load_ts_futuro_e_sha_duplicado(monkeypatch, tmp_path):
    # muse M10 (r6): ts futuro nunca expiraria; sha duplicado quebrava
    # o _MEDIA_SHA_TOKEN no cleanup
    f = tmp_path / "media_map.json"
    A, B = "a" * 24, "b" * 24
    data = {A: {"url": VM_URL, "mime": "image/webp", "sha": "c" * 64,
                "ts": 123.0},
            B: {"url": VM_URL + "?2", "mime": "image/webp",
                "sha": "c" * 64, "ts": time.time() + 10**9}}
    f.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", f)
    assert server._media_map_load() == 1
    m = server.state["media_map"]
    assert list(m) == [A]  # primeiro sha vence, futuro descartado
    assert server._MEDIA_SHA_TOKEN == {"c" * 64: A}


def test_guard_media_host_publico_com_porta_externa(monkeypatch):
    # muse M7 (r6): public host vem SEM porta — proxy que preserva a
    # porta externa caia em 403
    monkeypatch.setitem(server.state, "media_public_hosts",
                        {"media.example.com"})
    for host in (b"media.example.com", b"media.example.com:8443"):
        seen = _guard_call(monkeypatch, "/v1/models", [(b"host", host)])
        assert "reached" not in seen, host
    # loopback estranho continua fora
    seen = _guard_call(monkeypatch, "/v1/models",
                       [(b"host", b"127.0.0.1:9999")])
    assert "reached" not in seen


def test_guard_media_host_ipv6_publico(monkeypatch):
    monkeypatch.setitem(server.state, "media_public_hosts", {"2001:db8::1"})
    seen = _guard_call(monkeypatch, "/v1/models",
                       [(b"host", b"[2001:db8::1]:8443")])
    assert "reached" not in seen  # passou do host check (401 de key, nao 403)
    assert seen["denied"][0]["status"] == 401


def test_public_base_ipv6_sem_porta_ganha_porta(media_env):
    class R:
        headers = {"host": "[::1]"}
    import pytest as _pytest
    monkey = _pytest.MonkeyPatch()
    monkey.setitem(server.state, "port", 18081)
    try:
        assert server._media_public_base(R()) == "http://[::1]:18081"
    finally:
        monkey.undo()


def test_media_access_filter_decodifica_path():
    # muse M8 (r6): uvicorn loga raw_path — %6dedia escapava do filtro
    import logging as _logging

    class R:
        args = ("127.0.0.1:1", "GET", "/%6dedia/abc", "1.1", 200)

    flt = server._MediaAccessFilter()
    assert flt.filter(R()) is False
    R2 = type("R", (), {"args": ("127.0.0.1:1", "GET", "/v1/models",
                                 "1.1", 200)})
    assert flt.filter(R2()) is True
    R3 = type("R", (), {"args": None})
    assert flt.filter(R3()) is True  # fail-open


def test_images_n_nao_inteiro_400(media_env):
    # muse B5 (r6): True/1.9/1.5/"2" nao sao inteiros; -1 e inteiro
    # fora da faixa (I-tabela N06: negativo tambem e 400).
    for bad in (True, 1.9, 1.5, "2"):
        class R:
            async def is_disconnected(self):
                return False

            async def json(self):
                return {"model": "muse", "prompt": "um gato", "n": bad}
        assert asyncio.run(server.oa_images(R())).status_code == 400, bad
    for fora in (-1, 11, 0):
        class R:
            async def is_disconnected(self):
                return False

            async def json(self):
                return {"model": "muse", "prompt": "um gato", "n": fora}
        assert asyncio.run(server.oa_images(R())).status_code == 400, fora


def test_images_tool_call_com_parcial_entrega_parcial(
        media_env, monkeypatch):
    # muse M5 (r6): tool call no round 2 nao descarta a imagem do 1
    token, m = _register(monkeypatch)
    rounds = {"n": 0}

    async def fake_round(request, body, protocol, result):
        rounds["n"] += 1
        if rounds["n"] == 1:
            result["text"] = f"![img](http://127.0.0.1:18081/media/{token})"
            result["media_generated"] = [_cand_img(token)]
        else:
            result["text"] = ""
            result["calls"] = [{"id": "inv-1"}]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req_n2()))
    payload = json.loads(resp.body if not isinstance(resp, dict)
                         else json.dumps(resp))
    assert len(payload["data"]) == 1


def test_images_erro_depois_de_texto_com_media_aproveita(
        media_env, monkeypatch):
    # muse M5 (r6): round que entrega texto+media e THEN levanta erro
    # tinha a extração pulada pelo break
    token, m = _register(monkeypatch)

    async def fake_round(request, body, protocol, result):
        result["text"] = f"![img](http://127.0.0.1:18081/media/{token})"
        result["media_generated"] = [_cand_img(token)]
        raise MuseError("backend caiu no fim do turno")
        yield  # async generator (contrato de run_chat_round)

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert isinstance(resp, dict)  # 200: media do round de erro salvou
    assert len(resp["data"]) == 1


def test_gen_hint_nao_casa_falso_positivo():
    assert server._GEN_IMG_HINT_RE.search("criatura marinha") is None
    assert server._GEN_IMG_HINT_RE.search("fotossintese") is None
    assert server._GEN_IMG_HINT_RE.search("gere uma imagem") is not None
    assert server._GEN_IMG_HINT_RE.search("um gato") is None


# ---------- rodada 7 (fechamento) ----------

def test_media_response_tem_csp_sandbox(media_env, monkeypatch):
    # muse M2 (r7): image/svg+xml roda script quando ABERTO na aba —
    # CSP sandbox neutraliza na origem do gateway
    token, m = _register(monkeypatch, mime="image/svg+xml")

    async def fake_fetch(url):
        return b"<svg/>", True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 200
    assert resp.headers["content-security-policy"] \
        == "default-src 'none'; sandbox"
    assert resp.media_type == "image/svg+xml"


def test_media_b64_tolerante_a_query(media_env, monkeypatch):
    # muse B5 (r7): token?x=1 derrubava o parse
    token, m = _register(monkeypatch)

    async def fake_load(info):
        return b"BYTES"

    monkeypatch.setattr(server, "_media_load", fake_load)
    out = asyncio.run(server._media_b64(
        f"http://127.0.0.1:18081/media/{token}?x=1"))
    assert out == base64.b64encode(b"BYTES").decode()


def test_images_ignora_url_externa_no_markdown(media_env, monkeypatch):
    # muse M4 (r7): URL externa ecoada pelo modelo nao e media gerada
    async def fake_round(request, body, protocol, result):
        result["text"] = ("veja: ![gato](https://exemplo.com/gato.png)"
                          " e ![cachorro](https://cdn.exemplo.org/d.png)")
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert resp.status_code == 502  # nada entregue


def test_images_trunca_no_n_pedido(media_env, monkeypatch):
    # muse M4 (r7): round com 2 imagens e n=1 entrega 1
    # review noite (B#1): 2 candidatos ESTRUTURADOS distintos — antes o
    # teste tinha 2 URLs so no texto (que nao e mais origem).
    token, _ = _register(monkeypatch)
    vm2 = VM_URL.replace("aaa-bbb-ccc", "ddd-eee-fff")
    full2 = server._media_register(vm2, "image/webp", FakeReq())
    token2 = full2.rsplit("/media/", 1)[1]

    async def fake_round(request, body, protocol, result):
        result["media_generated"] = [_cand_img(token), _cand_img(token2)]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert isinstance(resp, dict)
    assert len(resp["data"]) == 1
    assert resp["data"][0]["url"] == f"http://127.0.0.1:18081/media/{token}"


# ---------- N06: origem estruturada do anexo ----------

def test_images_markdown_sem_evento_nao_e_prova_502(media_env, monkeypatch):
    # I09/I10: texto citando /media/ (token legitimo JA registrado ou URL
    # externa) sem evento estruturado nao e origem — nenhum download.
    token, _ = _register(monkeypatch)
    downloads = {"n": 0}

    async def fake_load(info):
        downloads["n"] += 1
        return b"NAO-DEVERIA-BAIXAR"

    monkeypatch.setattr(server, "_media_load", fake_load)

    async def fake_round(request, body, protocol, result):
        # texto com URL do proxy de um token ANTERIOR e URL externa com
        # /media/ — nenhum evento presentation/resources nesta tentativa
        result["text"] = (f"![antiga](http://127.0.0.1:18081/media/{token}) "
                          f"![citacao](https://example.invalid/media/x.png)")
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert resp.status_code == 502
    assert downloads["n"] == 0


def test_images_video_estruturado_rejeitado_e_imagem_entregue(
        media_env, monkeypatch):
    # I07: candidato com kind=video (mesmo com url_proxy de video) e
    # rejeitado antes de qualquer download; I08: imagem independente no
    # mesmo turno e a unica elegivel (200 com 1 imagem).
    token_img, _ = _register(monkeypatch)
    downloads = {"n": 0}

    async def fake_load(info):
        downloads["n"] += 1
        return b"IMG"

    monkeypatch.setattr(server, "_media_load", fake_load)

    async def fake_round(request, body, protocol, result):
        result["media_generated"] = [
            {"kind": "video", "mime": "video/mp4", "label": "clipe",
             "url_vm": VM_URL.replace(".webp", ".mp4"),
             "url_proxy": "http://127.0.0.1:18081/media/" + "b" * 24,
             "source": "presentation"},
            _cand_img(token_img),
        ]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req()))
    assert isinstance(resp, dict)
    assert len(resp["data"]) == 1
    assert resp["data"][0]["url"] == \
        f"http://127.0.0.1:18081/media/{token_img}"
    assert downloads["n"] == 0  # video nao disparou download


def test_images_contradicao_kind_mime_video_rejeitada(media_env, monkeypatch):
    # review R8 (I13): kind=image com MIME de video e contradicao —
    # conservador: rejeita sem baixar nada, nao confia no rotulo.
    # Antes da correcao o rotulo vencia e o candidato era entregavel.
    token, _ = _register(monkeypatch)
    downloads = {"n": 0}

    async def fake_load(info):
        downloads["n"] += 1
        return b"NAO-DEVERIA-BAIXAR"

    monkeypatch.setattr(server, "_media_load", fake_load)

    async def fake_round(request, body, protocol, result):
        result["media_generated"] = [{
            "kind": "image", "mime": "video/mp4", "label": "mini",
            "url_vm": VM_URL.replace(".webp", ".mp4"),
            "url_proxy": f"http://127.0.0.1:18081/media/{token}",
            "source": "presentation"}]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    for fmt in (None, "b64_json"):
        class R:
            async def is_disconnected(self):
                return False

            async def json(self):
                body = {"model": "muse", "prompt": "um gato"}
                if fmt:
                    body["response_format"] = fmt
                return body
        resp = asyncio.run(server.oa_images(R()))
        assert getattr(resp, "status_code", None) == 502, fmt
    assert downloads["n"] == 0


def test_images_candidato_sem_kind_e_sem_mime_e_ambiguo(media_env, monkeypatch):
    # review R8 (I13): sem kind e sem mime nao ha prova positiva de
    # origem de imagem — candidato ambiguo, descartado (antes passava).
    token, _ = _register(monkeypatch)
    downloads = {"n": 0}

    async def fake_load(info):
        downloads["n"] += 1
        return b"NAO-DEVERIA-BAIXAR"

    monkeypatch.setattr(server, "_media_load", fake_load)

    async def fake_round(request, body, protocol, result):
        result["media_generated"] = [{
            "kind": "", "mime": "", "label": "sem_tipo",
            "url_vm": VM_URL,
            "url_proxy": f"http://127.0.0.1:18081/media/{token}",
            "source": "resources"}]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    for fmt in (None, "b64_json"):
        class R:
            async def is_disconnected(self):
                return False

            async def json(self):
                body = {"model": "muse", "prompt": "um gato"}
                if fmt:
                    body["response_format"] = fmt
                return body
        resp = asyncio.run(server.oa_images(R()))
        assert getattr(resp, "status_code", None) == 502, fmt
    assert downloads["n"] == 0


def test_images_tres_imagens_um_round_trunca_no_n(media_env, monkeypatch):
    # I06: 3 imagens no primeiro round, n=2 — duas saidas e UMA chamada.
    # review noite (B#3): segunda imagem com token proprio registrado
    # (reuso de token com "?v=2" nao e registro fiel no media_map).
    token, _ = _register(monkeypatch)
    vm2 = VM_URL.replace("aaa-bbb-ccc", "ddd-eee-fff")
    full2 = server._media_register(vm2, "image/webp", FakeReq())
    token2 = full2.rsplit("/media/", 1)[1]
    rounds = {"n": 0}

    async def fake_round(request, body, protocol, result):
        rounds["n"] += 1
        result["media_generated"] = [
            _cand_img(token),
            _cand_img(token),  # mesma URL: reemissao, dedup
            {"kind": "image", "mime": "image/webp", "label": "b",
             "url_vm": vm2,
             "url_proxy": f"http://127.0.0.1:18081/media/{token2}",
             "source": "presentation"},
        ]
        return
        yield

    monkeypatch.setattr(server, "run_chat_round", fake_round)
    resp = asyncio.run(server.oa_images(_req_n2()))
    assert isinstance(resp, dict)
    assert len(resp["data"]) == 2
    assert rounds["n"] == 1


def test_guard_media_host_port_nao_numerica_403(monkeypatch):
    # muse B4 (r7): "host:lixo" nao colapsa em "host"
    monkeypatch.setitem(server.state, "media_public_hosts",
                        {"media.example.com"})
    seen = _guard_call(monkeypatch, "/v1/models",
                       [(b"host", b"media.example.com:lixo")])
    assert "reached" not in seen
