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
    # AUTH_REJEITADA tambem: rejeicao de auth de outro teste (janela
    # monotonic de 15 min) cruzava no alerta do watchdog e mudava qual
    # marcador era escrito (SESSAO em vez de generico) — isolamento,
    # nao enfraquecimento de assert.
    before = dict(metrics.PROTOCOL_STATS)
    wd_before = dict(metrics.WATCHDOG)
    auth_before = dict(metrics.AUTH_REJEITADA)
    metrics.PROTOCOL_STATS.update({"total": 0, "eventos": {},
                                   "desconhecidos": {},
                                   "novos_no_prefixo": {},
                                   "ultimo_desconhecido": None})
    metrics.WATCHDOG.update({"probes": 0, "falhas_consecutivas": 0,
                             "alertas": 0, "ultimo_ok_ts": None,
                             "ultimo_erro": None, "marker_atual": None,
                             "ultimo_probe_busy": False})
    metrics.AUTH_REJEITADA.update({"ultimo_ts": 0.0,
                                   "ultimo_status": None})
    yield
    metrics.PROTOCOL_STATS.update(before)
    metrics.WATCHDOG.update(wd_before)
    metrics.AUTH_REJEITADA.update(auth_before)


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


def test_note_event_nome_novo_em_prefixo_conhecido_visivel():
    # P09 (tripwire complementar): rename DENTRO de familia conhecida
    # (delta.text_append -> delta.texto_append) nao e "desconhecido"
    # (nao e prefixo novo) mas o drift TEM que ficar visivel — antes do
    # complemento ele sumia se nao entrasse no top 8.
    metrics.note_event("delta.texto_append")
    metrics.note_event("delta.texto_append")
    metrics.note_event("delta.text_append")  # nome legado: nao e novo?
    st = metrics.PROTOCOL_STATS
    assert st["desconhecidos"] == {}
    assert st["novos_no_prefixo"]["delta.texto_append"] == 2
    # o legado tambem aparece (primeiro sighting do processo) — o
    # contrato e visibilidade, nao whitelist manual
    assert st["novos_no_prefixo"]["delta.text_append"] == 1
    resumo = metrics.protocol_summary()
    assert resumo["novos_no_prefixo"]["delta.texto_append"] == 2
    # copia: mutar o retorno nao corrompe o estado global
    resumo["novos_no_prefixo"]["hack"] = 99
    assert "hack" not in metrics.PROTOCOL_STATS["novos_no_prefixo"]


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
    # rotacao real: .old existe; corrente abaixo do teto
    assert (tmp_path / "m.jsonl.old").exists()
    assert (tmp_path / "m.jsonl").stat().st_size <= 300 + 200
    # mem tem TUDO (mesmo o que foi pro .old no disco)
    assert len(hist.tail(1000)) == 30
    # fallback a disco (nova instancia, mem vazia): so o corrente
    hist2 = metrics.MetricsHistory(tmp_path / "m.jsonl")
    assert 0 < len(hist2.tail(1000)) < 30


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


def test_watchdog_alerta_escreve_marker_401_e_ok_limpa(monkeypatch, tmp_path):
    """Sessao rejeitada (401) deixa SESSAO-EXPIRADA.txt no state dir com
    instrucao de re-export; o primeiro probe ok remove os marcadores."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))

    async def probe_401():
        raise RuntimeError(
            "API /api/hatch/token falhou: 401: Authentication required")

    async def probe_ok():
        return True

    async def roda(probe):
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe, None, None, interval=0.02, max_fails=3))
        await asyncio.sleep(0.12)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(roda(probe_401))
    sessao = tmp_path / metrics.MARKER_SESSAO
    assert sessao.is_file()
    texto = sessao.read_text(encoding="utf-8")
    assert "401" in texto and "Re-exporte os cookies" in texto
    assert not (tmp_path / metrics.MARKER_ALERTA).is_file()
    # probe ok: marcadores somem (havia falha antes do reset)
    asyncio.run(roda(probe_ok))
    assert not sessao.is_file()
    assert not (tmp_path / metrics.MARKER_ALERTA).is_file()

    # erro sem 401: marcador generico, sem instrucao de re-export
    async def probe_generica():
        raise RuntimeError("sessao morta sem auth")

    asyncio.run(roda(probe_generica))
    generico = tmp_path / metrics.MARKER_ALERTA
    assert generico.is_file()
    assert "probe falhou" in generico.read_text(encoding="utf-8")
    assert not (tmp_path / metrics.MARKER_SESSAO).is_file()


def test_watchdog_timeout_com_401_observado_vira_marker_sessao(
        monkeypatch, tmp_path):
    """Achado em campo 21/12: sessao morta dava TimeoutError no probe
    (o 401 so aparecia no log do presence) e o marcador criado era o
    generico. Com 401/403 observado fora do probe (client._api ->
    metrics.note_auth_rejected) dentro da janela, o marcador e o de
    sessao, com a instrucao de re-export."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(metrics, "AUTH_REJEITADA", {"ultimo_ts": 0.0})
    metrics.note_auth_rejected()  # 401 visto pelo presence/keepalive

    async def probe_timeout():
        raise TimeoutError()  # sem "401" no texto

    async def roda():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_timeout, None, None, interval=0.02, max_fails=3))
        await asyncio.sleep(0.12)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(roda())
    sessao = tmp_path / metrics.MARKER_SESSAO
    assert sessao.is_file()
    assert "Re-exporte os cookies" in sessao.read_text(encoding="utf-8")
    assert not (tmp_path / metrics.MARKER_ALERTA).is_file()

    # fora da janela (sinal velho): volta a ser o generico
    monkeypatch.setattr(
        metrics, "AUTH_REJEITADA", {"ultimo_ts": 0.0})
    monkeypatch.setattr(metrics, "WATCHDOG", {
        "probes": 0, "falhas_consecutivas": 0, "alertas": 0,
        "ultimo_ok_ts": None, "ultimo_erro": None})
    sessao.unlink()
    asyncio.run(roda())
    assert (tmp_path / metrics.MARKER_ALERTA).is_file()
    assert not sessao.is_file()


# ---------- P03: ciclo de alerta de auth ----------

_WD_LIMPO = {"probes": 0, "falhas_consecutivas": 0, "alertas": 0,
             "ultimo_ok_ts": None, "ultimo_erro": None,
             "ultimo_probe_busy": False}


def test_auth_sinal_categoria_e_limpeza_explicita():
    """P03: 401/403 guardam categoria; sucesso autenticado limpa o
    sinal EXPLICITAMENTE — erro posterior na janela nao herda."""
    monkey_free = metrics.AUTH_REJEITADA  # restaura no fim (dict mutavel)
    try:
        metrics.note_auth_rejected(401)
        assert metrics._auth_recente() is True
        assert metrics.AUTH_REJEITADA["ultimo_status"] == 401
        metrics.note_auth_rejected(403)
        assert metrics.AUTH_REJEITADA["ultimo_status"] == 403
        # status diferente de 401/403 nao sobrescreve a categoria
        metrics.note_auth_rejected(500)
        assert metrics.AUTH_REJEITADA["ultimo_status"] == 403
        metrics.note_auth_ok()
        assert metrics._auth_recente() is False
        assert metrics.AUTH_REJEITADA["ultimo_status"] is None
    finally:
        metrics.AUTH_REJEITADA = monkey_free
        metrics.note_auth_ok()


def test_auth_limpa_nao_e_recente_em_maquina_recem_iniciada(monkeypatch):
    monkeypatch.setattr(metrics.time, "monotonic", lambda: 10.0)
    monkeypatch.setattr(metrics, "AUTH_REJEITADA",
                        {"ultimo_ts": 0.0, "ultimo_status": None})
    assert metrics._auth_recente() is False
    metrics.note_auth_rejected(401)
    assert metrics._auth_recente() is True
    metrics.note_auth_ok()
    assert metrics._auth_recente() is False


def test_marker_403_tem_instrucao_de_permissao(monkeypatch, tmp_path):
    """P03: 403 NAO e 'expirado' — marcador de sessao com instrucao de
    permissao/estado de conta, sem mandar re-exportar cookies cego."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(metrics, "AUTH_REJEITADA",
                        {"ultimo_ts": 0.0, "ultimo_status": None})
    metrics.note_auth_rejected(403)

    async def probe_403():
        raise RuntimeError("API /api/session falhou: 403: Forbidden")

    async def roda():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_403, None, None, interval=0.02, max_fails=3))
        await asyncio.sleep(0.12)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(roda())
    texto = (tmp_path / metrics.MARKER_SESSAO).read_text(encoding="utf-8")
    assert "403" in texto and "permissao" in texto
    assert "expirados ou invalidos" not in texto


def test_alerta_generico_promove_para_sessao_no_episodio(monkeypatch,
                                                        tmp_path):
    """P03: auth aparecendo DEPOIS do alerta generico promove o
    marcador no MESMO episodio (probe caiu por rede; o 401 so
    apareceu no client depois) — e o marcador e o estado atual:
    escrever um tipo remove o outro."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(metrics, "AUTH_REJEITADA",
                        {"ultimo_ts": 0.0, "ultimo_status": None})
    monkeypatch.setattr(metrics, "WATCHDOG", dict(_WD_LIMPO))
    falhas = {"n": 0}

    async def probe():
        falhas["n"] += 1
        if falhas["n"] <= 3:
            raise RuntimeError("rede caiu sem auth")  # generico
        # episodio continua e agora o client viu 401:
        metrics.note_auth_rejected(401)
        raise TimeoutError()

    async def roda():
        quarta_processada = asyncio.Event()
        marcadores = []

        def registrar_estado():
            # O watchdog chama snapshot_fn depois de atualizar os marcadores.
            if falhas["n"] in (3, 4):
                marcadores.append(((tmp_path / metrics.MARKER_ALERTA).is_file(),
                                   (tmp_path / metrics.MARKER_SESSAO).is_file()))
            if falhas["n"] == 4:
                quarta_processada.set()

        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe, None, registrar_estado, interval=0.02, max_fails=3))
        try:
            await asyncio.wait_for(quarta_processada.wait(), timeout=5)
        finally:
            tarefa.cancel()
            try:
                await tarefa
            except asyncio.CancelledError:
                pass
        assert marcadores == [(True, False), (False, True)]

    asyncio.run(roda())
    assert falhas["n"] >= 4
    # 3a falha: generico; 4a falha: PROMOVIDO pra sessao (401 na janela)
    assert (tmp_path / metrics.MARKER_SESSAO).is_file()
    assert not (tmp_path / metrics.MARKER_ALERTA).is_file()


def test_probe_ok_por_pool_busy_nao_apaga_marker(monkeypatch, tmp_path):
    """P03: probe ok POR POOL OCUPADO nao e prova de recovery — o
    marcador de auth NAO pode ser apagado por saturacao."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(metrics, "WATCHDOG", dict(_WD_LIMPO))
    marcador = tmp_path / metrics.MARKER_SESSAO
    marcador.write_text("alerta antigo\n", encoding="utf-8")

    async def probe_busy():
        # replica o _watchdog_probe: PoolBusy -> ok, mas busy=True
        metrics.WATCHDOG["ultimo_probe_busy"] = True
        return True

    async def roda():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_busy, None, None, interval=0.02))
        await asyncio.sleep(0.1)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(roda())
    assert marcador.is_file()  # saturacao nao apaga evidencia


def test_probe_ok_real_limpa_marker_pos_restart(monkeypatch, tmp_path):
    """P03: limpeza em recovery CONFIRMADO inclusive apos restart — o
    contador em memoria comeca zerado (havia_falha=False no codigo
    antigo) e um marcador velho da execucao anterior ficava para
    sempre no disco. Probe ok REAL apaga."""
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(metrics, "WATCHDOG", dict(_WD_LIMPO))
    marcador = tmp_path / metrics.MARKER_SESSAO
    marcador.write_text("da execucao anterior\n", encoding="utf-8")

    async def probe_ok_real():
        # replica o _watchdog_probe no caminho identity 200
        metrics.WATCHDOG["ultimo_probe_busy"] = False
        return True

    async def roda():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_ok_real, None, None, interval=0.02))
        await asyncio.sleep(0.1)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    asyncio.run(roda())
    assert not marcador.is_file()


def test_keepalive_ok_limpa_sinal_de_auth(monkeypatch):
    """P03: renew de cookies com 200 = recovery autenticado confirmado
    fora do _api tambem (server._keepalive_once)."""
    monkeypatch.setattr(metrics, "AUTH_REJEITADA",
                        {"ultimo_ts": 0.0, "ultimo_status": None})
    metrics.note_auth_rejected(401)
    assert metrics._auth_recente() is True

    class KeepaliveFake:
        def renew_session_cookies(self):
            return 200, False

    ok = asyncio.run(server._keepalive_once(KeepaliveFake()))
    assert ok is True
    assert metrics._auth_recente() is False
    assert metrics.AUTH_REJEITADA["ultimo_status"] is None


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
    assert metrics.WATCHDOG["alertas"] > antes  # alertou de verdade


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


# ---------- P02: readiness, status e identidade do build ----------

def test_healthz_erro_tem_versao_real_e_status(monkeypatch):
    """P02: o ramo de erro nao usa versao literal '0.5.0' (mentia se a
    build fosse outra) e o status separa unavailable de busy."""
    class PoolFake:
        def stats(self):
            return {}

        def acquire(self, key):
            raise RuntimeError("sem rede")

    monkeypatch.setitem(server.state, "pool", PoolFake())
    out = asyncio.run(server.healthz())
    assert out["ok"] is False
    assert out["status"] == "unavailable"
    assert out["version"] == server.MUSE_GATEWAY_VERSION
    assert "build_sha" in out


def test_healthz_pool_saturado_e_busy_nao_auth(monkeypatch):
    """P02: PoolBusyError = estado OCUPADO (ok=false, status busy) —
    nao 'auth invalida' nem prova de backend saudavel."""
    class PoolBusy:
        def stats(self):
            return {"entries": 6}

        def acquire(self, key):
            raise server.PoolBusyError(
                "pool ocupado (6/6 conexoes em uso)")

    monkeypatch.setitem(server.state, "pool", PoolBusy())
    out = asyncio.run(server.healthz())
    assert out["ok"] is False
    assert out["status"] == "busy"
    assert "ocupado" in out["error"]


def test_readyz_pronto_so_com_backend_utilizavel(monkeypatch):
    """P02: /readyz 200 SOMENTE com ok=true + status ready (identity
    respondeu); busy e unavailable sao 503 com o codigo certo."""
    class ClienteFake:
        _vm_id = "vm123456"
        ws = None

        async def request(self, method, path, timeout=15):
            return 200, {"vm_id": self._vm_id}

    class Entrada:
        client = ClienteFake()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class PoolOK:
        def stats(self):
            return {}

        def acquire(self, key):
            return Entrada()

    class PoolBusy:
        def stats(self):
            return {}

        def acquire(self, key):
            raise server.PoolBusyError("pool ocupado (6/6)")

    class PoolDoente:
        def stats(self):
            return {}

        def acquire(self, key):
            raise RuntimeError("sessao rejeitada")

    monkeypatch.setitem(server.state, "pool", PoolOK())
    ok = asyncio.run(server.readyz())
    import json as _json
    if isinstance(ok, dict):
        corpo = ok  # FastAPI serializa dict puro como 200
    else:
        assert ok.status_code == 200
        corpo = _json.loads(ok.body)
    assert corpo["ok"] is True and corpo["status"] == "ready"

    monkeypatch.setitem(server.state, "pool", PoolBusy())
    busy = asyncio.run(server.readyz())
    assert busy.status_code == 503
    corpo = _json.loads(busy.body)
    assert corpo["ok"] is False and corpo["status"] == "busy"

    monkeypatch.setitem(server.state, "pool", PoolDoente())
    doente = asyncio.run(server.readyz())
    assert doente.status_code == 503
    corpo = _json.loads(doente.body)
    assert corpo["ok"] is False and corpo["status"] == "unavailable"


def test_build_sha_so_de_fonte_confiavel(monkeypatch):
    """P02: MUSE_BUILD_SHA do ambiente do servico e reportada; sem env,
    None (nao se infere pelo git do diretorio — processo pode ser
    velho)."""
    monkeypatch.setattr(server, "_BUILD_SHA", None)
    monkeypatch.setitem(server.state, "pool", PoolFakeErro())
    out = asyncio.run(server.healthz())
    assert out["build_sha"] is None

    monkeypatch.setattr(server, "_BUILD_SHA", "abc1234def5678")
    out = asyncio.run(server.healthz())
    assert out["build_sha"] == "abc1234def5678"


class PoolFakeErro:
    def stats(self):
        return {}

    def acquire(self, key):
        raise RuntimeError("sem rede")


def test_metrics_endpoint_tail_e_agregados(monkeypatch):
    agora = time.time()

    class HistFake:
        mem_cheia = False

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
    # statistics.median: lista par = media dos 2 centrais (1000+3000)/2
    assert out["agregados"]["5min"]["dur_ms_mediana"] == 2000
    assert out["agregados"]["1h"]["turnos"] == 3
    assert out["agregados"]["1h"]["ttft_ms_mediana"] == 400


def test_metrics_endpoint_tail_cap_e_lixo(monkeypatch):
    class HistFake:
        mem_cheia = False

        def tail(self, n):
            assert n <= 500  # cap de payload
            return []

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    out = asyncio.run(server.metrics_endpoint(tail="abc"))
    assert out["tail"] == 0
    asyncio.run(server.metrics_endpoint(tail=99999))


# ---------- r-obs (fixes da review dupla da fase 3) ----------

def test_metrics_turn_agrega_todos_os_segmentos(monkeypatch):
    # muse M1 (r-obs): turno com tool/nudge gera 2+ recs com o MESMO
    # turn_id — ttft do PRIMEIRO segmento, chunks/chars SOMADOS
    regs = []

    class HistFake:
        def append(self, rec):
            regs.append(rec)
            return True

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    tid = "fedcba0987654321"
    rec_principal = {"turn_id": tid, "ttft_ms": 40000, "chunks": 50,
                     "chars": 3000, "phase": "streaming",
                     "started": time.time() - 40}
    rec_nudge = {"turn_id": tid, "ttft_ms": 800, "chunks": 2,
                 "chars": 30, "phase": "streaming",
                 "started": time.time() - 1}
    server.LIVE_TURNS.appendleft(rec_nudge)   # mais recente primeiro
    server.LIVE_TURNS.appendleft(rec_principal)
    try:
        server._metrics_turn(tid, time.monotonic() - 45, True,
                             "openai", "sid-aaaa", None)
    finally:
        server.LIVE_TURNS.remove(rec_nudge)
        server.LIVE_TURNS.remove(rec_principal)
    r = regs[0]
    assert r["ttft_ms"] == 40000   # primeiro segmento, nao o do nudge
    assert r["chunks"] == 52       # soma
    assert r["chars"] == 3030      # soma


def test_note_event_trunca_nome_gigante():
    # muse M3 (r-obs): nome de 100k chars nao vira chave gigante
    metrics.note_event("x" * 100_000)
    desc = metrics.PROTOCOL_STATS["desconhecidos"]
    assert list(desc) == ["x" * 64]
    assert desc["x" * 64] == 1


def test_note_event_cap_cheio_nao_congela():
    # muse M3 (r-obs): 64 nomes preenchem o teto — o 65o NOVO entra
    # (ejeta o menos contado) e continua detectavel
    for i in range(64):
        metrics.note_event(f"lixo{i}.ev")
    assert len(metrics.PROTOCOL_STATS["desconhecidos"]) == 64
    metrics.note_event("diferente.novo")  # visto 1x, sera ejetado
    metrics.note_event("diferente.novo")  # agora tem contagem 2
    for _ in range(64):
        metrics.note_event(f"outro{i}.ev")
    desc = metrics.PROTOCOL_STATS["desconhecidos"]
    assert len(desc) <= 64
    # nomes com contagem alta sobrevivem; "lixo0" (1x) pode ter saido
    # mas "diferente.novo" (2x) esta
    assert desc.get("diferente.novo") == 2


def test_protocol_summary_devolve_copias():
    metrics.note_event("evento.livianinho")
    resumo = metrics.protocol_summary()
    resumo["desconhecidos"]["evento.livianinho"] = 999
    resumo["ultimo_desconhecido"]["event"] = "MUTADO"
    assert metrics.PROTOCOL_STATS["desconhecidos"][
        "evento.livianinho"] == 1
    assert metrics.PROTOCOL_STATS["ultimo_desconhecido"][
        "event"] == "evento.livianinho"


def test_watchdog_probe_timeout_nao_pendura(monkeypatch):
    # muse M4 (r-obs): probe preso > timeout = falha contada, loop vivo
    async def probe_presa():
        await asyncio.sleep(10)
        return True

    async def go():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_presa, None, None, interval=0.01, max_fails=1))
        # timeout injetado via env: 0.05s
        await asyncio.sleep(0.3)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    monkeypatch.setenv("MUSE_WATCHDOG_TIMEOUT_S", "0.05")
    asyncio.run(go())
    assert metrics.WATCHDOG["probes"] >= 2
    assert metrics.WATCHDOG["falhas_consecutivas"] >= 1
    assert "TimeoutError" in (metrics.WATCHDOG["ultimo_erro"] or "") \
        or metrics.WATCHDOG["alertas"] >= 1


def test_watchdog_probe_pool_busy_nao_e_doenca(monkeypatch):
    # muse M4 (r-obs): saturacao por turnos legitimos = ok
    from server import PoolBusyError

    class PoolFake:
        def acquire(self, key):
            return self

        async def __aenter__(self):
            raise PoolBusyError("saturado")

        async def __aexit__(self, *a):
            return False

    monkeypatch.setitem(server.state, "pool", PoolFake())
    assert asyncio.run(server._watchdog_probe()) is True


def test_history_mem_evita_leitura_de_disco(tmp_path, monkeypatch):
    # muse M2 (r-obs): tail com mem populada NAO abre o arquivo
    hist = metrics.MetricsHistory(tmp_path / "m.jsonl")
    hist.append({"ev": "turn", "i": 1})
    hist.append({"ev": "turn", "i": 2})

    def abre_proibido(*a, **k):
        raise AssertionError("tail com mem nao devia ler disco")

    monkeypatch.setattr(Path, "open", abre_proibido)
    assert [r["i"] for r in hist.tail(2)] == [1, 2]
    monkeypatch.undo()
    # nao-dict filtrado no fallback de disco
    f = tmp_path / "d.jsonl"
    f.write_text('{"ev": "turn"}\n"so-uma-string"\n[]\n', encoding="utf-8")
    h2 = metrics.MetricsHistory(f)
    assert len(h2.tail(10)) == 1


def test_metrics_endpoint_truncado_flag(monkeypatch):
    class HistCheio:
        mem_cheia = True

        def tail(self, n):
            return [{"ev": "turn", "ts": time.time(), "dur_ms": 5,
                     "ok": True}]

    monkeypatch.setitem(server.state, "metrics_history", HistCheio())
    out = asyncio.run(server.metrics_endpoint(tail=10))
    assert out["truncado"] is True


def test_env_seconds_rejeita_inf_nan(monkeypatch):
    for lixo in ("inf", "-inf", "nan", "1e400"):
        monkeypatch.setenv("MUSE_TEST_ENV", lixo)
        assert server._env_seconds("MUSE_TEST_ENV", 7.0) == 7.0, lixo
    monkeypatch.setenv("MUSE_TEST_ENV", "0")
    assert server._env_seconds("MUSE_TEST_ENV", 7.0) == 0.0
    monkeypatch.setenv("MUSE_TEST_ENV", "45.5")
    assert server._env_seconds("MUSE_TEST_ENV", 7.0) == 45.5


# ---------- r-obs2 (fixes da confirmacao do muse) ----------

def test_pool_acquire_cancelado_devolve_slot(monkeypatch):
    # muse M1 (r-obs2): cancelamento no meio do connect (wait_for do
    # probe) NAO vaza o slot — except BaseException devolve sempre
    class ClienteCancelado:
        def __init__(self, *a, **k):
            pass

        async def connect(self):
            await asyncio.sleep(0.05)
            raise asyncio.CancelledError()

        async def close(self):
            pass

    monkeypatch.setattr(server, "MuseClient", ClienteCancelado)
    pool = server.ConnPool("nao-existe.txt")
    pool.nodes = ["n0", "n1"]
    pool._free_slots = [0, 1]

    async def go():
        with pytest.raises(asyncio.CancelledError):
            async with pool.acquire("__fixed__"):
                pass

    asyncio.run(go())
    assert 0 in pool._free_slots, "slot vazado no cancelamento"
    assert not pool.entries


def test_metrics_turn_ttft_com_offset_do_segmento(monkeypatch):
    # muse M3 (r-obs2): 1o segmento so tool-call (ttft None, 40s),
    # 2o responde com ttft=800ms relativo a si — ttft do turno =
    # offset (40000) + 800 = 40800, nao 800
    regs = []

    class HistFake:
        def append(self, rec):
            regs.append(rec)
            return True

    monkeypatch.setitem(server.state, "metrics_history", HistFake())
    tid = "aabbccdd11223344"
    t0 = time.time() - 50
    rec_tool = {"turn_id": tid, "ttft_ms": None, "chunks": 0,
                "chars": 0, "phase": "tools", "started": t0}
    rec_final = {"turn_id": tid, "ttft_ms": 800, "chunks": 5,
                 "chars": 200, "phase": "streaming", "started": t0 + 40}
    server.LIVE_TURNS.appendleft(rec_final)   # mais recente primeiro
    server.LIVE_TURNS.appendleft(rec_tool)
    try:
        server._metrics_turn(tid, time.monotonic() - 50, True,
                             "openai", "sid-bbbb", None)
    finally:
        server.LIVE_TURNS.remove(rec_final)
        server.LIVE_TURNS.remove(rec_tool)
    r = regs[0]
    assert r["ttft_ms"] == 40800


def test_history_precarrega_do_disco(tmp_path):
    # muse M2 (r-obs2): sem pre-carga, o 1o append apos restart
    # sombreava todo o historico em disco
    f = tmp_path / "m.jsonl"
    with f.open("w", encoding="utf-8") as fh:
        for i in range(3):
            fh.write(json.dumps({"ev": "turn", "i": i}) + "\n")
    hist = metrics.MetricsHistory(f)
    assert [r["i"] for r in hist.tail(10)] == [0, 1, 2]
    # append depois NAO perde o que veio do disco
    hist.append({"ev": "turn", "i": 3})
    assert [r["i"] for r in hist.tail(10)] == [0, 1, 2, 3]


def test_tail_zero_e_negativo_vazios(tmp_path):
    # muse B1 (r-obs2): [-0:] devolvia a lista INTEIRA
    hist = metrics.MetricsHistory(tmp_path / "m.jsonl")
    hist.append({"ev": "turn", "i": 1})
    assert hist.tail(0) == []
    assert hist.tail(-1) == []
    assert hist._tail_disk(0) == []


def test_watchdog_timeout_negativo_nao_falha_todo_probe(monkeypatch):
    # muse B2 (r-obs2): MUSE_WATCHDOG_TIMEOUT_S negativo/inf nao passa —
    # negativo antes = TimeoutError instantanea em TODO probe (alerta
    # falso permanente)
    async def probe_ok():
        await asyncio.sleep(0.05)
        return True

    async def go():
        tarefa = asyncio.create_task(metrics.watchdog_loop(
            probe_ok, None, None, interval=0.01, max_fails=3))
        await asyncio.sleep(0.25)
        tarefa.cancel()
        try:
            await tarefa
        except asyncio.CancelledError:
            pass

    monkeypatch.setenv("MUSE_WATCHDOG_TIMEOUT_S", "-5")
    asyncio.run(go())
    assert metrics.WATCHDOG["probes"] >= 2
    assert metrics.WATCHDOG["falhas_consecutivas"] == 0

    metrics.WATCHDOG.update({"probes": 0, "falhas_consecutivas": 0})
    monkeypatch.setenv("MUSE_WATCHDOG_TIMEOUT_S", "inf")
    asyncio.run(go())
    assert metrics.WATCHDOG["probes"] >= 2
    assert metrics.WATCHDOG["falhas_consecutivas"] == 0


# ---------- P09: tempos por fase e sanitizacao de excecao ----------

def test_note_phase_timing_media_e_max():
    zerado = {"samples": 0, "pool_wait_ms": 0.0, "backend_ms": 0.0,
              "pool_wait_ms_max": 0.0, "backend_ms_max": 0.0,
              "pool_wait_ms_ultimo": None, "backend_ms_ultimo": None}
    saved = dict(metrics.TIMING)
    try:
        metrics.TIMING.clear()
        metrics.TIMING.update(zerado)
        metrics.note_phase_timing(pool_wait_ms=10.0, backend_ms=100.0)
        metrics.note_phase_timing(pool_wait_ms=30.0, backend_ms=200.0)
        s = metrics.timing_summary()
        assert s["samples"] == 2
        assert s["pool_wait_ms_media"] == 20.0
        assert s["backend_ms_media"] == 150.0
        assert s["pool_wait_ms_max"] == 30.0
        assert s["backend_ms_max"] == 200.0
        assert s["pool_wait_ms_ultimo"] == 30.0
        # media sem amostra = None (nao finge numero)
        metrics.TIMING.clear()
        metrics.TIMING.update(zerado)
        s = metrics.timing_summary()
        assert s["pool_wait_ms_media"] is None
        assert s["backend_ms_media"] is None
    finally:
        metrics.TIMING.clear()
        metrics.TIMING.update(saved)


def test_sanitize_exc_redige_rodada_longa_e_preserva_curto():
    segredo = "datr=" + "A" * 60
    msg = metrics.sanitize_exc(f"falha com {segredo} e vm123456")
    assert "A" * 60 not in msg
    assert "[redacted]" in msg
    assert "vm123456" in msg
    assert metrics.sanitize_exc("pool ocupado (6/6)") == "pool ocupado (6/6)"
    assert metrics.sanitize_exc(None) == ""


def test_healthz_erro_sanitizado_e_timing_presente(monkeypatch):
    saved = dict(metrics.TIMING)

    class PoolSegredo:
        def stats(self):
            return {}

        def acquire(self, key):
            raise RuntimeError("vazou " + "B" * 60)

    monkeypatch.setitem(server.state, "pool", PoolSegredo())
    try:
        out = asyncio.run(server.healthz())
        assert ("B" * 60) not in out["error"]
        assert "[redacted]" in out["error"]
        assert "timing" in out
        # P12: contadores de aceitacao de anexo expostos por fase
        assert out["anexos"]["aceitos"] >= 0
        assert out["anexos"]["rejeitados"] >= 0
    finally:
        metrics.TIMING.clear()
        metrics.TIMING.update(saved)


def test_healthz_identity_nao_200_e_unavailable(monkeypatch):
    saved = dict(metrics.TIMING)

    class Cliente503:
        _vm_id = "vm-x"
        ws = None

        async def request(self, method, path, timeout=15):
            return 503, {}

    class Entrada:
        client = Cliente503()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class Pool503:
        def stats(self):
            return {}

        def acquire(self, key):
            return Entrada()

    monkeypatch.setitem(server.state, "pool", Pool503())
    try:
        out = asyncio.run(server.healthz())
        assert out["ok"] is False
        assert out["status"] == "unavailable"
        assert out["error"] == "identity HTTP 503"
    finally:
        metrics.TIMING.clear()
        metrics.TIMING.update(saved)
