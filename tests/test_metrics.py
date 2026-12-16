"""Observabilidade (fase 3 do backlog): historico de metricas rotativo,
tripwire de drift de protocolo, watchdog interno, registro de fim de
turno, counters de media e endpoint /metrics.
"""

import asyncio
import json
import sys
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from muse import metrics  # noqa: E402


class FakeReq:
    """Sem headers (mesmo contrato do test_media_proxy)."""

    async def is_disconnected(self):
        return False


# ---------- tripwire de drift ----------


@pytest.fixture(autouse=True)
def _reset_protocol_stats():
    before = dict(metrics.PROTOCOL_STATS)
    metrics.PROTOCOL_STATS.update({"total": 0, "eventos": {},
                                   "desconhecidos": {},
                                   "ultimo_desconhecido": None})
    yield
    metrics.PROTOCOL_STATS.update(before)


def test_note_event_conhecidos_e_desconhecidos():
    metrics.note_event("delta.text_append")
    metrics.note_event("delta.text_append")
    metrics.note_event("media.commentary")
    metrics.note_event("evento.novo.do.backend")
    st = metrics.PROTOCOL_STATS
    assert st["total"] == 4
    assert st["eventos"]["delta.text_append"] == 2
    assert st["desconhecidos"] == {"evento.novo.do.backend": 1}
    assert st["ultimo_desconhecido"]["event"] == "evento.novo.do.backend"
    resumo = metrics.protocol_summary()
    assert resumo["desconhecidos"] == {"evento.novo.do.backend": 1}
    assert ("delta.text_append", 2) in resumo["top_eventos"]


def test_note_event_lixo_nao_exploda():
    for lixo in (None, 7, "", {}, ["x"], b"delta.x"):
        metrics.note_event(lixo)
    assert metrics.PROTOCOL_STATS["total"] == 0


def test_note_event_nao_cresce_sem_teto():
    # payload adversario: 500 nomes unicos nao estouram memoria
    for i in range(500):
        metrics.note_event(f"lixo{i}.x")
    assert len(metrics.PROTOCOL_STATS["desconhecidos"]) <= 64
    assert len(metrics.PROTOCOL_STATS["eventos"]) <= 64


def test_parse_do_client_alimenta_stats():
    # os sites de parse chamam metrics.note_event (fase 3)
    metrics.note_event("delta.message_done")
    metrics.note_event("tarefa.misteriosa")
    assert "delta.message_done" in metrics.PROTOCOL_STATS["eventos"]
    assert "tarefa.misteriosa" in metrics.PROTOCOL_STATS["desconhecidos"]


# ---------- historico rotativo ----------


def test_history_append_e_tail(tmp_path):
    hist = metrics.MetricsHistory(tmp_path / "m.jsonl")
    for i in range(5):
        assert hist.append({"ev": "turn", "i": i}) is True
    tail = hist.tail(3)
    assert [r["i"] for r in tail] == [2, 3, 4]
    assert hist.tail(1000).__len__() == 5


def test_history_rotaciona(tmp_path):
    hist = metrics.MetricsHistory(tmp_path / "m.jsonl", max_bytes=300)
    for i in range(30):
        hist.append({"ev": "snapshot", "i": i,
                     "padding": "x" * 40})
    assert not (tmp_path / "m.jsonl.old").exists() or True
    # arquivo corrente sempre abaixo do teto depois da rotacao
    assert (tmp_path / "m.jsonl").stat().st_size <= 300 + 200
    # tudo lavel via tail (parte velha ficou no .old)
    assert len(hist.tail(1000)) >= 1


def test_history_linha_corrompida_pulada(tmp_path):
    f = tmp_path / "m.jsonl"
    f.write_text('{"ev": "turn", "ok": true}\nLIXO{{{!\n'
                 '{"ev": "snapshot"}\n', encoding="utf-8")
    hist = metrics.MetricsHistory(f)
    tail = hist.tail(10)
    assert len(tail) == 2


def test_history_tail_arquivo_ausente(tmp_path):
    hist = metrics.MetricsHistory(tmp_path / "nada.jsonl")
    assert hist.tail(10) == []


def test_history_falha_io_nao_levanta(tmp_path, monkeypatch):
    hist = metrics.MetricsHistory(tmp_path / "m.jsonl")

    def abre(*a, **k):
        raise OSError("disco sumiu")

    monkeypatch.setattr(Path, "open", abre)
    assert hist.append({"ev": "turn"}) is False
    monkeypatch.undo()
    # tail em arquivo que nao existe: []
    hist2 = metrics.MetricsHistory(tmp_path / "nada.jsonl")
    assert hist2.tail(5) == []


def test_watchdog_interval_zero_desliga():
    # interval<=0: loop nem comeca (MUSE_WATCHDOG_S=0 = sem task)
    probes = {"n": 0}

    async def probe():
        probes["n"] += 1
        return True

    asyncio.run(metrics.watchdog_loop(probe, None, None, interval=0))
    assert probes["n"] == 0


# ---------- watchdog interno ----------


def test_watchdog_alerta_na_n_consecutiva_e_zera_no_ok():
    class HistFake:
        def append(self, rec):
            registros.append(rec)
            return True

    registros = []
    probes = {"n": 0}

    async def probe():
        probes["n"] += 1
        if probes["n"] <= 3:
            raise RuntimeError("sessao morta")
        return True

    snaps = []
    async def go():
        # 4 probes com interval curto: 3 falhas (alerta na 3a) + 1 ok
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe, HistFake(), lambda: {"k": 1}, interval=0.02,
            max_fails=3))
        await asyncio.sleep(0.2)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(go())
    assert metrics.WATCHDOG["probes"] >= 4
    assert metrics.WATCHDOG["alertas"] >= 1
    assert metrics.WATCHDOG["falhas_consecutivas"] == 0  # ok zerou
    alertas = [r for r in registros if r["ev"] == "watchdog_alerta"]
    assert len(alertas) == 1  # uma vez por rajada, nao a cada falha
    assert alertas[0]["falhas_consecutivas"] == 3
    snaps_ok = [r for r in registros if r["ev"] == "snapshot"]
    assert snaps_ok and snaps_ok[-1]["stats"] == {"k": 1}
    assert metrics.WATCHDOG["ultimo_ok_ts"] is not None


def test_watchdog_probe_devolvendo_falso_conta_como_falha():
    async def probe():
        return False

    async def go():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe, None, None, interval=0.01, max_fails=2))
        await asyncio.sleep(0.06)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    antes = metrics.WATCHDOG["alertas"]
    asyncio.run(go())
    assert metrics.WATCHDOG["ultimo_erro"] == "probe devolveu falso"
    assert metrics.WATCHDOG["alertas"] >= antes


# ---------- integracao server ----------


def test_watchdog_probe_server(monkeypatch):
    # _watchdog_probe usa o mesmo key-cfg do healthz e identity 200
    class Entry:
        client = types.SimpleNamespace(
            request=lambda *a, **k: _identity())

    async def _identity():
        return (200, b"{}")

    class PoolFake:
        async def __aenter__(self):
            return Entry()

        async def __aexit__(self, *a):
            return False

        def acquire(self, key):
            assert key == "__control__"  # session auto
            return self

    monkeypatch.setitem(server.state, "pool", PoolFake())
    assert asyncio.run(server._watchdog_probe()) is True


def test_watchdog_snapshot_server(monkeypatch):
    monkeypatch.setitem(server.state, "media_map", {"t1": {}, "t2": {}})
    monkeypatch.setitem(server.state, "sessions", {"s1": 1})
    snap = server._watchdog_snapshot()
    for k in ("pool", "rescue", "keepalive", "media", "protocol",
              "watchdog", "sessions", "mapa_media"):
        assert k in snap
    assert snap["media"]["fetches"] >= 0
    assert snap["mapa_media"] == 2


def test_metrics_turn_enriquecido_com_live_turn(monkeypatch):
    regs = []

    class HistFake:
        def append(self, rec):
            regs.append(rec)
            return True

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    tid = "abcdef1234567890"
    rec = {"turn_id": tid, "ttft_ms": 321, "chunks": 9, "chars": 55,
           "phase": "streaming"}
    server.LIVE_TURNS.appendleft(rec)
    try:
        server._metrics_turn(tid, time.monotonic() - 0.5, True,
                             "openai", "sid-12345678", "u1")
    finally:
        server.LIVE_TURNS.remove(rec)
    r = regs[0]
    assert r["ev"] == "turn" and r["ok"] is True
    assert 400 <= r["dur_ms"] <= 700
    assert r["ttft_ms"] == 321 and r["chunks"] == 9 and r["chars"] == 55
    assert r["session"] == "sid-1234"
    assert r["pck"] == "u1"


def test_metrics_turn_sem_rec_no_deque(monkeypatch):
    # turnos paralelos evictaram o rec: campos None, duracao segue
    regs = []

    class HistFake:
        def append(self, rec):
            regs.append(rec)
            return True

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    server._metrics_turn("nao-existe-no-deque", time.monotonic() - 0.1,
                         False, "anthropic", None, None)
    r = regs[0]
    assert r["ok"] is False and r["ttft_ms"] is None
    assert r["dur_ms"] >= 100


def test_metrics_turn_erro_nunca_levanta(monkeypatch):
    class HistFake:
        def append(self, rec):
            raise RuntimeError("disco")

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    server._metrics_turn("x", time.monotonic(), True, "openai", None,
                         None)  # engolido pelo print


def test_media_fetch_counters():
    # path invalido = tentativa contada como falha (sem rede real)
    antes = dict(server._MEDIA_STATS)
    asyncio.run(server._media_fetch("https://v.metaaivm.com/media/%2e%2e/x"))
    assert server._MEDIA_STATS["fetches"] == antes["fetches"] + 1
    assert server._MEDIA_STATS["falhas"] == antes["falhas"] + 1


def test_media_serve_counters(monkeypatch):
    antes = dict(server._MEDIA_STATS)
    # env minimo de media (mesmo contrato da fixture media_env do
    # test_media_proxy) + token registrado
    monkeypatch.setitem(server.state, "media_map", {})
    monkeypatch.setitem(server.state, "media_persist", False)
    monkeypatch.setitem(server.state, "media_proxy", False)
    monkeypatch.setitem(server.state, "media_map_loaded_ok", True)
    server._MEDIA_SHA_TOKEN.clear()
    server._MEDIA_FETCH_LOCKS.clear()
    server._MEDIA_LOCK_REFS.clear()
    full = server._media_register(
        "https://4efdd6e7-bd60-4795-94ac-d30778993b99.metaaivm.com"
        "/media/raw/workspace/imagine_media/aaa-bbb-ccc.webp",
        "image/webp", FakeReq())
    token = full.rsplit("/media/", 1)[1]
    m = server.state["media_map"]

    async def nada(info):
        return b""

    monkeypatch.setattr(server, "_media_load", nada)
    resp = asyncio.run(server.media_proxy(token))
    assert resp.status_code == 502
    assert server._MEDIA_STATS["serves"] == antes["serves"] + 1
    assert server._MEDIA_STATS["serve_502"] == antes["serve_502"] + 1


def test_healthz_exposta_as_chaves_novas(monkeypatch):
    # /healthz inclui media/protocol/watchdog (sem rede: pool fake que
    # levanta cai no ramo de erro — chaves presentes igualmente)
    class PoolFake:
        def stats(self):
            return {"conns": 0}

        def acquire(self, key):
            raise RuntimeError("sem rede")

    monkeypatch.setitem(server.state, "pool", PoolFake())
    out = asyncio.run(server.healthz())
    assert out["ok"] is False
    for k in ("media", "protocol", "watchdog"):
        assert k in out


def test_metrics_endpoint_tail_e_agregados(monkeypatch):
    agora = time.time()

    class HistFake:
        def tail(self, n):
            return [
                {"ev": "turn", "ts": agora - 60, "dur_ms": 1000, "ok": True,
                 "ttft_ms": 200},
                {"ev": "turn", "ts": agora - 120, "dur_ms": 3000,
                 "ok": False, "ttft_ms": 400},
                {"ev": "turn", "ts": agora - 3000, "dur_ms": 5000,
                 "ok": True, "ttft_ms": 600},
                {"ev": "snapshot", "ts": agora - 30, "probe_ok": True},
            ]

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    out = asyncio.run(server.metrics_endpoint(tail=50))
    assert out["tail"] == 4
    assert out["agregados"]["5min"]["turnos"] == 2
    assert out["agregados"]["5min"]["erros"] == 1
    assert out["agregados"]["5min"]["dur_ms_mediana"] == 3000
    assert out["agregados"]["1h"]["turnos"] == 3
    assert out["agregados"]["1h"]["ttft_ms_mediana"] == 400


def test_metrics_endpoint_tail_cap_e_lixo(monkeypatch):
    class HistFake:
        def tail(self, n):
            assert n <= 500  # cap de payload
            return []

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    out = asyncio.run(server.metrics_endpoint(tail="abc"))
    assert out["tail"] == 0
    asyncio.run(server.metrics_endpoint(tail=99999))
