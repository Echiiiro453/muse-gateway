"""Testes de regressao das otimizacoes de latencia (14/12/2026).

Cobre:
1. ToolCallFilter: resposta comecando com fence ``` passa no 1o chunk
   (antes: hold de ate 160 chars atrasava o TTFT de respostas-codigo).
2. ConnPool.prewarm(): conexao standby criada em background e ADOTADA
   pela primeira conversa conv:* que chega (sem TLS/Noise novo).
3. ConnPool._close_idle(): a standby NAO e vítima do sweeper idle.
4. Cache compartilhado de token: 2a conexao com cache fresco nao
   refaz discover_vm/hatch (guardadas em shared_token do pool).
"""

import asyncio
import os
import sys
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from server import ToolCallFilter, ConnPool, PoolEntry  # noqa: E402


# ---------- stubs ----------


class FakeClient:
    """MuseClient de mentira: connect()/open_session() sao no-op, sem rede."""

    instances: list["FakeClient"] = []
    _sid_n = 0  # contador de classe: sids unicos entre instancias
    open_delay = 0.0  # class attr: nova instancia herda delay de teste

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self.connect_calls = 0
        self.open_calls = 0
        self.closed = False
        # ws "vivo" pro _ws_alive (state.name == "OPEN")
        self.ws = types.SimpleNamespace(
            state=types.SimpleNamespace(name="OPEN"))
        FakeClient.instances.append(self)

    async def connect(self):
        self.connect_calls += 1

    async def open_session(self):
        self.open_calls += 1
        if self.open_delay:
            await asyncio.sleep(self.open_delay)
        FakeClient._sid_n += 1
        return f"sid-{FakeClient._sid_n}"

    async def close(self):
        self.closed = True


@pytest.fixture()
def pool(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "MuseClient", FakeClient)
    monkeypatch.setattr(server, "_load_node_ids", lambda n: ["node-0"] * n)
    # isolamento: sessions.json e sessions_map em area temporaria do teste
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setitem(server.state, "sessions", {})
    FakeClient.instances.clear()
    FakeClient._sid_n = 0
    p = ConnPool("dummy-cookies.txt", max_conns=2)
    return p


# ---------- 1. ToolCallFilter fence ----------


def test_fence_prefix_passa_no_primeiro_chunk():
    flt = ToolCallFilter()
    out = flt.feed("```python\nprint(1)\n```")
    assert out == "```python\nprint(1)\n```"
    assert flt.mode == "pass"
    assert flt.feed("mais") == "mais"


def test_fence_hold_nao_mais_existe_nem_no_limite_160():
    # regressao do comportamento antigo: segurar ate 160 chars
    flt = ToolCallFilter()
    chunk = "```json\n" + "a" * 200
    assert flt.feed(chunk) == chunk  # sai inteiro no 1o feed


def test_marker_prefixo_ainda_segura():
    # legado preservado: "tool" pode virar "toolcall:" -> hold
    flt = ToolCallFilter()
    assert flt.feed("to") == ""
    assert flt.mode == "hold"
    assert flt.feed("ken de acesso") == "token de acesso"


# ---------- 2. prewarm + adocao ----------


def test_prewarm_cria_standby_conectada_com_sessao(pool):
    async def go():
        await pool.prewarm()
        st = pool.entries.get("__standby__")
        assert st is not None
        assert st.client.connect_calls == 1
        assert st.client.open_calls == 1
        assert st.in_flight == 0  # solta apos conectar
        assert pool.standby_sid == "sid-1"  # sessao vazia materializada
    asyncio.run(go())


def test_primeira_conversa_adota_standby_e_herda_sessao(pool):
    async def go():
        await pool.prewarm()
        standby = pool.entries["__standby__"]
        sid_herdado = pool.standby_sid
        async with pool.acquire("conv:abc") as entry:
            assert entry is standby          # mesma conexao
            assert entry.key == "conv:abc"   # renomeada
            assert "__standby__" not in pool.entries
            assert entry.client.connect_calls == 1  # NAO reconectou
            # sessao herdada: sessions_map preenchido sem open_session novo
            assert server.state["sessions"]["abc"]["sid"] == sid_herdado
            assert entry.client.open_calls == 1  # nenhum open_session extra
            assert pool.standby_sid is None
        # reabastece: prewarm foi re-disparado pela adocao
        for _ in range(30):
            if pool.standby_sid is not None:
                break
            await asyncio.sleep(0.05)
        assert pool.standby_sid == "sid-2"  # nova sessao na nova standby
    asyncio.run(go())


def test_adocao_sem_sessao_continua_funcionando(pool):
    async def go():
        await pool.prewarm()
        standby = pool.entries["__standby__"]
        standby.client.open_session = lambda: (_ for _ in ()).throw(
            RuntimeError("sem sessao"))
        # re-materializacao falhou -> standby segue sem sessao
        pool.standby_sid = None
        async with pool.acquire("conv:x") as entry:
            assert entry is standby
            assert "x" not in server.state["sessions"]  # nada herdado
            # run_chat_round abriria a sessao normalmente (caminho antigo)
    asyncio.run(go())


# ---------- regressoes do review (gemini, 14/12) ----------


def test_conversa_com_sessao_existente_nao_perde_sid(pool):
    # BUG sev alta (review item 1-B): adocao sobrescrevia sessions_map
    # de conversas que ja tinham sid (voltaram de idle/restart)
    async def go():
        server.state["sessions"]["old"] = {
            "sid": "sessao-antiga", "created_at": 1.0, "last_used": 1.0}
        await pool.prewarm()
        async with pool.acquire("conv:old") as entry:
            assert entry.key == "conv:old"  # conexao adoptada
            # sid original PRESERVADO (sessao vazia da standby descartada)
            assert server.state["sessions"]["old"]["sid"] == "sessao-antiga"
    asyncio.run(go())


def test_sessao_standby_stale_nao_herdada(pool):
    # BUG sev media (review item 3): sid materializado ha horas pode ter
    # sido reciclado pelo backend — so herda com idade < TTL e ws vivo
    async def go():
        await pool.prewarm()
        pool.standby_sid_at = time.monotonic() - 3600  # 1h atras
        async with pool.acquire("conv:stale") as entry:
            assert server.state["sessions"].get("stale") is None
            assert entry.key == "conv:stale"
    asyncio.run(go())


def test_prewarm_segura_inflight_durante_materializacao(pool):
    # BUG sev alta (review item 2): prewarm soltava in_flight ANTES do
    # open_session — conversa podia adotar e conversar DURANTE a
    # materializacao (ws derrubado / invokes rejeitados)
    async def go():
        await pool.prewarm()
        # simula a janela de reposicao: standby consumida (adotada), nova
        # sendo criada em background com open_session lento
        pool.standby_sid = None
        del pool.entries["__standby__"]
        FakeClient.open_delay = 0.25  # nova instancia tambem fica lenta
        try:
            t = asyncio.create_task(pool.prewarm())
            await asyncio.sleep(0.08)  # connect() rapido, open_session em voo
            assert pool.entries["__standby__"].in_flight == 1  # NAO adotavel
            await t
            assert pool.entries["__standby__"].in_flight == 0  # adotavel
            assert pool.standby_sid == "sid-2"  # 2o prewarm = 2o sid
        finally:
            FakeClient.open_delay = 0.0
    asyncio.run(go())


def test_recheck_nao_sobrescreve_entrada_existente(pool):
    # BUG sev alta (review item 1-A): adocao sem re-check podia
    # sobrescrever entries[conv] criado por outra coroutine no ilock
    async def go():
        await pool.prewarm()
        # pre-existe entrada da conversa (criada pela "coroutine A")
        pre = PoolEntry("conv:abc", FakeClient("d"), "node-0", None)
        pool.entries["conv:abc"] = pre
        # segura o ilock: simula _get B que passou pelo fast-path antes
        # de A criar a entrada
        ilock = pool._init_locks.setdefault("conv:abc", asyncio.Lock())
        async with ilock:
            task = asyncio.create_task(pool._get("conv:abc", True))
            await asyncio.sleep(0.05)  # B travado no ilock
            # A "criou" a entrada enquanto B esperava
            pool.entries["conv:abc"] = pre
        got = await task
        assert got is pre                       # re-check devolveu a de A
        assert got.in_flight == 1
        assert "__standby__" in pool.entries    # standby NAO foi adotada
        assert "abc" not in server.state["sessions"]
    asyncio.run(go())


def test_segunda_conversa_fresh_quando_nao_ha_standby(pool):
    async def go():
        async with pool.acquire("conv:x") as e1:
            pass
        async with pool.acquire("conv:y") as e2:
            assert e2.key == "conv:y"
            assert e2 is not e1
            assert e2.client.connect_calls == 1  # criada e conectada agora
    asyncio.run(go())


# ---------- 3. sweeper nao fecha standby ----------


def test_close_idle_preserva_standby(pool, monkeypatch):
    async def go():
        # entradas manuais: standby + conversa idle (sem tocar em prewarm,
        # pra nao depender do timing do reabastecimento em background)
        st = PoolEntry("__standby__", FakeClient("d"), "node-0", 0)
        pool.entries["__standby__"] = st
        e = PoolEntry("conv:old", FakeClient("d"), "node-1", 1)
        pool.entries["conv:old"] = e
        st.last_used = time.monotonic() - 2.0
        e.last_used = time.monotonic() - 2.0
        monkeypatch.setenv("MUSE_IDLE_CLOSE", "1")
        await pool._close_idle()
        assert "conv:old" not in pool.entries
        assert "__standby__" in pool.entries
        assert not st.client.closed
        assert e.client.closed
    asyncio.run(go())


# ---------- 4. cache compartilhado de token ----------


def test_cache_compartilhado_evita_refetch():
    from muse.client import MuseClient, TOKEN_TTL_S

    shared = {"lock": __import__("threading").Lock()}
    calls = {"n": 0}
    c1 = MuseClient("dummy", shared=shared)
    c2 = MuseClient("dummy", shared=shared)

    def fake_remote(self):
        calls["n"] += 1
        self._vm_id = "vm-1"
        return "tok-1", "not-1"

    c1._fetch_token_remote = lambda: fake_remote(c1)
    c2._fetch_token_remote = lambda: fake_remote(c2)

    t1 = c1._fresh_token()
    assert t1 == ("tok-1", "not-1")
    # 2a conexao: cache fresco -> sem chamada remota
    t2 = c2._fresh_token()
    assert t2 == ("tok-1", "not-1")
    assert calls["n"] == 1
    assert c2._vm_id == "vm-1"  # vm_id herdado do cache
    # force=True ignora o cache (auth quebrada)
    t3 = c2._fresh_token(force=True)
    assert calls["n"] == 2
    # cache expirado: refetch
    shared["at"] = time.time() - (TOKEN_TTL_S + 10)
    c2._fresh_token()
    assert calls["n"] == 3


def test_fresh_token_sem_cache_continua_funcionando():
    from muse.client import MuseClient

    c = MuseClient("dummy")
    c._fetch_token_remote = lambda: ("t", "n")
    assert c._fresh_token() == ("t", "n")
    assert os.environ.get("MUSE_PREWARM") in (None, "0", "1")  # sanity
