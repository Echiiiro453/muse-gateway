# -*- coding: utf-8 -*-
"""Estabilidade de sessoes/pool e expiracao (permanente).

Complementa test_sessao_longa_ensaio, test_pool_prewarm, test_keepalive
e test_invoke_purge: concorrencia real sobre ConnPool com configuracao
explicita, barreiras/eventos, prazos via wait_for e limites de TTL
cruzados com relogio virtual (sem sleep de parede; sleep(0) so cede o
loop). Sem rede: MuseClient substituido por FakeClient.
"""
from __future__ import annotations
import asyncio, sys, time as _real_time, types
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402
from server import (ConnPool, PoolBusyError, PoolEntry,  # noqa: E402
    SESSION_RESUME_TTL_S, _RESULT_UNKNOWN, _expire_stale_conv,
    _purge_expired_invokes, _resolver_instancia_auto_final)

class FakeClient:
    instances = []
    _sid_n = 0
    fail_connects = 0
    connect_gate = None
    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.shared = shared; self.dedicated = False
        self.closed = False; self._closed = False
        self.connect_calls = 0; self.open_calls = 0; self.open_gate = None
        self.forget_calls = []; self.invoke_results = []
        self._subscribed = set(); self._stream_to_session = {}
        self.ws = types.SimpleNamespace(state=types.SimpleNamespace(name="OPEN"))
        FakeClient.instances.append(self)
    @classmethod
    def reset(cls):
        cls.instances = []; cls._sid_n = 0
        cls.fail_connects = 0; cls.connect_gate = None
    async def connect(self):
        self.connect_calls += 1
        if FakeClient.fail_connects > 0:
            FakeClient.fail_connects -= 1
            raise RuntimeError("connect falhou (fake)")
        if FakeClient.connect_gate is not None:
            await FakeClient.connect_gate.wait()
    async def open_session(self):
        self.open_calls += 1
        if self.open_gate is not None:
            await self.open_gate.wait()
        FakeClient._sid_n += 1; sid = f"sid-{FakeClient._sid_n}"
        self._subscribed.add(sid)
        self._stream_to_session[10 + FakeClient._sid_n] = sid
        return sid
    def forget_session(self, sid):
        self.forget_calls.append(sid); self._subscribed.discard(sid)
        for k in [k for k, v in self._stream_to_session.items() if v == sid]:
            self._stream_to_session.pop(k, None)
    async def invoke_result(self, inv_id, payload):
        self.invoke_results.append((inv_id, payload))
    async def close(self):
        self.closed = True; self._closed = True; self.ws.state.name = "CLOSED"

class VirtualClock:
    def __init__(self): self.wall = 1_700_000_000.0; self.mono = 50_000.0
    def time(self): return self.wall
    def monotonic(self): return self.mono
    def strftime(self, fmt):
        return _real_time.strftime(fmt, _real_time.gmtime(self.wall))
    def fromtimestamp(self, ts, tz=None):
        return _real_time.fromtimestamp(ts, tz)
    def advance(self, seconds): self.wall += seconds; self.mono += seconds

def isolate_state(monkeypatch, tmp_path, *, virtual=True):
    FakeClient.reset()
    monkeypatch.setattr(server, "MuseClient", FakeClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    for k in ("sessions", "evidencias", "pending_invokes", "conv_locks"):
        monkeypatch.setitem(server.state, k, {})
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setenv("MUSE_IDLE_CLOSE", "900")
    monkeypatch.setenv("MUSE_INVOKE_TTL", "110")
    monkeypatch.setenv("MUSE_INVOKE_TTL_FULL", "360")
    clock = VirtualClock()
    if virtual: monkeypatch.setattr(server, "time", clock)
    return clock

def make_pool(monkeypatch, tmp_path, *, max_conns, prewarm_n="1",
              saturated_wait_s=10.0, virtual=True):
    clock = isolate_state(monkeypatch, tmp_path, virtual=virtual)
    monkeypatch.setenv("MUSE_PREWARM_N", prewarm_n)
    pool = ConnPool("dummy-cookies.txt", max_conns=max_conns)
    pool.SATURATED_WAIT_S = saturated_wait_s
    assert pool.nodes == [f"node-{i}" for i in range(max_conns)]
    assert pool._free_slots == list(range(max_conns))
    return pool, clock

async def _ceder(vezes=10):
    for _ in range(vezes): await asyncio.sleep(0)

async def _drenar_background():
    atual = asyncio.current_task()
    pend = [t for t in asyncio.all_tasks() if t is not atual]
    if pend:
        await asyncio.wait_for(asyncio.gather(*pend, return_exceptions=True), 5)

def _holder(pool, key, entered, release, results, **kw):
    async def run():
        async with pool.acquire(key, **kw) as entry:
            results[key] = entry; entered.set(); await release.wait()
            return entry
    return run()

async def _start_holders(pool, keys, release, results):
    tasks = []
    for key in keys:
        entered = asyncio.Event()
        tasks.append(asyncio.create_task(
            _holder(pool, key, entered, release, results)))
        await asyncio.wait_for(entered.wait(), 5)
    return tasks

# ---------- 1/3/6 em paralelo, saturacao, prazos ----------
@pytest.mark.parametrize("n", [1, 3, 6])
def test_paralelo_1_3_6_conversas_isoladas(monkeypatch, tmp_path, n):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=n, prewarm_n="1")
    async def go():
        barrier = asyncio.Barrier(n + 1); results = {}
        async def worker(i):
            async with pool.acquire(f"conv:c{i}") as entry:
                entry.pending_invoke_ids.add(f"inv-{i}")
                results[f"conv:c{i}"] = entry
                await asyncio.wait_for(barrier.wait(), 5)
                await asyncio.wait_for(barrier.wait(), 5)
        tasks = [asyncio.create_task(worker(i)) for i in range(n)]
        await asyncio.wait_for(barrier.wait(), 5)  # todos dentro
        entries = [results[f"conv:c{i}"] for i in range(n)]
        assert len({id(e) for e in entries}) == n
        assert len({id(e.client) for e in entries}) == n
        assert {e.slot for e in entries} == set(range(n))
        assert {e.node_id for e in entries} == {f"node-{i}" for i in range(n)}
        assert all(e.in_flight == 1 and e.client.dedicated for e in entries)
        for i, e in enumerate(entries):
            assert e.pending_invoke_ids == {f"inv-{i}"}
        assert pool.stats() == {"entries": n, "max_conns": n, "in_flight": n,
                                "pending_invokes": n, "standby": 0}
        assert pool._free_slots == []
        await asyncio.wait_for(barrier.wait(), 5)  # libera todos
        await asyncio.wait_for(asyncio.gather(*tasks), 5)
        assert all(e.in_flight == 0 for e in entries)
        assert set(pool.entries) == {f"conv:c{i}" for i in range(n)}
        assert pool._free_slots == []  # slot so volta em drop/idle/evict/close
        for e in entries: e.pending_invoke_ids.clear()
        await pool.close_all()
        assert pool.entries == {} and sorted(pool._free_slots) == list(range(n))
        assert all(e.client.closed for e in entries)
    asyncio.run(go())

def test_saturacao_fail_fast_e_eviction_apos_liberar(monkeypatch, tmp_path):
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=3,
                            saturated_wait_s=10.0)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(
            pool, ["conv:c0", "conv:c1", "conv:c2"], release, results)
        clock.advance(11.0)  # bloqueadores alem do horizonte (virtual)
        with pytest.raises(PoolBusyError, match=r"pool ocupado \(3/3") as ei:
            async with pool.acquire("conv:extra"): pass
        assert ei.value.status == 429
        assert "conv:extra" not in pool.entries
        assert len(FakeClient.instances) == 3
        assert all(e.in_flight == 1 for e in results.values())
        release.set(); await asyncio.wait_for(asyncio.gather(*holders), 5)
        async with pool.acquire("conv:extra") as extra:  # eviction LRU
            assert extra.slot == results["conv:c0"].slot
            assert results["conv:c0"].client.closed is True
            assert pool.entries["conv:c1"] is results["conv:c1"]
            assert pool.entries["conv:c2"] is results["conv:c2"]
        await pool.close_all()
    asyncio.run(go())

def test_saturacao_waiter_entra_quando_holder_libera(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2,
                        saturated_wait_s=30.0)
    async def go():
        results, releases, holders = {}, {}, []
        for i in range(2):
            entered, releases[i] = asyncio.Event(), asyncio.Event()
            holders.append(asyncio.create_task(_holder(
                pool, f"conv:c{i}", entered, releases[i], results)))
            await asyncio.wait_for(entered.wait(), 5)
        w_in, w_rel = asyncio.Event(), asyncio.Event()
        waiter = asyncio.create_task(_holder(
            pool, "conv:espera", w_in, w_rel, results))
        await _ceder()
        assert not waiter.done() and not w_in.is_set()
        releases[0].set()  # libera um: waiter evicta a entry idle dele
        await asyncio.wait_for(w_in.wait(), 5)
        assert results["conv:espera"].slot == results["conv:c0"].slot
        assert results["conv:c0"].client.closed is True
        assert pool.entries["conv:c1"].in_flight == 1
        assert results["conv:c1"].client.closed is False
        w_rel.set(); releases[1].set()
        await asyncio.wait_for(asyncio.gather(waiter, *holders), 5)
        await pool.close_all()
    asyncio.run(go())

def test_saturacao_dois_waiters_um_slot_so_um_entra(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2,
                        saturated_wait_s=30.0)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(pool, ["conv:c0", "conv:c1"],
                                       release, results)
        entrou, w_rel = asyncio.Event(), asyncio.Event()
        waiters = [asyncio.create_task(_holder(
            pool, f"conv:w{i}", entrou, w_rel, results)) for i in range(2)]
        await _ceder(); assert not any(t.done() for t in waiters)
        await pool._drop(results["conv:c0"])  # libera exatamente 1 slot
        await asyncio.wait_for(entrou.wait(), 5); await _ceder()
        dentro = [k for k in results if k.startswith("conv:w")]
        assert len(dentro) == 1 and not any(t.done() for t in waiters)
        assert results[dentro[0]].slot == 0
        assert set(pool.entries) == {"conv:c1", dentro[0]}
        fora = waiters[0] if dentro[0] == "conv:w1" else waiters[1]
        fora.cancel()
        with pytest.raises(asyncio.CancelledError): await fora
        assert set(pool.entries) == {"conv:c1", dentro[0]}
        w_rel.set(); release.set()
        await asyncio.wait_for(asyncio.gather(
            *holders, *[t for t in waiters if t is not fora]), 5)
        await pool.close_all()
    asyncio.run(go())

def test_saturacao_prazo_esgota_429(monkeypatch, tmp_path):
    # prazo do waiter e do loop (wait_for interno), relogio real
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2,
                        saturated_wait_s=0.05, virtual=False)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(pool, ["conv:c0", "conv:c1"],
                                       release, results)
        t0 = _real_time.monotonic()
        with pytest.raises(PoolBusyError, match=r"pool ocupado \(2/2"):
            async with pool.acquire("conv:extra"): pass
        assert 0.04 <= _real_time.monotonic() - t0 < 1.5
        assert "conv:extra" not in pool.entries
        release.set(); await asyncio.wait_for(asyncio.gather(*holders), 5)
        await pool.close_all()
    asyncio.run(go())

# ---------- 2 requisicoes na mesma conversa ----------
def test_duas_requisicoes_mesma_conversa_mesma_entry(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=1)  # saturado p/ outra
    async def go():
        results, releases, tasks = {}, {}, []
        for i in range(2):
            entered, releases[i] = asyncio.Event(), asyncio.Event()
            tasks.append(asyncio.create_task(_holder(
                pool, "conv:mesma", entered, releases[i], results)))
            await asyncio.wait_for(entered.wait(), 5)
        entry = results["conv:mesma"]
        assert entry.in_flight == 2 and len(FakeClient.instances) == 1
        assert pool.stats() == {"entries": 1, "max_conns": 1, "in_flight": 2,
                                "pending_invokes": 0, "standby": 0}
        releases[0].set(); await asyncio.wait_for(tasks[0], 5)
        assert entry.in_flight == 1 and pool.entries["conv:mesma"] is entry
        releases[1].set(); await asyncio.wait_for(tasks[1], 5)
        assert entry.in_flight == 0 and entry.client.closed is False
        await pool.close_all()
    asyncio.run(go())

def test_duas_requisicoes_mesma_conversa_abrem_uma_sessao(monkeypatch, tmp_path):
    isolate_state(monkeypatch, tmp_path)
    async def go():
        sm = server.state["sessions"]
        cli_a, cli_b = FakeClient("d"), FakeClient("d")
        cli_a.open_gate = asyncio.Event()  # abertura de A fica em voo
        a1 = asyncio.create_task(_resolver_instancia_auto_final(cli_a, sm, "A"))
        a2 = asyncio.create_task(_resolver_instancia_auto_final(cli_a, sm, "A"))
        b = asyncio.create_task(_resolver_instancia_auto_final(cli_b, sm, "B"))
        # B (outra conversa) nao espera o lock de A
        sid_b, inst_b = await asyncio.wait_for(b, 5)
        await _ceder()
        assert cli_a.open_calls == 1 and cli_b.open_calls == 1
        assert not a1.done() and not a2.done() and set(sm) == {"B"}
        cli_a.open_gate.set()
        (sid_a1, inst_a1), (sid_a2, inst_a2) = await asyncio.wait_for(
            asyncio.gather(a1, a2), 5)
        assert sid_a1 == sid_a2 and inst_a1 == inst_a2  # uma sessao so
        assert sid_a1 != sid_b and inst_a1 != inst_b
        assert cli_a.open_calls == 1 and set(sm) == {"A", "B"}
        assert (tmp_path / "sessions.json").exists()
    asyncio.run(go())

# ---------- TTL virtual: sessao/ledger e standby ----------
def test_ttl_sessao_limites_exatos(monkeypatch, tmp_path):
    clock = isolate_state(monkeypatch, tmp_path)
    ttl = SESSION_RESUME_TTL_S
    for age, expira in [(ttl - 1, False), (ttl, False), (ttl + 1, True)]:
        sm = {"alvo": {"sid": "sid-alvo", "last_used": clock.wall - age},
              "outra": {"sid": "sid-outra", "last_used": clock.wall}}
        server.state["evidencias"] = {
            "alvo": {"sid": "sid-alvo", "inst": "i1", "itens": ["ev"],
                     "ultimo_ts": clock.mono - age},
            "outra": {"sid": "sid-outra", "inst": "i2", "itens": ["ev"],
                      "ultimo_ts": clock.mono}}
        _expire_stale_conv(sm, "alvo")
        assert ("alvo" not in sm) is expira, age
        assert ("alvo" not in server.state["evidencias"]) is expira, age
        assert sm["outra"]["sid"] == "sid-outra"  # isolamento
        assert "outra" in server.state["evidencias"]

def test_ttl_ledger_nao_ligado_limites_e_invalido(monkeypatch, tmp_path):
    clock = isolate_state(monkeypatch, tmp_path)
    ttl = SESSION_RESUME_TTL_S
    for age, expira in [(ttl - 1, False), (ttl, False), (ttl + 1, True)]:
        server.state["evidencias"] = {"c": {
            "sid": None, "itens": ["ev"], "ultimo_ts": clock.mono - age}}
        _expire_stale_conv({}, "c")
        assert ("c" not in server.state["evidencias"]) is expira, age
    for ultimo in (None, "ontem"):
        server.state["evidencias"] = {"c": {
            "sid": None, "itens": ["ev"], "ultimo_ts": ultimo}}
        _expire_stale_conv({}, "c")
        assert "c" not in server.state["evidencias"]  # sem prova de frescor

def test_ttl_standby_limites_exatos_e_ws_morto(monkeypatch, tmp_path):
    ttl = ConnPool.STANDBY_SID_TTL_S
    for age, herda in [(ttl - 1, True), (ttl, False), (ttl + 1, False)]:
        pool, clock = make_pool(monkeypatch, tmp_path, max_conns=2,
                                prewarm_n="1")
        monkeypatch.setenv("MUSE_PREWARM", "1")
        async def go(age=age, herda=herda, pool=pool, clock=clock):
            await pool.prewarm()
            st = pool.entries["__standby:0__"]
            sid = st.standby_sid
            st.standby_sid_at = clock.mono - age
            monkeypatch.setenv("MUSE_PREWARM", "0")  # sem refill background
            async with pool.acquire("conv:alvo") as entry:
                assert entry is st and entry.client.dedicated is True
                assert entry.standby_sid is None
                if herda:
                    assert server.state["sessions"]["alvo"]["sid"] == sid
                    assert sid in entry.client._subscribed
                else:
                    assert "alvo" not in server.state["sessions"]
                    assert entry.client.forget_calls == [sid]
                    assert sid not in entry.client._subscribed
            await _drenar_background(); await pool.close_all()
        asyncio.run(go())
    pool, _clock = make_pool(monkeypatch, tmp_path, max_conns=2, prewarm_n="1")
    monkeypatch.setenv("MUSE_PREWARM", "1")
    async def go_ws():
        await pool.prewarm()
        st = pool.entries["__standby:0__"]; sid = st.standby_sid
        st.client.ws.state.name = "CLOSED"  # fresca, mas ws morto
        monkeypatch.setenv("MUSE_PREWARM", "0")
        async with pool.acquire("conv:alvo") as entry:
            assert "alvo" not in server.state["sessions"]
            assert entry.client.forget_calls == [sid]
        await _drenar_background(); await pool.close_all()
    asyncio.run(go_ws())

# ---------- TTL virtual: idle close e purga de invokes ----------
def test_ttl_idle_close_limites_protecoes_e_higiene(monkeypatch, tmp_path):
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=6)
    async def go():
        entries = {}
        for key in ("__standby:0__", "conv:a", "conv:b", "conv:c", "conv:d"):
            async with pool.acquire(key) as e: entries[key] = e
        ttl = 900.0  # MUSE_IDLE_CLOSE explicito em isolate_state
        entries["conv:a"].last_used = clock.mono - ttl - 1      # expira
        entries["conv:b"].last_used = clock.mono - ttl - 1
        entries["conv:b"].in_flight = 1                         # protegido
        entries["conv:c"].last_used = clock.mono - ttl - 1
        entries["conv:c"].pending_invoke_ids.add("inv-c")       # protegido
        entries["conv:d"].last_used = clock.mono - ttl          # no limite
        entries["__standby:0__"].last_used = clock.mono - 10_000  # standby
        server.state["sessions"] = {
            "morta": {"sid": "s1", "last_used": clock.wall - SESSION_RESUME_TTL_S - 1},
            "fresca": {"sid": "s2", "last_used": clock.wall}}
        lock_vivo = asyncio.Lock(); await lock_vivo.acquire()
        server.state["conv_locks"] = {"orfao": asyncio.Lock(),
                                      "d": asyncio.Lock(), "vivo": lock_vivo}
        pool._init_locks["conv:sumiu"] = asyncio.Lock()
        await pool._close_idle()
        assert "conv:a" not in pool.entries
        assert entries["conv:a"].client.closed is True
        assert entries["conv:a"].slot in pool._free_slots
        for key in ("__standby:0__", "conv:b", "conv:c", "conv:d"):
            assert pool.entries[key] is entries[key]
            assert entries[key].client.closed is False
        assert set(server.state["sessions"]) == {"fresca"}
        assert set(server.state["conv_locks"]) == {"d", "vivo"}
        assert "conv:sumiu" not in pool._init_locks
        # higiene de locks roda antes do idle-close no mesmo sweep:
        # o lock de conv:a so sai no sweep seguinte
        clock.advance(1.0)  # d cruza o limite; protecoes seguem
        await pool._close_idle()
        assert "conv:a" not in pool._init_locks
        assert "conv:d" not in pool.entries
        assert entries["conv:d"].client.closed is True
        assert "conv:b" in pool.entries and "conv:c" in pool.entries
        entries["conv:b"].in_flight = 0
        entries["conv:c"].pending_invoke_ids.clear()
        await pool._close_idle()  # liberados, agora expiram
        assert set(pool.entries) == {"__standby:0__"}
        lock_vivo.release(); await pool.close_all()
        assert sorted(pool._free_slots) == list(range(6))
    asyncio.run(go())

def test_ttl_invoke_purga_limites_exatos(monkeypatch, tmp_path):
    clock = isolate_state(monkeypatch, tmp_path)  # TTLs 110/360 por env
    async def go():
        def rec(inv, age, notified=False):
            e = PoolEntry(f"conv:{inv}", FakeClient("d"), "node-0", 0)
            e.pending_invoke_ids.add(inv)
            r = {"invoke_id": inv, "created_at": clock.wall - age, "entry": e}
            if notified: r["notified"] = True
            return r
        pending = {"fresco": rec("fresco", 109), "fase1": rec("fase1", 110),
                   "tardio": rec("tardio", 359, notified=True),
                   "fase2": rec("fase2", 360, notified=True)}
        _purge_expired_invokes(pending); await _drenar_background()
        assert "notified" not in pending["fresco"]
        assert pending["fresco"]["entry"].pending_invoke_ids == {"fresco"}
        assert pending["fase1"]["notified"] is True  # ==110: fase 1, mantido
        assert pending["fase1"]["entry"].pending_invoke_ids == set()
        assert pending["fase1"]["entry"].client.invoke_results == [
            ("fase1", {"error": _RESULT_UNKNOWN})]
        assert "tardio" in pending and "fase2" not in pending  # ==360: fora
        clock.advance(1.0)  # fresco->110, fase1->111, tardio->360
        _purge_expired_invokes(pending); await _drenar_background()
        assert pending["fresco"]["notified"] is True
        assert len(pending["fase1"]["entry"].client.invoke_results) == 1
        assert "tardio" not in pending and "fase1" in pending
    asyncio.run(go())

# ---------- eviction LRU, protecoes e sticky ----------
def test_eviction_lru_respeita_pending_inflight_e_saturacao(monkeypatch, tmp_path):
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=3,
                            saturated_wait_s=10.0)
    async def go():
        entries = {}
        for key in ("conv:a", "conv:b", "conv:c"):
            async with pool.acquire(key) as e: entries[key] = e
        entries["conv:a"].last_used = clock.mono - 300
        entries["conv:a"].pending_invoke_ids.add("inv-a")  # mais velha, protegida
        entries["conv:b"].last_used = clock.mono - 200
        entries["conv:b"].in_flight = 1                    # protegida
        entries["conv:c"].last_used = clock.mono - 100      # unica evictavel
        async with pool.acquire("conv:d") as d:
            entries["conv:d"] = d
            assert d.slot == entries["conv:c"].slot
            assert entries["conv:c"].client.closed is True
            assert pool.entries["conv:a"] is entries["conv:a"]
            assert pool.entries["conv:b"] is entries["conv:b"]
        entries["conv:d"].last_used = clock.mono - 50
        async with pool.acquire("conv:e") as e:
            entries["conv:e"] = e
            assert e.slot == entries["conv:d"].slot
        entries["conv:e"].pending_invoke_ids.add("inv-e")
        clock.advance(11.0)  # todos protegidos e velhos: saturacao total
        with pytest.raises(PoolBusyError, match=r"pool ocupado \(3/3"):
            async with pool.acquire("conv:f"): pass
        assert len(FakeClient.instances) == 5  # f nem nasceu
        entries["conv:a"].pending_invoke_ids.clear()
        entries["conv:e"].pending_invoke_ids.clear()
        entries["conv:b"].in_flight = 0
        async with pool.acquire("conv:f") as f:  # LRU livre: a
            assert f.slot == entries["conv:a"].slot
            assert entries["conv:a"].client.closed is True
            assert pool.entries["conv:b"] is entries["conv:b"]
            assert pool.entries["conv:e"] is entries["conv:e"]
        await pool.close_all()
    asyncio.run(go())

def test_control_sticky_sem_slot_nunca_evictado(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=1)
    async def go():
        async with pool.acquire("__control__") as control:
            assert control.slot is None and control.sticky is True
        async with pool.acquire("conv:a") as a: slot_a = a.slot
        async with pool.acquire("conv:b") as b:
            assert b.slot == slot_a  # evictou a, nao o control
            assert set(pool.entries) == {"__control__", "conv:b"}
            assert control.client.closed is False
        await pool.close_all(); assert pool._free_slots == [0]
    asyncio.run(go())

# ---------- liberacao, cancelamento e falha de connect ----------
def test_drop_libera_slot_sem_tocar_outra_conversa(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        async with pool.acquire('conv:a') as a: pass
        async with pool.acquire('conv:b') as b: pass
        server.state['sessions'] = {'a': {'sid': 'sid-a', 'last_used': 0},
                                    'b': {'sid': 'sid-b', 'last_used': 0}}
        await pool._drop(a)
        assert a.client.closed is True and 'conv:a' not in pool.entries
        assert pool._free_slots == [a.slot]
        assert pool.entries['conv:b'] is b and b.client.closed is False
        async with pool.acquire('conv:c') as c:
            assert c.slot == a.slot and c is not a
            assert pool.entries['conv:b'] is b
        await pool.close_all()
        assert sorted(pool._free_slots) == [0, 1]
    asyncio.run(go())

def test_excecao_no_acquire_libera_inflight_e_isola(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        async with pool.acquire('conv:b') as b: pass
        with pytest.raises(RuntimeError, match='boom'):
            async with pool.acquire('conv:a') as a:
                raise RuntimeError('boom')
        assert a.in_flight == 0 and a.client.closed is False
        assert pool.entries['conv:a'] is a and pool.entries['conv:b'] is b
        async with pool.acquire('conv:a') as a2:
            assert a2 is a and a2.in_flight == 1
        await pool.close_all()
    asyncio.run(go())

def test_cancelamento_waiter_e_holder_nao_vaza(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2,
                        saturated_wait_s=30.0)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(pool, ['conv:c0', 'conv:c1'],
                                       release, results)
        w_in, w_rel = asyncio.Event(), asyncio.Event()
        waiter = asyncio.create_task(_holder(pool, 'conv:espera',
                                             w_in, w_rel, results))
        await _ceder(); waiter.cancel()
        with pytest.raises(asyncio.CancelledError): await waiter
        assert 'conv:espera' not in pool.entries
        assert all(e.in_flight == 1 for e in results.values())
        holders[0].cancel()  # cancela holder dentro do acquire
        with pytest.raises(asyncio.CancelledError): await holders[0]
        assert results['conv:c0'].in_flight == 0
        assert pool.entries['conv:c0'] is results['conv:c0']
        assert results['conv:c1'].in_flight == 1
        async with pool.acquire('conv:nova') as nova:  # evicta c0 idle
            assert nova.slot == results['conv:c0'].slot
        release.set(); await asyncio.wait_for(holders[1], 5)
        await pool.close_all()
    asyncio.run(go())

def test_cancelamento_e_falha_no_connect_devolvem_slot(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=1)
    async def go():
        FakeClient.connect_gate = asyncio.Event()  # connect fica em voo
        task = asyncio.create_task(pool._get('conv:a', True))
        await _ceder()
        assert len(FakeClient.instances) == 1
        assert FakeClient.instances[0].connect_calls == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert pool.entries == {} and pool._free_slots == [0]
        assert FakeClient.instances[0].closed is True
        FakeClient.connect_gate = None; FakeClient.fail_connects = 1
        with pytest.raises(RuntimeError, match='connect falhou'):
            async with pool.acquire('conv:a'): pass
        assert pool.entries == {} and pool._free_slots == [0]
        assert FakeClient.instances[1].closed is True
        async with pool.acquire('conv:a') as a:  # retry usa o mesmo slot
            assert a.slot == 0 and a.client.connect_calls == 1
        # falha apos eviction tambem nao vaza o slot da vitima
        FakeClient.fail_connects = 1
        with pytest.raises(RuntimeError, match='connect falhou'):
            async with pool.acquire('conv:b'): pass
        assert a.client.closed is True and pool.entries == {}
        assert pool._free_slots == [0]
        async with pool.acquire('conv:b') as b: assert b.slot == 0
        await pool.close_all()
    asyncio.run(go())

def test_close_all_acorda_waiter_e_restaura_slots(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2,
                        saturated_wait_s=30.0)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(pool, ['conv:c0', 'conv:c1'],
                                       release, results)
        w_in, w_rel = asyncio.Event(), asyncio.Event()
        waiter = asyncio.create_task(_holder(pool, 'conv:espera',
                                             w_in, w_rel, results))
        await _ceder(); assert not waiter.done()
        await pool.close_all()
        assert all(e.client.closed for e in list(results.values()))
        await asyncio.wait_for(w_in.wait(), 5)  # waiter entra no pool limpo
        assert set(pool.entries) == {'conv:espera'}
        assert results['conv:espera'].slot in (0, 1)
        w_rel.set(); release.set()
        await asyncio.wait_for(asyncio.gather(waiter, *holders), 5)
        assert all(e.in_flight == 0 for e in results.values())
        await pool.close_all()
        assert pool.entries == {} and sorted(pool._free_slots) == [0, 1]
    asyncio.run(go())

# ---------- prewarm com configuracao explicita ----------
def test_prewarm_explicito_limite_fifo_e_desligado(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=4, prewarm_n='2')
    monkeypatch.setenv('MUSE_PREWARM', '1')
    async def go():
        await pool.prewarm()
        assert pool.stats() == {'entries': 2, 'max_conns': 4, 'in_flight': 0,
                                'pending_invokes': 0, 'standby': 2}
        s0, s1 = pool.entries['__standby:0__'], pool.entries['__standby:1__']
        assert list(pool._standby_fifo) == ['__standby:0__', '__standby:1__']
        assert s0.slot != s1.slot and s0.standby_sid != s1.standby_sid
        assert not s0.client.dedicated and not s1.client.dedicated
        sid0, sid1 = s0.standby_sid, s1.standby_sid
        monkeypatch.setenv('MUSE_PREWARM', '0')  # sem refill em background
        async with pool.acquire('conv:a') as a:
            assert a is s0  # FIFO: primeira standby primeiro
            assert server.state['sessions']['a']['sid'] == sid0
        async with pool.acquire('conv:b') as b:
            assert b is s1
            assert server.state['sessions']['b']['sid'] == sid1
        await _drenar_background(); await pool.close_all()
    asyncio.run(go())
    # standby_n maior que o pool: teto e max_conns - 1
    pool2, _ = make_pool(monkeypatch, tmp_path, max_conns=2, prewarm_n='5')
    monkeypatch.setenv('MUSE_PREWARM', '1')
    async def go2():
        await pool2.prewarm()
        assert pool2.stats()['standby'] == 1
        await pool2.close_all()
    asyncio.run(go2())
    pool3, _ = make_pool(monkeypatch, tmp_path, max_conns=3, prewarm_n='2')
    async def go3():  # MUSE_PREWARM=0 (isolate_state): nada nasce
        await pool3.prewarm()
        assert pool3.entries == {} and FakeClient.instances == []
    asyncio.run(go3())

# ---------- bugs descobertos na inspecao (sem xfail) ----------
# Expectativa fundamental: lock com waiter na fila nao pode sair do
# registro na janela entre release() do holder e o waiter acordar;
# se sair, um terceiro cria OUTRO lock para a mesma chave e os dois
# rodam concorrentes (duas sessoes / duas entries para a conversa).
def test_bug_sweeper_nao_remove_conv_lock_com_waiter(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        lock = asyncio.Lock(); server.state['conv_locks'] = {'abc': lock}
        await lock.acquire()
        entered, release = asyncio.Event(), asyncio.Event()
        async def waiter():
            async with lock: entered.set(); await release.wait()
        task = asyncio.create_task(waiter()); await _ceder(3)
        lock.release()  # waiter ainda nao acordou: locked() == False
        try:
            await pool._close_idle()
            assert server.state['conv_locks'].get('abc') is lock, (
                'sweeper removeu conv_lock com waiter na fila: terceiro '
                'criaria outro lock para a mesma conversa')
            await asyncio.wait_for(entered.wait(), 5)
            mesmo = server.state['conv_locks'].setdefault('abc', asyncio.Lock())
            assert mesmo is lock and mesmo.locked()
        finally:
            release.set()
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 5)
            await pool.close_all()
    asyncio.run(go())

def test_bug_sweeper_nao_remove_init_lock_com_waiter(monkeypatch, tmp_path):
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        lock = asyncio.Lock(); pool._init_locks['conv:nova'] = lock
        await lock.acquire()
        entered, release = asyncio.Event(), asyncio.Event()
        async def waiter():
            async with lock: entered.set(); await release.wait()
        task = asyncio.create_task(waiter()); await _ceder(3)
        lock.release()
        try:
            await pool._close_idle()
            assert pool._init_locks.get('conv:nova') is lock, (
                'sweeper removeu _init_lock com waiter na fila: dois _get '
                'concorrentes para a mesma chave')
            await asyncio.wait_for(entered.wait(), 5)
        finally:
            release.set()
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 5)
            await pool.close_all()
    asyncio.run(go())

def test_bug_higiene_nao_apaga_sessao_de_conversa_ativa(monkeypatch, tmp_path):
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        velha = clock.wall - SESSION_RESUME_TTL_S - 1
        server.state['sessions'] = {
            'ativa': {'sid': 'sid-ativa', 'inst': 'i1', 'last_used': velha},
            'morta': {'sid': 'sid-morta', 'last_used': velha}}
        server.state['evidencias'] = {'ativa': {
            'sid': 'sid-ativa', 'inst': 'i1', 'itens': ['ev'],
            'ultimo_ts': clock.mono}}
        async with pool.acquire('conv:ativa') as entry:
            assert entry.in_flight == 1  # turno longo em andamento
            await pool._close_idle()
            assert 'morta' not in server.state['sessions']  # higiene ok
            assert server.state['sessions'].get('ativa', {}).get('sid') == (
                'sid-ativa'), (
                'higiene apagou a sessao de conversa com turno ativo '
                '(in_flight=1); ledger ficou orfao')
            assert 'ativa' in server.state['evidencias']
        await pool.close_all()
    asyncio.run(go())


def test_ttl_request_concorrente_preserva_identidade_ativa(monkeypatch, tmp_path):
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=1)
    monkeypatch.setitem(server.state, "pool", pool)

    async def go():
        sessions = {"ativa": {"sid": "sid-ativa", "last_used":
                              clock.wall - SESSION_RESUME_TTL_S - 1}}
        server.state["evidencias"] = {"ativa": {
            "sid": "sid-ativa", "itens": ["ev"], "ultimo_ts": clock.mono}}
        async with pool.acquire("conv:ativa"):
            _expire_stale_conv(sessions, "ativa")
            assert sessions["ativa"]["sid"] == "sid-ativa"
            assert "ativa" in server.state["evidencias"]
        _expire_stale_conv(sessions, "ativa")
        assert "ativa" not in sessions
        await pool.close_all()

    asyncio.run(go())

# ---------- lacunas: mesmo ID em voo, saturacao mista, relogio ----------
def test_mesma_conversa_concorrente_durante_connect_uma_entry(
        monkeypatch, tmp_path):
    # Os dois requests chegam ANTES de a entry existir (connect em voo):
    # o segundo espera no init lock, nao cria conexao/entry paralela.
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=1)
    async def go():
        FakeClient.connect_gate = asyncio.Event()
        entered = [asyncio.Event(), asyncio.Event()]
        releases = [asyncio.Event(), asyncio.Event()]
        results = {}
        tasks = [asyncio.create_task(_holder(
            pool, 'conv:mesma', entered[i], releases[i], results))
            for i in range(2)]
        await _ceder(20)
        assert len(FakeClient.instances) == 1
        assert FakeClient.instances[0].connect_calls == 1
        assert not any(e.is_set() for e in entered)
        assert pool.entries == {} and pool._free_slots == []
        FakeClient.connect_gate.set()
        for e in entered:
            await asyncio.wait_for(e.wait(), 5)
        entry = results['conv:mesma']
        assert pool.entries['conv:mesma'] is entry
        assert entry.in_flight == 2 and len(FakeClient.instances) == 1
        for r in releases: r.set()
        await asyncio.wait_for(asyncio.gather(*tasks), 5)
        assert entry.in_flight == 0
        await pool.close_all(); assert pool._free_slots == [0]
    asyncio.run(go())

def test_cancelamento_primeiro_mesma_conversa_segundo_recupera(
        monkeypatch, tmp_path):
    # Cancelar quem segura o init lock (connect em voo) nao pode travar
    # nem duplicar o segundo request da mesma conversa: ele refaz o
    # connect no mesmo slot e entra sozinho.
    pool, _ = make_pool(monkeypatch, tmp_path, max_conns=1)
    async def go():
        FakeClient.connect_gate = asyncio.Event()
        entered = [asyncio.Event(), asyncio.Event()]
        releases = [asyncio.Event(), asyncio.Event()]
        results = {}
        tasks = [asyncio.create_task(_holder(
            pool, 'conv:mesma', entered[i], releases[i], results))
            for i in range(2)]
        await _ceder(20)
        assert len(FakeClient.instances) == 1
        tasks[0].cancel()
        with pytest.raises(asyncio.CancelledError): await tasks[0]
        await _ceder(20)
        assert len(FakeClient.instances) == 2
        assert FakeClient.instances[0].closed is True
        assert FakeClient.instances[1].connect_calls == 1
        assert not entered[1].is_set()
        assert pool.entries == {} and pool._free_slots == []
        FakeClient.connect_gate.set()
        await asyncio.wait_for(entered[1].wait(), 5)
        entry = results['conv:mesma']
        assert entry.slot == 0 and entry.in_flight == 1
        assert entry.client is FakeClient.instances[1]
        releases[1].set()
        await asyncio.wait_for(tasks[1], 5)
        await pool.close_all(); assert pool._free_slots == [0]
    asyncio.run(go())

def test_saturacao_blocker_misto_nao_e_fail_fast(monkeypatch, tmp_path):
    # Fail-fast exige TODOS os blockers velhos: um recente pode liberar
    # dentro do horizonte, entao o waiter espera (e entra ao liberar).
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=2,
                            saturated_wait_s=10.0)
    async def go():
        results, releases, holders = {}, {}, []
        for i in range(2):
            entered, releases[i] = asyncio.Event(), asyncio.Event()
            holders.append(asyncio.create_task(_holder(
                pool, f'conv:c{i}', entered, releases[i], results)))
            await asyncio.wait_for(entered.wait(), 5)
        results['conv:c0'].last_used = clock.mono - 1000  # velho
        # c1 fresco: idade 0 < horizonte
        w_in, w_rel = asyncio.Event(), asyncio.Event()
        waiter = asyncio.create_task(_holder(
            pool, 'conv:espera', w_in, w_rel, results))
        await _ceder(20)
        assert not waiter.done() and not w_in.is_set()
        releases[1].set()
        await asyncio.wait_for(w_in.wait(), 5)
        assert results['conv:espera'].slot == results['conv:c1'].slot
        assert results['conv:c1'].client.closed is True
        assert results['conv:c0'].in_flight == 1
        assert results['conv:c0'].client.closed is False
        w_rel.set(); releases[0].set()
        await asyncio.wait_for(asyncio.gather(waiter, *holders), 5)
        await pool.close_all()
    asyncio.run(go())

def test_saturacao_fail_fast_no_limite_exato(monkeypatch, tmp_path):
    # Idade == horizonte ja e fail-fast (>=), sem esperar o prazo.
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=2,
                            saturated_wait_s=10.0)
    async def go():
        release, results = asyncio.Event(), {}
        holders = await _start_holders(
            pool, ['conv:c0', 'conv:c1'], release, results)
        clock.advance(10.0)
        with pytest.raises(PoolBusyError, match=r'pool ocupado \(2/2') as ei:
            async with pool.acquire('conv:extra'): pass
        assert ei.value.status == 429
        assert 'conv:extra' not in pool.entries
        assert len(FakeClient.instances) == 2
        release.set()
        await asyncio.wait_for(asyncio.gather(*holders), 5)
        await pool.close_all()
    asyncio.run(go())

def test_resolver_preserva_sessao_que_aparece_durante_open(
        monkeypatch, tmp_path):
    # Outro request materializa a sessao enquanto este esta em
    # open_session: o sid recem-aberto e descartado, nunca sobrescreve.
    clock = isolate_state(monkeypatch, tmp_path)
    async def go():
        sm = {}
        cli = FakeClient('d')
        cli.open_gate = asyncio.Event()
        task = asyncio.create_task(
            _resolver_instancia_auto_final(cli, sm, 'A'))
        await _ceder(20)
        assert cli.open_calls == 1 and not task.done() and sm == {}
        sm['A'] = {'sid': 'sid-externo', 'inst': 'inst-externo',
                   'last_used': clock.wall - 100}
        cli.open_gate.set()
        sid, inst = await asyncio.wait_for(task, 5)
        assert (sid, inst) == ('sid-externo', 'inst-externo')
        assert sm['A']['sid'] == 'sid-externo'
        assert sm['A']['last_used'] == clock.wall
        assert 'sid-1' not in {v['sid'] for v in sm.values()}
        assert not (tmp_path / 'sessions.json').exists()
    asyncio.run(go())

def test_higiene_teto_500_sessoes_protege_ativa(monkeypatch, tmp_path):
    # Acima de 500 sessoes a higiene corta as mais velhas mesmo frescas,
    # mas nunca a de conversa com turno ativo.
    pool, clock = make_pool(monkeypatch, tmp_path, max_conns=2)
    async def go():
        async with pool.acquire('conv:k000') as entry:
            server.state['sessions'] = {
                f'k{i:03d}': {'sid': f'sid-{i}',
                              'last_used': clock.wall - (502 - i)}
                for i in range(502)}
            await pool._close_idle()
            sm = server.state['sessions']
            assert len(sm) == 500
            assert 'k000' in sm  # mais velha, mas ativa
            assert 'k001' not in sm and 'k002' not in sm
            assert 'k003' in sm and 'k501' in sm
            assert pool.entries['conv:k000'] is entry
        await pool.close_all()
    asyncio.run(go())

def test_expire_relogio_futuro_preserva_e_ledger_nan_expira(
        monkeypatch, tmp_path):
    clock = isolate_state(monkeypatch, tmp_path)
    sm = {'alvo': {'sid': 'sid-alvo', 'last_used': clock.wall + 3600}}
    server.state['evidencias'] = {'alvo': {
        'sid': 'sid-alvo', 'itens': ['ev'], 'ultimo_ts': clock.mono}}
    _expire_stale_conv(sm, 'alvo')  # skew de relogio nao expira
    assert sm['alvo']['sid'] == 'sid-alvo'
    assert 'alvo' in server.state['evidencias']
    server.state['evidencias'] = {'c': {
        'sid': None, 'itens': ['ev'], 'ultimo_ts': float('nan')}}
    _expire_stale_conv({}, 'c')  # NaN nao prova frescor: fail-safe
    assert 'c' not in server.state['evidencias']

# ---------- bugs: timestamp invalido nao pode travar/preservar ----------
def test_bug_expire_last_used_invalido_expira_fail_safe(
        monkeypatch, tmp_path):
    # Mesmo fail-safe do ledger: sem last_used valido nao ha prova de
    # frescor. Hoje 'ontem'/None levantam TypeError no caminho do
    # request e NaN/inf preservam a sessao para sempre.
    isolate_state(monkeypatch, tmp_path)
    for invalido in ('ontem', None, float('nan'), float('inf')):
        sm = {'c': {'sid': 'sid-c', 'last_used': invalido}}
        server.state['evidencias'] = {'c': {
            'sid': 'sid-c', 'itens': ['ev'], 'ultimo_ts': 0}}
        _expire_stale_conv(sm, 'c')
        assert 'c' not in sm, repr(invalido)
        assert 'c' not in server.state['evidencias'], repr(invalido)

def test_bug_ledger_ultimo_ts_infinito_expira(monkeypatch, tmp_path):
    # ultimo_ts=inf: mono - inf = -inf <= TTL preserva para sempre;
    # timestamp monotonico infinito nao e prova de frescor.
    isolate_state(monkeypatch, tmp_path)
    server.state['evidencias'] = {'c': {
        'sid': None, 'itens': ['ev'], 'ultimo_ts': float('inf')}}
    _expire_stale_conv({}, 'c')
    assert 'c' not in server.state['evidencias']
