"""Rate limiting por chave API + consumo agregado no /metrics.

Token bucket in-memory por chave (principal + MUSE_API_KEYS), so nas
rotas pesadas de geracao; /healthz, /metrics e /live nunca limitados.
Consumo: totais + buckets por dia UTC (7 dias) + top 5 sessoes
(session_id truncado), contabilizado 1x por rodada concluida.
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_media_proxy import VM_URL  # noqa: E402
from test_sdk_contract import (  # noqa: E402,F401
    TEST_API_KEY,
    TEST_BASE,
    _import_httpx,
    _text_events,
    gateway_env,
)

EXTRA_KEY = "k-extra-rate-limit-123456789"
CHAT_BODY = {"model": "muse",
             "messages": [{"role": "user", "content": "oi"}]}


class _HistFake:
    mem_cheia = False

    def tail(self, limit):
        return []


def _client():
    hx = _import_httpx()
    return hx.AsyncClient(transport=hx.ASGITransport(app=server.app),
                          base_url=TEST_BASE)


def _auth(key=TEST_API_KEY):
    return {"Authorization": f"Bearer {key}"}


def _set_limit(monkeypatch, rpm, burst=None, extra_keys=None):
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", str(rpm))
    if burst is None:
        monkeypatch.delenv("MUSE_RATE_LIMIT_BURST", raising=False)
    else:
        monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", str(burst))
    if extra_keys is None:
        monkeypatch.delenv("MUSE_API_KEYS", raising=False)
    else:
        monkeypatch.setenv("MUSE_API_KEYS", extra_keys)


# ---------------- rate limiting (ASGI) ----------------

def test_burst_pequeno_429_na_n_mais_1_com_retry_after(
        gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=2)
    gateway_env.chat_script.extend(
        [_text_events("um"), _text_events("dois")])

    async def run():
        async with _client() as http:
            r1 = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth())
            r2 = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth())
            r3 = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth())
            assert (r1.status_code, r2.status_code) == (200, 200)
            assert r3.status_code == 429
            assert int(r3.headers["retry-after"]) >= 1
            err = r3.json()["error"]
            assert err["type"] == "rate_limit_error"
            assert err["retry_after"] >= 1
            r3.content.decode("ascii")  # corpo ASCII
            assert TEST_API_KEY not in r3.text  # sem segredo

    asyncio.run(run())


def test_bucket_de_chave_a_nao_afeta_b_e_segunda_chave_aceita(
        gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1, extra_keys=EXTRA_KEY)
    gateway_env.chat_script.extend(
        [_text_events("a"), _text_events("b")])

    async def run():
        async with _client() as http:
            ra = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth())
            ra2 = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                  headers=_auth())
            rb = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth(EXTRA_KEY))
            assert ra.status_code == 200
            assert ra2.status_code == 429
            assert rb.status_code == 200  # bucket proprio da 2a chave
            rc = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth("k-desconhecida-000"))
            assert rc.status_code == 401

    asyncio.run(run())


def test_rpm_zero_desliga(gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=0, burst=1)
    gateway_env.chat_script.extend([_text_events("x")] * 3)

    async def run():
        async with _client() as http:
            codes = []
            for _ in range(3):
                r = await http.post("/v1/chat/completions",
                                    json=CHAT_BODY, headers=_auth())
                codes.append(r.status_code)
            assert codes == [200, 200, 200]

    asyncio.run(run())


def test_healthz_metrics_live_e_models_nunca_limitados(
        gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1)
    server.state["metrics_history"] = _HistFake()
    gateway_env.chat_script.append(_text_events("ok"))

    async def run():
        async with _client() as http:
            r = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                headers=_auth())
            assert r.status_code == 200
            r = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                headers=_auth())
            assert r.status_code == 429  # bucket esgotado
            for path in ("/healthz", "/metrics", "/live", "/v1/models"):
                for _ in range(3):
                    rr = await http.get(path, headers=_auth())
                    assert rr.status_code == 200, path

    asyncio.run(run())


def test_metrics_expoe_rate_limit_sem_segredo(gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1, extra_keys=EXTRA_KEY)
    server.state["metrics_history"] = _HistFake()
    gateway_env.chat_script.append(_text_events("ok"))

    async def run():
        async with _client() as http:
            await http.post("/v1/chat/completions", json=CHAT_BODY,
                            headers=_auth())
            await http.post("/v1/chat/completions", json=CHAT_BODY,
                            headers=_auth())  # 429
            r = await http.get("/metrics", headers=_auth())
            assert r.status_code == 200
            rl = r.json()["rate_limit"]
            assert rl["enabled"] is True
            assert rl["rpm"] == 60 and rl["burst"] == 1
            assert rl["active_keys"] == 1
            assert rl["rejected_total"] == 1
            assert list(rl["rejected_by_key"].values()) == [1]
            assert TEST_API_KEY not in r.text
            assert EXTRA_KEY not in r.text

    asyncio.run(run())


def test_config_defaults_e_burst_invalido(monkeypatch):
    monkeypatch.delenv("MUSE_RATE_LIMIT_RPM", raising=False)
    monkeypatch.delenv("MUSE_RATE_LIMIT_BURST", raising=False)
    assert server._rate_limit_config() == (60, 60)
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "30")
    assert server._rate_limit_config() == (30, 30)  # burst = rpm
    monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", "0")
    assert server._rate_limit_config() == (30, 30)
    monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", "5")
    assert server._rate_limit_config() == (30, 5)
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "0")
    assert server._rate_limit_config() == (0, 0)


def test_bucket_reabre_com_o_tempo(monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1)  # 1 token/s
    st = {"api_key": TEST_API_KEY}
    assert server._rate_limit_check(st, TEST_API_KEY, now=1000.0) is None
    assert server._rate_limit_check(st, TEST_API_KEY, now=1000.0) == 1
    assert server._rate_limit_check(st, TEST_API_KEY, now=1001.0) is None


# ---------------- consumo agregado ----------------

def test_consumo_sobe_apos_requests_fake(gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=0)
    server.state["metrics_history"] = _HistFake()
    gateway_env.chat_script.extend(
        [_text_events("Resposta um."), _text_events("Resposta dois.")])

    async def run():
        async with _client() as http:
            r1 = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                 headers=_auth())
            assert r1.status_code == 200
            usage1 = r1.json()["usage"]
            r2 = await http.post("/v1/responses",
                                 json={"model": "muse", "input": "oi"},
                                 headers=_auth())
            assert r2.status_code == 200
            usage2 = r2.json()["usage"]
            m = (await http.get("/metrics", headers=_auth())).json()
            cons = m["consumption"]
            assert cons["estimated"] is True
            total = cons["total"]
            assert total["requests"] == 2
            assert total["input_tokens"] == (
                usage1["prompt_tokens"] + usage2["input_tokens"])
            assert total["output_tokens"] == (
                usage1["completion_tokens"] + usage2["output_tokens"])
            assert total["total_tokens"] == (
                total["input_tokens"] + total["output_tokens"])
            today = datetime.now(timezone.utc).date().isoformat()
            assert cons["days"][today]["requests"] == 2
            assert cons["top_sessions"]
            for sess in cons["top_sessions"]:
                assert len(sess["session"]) <= 8
                assert len(sess["key"]) == 8
                assert sess["last_seen"] is not None

    asyncio.run(run())


def test_consumo_buckets_por_dia_e_cleanup_7_dias():
    st: dict = {}
    now = time.time()
    today = datetime.fromtimestamp(now, tz=timezone.utc).date()
    server._record_consumption(100, 50, "sessao-aaaaaaaaaaaa",
                               now=now, state_dict=st)
    server._record_consumption(10, 5, "sessao-aaaaaaaaaaaa",
                               now=now - 2 * 86400, state_dict=st)
    server._record_consumption(999, 999, "sessao-velha-000000",
                               now=now - 8 * 86400, state_dict=st)
    # novo registro dispara o cleanup do bucket > 7 dias
    server._record_consumption(1, 1, "sessao-bbbbbbbbbbbb",
                               now=now, state_dict=st)
    cons = server._consumption_summary(state_dict=st, now=now)
    days = cons["days"]
    assert days[today.isoformat()]["input_tokens"] == 101
    assert days[(today - timedelta(days=2)).isoformat()]
    assert (today - timedelta(days=8)).isoformat() not in days
    assert len(days) == 2
    assert cons["total"]["requests"] == 4  # total nao e podado
    assert cons["total"]["input_tokens"] == 100 + 10 + 999 + 1


def test_consumo_top_sessoes_truncado_e_ordenado():
    st: dict = {}
    now = time.time()
    for i in range(7):
        server._record_consumption(10 * (i + 1), 0,
                                   f"sessao-{i:02d}-restante-longo",
                                   now=now, state_dict=st)
    cons = server._consumption_summary(state_dict=st, now=now)
    top = cons["top_sessions"]
    assert len(top) == 5
    assert top[0]["total_tokens"] == 70
    assert top[-1]["total_tokens"] == 30
    assert all(len(s["session"]) == 8 for s in top)
    assert all(len(s["key"]) == 8 for s in top)
    assert "restante" not in str(top)


def test_consumo_zero_tokens_conta_request_sem_somar_tokens():
    st: dict = {}
    now = time.time()
    today = datetime.fromtimestamp(now, tz=timezone.utc).date().isoformat()
    server._record_consumption(10, 5, "sessao-x", now=now, state_dict=st)
    server._record_consumption(0, 0, "sessao-x", now=now, state_dict=st)
    server._record_consumption(0, 0, "sessao-zero", now=now, state_dict=st)
    cons = server._consumption_summary(state_dict=st, now=now)
    assert cons["total"]["requests"] == 3
    assert cons["total"]["input_tokens"] == 10
    assert cons["total"]["output_tokens"] == 5
    assert cons["total"]["total_tokens"] == 15
    assert cons["days"][today]["requests"] == 3
    assert cons["days"][today]["total_tokens"] == 15
    por_sessao = {s["session"]: s for s in cons["top_sessions"]}
    assert por_sessao["sessao-x"]["requests"] == 2
    assert por_sessao["sessao-x"]["total_tokens"] == 15
    assert por_sessao["sessao-z"]["requests"] == 1
    assert por_sessao["sessao-z"]["total_tokens"] == 0
    assert por_sessao["sessao-z"]["last_seen"] == now


def test_consumo_top_sessoes_mesmo_prefixo_key_desambigua():
    st: dict = {}
    now = time.time()
    id_a = "prefixo1-aaaaaaaa"
    id_b = "prefixo1-bbbbbbbb"
    server._record_consumption(30, 0, id_a, now=now, state_dict=st)
    server._record_consumption(20, 0, id_b, now=now + 1, state_dict=st)
    cons = server._consumption_summary(state_dict=st, now=now + 1)
    top = cons["top_sessions"]
    assert len(top) == 2
    assert [s["session"] for s in top] == ["prefixo1", "prefixo1"]
    assert top[0]["key"] != top[1]["key"]
    assert top[0]["key"] == hashlib.sha256(
        id_a.encode("utf-8")).hexdigest()[:8]
    assert top[1]["key"] == hashlib.sha256(
        id_b.encode("utf-8")).hexdigest()[:8]
    assert top[0]["requests"] == top[1]["requests"] == 1
    assert top[1]["last_seen"] == now + 1
    assert id_a not in str(top) and id_b not in str(top)


# ---------------- review: config/poda/metodo/rotas ----------------

def test_config_fracionaria_negativa_invalida_cai_no_default(
        monkeypatch, capsys):
    monkeypatch.delenv("MUSE_RATE_LIMIT_BURST", raising=False)
    for bruto in ("2.5", "-5", "abc", "inf", "nan"):
        monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", bruto)
        # nao vira 0 silencioso (limite desligado sem aviso): default 60
        assert server._rate_limit_config() == (60, 60), bruto
    assert "MUSE_RATE_LIMIT_RPM invalido" in capsys.readouterr().out
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "30")
    for bruto in ("2.5", "-1", "xyz"):
        monkeypatch.setenv("MUSE_RATE_LIMIT_BURST", bruto)
        assert server._rate_limit_config() == (30, 30), bruto
    assert "MUSE_RATE_LIMIT_BURST invalido" in capsys.readouterr().out


def test_burst_maior_que_rpm_clampa(monkeypatch):
    _set_limit(monkeypatch, rpm=30, burst=999)
    assert server._rate_limit_config() == (30, 30)
    _set_limit(monkeypatch, rpm=30, burst=30)
    assert server._rate_limit_config() == (30, 30)


def test_poda_bucket_ocioso_com_refill_virtual(monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=2)
    now = 10000.0
    st = {"rate_limit_buckets": {
        "cheio-velho": {"tokens": 2.0, "updated": now - 7200,
                        "seen": now - 7200, "rejected": 0},
        # parcial ocioso: refill virtual (0.5 + 7200s * 1/s) encheu
        "parcial-velho": {"tokens": 0.5, "updated": now - 7200,
                          "seen": now - 7200, "rejected": 0},
        # parcial EM USO: seen recente nunca e podado
        "parcial-em-uso": {"tokens": 0.5, "updated": now - 7200,
                           "seen": now, "rejected": 0},
        # ocioso mas refill virtual insuficiente (updated recente)
        "parcial-sem-refill": {"tokens": 0.0, "updated": now,
                               "seen": now - 7200, "rejected": 0},
        "cheio-recente": {"tokens": 2.0, "updated": now,
                          "seen": now, "rejected": 0},
    }}
    assert server._rate_limit_check(st, TEST_API_KEY, now=now) is None
    buckets = st["rate_limit_buckets"]
    assert "cheio-velho" not in buckets  # cheio + ocioso > 1h: poda
    assert "parcial-velho" not in buckets  # refill virtual encheu
    assert "parcial-em-uso" in buckets
    assert "parcial-sem-refill" in buckets
    assert "cheio-recente" in buckets


def test_prune_throttle_uma_vez_por_minuto(monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=60)
    chamadas = []
    original = server._prune_rate_limit_buckets

    def contando(buckets, burst, mono, rpm=0):
        chamadas.append(mono)
        return original(buckets, burst, mono, rpm)

    monkeypatch.setattr(server, "_prune_rate_limit_buckets", contando)
    st: dict = {}
    assert server._rate_limit_check(st, TEST_API_KEY, now=1000.0) is None
    assert server._rate_limit_check(st, TEST_API_KEY, now=1001.0) is None
    server._rate_limit_summary(st, now=1030.0)
    assert chamadas == [1000.0]  # 2o POST e /metrics nao re-executam
    assert server._rate_limit_check(st, TEST_API_KEY, now=1061.0) is None
    assert chamadas == [1000.0, 1061.0]  # apos 60s poda de novo


def test_summary_poda_ocioso_e_agrega_rejeitados_64bits(monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=2)
    now = 10000.0
    prefixo = "a" * 16  # truncamento de 64 bits
    st = {"rate_limit_buckets": {
        prefixo + "1111": {"tokens": 0.0, "updated": now, "seen": now,
                           "rejected": 2},
        prefixo + "2222": {"tokens": 0.0, "updated": now, "seen": now,
                           "rejected": 3},
        "cheio-velho": {"tokens": 2.0, "updated": now - 7200,
                        "seen": now - 7200, "rejected": 7},
        "parcial-velho": {"tokens": 0.5, "updated": now - 7200,
                          "seen": now - 7200, "rejected": 0},
    }}
    resumo = server._rate_limit_summary(st, now=now)
    # cheio e parcial ociosos podados (refill virtual; saem de
    # active_keys e dos rejeitados); colisao do truncamento AGREGA
    assert resumo["active_keys"] == 2
    assert resumo["rejected_by_key"] == {prefixo: 5}
    assert resumo["rejected_total"] == 5


def test_get_nao_consome_bucket_e_segue_405(gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1)
    gateway_env.chat_script.append(_text_events("ok"))

    async def run():
        async with _client() as http:
            r = await http.get("/v1/chat/completions", headers=_auth())
            assert r.status_code == 405  # metodo errado, sem tocar bucket
            r = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                headers=_auth())
            assert r.status_code == 200  # bucket intacto p/ o POST
            r = await http.get("/v1/chat/completions", headers=_auth())
            assert r.status_code == 405  # nem com bucket esgotado vira 429
            r = await http.post("/v1/chat/completions", json=CHAT_BODY,
                                headers=_auth())
            assert r.status_code == 429

    asyncio.run(run())


def test_messages_e_images_limitados_count_tokens_e_models_nao(
        gateway_env, monkeypatch):
    _set_limit(monkeypatch, rpm=60, burst=1)
    # review noite (A#1): resposta publica do Images so leva URL do proxy
    # — liga o proxy para o rewriter registrar o anexo da VM em token.
    monkeypatch.setitem(server.state, "media_proxy", True)
    gateway_env.chat_script.extend([
        _text_events("resposta"),
        # round de images: origem estruturada do anexo (N06) — texto
        # markdown sozinho nao e prova de midia gerada
        [{"type": "event", "event": "delta.presentation",
          "payload": {"kind": "image", "data": {"images": [
              {"label": "gato",
               "variants": {"original": VM_URL}}]}}},
         *_text_events()],
    ])
    msg_body = {"model": "muse", "max_tokens": 16,
                "messages": [{"role": "user", "content": "oi"}]}

    async def run():
        async with _client() as http:
            r = await http.post("/v1/messages", json=msg_body,
                                headers=_auth())
            assert r.status_code == 200
            r = await http.post("/v1/messages", json=msg_body,
                                headers=_auth())
            assert r.status_code == 429
            # count_tokens e models nunca limitados, mesmo esgotado
            for _ in range(3):
                r = await http.post("/v1/messages/count_tokens",
                                    json=msg_body, headers=_auth())
                assert r.status_code == 200
                r = await http.get("/v1/models", headers=_auth())
                assert r.status_code == 200
            server.state["rate_limit_buckets"].clear()
            r = await http.post("/v1/images/generations",
                                json={"prompt": "gere um gato"},
                                headers=_auth())
            assert r.status_code == 200
            r = await http.post("/v1/images/generations",
                                json={"prompt": "gere um gato"},
                                headers=_auth())
            assert r.status_code == 429

    asyncio.run(run())
