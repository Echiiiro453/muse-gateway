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
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from server import ToolCallFilter, ConnPool, PoolEntry  # noqa: E402


# ---------- stubs ----------


class FakeClient:
    """MuseClient de mentira: connect() e no-op, sem rede."""

    instances: list["FakeClient"] = []

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self.connect_calls = 0
        self.closed = False
        FakeClient.instances.append(self)

    async def connect(self):
        self.connect_calls += 1

    async def close(self):
        self.closed = True


@pytest.fixture()
def pool(monkeypatch):
    monkeypatch.setattr(server, "MuseClient", FakeClient)
    monkeypatch.setattr(server, "_load_node_ids", lambda n: ["node-0"] * n)
    FakeClient.instances.clear()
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


def test_prewarm_cria_standby_conectada(pool):
    asyncio.get_event_loop_policy()
    async def go():
        await pool.prewarm()
        st = pool.entries.get("__standby__")
        assert st is not None
        assert st.client.connect_calls == 1
        assert st.in_flight == 0  # solta apos conectar
    asyncio.run(go())


def test_primeira_conversa_adota_standby_sem_nova_conexao(pool):
    async def go():
        await pool.prewarm()
        standby = pool.entries["__standby__"]
        async with pool.acquire("conv:abc") as entry:
            assert entry is standby          # mesma conexao
            assert entry.key == "conv:abc"   # renomeada
            assert "__standby__" not in pool.entries
            assert entry.client.connect_calls == 1  # NAO reconectou
        # reabastece: prewarm foi re-disparado pela adocao
        for _ in range(20):
            if "__standby__" in pool.entries:
                break
            await asyncio.sleep(0.05)
        assert "__standby__" in pool.entries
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
