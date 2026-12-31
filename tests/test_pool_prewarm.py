"""Testes de regressao das otimizacoes de latencia (14/12/2026).

Cobre:
1. ToolCallFilter: resposta comecando com fence ``` passa no 1o chunk
   (antes: hold de ate 160 chars atrasava o TTFT de respostas-codigo).
2. ConnPool.prewarm(): N conexoes standby (MUSE_PREWARM_N, default 2)
   com sessao vazia pre-materializada, adotadas pelas primeiras
   conversas conv:* (sem TLS/Noise/open_session novo). N=2 existe
   porque o OpenCode dispara geracao de titulo (sem tools) e o
   request principal quase juntos — 1 standby so deixava a conversa
   principal nascendo fria (dogfood 14/12).
3. ConnPool._close_idle(): standby NAO e vitima do sweeper idle.
4. Cache compartilhado de token: 2a conexao com cache fresco nao
   refaz discover_vm/hatch (guardadas em shared_token do pool).
"""

import asyncio
import json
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
        self.dedicated = False
        # estado de subscription espelhando MuseClient (roteamento invokes)
        self._subscribed: set[str] = set()
        self._stream_to_session: dict[int, str] = {}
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
        sid = f"sid-{FakeClient._sid_n}"
        self._subscribed.add(sid)
        self._stream_to_session[10 + FakeClient._sid_n] = sid
        return sid

    def forget_session(self, sid):
        self._subscribed.discard(sid)
        for k in [k for k, v in self._stream_to_session.items()
                  if v == sid]:
            self._stream_to_session.pop(k, None)

    async def close(self):
        self.closed = True


def standby_key(pool: ConnPool) -> str | None:
    """Primeira key __standby:N__ presente no pool (ou None)."""
    for k in pool.entries:
        if k.startswith(pool.STANDBY_PREFIX):
            return k
    return None


def standby_entry(pool: ConnPool) -> PoolEntry | None:
    k = standby_key(pool)
    return pool.entries[k] if k else None


def make_pool(monkeypatch, tmp_path, max_conns=2, prewarm_n="1") -> ConnPool:
    monkeypatch.setattr(server, "MuseClient", FakeClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    # isolamento: sessions.json e sessions_map em area temporaria do teste
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setitem(server.state, "sessions", {})
    monkeypatch.setenv("MUSE_PREWARM_N", prewarm_n)
    FakeClient.instances.clear()
    FakeClient._sid_n = 0
    return ConnPool("dummy-cookies.txt", max_conns=max_conns)


@pytest.fixture()
def pool(monkeypatch, tmp_path):
    return make_pool(monkeypatch, tmp_path, max_conns=2, prewarm_n="1")


@pytest.fixture()
def pool_n2(monkeypatch, tmp_path):
    return make_pool(monkeypatch, tmp_path, max_conns=4, prewarm_n="2")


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
        st = standby_entry(pool)
        assert standby_key(pool) == "__standby:0__"
        assert st is not None
        assert st.client.connect_calls == 1
        assert st.client.open_calls == 1
        assert st.in_flight == 0  # solta apos conectar
        assert st.standby_sid == "sid-1"  # sessao vazia materializada
        assert p_stats_standby(pool) == 1
    asyncio.run(go())


def p_stats_standby(pool: ConnPool) -> int:
    return pool.stats()["standby"]


def test_primeira_conversa_adota_standby_e_herda_sessao(pool):
    async def go():
        await pool.prewarm()
        standby = standby_entry(pool)
        sid_herdado = standby.standby_sid
        async with pool.acquire("conv:abc") as entry:
            assert entry is standby          # mesma conexao
            assert entry.key == "conv:abc"   # renomeada
            assert standby_key(pool) is None
            assert entry.client.connect_calls == 1  # NAO reconectou
            # sessao herdada: sessions_map preenchido sem open_session novo
            assert server.state["sessions"]["abc"]["sid"] == sid_herdado
            assert entry.client.open_calls == 1  # nenhum open_session extra
        # reabastece: prewarm foi re-disparado pela adocao
        st = None
        for _ in range(30):
            st = standby_entry(pool)
            if st is not None and st.standby_sid is not None:
                break
            await asyncio.sleep(0.05)
        assert st is not None
        assert st.standby_sid == "sid-2"  # nova sessao na nova standby
    asyncio.run(go())


def test_adocao_sem_sessao_continua_funcionando(pool):
    async def go():
        await pool.prewarm()
        standby = standby_entry(pool)
        standby.client.open_session = lambda: (_ for _ in ()).throw(
            RuntimeError("sem sessao"))
        # re-materializacao falhou -> standby segue sem sessao
        standby.standby_sid = None
        async with pool.acquire("conv:x") as entry:
            assert entry is standby
            assert "x" not in server.state["sessions"]  # nada herdado
            # run_chat_round abriria a sessao normalmente (caminho antigo)
    asyncio.run(go())


# ---------- padrao OpenCode: N standbys ----------


def test_prewarm_n2_cria_duas_standbys(pool_n2):
    async def go():
        await pool_n2.prewarm()
        sks = sorted(k for k in pool_n2.entries
                     if k.startswith(pool_n2.STANDBY_PREFIX))
        assert sks == ["__standby:0__", "__standby:1__"]
        assert p_stats_standby(pool_n2) == 2
        # cada uma com sua sessao materializada (sids distintos)
        sids = {pool_n2.entries[k].standby_sid for k in sks}
        assert sids == {"sid-1", "sid-2"}
    asyncio.run(go())


def test_padrao_opencode_aux_e_principal_herdam(pool_n2):
    # dogfood 14/12: OpenCode dispara geracao de titulo (conv:aux, sem
    # tools) e o request principal (conv:main, com tools) quase juntos.
    # Com N=2, os DOIS herdam conexao + sessao — nenhum nasce frio.
    async def go():
        await pool_n2.prewarm()
        async with pool_n2.acquire("conv:aux") as aux:
            assert aux.client.open_calls == 1   # sem open_session novo
            sid_aux = server.state["sessions"]["aux"]["sid"]
            assert sid_aux.startswith("sid-")   # herdou sessao de standby
        # reposicao das 2 standbys roda em background; espera completar
        for _ in range(40):
            sks = [k for k in pool_n2.entries
                   if k.startswith(pool_n2.STANDBY_PREFIX)]
            if len(sks) == 2 and all(pool_n2.entries[k].standby_sid
                                     for k in sks):
                break
            await asyncio.sleep(0.05)
        async with pool_n2.acquire("conv:main") as main:
            assert main.client.open_calls == 1  # tambem herdou sem abrir
            sid = server.state["sessions"]["main"]["sid"]
            # pareamento aux/standby especifico e detalhe de implementacao
            # (FIFO por ordem de criacao decide); a garantia e: cada um herdou
            # uma SESSAO DIFERENTE — nenhum nasceu frio.
            assert sid.startswith("sid-") and sid != sid_aux
    asyncio.run(go())


def test_adocao_fifo_rota_entre_as_standbys(pool_n2):
    # mineracao 16/12: adocao por ordem de indice adotava sempre
    # __standby:0__ ('0' ordena antes de '1'); a :1__ nunca era
    # consumida e morria evictada sem uso (119 evictions no dia, todas
    # dela; 237 pre-aquecidas p/ 102 adotadas). FIFO por ORDEM DE
    # CRIACAO (dict _standby_fifo) — last_used nao serve: monotonic()
    # no Windows tem resolucao ~15.6ms e tudo empata no mesmo tick.
    # As duas adocoes tem que consumir as DUAS conexoes originais,
    # cada uma herdando a SESSAO ORIGINAL (sid-1/sid-2), nao refill.
    async def go():
        await pool_n2.prewarm()
        c0 = pool_n2.entries["__standby:0__"].client
        c1 = pool_n2.entries["__standby:1__"].client
        async with pool_n2.acquire("conv:a") as a:
            assert a.client in (c0, c1)  # 1a adocao: qualquer uma serve
        # reposicao dispara em background; espera as 2 standbys ficarem
        # prontas de novo antes da 2a adocao
        for _ in range(40):
            sks = [k for k in pool_n2.entries
                   if k.startswith(pool_n2.STANDBY_PREFIX)]
            if len(sks) == 2 and all(pool_n2.entries[k].standby_sid
                                     for k in sks):
                break
            await asyncio.sleep(0.05)
        async with pool_n2.acquire("conv:b") as b:
            # rotacao: a OUTRA conexao original foi consumida (e nao uma
            # refill nova) — prova que nenhuma standby morre de fome
            assert b.client in (c0, c1) and b.client is not a.client
            assert b.client.open_calls == 1  # herdou, sem open_session
            sid = server.state["sessions"]["b"]["sid"]
            assert sid in ("sid-1", "sid-2")  # sessao ORIGINAL herdada
    asyncio.run(go())


def test_drop_limpa_fila_fifo_do_pool(pool_n2):
    # gemini review: _drop/close_all nao limpavam _standby_fifo — sem
    # vazamento real hoje (limpeza lazy na adocao cobre), mas key
    # morta na fila e armadilha futura. _drop tem que remover.
    async def go():
        await pool_n2.prewarm()
        c1 = pool_n2.entries["__standby:1__"].client
        s0 = pool_n2.entries["__standby:0__"]
        assert "__standby:0__" in pool_n2._standby_fifo
        await pool_n2._drop(s0)
        assert "__standby:0__" not in pool_n2._standby_fifo
        assert "__standby:0__" not in pool_n2.entries
        # adocao segue funcionando com a fila sem a key morta: a 1a
        # elegivel agora e a :1 ORIGINAL (repoe :0 foi pro fim da fila)
        await pool_n2.prewarm()  # repoe :0 (vai pro FIM da fila)
        async with pool_n2.acquire("conv:x") as e:
            assert e.client is c1  # rotacao passou pela limpeza da fila
    asyncio.run(go())


# ---------- correcao da degradacao de invokes (review 15/12) ----------


def test_invoke_mine_dedicada_aceita_em_qualquer_stream():
    from muse.client import MuseClient

    c = MuseClient("dummy")
    c._subscribed = {"sid-a", "sid-b"}
    c._stream_to_session = {1: "sid-a"}
    c.dedicated = True
    # invoke chegando no stream 99 (sem mapeamento p/ a sessao do turno):
    # conn dedicada = aceita, venha no stream que vier
    assert c._invoke_mine(99, {"invoke_id": "i1"}, "sid-b") is True
    assert "i1" in c._routed_invokes  # dedupe registrado


def test_invoke_mine_nao_dedicada_stream_desconhecido_rejeita():
    from muse.client import MuseClient

    c = MuseClient("dummy")
    c._subscribed = {"sid-a", "sid-b"}
    c._stream_to_session = {1: "sid-a"}
    c.dedicated = False
    assert c._invoke_mine(99, {"invoke_id": "i2"}, "sid-b") is False


def test_invoke_mine_dedicada_ainda_rejeita_psid_estranho():
    from muse.client import MuseClient

    c = MuseClient("dummy")
    c.dedicated = True
    # defesa contra invokes de outros clientes da CONTA (agente web)
    assert c._invoke_mine(
        1, {"invoke_id": "i3", "session_id": "outra-sessao"},
        "minha-sessao") is False


# ---------- multi-invoke: grace para invokes paralelos (15/12) ----------
#
# Dogfood muse: o modelo emitiu read+shell PARALELOS na mesma resposta;
# chat() fazia `yield ev; return` no 1o invoke — o 2o chegava sem waiter
# e era descartado -> timeout de ~125s no cliente. Agora: sem return, as
# linhas restantes do chunk e os chunks dentro de INVOKE_GRACE_S sao
# consumidos e TODOS os invokes sao entregues.


def _fake_client_chat():
    """MuseClient com rede mockada: chat()/continue_turn() rodam de verdade
    consumindo frames colocados direto na queue do waiter."""
    from muse.client import MuseClient

    c = MuseClient("dummy")
    c._subscribed = {"sid-a"}
    c.dedicated = True
    c._gen = 1
    c.INVOKE_GRACE_S = 0.05
    c.send_calls = []
    c.cancel_calls = []

    async def noop(*args, **kwargs):
        # *args/**kwargs: _disconnect(gen=...) e
        # connect(force_new_token=True) do caminho de reconnect
        pass

    async def fake_subscribe(sid):
        pass

    async def fake_send(method, path, body, timeout=30):
        c.send_calls.append(path)
        return 7

    async def fake_cancel(sid):
        c.cancel_calls.append(sid)

    c._connect_restored = noop
    c.subscribe = fake_subscribe
    c._send = fake_send
    # caminho de reconexao/cancelamento mockado (so roda no reenvio
    # sem emissao — os asserts de send_calls/cancel_calls provam)
    c._disconnect = noop
    c.connect = noop
    c._after_reconnect = noop
    c._cancel_chat = fake_cancel
    return c


def _spy_waiter(c):
    """Intercepta _register pra expor o waiter que chat()/continue_turn()
    criam — os frames de teste sao colocados nessa queue."""
    holder = {}
    orig = c._register

    def spy(pred):
        w = orig(pred)
        holder["w"] = w
        return w

    c._register = spy
    return holder


def _invoke_line(inv_id, cmd):
    return json.dumps({"type": "event", "event": "client.invoke",
                       "payload": {"invoke_id": inv_id,
                                   "command_id": cmd}})


def _chunk(stream_id, *lines):
    return types.SimpleNamespace(
        kind="body_chunk", stream_id=stream_id,
        body=("\n".join(lines) + "\n").encode())


async def _await_waiter(holder, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if "w" in holder:
            return holder["w"]
        await asyncio.sleep(0.005)
    raise AssertionError("chat()/continue_turn() nao registrou waiter")


def test_chat_entrega_dois_invokes_paralelos_no_mesmo_chunk():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "rodada"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read"),
                                 _invoke_line("i2", "shell")))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i1", "i2"]
    asyncio.run(go())


def test_chat_entrega_invokes_paralelos_em_chunks_seguidos():
    # 2o invoke chega num frame DEPOIS do 1o (janela de grace cobre)
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "rodada"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _invoke_line("i2", "shell")))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i1", "i2"]
    asyncio.run(go())


def test_chat_invoke_unico_encerra_limpo_apos_grace():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "rodada"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read")))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i1"]
    asyncio.run(go())


def test_continue_turn_entrega_dois_invokes_paralelos():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read"),
                                 _invoke_line("i2", "shell")))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i1", "i2"]
        assert sent == []  # sem invoke_results pra enviar
    asyncio.run(go())


# ---------------------------------------------------------------------
# Sessao zumbi (maratona 2, 16/12): invokes client.invoke chegando SEM
# nenhum waiter depois do fim do turno do cliente — o reader descartava
# (21 drops em ~53min; cada drop = backend esperando node_invoke_timeout
# 125s sem pista; o ciclo expiry->purge->flatten quebrava a continuacao,
# 5x "continuacao inviavel"). Agora: _orphan_capture enfileira (bounded,
# dedup por invoke_id) e o continue_turn seguinte drena: frescos viram
# invokes da continuacao (tool_call do agente -> resultado -> backend
# continua); velhos (> ORPHAN_TTL_S) sao liberados com result_unknown.

def test_orphan_capture_enfileira_com_dedup():
    c = _fake_client_chat()
    c._orphan_capture(7, _chunk(7, _invoke_line("i1", "read")).body)
    c._orphan_capture(7, _chunk(7, _invoke_line("i1", "read")).body)  # reenvio
    c._orphan_capture(7, _chunk(7, _invoke_line("i2", "shell")).body)
    assert len(c._orphan_invokes) == 2
    ids = [ev["payload"]["invoke_id"] for _, ev in c._orphan_invokes]
    assert ids == ["i1", "i2"]  # ordem de chegada preservada


def test_orphan_capture_descarta_sem_invoke_id():
    c = _fake_client_chat()
    linha = json.dumps({"type": "event", "event": "client.invoke",
                        "payload": {"command_id": "read"}})
    c._orphan_capture(7, _chunk(7, linha).body)
    assert len(c._orphan_invokes) == 0


def test_orphan_fila_bounded_fifo():
    # review gemini (media 4): evictado por overflow NAO fica preso —
    # recebe invoke_result(iid, None) em background (mesmo racional dos
    # velhos do drain); o dedup (_orphan_seen) mantem para nao re-capturar
    # reenvio do backend apos o result_unknown
    async def go():
        c = _fake_client_chat()
        released = []

        async def fake_invoke(inv_id, payload):
            released.append(inv_id)
            return {"status": 200, "body": "ok"}

        c.invoke_result = fake_invoke
        for n in range(10):
            c._orphan_capture(7, _chunk(7, _invoke_line(f"i{n}",
                                                        "read")).body)
        assert len(c._orphan_invokes) == c.ORPHAN_QUEUE_MAX
        # os MAIS NOVOS sobram (o mais velho saiu da frente)
        ids = [ev["payload"]["invoke_id"] for _, ev in c._orphan_invokes]
        assert ids == [f"i{n}" for n in range(10 - c.ORPHAN_QUEUE_MAX, 10)]
        # evictados (i0, i1) liberados em background
        for _ in range(40):
            if len(released) >= 2:
                break
            await asyncio.sleep(0.01)
        assert sorted(released) == ["i0", "i1"]
        # dedup intacto para reenvio posterior (nao re-enfileira)
        c._orphan_capture(7, _chunk(7, _invoke_line("i0", "read")).body)
        assert [ev["payload"]["invoke_id"]
                for _, ev in c._orphan_invokes] == ids
        await asyncio.sleep(0.05)  # bg tasks penduradas no fake encerram
    asyncio.run(go())


def test_drain_orphans_fresh_vira_evento_stale_recebe_result_unknown():
    async def go():
        c = _fake_client_chat()
        released = []

        async def fake_invoke(inv_id, payload):
            released.append((inv_id, payload))

        c.invoke_result = fake_invoke
        c._orphan_capture(7, _chunk(7, _invoke_line("velho", "read")).body)
        c._orphan_capture(7, _chunk(7, _invoke_line("fresco", "shell")).body)
        # envelhece o 1o alem do TTL
        ts, ev = c._orphan_invokes[0]
        c._orphan_invokes[0] = (ts - (c.ORPHAN_TTL_S + 5.0), ev)
        fresh = await c._drain_orphans("sid-a")
        # muse baixa 3: fresh devolve (ts, ev) — ts da fila
        assert [e["payload"]["invoke_id"] for _, e in fresh] == ["fresco"]
        assert fresh[0][1]["payload"]["session_id"] == "sid-a"  # anotado
        assert isinstance(fresh[0][0], float)
        # stale liberado em background task — espera o _bg_tasks drenar
        for _ in range(40):
            if released:
                break
            await asyncio.sleep(0.01)
        assert released == [("velho", None)]  # ok=False -> result_unknown
        assert len(c._orphan_invokes) == 0  # fila drenada
    asyncio.run(go())


def test_drain_orphans_vazia_custo_zero():
    async def go():
        c = _fake_client_chat()
        assert await c._drain_orphans("sid-a") == []
    asyncio.run(go())


def test_continue_turn_drena_orphans_antes_dos_resultados():
    # o invoke orfao entra como PRIMEIRO evento da continuacao; o
    # resultado original (invoke_results) sai mesmo assim; o backend
    # para de esperar 125s sem pista
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        c._orphan_capture(7, _chunk(7, _invoke_line("orf1", "list_dir")).body)
        got = []

        async def consume():
            async for ev in c.continue_turn(
                    "sid-a", [("i-orig", {"value": 1})]):
                got.append(ev)

        task = asyncio.create_task(consume())
        await _await_waiter(holder)
        await asyncio.wait_for(task, timeout=5)
        # 1o evento = o orfao, anotado com a sessao da continuacao
        assert got[0]["event"] == "client.invoke"
        assert got[0]["payload"]["invoke_id"] == "orf1"
        assert got[0]["payload"]["session_id"] == "sid-a"
        # o resultado original foi entregue ao backend
        assert sent == ["i-orig"]
        # grace ja ativa (outcome=invoke): sem mais nada nasce da fila
        assert len(got) == 1
    asyncio.run(go())


def test_continue_turn_sem_orphans_fluxo_original_inalterado():
    # regressao: fila vazia = comportamento identico ao de antes
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn(
                    "sid-a", [("i1", {"value": 1})]):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i2", "read")))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i2"]
        assert sent == ["i1"]
    asyncio.run(go())


# ---------------------------------------------------------------------
# Tail de MEDIA (probe RAW 16/12): o turno de geracao tem DOIS
# message_done de assistente — o 1o e o COMENTARIO ("Vou gerar...",
# recipient="commentary") com task.status=running; o final chega depois
# com delta.presentation (anexo) e task.status=completed. Sem tail o
# chat() fechava no comentario e o gateway devolvia so o preambulo
# (P4/P5 da sonda: imagem/video gerados no backend, perdidos no gateway).

def _task_status(status):
    return json.dumps({"type": "event", "event": "task.status",
                       "payload": {"status": status}})


def _done_msg(status, text=None, recipient=None):
    content = []
    if text is not None:
        c = {"type": "text", "text": text}
        if recipient:
            c["recipient"] = recipient
        content.append(c)
    return json.dumps({"type": "event", "event": "delta.message_done",
                       "payload": {"status": status,
                                   "transcript": {"messages": [
                                       {"role": "assistant",
                                        "content": content}]}}})


def _presentation_line():
    return json.dumps({"type": "event", "event": "delta.presentation",
                       "payload": {"kind": "image",
                                   "display_text": "Gato laranja",
                                   "data": {"images": [{
                                       "label": "Gato laranja",
                                       "mime": "image/webp",
                                       "byte_len": 1, "width": 2, "height": 3,
                                       "missing": False,
                                       "publication_id": "pub-1",
                                       "variants": {"original":
                                                    "https://vm/x.webp"}}]}}})


def test_chat_media_tail_entrega_anexo_e_done_final():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere uma imagem"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7,
            json.dumps({"type": "event", "event": "delta.text_append",
                        "payload": {"text": "Vou gerar a imagem."}}),
            _done_msg("completed", "Vou gerar a imagem.", "commentary")))
        await asyncio.sleep(0.01)
        # janela de geracao: final com anexo
        await w.queue.put(_chunk(
            7,
            json.dumps({"type": "event", "event": "delta.text_append",
                        "payload": {"text": "Pronto, gerei a imagem."}}),
            _presentation_line()))
        await w.queue.put(_chunk(7, _task_status("completed")))
        await w.queue.put(_chunk(7, _done_msg("completed",
                                              "Pronto, gerei a imagem.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        # o done de comentario NAO aparece (foi swallow)
        assert names.count("delta.message_done") == 1
        final = [e for e in got if e.get("event") == "delta.message_done"][0]
        assert "Pronto" in final["payload"]["transcript"]["messages"][0]["content"][0]["text"]
        # o anexo passou
        assert "delta.presentation" in names
        # texto final streamou; a narracao "Vou gerar" foi DROPADA pelo
        # commentary done (MUSE_DROP_COMMENTARY)
        texts = "".join(e["payload"].get("text", "") for e in got
                        if e.get("event") == "delta.text_append")
        assert "Pronto" in texts and "Vou gerar" not in texts
        # NAO reenviou o turno
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_media_tail_reset_nao_reenvia_turno():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        # tail: conn caiu -> fecha SEM reconnect/reenvio (o turno ja rodou)
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
        # o done de comentario foi swallow (nenhum done entregue)
        assert "delta.message_done" not in [e.get("event") for e in got]
    asyncio.run(go())


def test_chat_done_comentario_sem_task_running_fecha_normal():
    # muse ALTA 3: commentary done SEM task vista abre tail GRACE curto
    # (running pode ter se perdido/chegado fora de ordem). Sem final
    # durante a grace: fecha com o que tem — o texto streamou, o done
    # de comentario foi swallow, nada de cancel
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_GRACE_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(
            7, json.dumps({"type": "event", "event": "delta.text_append",
                           "payload": {"text": "resposta."}}),
            _done_msg("completed", "resposta.", "commentary")))
        # nada mais chega: grace 0.3s esgota
        await asyncio.wait_for(task, timeout=5)
        # narracao descartada no commentary done (MUSE_DROP_COMMENTARY);
        # done de comentario NAO entregue; marcador media.commentary
        # sinaliza o round (muse A1: sem nudge) — server decide
        # continuacao/resgate
        assert [e.get("event") for e in got] == ["media.commentary"]
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_grace_tail_upgrade_com_running_tardio():
    # muse ALTA 3 (direção boa): commentary done chega ANTES de qualquer
    # task running — grace tail abre; o running tardio confirma geracao
    # e sobe o deadline pro teto cheio; o final e entregue
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_GRACE_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        # commentary SEM task.status antes (ordem invertida do probe)
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.05)  # < grace 0.3s
        await w.queue.put(_chunk(7, _task_status("running")))  # upgrade
        await asyncio.sleep(0.3)  # > grace original — tail sobrevive
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_dois_comentarios_renovam_tail():
    # muse ALTA 2: commentary ADICIONAL durante o tail renova o teto
    # em vez de fechar no segundo (progresso/retry/2a media)
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_MAX_S = 1.0
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.02)
        # 2o commentary durante o tail (progresso) — renova, nao fecha
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Ainda gerando...", "commentary")))
        await asyncio.sleep(0.02)
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1  # so o final
        assert "delta.presentation" in names
    asyncio.run(go())


def test_chat_stub_interrupted_com_task_running_swallow():
    # probe: done interrupted VAZIO no arranque do turno com task running
    # e cleanup do runtime, nao fim de turno
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(7, _done_msg("interrupted")))  # stub vazio
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(
            7, _done_msg("completed", "resposta real.")))  # nao-commentary
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "resposta real" in json.dumps(got[-1])
    asyncio.run(go())


def test_chat_interrupted_sem_task_running_fecha():
    # regressao: interrupcao real (usuario cortou do celular) fecha igual
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _done_msg("interrupted")))
        await asyncio.wait_for(task, timeout=5)
        assert [e.get("event") for e in got] == ["delta.message_done"]
    asyncio.run(go())


def test_chat_media_tail_quiet_timeout_fecha():
    async def go():
        c = _fake_client_chat()
        c.TAIL_QUIET_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        # nada mais chega: quiet 0.3s esgota o tail
        await asyncio.wait_for(task, timeout=5)
        assert "delta.message_done" not in [e.get("event") for e in got]
        assert c.send_calls.count("/chat/stream") == 1
    asyncio.run(go())


def test_continue_turn_swallow_comentario_media():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(
            7, json.dumps({"type": "event", "event": "delta.text_append",
                           "payload": {"text": "Pronto, gerei."}}),
            _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1  # so o final
        assert "delta.presentation" in names
    asyncio.run(go())


# ---------------------------------------------------------------------
# Fixes do review gemini (sessao concorrente, alta 1/2; media 5/6).

def _task_status_sid(status, sid):
    return json.dumps({"type": "event", "event": "task.status",
                       "payload": {"status": status, "session_id": sid}})


def test_chat_task_status_de_outra_sessao_nao_liga_tail():
    # alta 1: waiter casa TUDO na conn; task.status=running da sessao B
    # nao pode fazer o commentary done da sessao A virar tail CHEIO —
    # sem task propria vista, o commentary abre apenas o grace curto
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_GRACE_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-B")))
        await w.queue.put(_chunk(
            7, json.dumps({"type": "event", "event": "delta.text_append",
                           "payload": {"text": "resposta."}}),
            _done_msg("completed", "resposta.", "commentary")))
        await asyncio.wait_for(task, timeout=5)
        # narracao descartada no commentary done (MUSE_DROP_COMMENTARY);
        # done de comentario NAO entregue; marcador media.commentary
        # sinaliza o round
        assert [e.get("event") for e in got] == ["media.commentary"]
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_task_completed_de_outra_sessao_nao_desliga_tail():
    # alta 1 (direcao oposta): task.status=completed da sessao B durante
    # a geracao de A nao pode limpar o estado e fechar o turno de A no
    # commentary — o final com o anexo viria depois
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-a")))
        await w.queue.put(_chunk(7, _task_status_sid("completed", "sid-B")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
    asyncio.run(go())


def test_chat_tail_complet_de_outra_sessao_antes_do_comentario():
    # media 5 (ordem invertida): task.status=completed da MESMA sessao
    # antes do commentary done — flag sticky saw_media_task mantem o tail
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-a")))
        await w.queue.put(_chunk(7, _task_status_sid("completed", "sid-a")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
    asyncio.run(go())


def test_chat_trafego_de_outra_sessao_nao_estende_tail_quiet():
    # alta 2: last_ev_at so com evento RELEVANTE da sessao — chunk de
    # outra sessao durante o tail nao reseta o quiet timer
    async def go():
        c = _fake_client_chat()
        c.TAIL_QUIET_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-a")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.1)
        # trafego de outra sessao no meio do tail: nao deve estender
        for _ in range(3):
            await w.queue.put(_chunk(
                7, json.dumps({"type": "event", "event": "agent.status",
                               "payload": {"session_id": "sid-B",
                                           "state": "busy"}})))
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        # quiet esgotou apesar do trafego de sid-B
        assert "delta.message_done" not in [e.get("event") for e in got]
        assert c.send_calls.count("/chat/stream") == 1
    asyncio.run(go())


def test_continue_turn_stub_interrupted_com_media_swallow():
    # media 6: mesmo guard do chat() em continue_turn — stub interrupted
    # vazio com geracao em andamento nao encerra a continuacao
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-a")))
        await w.queue.put(_chunk(7, _done_msg("interrupted")))  # stub vazio
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
    asyncio.run(go())


def test_continue_turn_comentario_de_outra_sessao_nao_swallow():
    # alta 1 no continue_turn: task.status=completed da sessao B entre o
    # running da A e o commentary done da A — sem filtro, B limparia o
    # task_state e o comentario de A viria pro consumidor (turno fechado
    # no preambulo, anexo perdido)
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status_sid("running", "sid-a")))
        await w.queue.put(_chunk(7, _task_status_sid("completed", "sid-B")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, gerei.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        # comentario engolido: so o done FINAL chega ao consumidor
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
        assert "Pronto" in json.dumps(got[-1])
    asyncio.run(go())


def test_chat_reset_durante_grace_nao_reenvia_turno():
    # review 15/12 achado 2: reset/disconnected na grace sobrescrevia
    # outcome="invoke" -> _cancel_chat + reconexao + REENVIO do prompt
    # (turno duplicado com invoke ja entregue ao cliente)
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "rodada"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read")))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        assert [e["payload"]["invoke_id"] for e in got] == ["i1"]
        # NAO reconectou/reenviou: /chat/stream disparado 1 unica vez
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []  # nao cancelou o turno
    asyncio.run(go())


def test_chat_reset_disconnected_apos_texto_nao_reenvia_turno():
    # RETRY-01: reset/disconnected DEPOIS de delta.text_append ja
    # entregue caia no reconnect generico e reenviava o MESMO turno
    # (ate 3x) — texto duplicado pro consumidor. Agora fecha com o
    # parcial, sem reenvio e sem _cancel_chat (turno ja rodou).
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, json.dumps(
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "parcial "}})))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)  # sem excecao
        # GPT-2: marcador de truncagem fecha a sequencia
        assert [e.get("event") for e in got] == [
            "delta.text_append", "delta.stream_truncated"]
        assert got[0]["payload"]["text"] == "parcial "
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_reset_disconnected_sem_emissao_reenvia_turno(monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    # RETRY-01 (outro lado): sem NADA emitido o reconnect+reenvio
    # continua permitido (retry E seguro) — comportamento preservado.
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        # espera a 2a tentativa registrar waiter e disparar o POST
        deadline = time.monotonic() + 2.0
        while c.send_calls.count("/chat/stream") < 2:
            assert time.monotonic() < deadline, "nao reenviou o turno"
            await asyncio.sleep(0.005)
        w2 = holder["w"]
        assert w2 is not w
        await w2.queue.put(_chunk(7, _done_msg("completed", "ok")))
        await asyncio.wait_for(task, timeout=5)
        assert c.send_calls.count("/chat/stream") == 2
        assert c.cancel_calls == []
        assert "delta.message_done" in [e.get("event") for e in got]
    asyncio.run(go())


def test_chat_reset_disconnected_apos_texto_com_retries_zero_nao_reenvia():
    # RETRY-01 com _retries=0 (probe): idem — 1 POST so, parcial
    # entregue sem excecao, sem _cancel_chat. _retries so governa o
    # retry de status != 200; o guard de emissao vale sempre.
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi", _retries=0):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, json.dumps(
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "parcial "}})))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)  # sem excecao
        # GPT-2: marcador de truncagem fecha a sequencia
        assert [e.get("event") for e in got] == [
            "delta.text_append", "delta.stream_truncated"]
        assert got[0]["payload"]["text"] == "parcial "
        assert c.send_calls.count("/chat/stream") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_grace_nao_estendida_por_frames_texto():
    # review 15/12 achado 3: frames nao-invoke durante a grace NAO podem
    # estender a janela (deadline absoluto a partir do 1o invoke)
    async def go():
        c = _fake_client_chat()
        c.INVOKE_GRACE_S = 0.3
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "rodada"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read")))

        async def feeder():
            for i in range(12):
                await asyncio.sleep(0.05)
                await w.queue.put(_chunk(7, json.dumps(
                    {"type": "event", "event": "delta.text_append",
                     "payload": {"text": f"txt {i}"}})))

        asyncio.create_task(feeder())
        t0 = time.monotonic()
        await asyncio.wait_for(task, timeout=5)
        elapsed = time.monotonic() - t0
        assert [e["payload"]["invoke_id"] for e in got] == ["i1"]
        # sem deadline absoluto a grace seria estendida ate ~0.9s+
        assert elapsed < 0.55, f"grace estendida: {elapsed:.2f}s"
    asyncio.run(go())


def test_chat_events_entrega_dois_invokes_paralelos():
    # review 15/12 achado 1: o wrapper chat_events() fechava no 1o invoke
    # (completed=True) e o aclose() matava o generator do client ANTES da
    # grace — o multi-invoke nunca chegava ao run_chat_round em producao
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)

        class FakeReq:
            async def is_disconnected(self):
                return False

        got = []

        async def consume():
            async for kind, ev in server.chat_events(
                    FakeReq(), c, "rodada", session_id="sid-a"):
                if kind == "event":
                    got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _invoke_line("i1", "read"),
                                 _invoke_line("i2", "shell")))
        await asyncio.wait_for(task, timeout=5)
        ids = [e["payload"]["invoke_id"] for e in got
               if e.get("event") == "client.invoke"]
        assert ids == ["i1", "i2"]
    asyncio.run(go())


def test_adocao_com_sid_descartado_limpa_subscricao(pool):
    # conversa que ja tem sessao adota a standby e o sid materializado e
    # descartado: o sid morto NAO pode ficar em _subscribed (antes o
    # roteamento estrito rejeitava invokes legitimos -> mine=False ->
    # timeout de ~125s no cliente; log: mine=False no stream da standby)
    async def go():
        server.state["sessions"]["old"] = {
            "sid": "sessao-antiga", "created_at": 1.0, "last_used": 1.0}
        await pool.prewarm()
        st = standby_entry(pool)
        sid_standby = st.standby_sid
        assert sid_standby in st.client._subscribed  # pre-condicao
        async with pool.acquire("conv:old") as entry:
            assert entry is st
            assert entry.client.dedicated is True
            assert sid_standby not in entry.client._subscribed
            assert sid_standby not in (
                entry.client._stream_to_session.values())
            # sid original da conversa preservado
            assert server.state["sessions"]["old"]["sid"] == "sessao-antiga"
    asyncio.run(go())


def test_adocao_sem_sessao_herdada_tambem_dedica(pool):
    async def go():
        await pool.prewarm()
        st = standby_entry(pool)
        st.standby_sid_at = time.monotonic() - 3600  # TTL expirado
        sid_standby = st.standby_sid
        async with pool.acquire("conv:novo") as entry:
            assert entry.client.dedicated is True
            assert sid_standby not in entry.client._subscribed
            assert "novo" not in server.state["sessions"]  # nada herdado
    asyncio.run(go())


def test_expire_stale_conv_descarta_e_preserva():
    from server import _expire_stale_conv, SESSION_RESUME_TTL_S

    sm = server.state.setdefault("sessions", {})
    sm["fresh"] = {"sid": "s-fresh", "created_at": 1.0,
                   "last_used": time.time()}
    sm["stale"] = {"sid": "s-stale", "created_at": 1.0,
                   "last_used": time.time() - SESSION_RESUME_TTL_S - 60}
    _expire_stale_conv(sm, "fresh")
    assert sm["fresh"]["sid"] == "s-fresh"      # fresca: mantida
    _expire_stale_conv(sm, "stale")
    assert "stale" not in sm                    # expirada: descartada
    _expire_stale_conv(sm, "inexistente")       # no-op sem erro


def test_client_criado_para_conv_e_dedicado(pool, monkeypatch, tmp_path):
    async def go():
        # caminho frio sem standby: client criado direto pra conv:*
        async with pool.acquire("conv:cold") as entry:
            assert entry.client.dedicated is True
        # e a standby NAO e dedicada (nao pertence a conversa nenhuma)
        await pool.prewarm()
        st = standby_entry(pool)
        assert st.client.dedicated is False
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
        standby_entry(pool).standby_sid_at = time.monotonic() - 3600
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
        st = standby_entry(pool)
        st.standby_sid = None
        del pool.entries[st.key]
        FakeClient.open_delay = 0.25  # nova instancia tambem fica lenta
        try:
            t = asyncio.create_task(pool.prewarm())
            await asyncio.sleep(0.08)  # connect() rapido, open_session em voo
            assert standby_entry(pool).in_flight == 1  # NAO adotavel
            await t
            assert standby_entry(pool).in_flight == 0  # adotavel
            assert standby_entry(pool).standby_sid == "sid-2"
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
        assert standby_key(pool) is not None    # standby NAO foi adotada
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
        st = PoolEntry("__standby:0__", FakeClient("d"), "node-0", 0)
        pool.entries["__standby:0__"] = st
        e = PoolEntry("conv:old", FakeClient("d"), "node-1", 1)
        pool.entries["conv:old"] = e
        st.last_used = time.monotonic() - 2.0
        e.last_used = time.monotonic() - 2.0
        monkeypatch.setenv("MUSE_IDLE_CLOSE", "1")
        await pool._close_idle()
        assert "conv:old" not in pool.entries
        assert "__standby:0__" in pool.entries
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


# ---------------------------------------------------------------------
# Cobertura pedida no review gemini (2a rodada): abort de consumidor no
# meio do drain de fresh orphans (baixa 9) e deadline global durante o
# tail (baixa 10).

def test_continue_turn_abort_no_meio_dos_fresh_libera_restantes():
    # baixa 9: consumidor fecha o generator entre 2 fresh orphans — os
    # NAO entregues recebem invoke_result(iid, None) em background
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        # enfileira 2 orphans FRESH (capturados agora)
        c._orphan_capture(7, _chunk(7, _invoke_line("f1", "read")).body)
        c._orphan_capture(7, _chunk(7, _invoke_line("f2", "shell")).body)

        # consumidor aborta no 1o evento
        agen = c.continue_turn("sid-a", [])
        got = []
        async for ev in agen:
            got.append(ev)
            break
        await agen.aclose()
        await asyncio.sleep(0.05)
        # o consumidor so viu o f1; o f2 liberado em bg
        assert [e["payload"]["invoke_id"] for e in got] == ["f1"]
        # muse M5: APENAS os nao-yieldados sao liberados — f1 pode estar
        # EXECUTANDO no cliente; result_unknown sobre invoke em curso
        # induz retry/duplicacao
        assert sent == ["f2"]
        assert c.cancel_calls == []  # outcome ficou "invoke" — sem cancel
    asyncio.run(go())


def test_continue_turn_final_sem_texto_com_presentation_fecha():
    # muse ALTA 1: done final que e SO anexo (transcript vazio) ou que
    # repete o pre_text — saw_presentation fecha o turno sem esperar o
    # idle timeout (que cancelaria a geracao no finally)
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", [],
                                            pre_text="texto anterior"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        # done final SEM texto no transcript (so o anexo)
        await w.queue.put(_chunk(7, _done_msg("completed")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
        assert c.cancel_calls == []
    asyncio.run(go())


def test_orphan_release_falha_tira_do_dedup():
    # muse M5: invoke_result NAO levanta em status != 200 (so loga) —
    # release que falha tem que remover o iid do _orphan_seen, senao o
    # reenvio do backend fica dedupado sem resposta (hang 125s de volta)
    async def go():
        c = _fake_client_chat()

        async def fake_invoke_falho(inv_id, payload):
            return {"status": 500, "body": "err"}

        c.invoke_result = fake_invoke_falho
        # 10 orphans: 2 evictados por overflow, release com 500
        for n in range(10):
            c._orphan_capture(7, _chunk(7, _invoke_line(f"i{n}",
                                                        "read")).body)
        for _ in range(40):
            if "i0" not in c._orphan_seen:
                break
            await asyncio.sleep(0.01)
        assert "i0" not in c._orphan_seen
        assert "i1" not in c._orphan_seen
        # reenvio do backend recaptura (dedup liberado)
        c._orphan_capture(7, _chunk(7, _invoke_line("i0", "read")).body)
        ids = [ev["payload"]["invoke_id"] for _, ev in c._orphan_invokes]
        assert "i0" in ids
        await asyncio.sleep(0.05)
    asyncio.run(go())


def test_chat_deadline_global_durante_tail_normaliza_done():
    # baixa 10: deadline global estoura durante o tail -> outcome="done"
    # (turno ja rodou) — _cancel_chat NAO pode disparar
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []
        # timeout global curtissimo (deadline do while do chat)
        import muse.client as mc

        orig = mc.CHAT_TIMEOUT_DEFAULT
        mc.CHAT_TIMEOUT_DEFAULT = 0.2
        try:
            async def consume():
                async for ev in c.chat("sid-a", "gere"):
                    got.append(ev)

            task = asyncio.create_task(consume())
            w = await _await_waiter(holder)
            await w.queue.put(_chunk(7, _task_status("running")))
            await w.queue.put(_chunk(
                7, _done_msg("completed", "Vou gerar.", "commentary")))
            # nada mais chega: deadline global estoura no tail
            await asyncio.wait_for(task, timeout=5)
        finally:
            mc.CHAT_TIMEOUT_DEFAULT = orig
        assert "delta.message_done" not in [e.get("event") for e in got]
        assert c.cancel_calls == []  # outcome normalizado pra done
        assert c.send_calls.count("/chat/stream") == 1  # nunca reenviou
    asyncio.run(go())


# ---------------------------------------------------------------------
# Fixes da 3a rodada (gemini sobre 9106fa9) + cobertura faltante.

def test_continue_turn_segundo_comentario_sem_task_fica_grace():
    # gemini media 1: `or tail_deadline is not None` promovia o 2o
    # commentary SEM task pro teto de 120s — tem que renovar o GRACE
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_GRACE_S = 0.3
        c.TAIL_QUIET_S = 0.4
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        # dois commentary SEGUIDOS sem task.status nenhum
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.05)
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Ainda...", "commentary")))
        await asyncio.sleep(0.05)
        # nada mais: fecha pelo GRACE (0.3s), nao pelo teto/quiet
        await asyncio.wait_for(task, timeout=3)
        names = [e.get("event") for e in got]
        assert names.count("media.commentary") == 2  # 1 por done engolido
        assert "delta.message_done" not in names
        assert c.cancel_calls == []
        # continue_turn nao envia /chat/stream — so o log prova o grace
    asyncio.run(go())


def test_continue_turn_reset_durante_tail_fecha_sem_reenvio():
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        # tail: conn caiu -> fecha SEM reconnect/reenvio/cancel
        # (continue_turn nao envia /chat/stream — so o cancel prova)
        assert c.cancel_calls == []
        assert "delta.message_done" not in [e.get("event") for e in got]
    asyncio.run(go())


def test_chat_noise_de_protocolo_nao_estende_quiet_do_tail():
    # gemini cobertura 4: sessions.updated/approvals/model_lock nao
    # estendem o quiet (so task.status/agent.status/delta.*)
    async def go():
        c = _fake_client_chat()
        c.TAIL_QUIET_S = 0.4
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        # noise continuo de protocolo no meio do tail
        for _ in range(6):
            await w.queue.put(_chunk(
                7, json.dumps({"type": "event", "event": "sessions.updated",
                               "payload": {"session_id": "sid-a",
                                           "x": 1}})))
            await asyncio.sleep(0.08)
        # quiet 0.4s esgotou apesar do noise continuo
        await asyncio.wait_for(task, timeout=5)
        assert "delta.message_done" not in [e.get("event") for e in got]
    asyncio.run(go())


def test_orphan_unsee_respeita_marca_da_recaptura():
    # gemini baixa 4: release tardio falhando NAO pode limpar a marca de
    # uma recaptura posterior (ts diferente)
    async def go():
        c = _fake_client_chat()

        async def fake_invoke_falho(inv_id, payload):
            return {"status": 500, "body": "err"}

        c.invoke_result = fake_invoke_falho
        c._orphan_capture(7, _chunk(7, _invoke_line("i0", "read")).body)
        ts_orig = c._orphan_seen["i0"]
        # recaptura "nova" sobrescreve a marca (reenvio apos pop externo)
        c._orphan_seen["i0"] = ts_orig + 999.0
        c._orphan_unsee("i0", "teste", ts=ts_orig)
        # marca NOVA preservada — ts nao casou
        assert c._orphan_seen.get("i0") == ts_orig + 999.0
        # sem ts: remove incondicional (legacy/call direto)
        c._orphan_unsee("i0", "teste")
        assert "i0" not in c._orphan_seen
        await asyncio.sleep(0.05)
    asyncio.run(go())


def test_orphan_stale_release_falho_tira_do_dedup():
    # gemini cobertura 2: caminho stale do _drain_orphans
    async def go():
        c = _fake_client_chat()

        async def fake_invoke_falho(inv_id, payload):
            return {"status": 500, "body": "err"}

        c.invoke_result = fake_invoke_falho
        c._orphan_capture(7, _chunk(7, _invoke_line("velho", "read")).body)
        # envelhece alem do TTL — fila E marca do seen (producao: mesma ts)
        ts, ev = c._orphan_invokes[0]
        aged = ts - (c.ORPHAN_TTL_S + 5.0)
        c._orphan_invokes[0] = (aged, ev)
        c._orphan_seen["velho"] = aged
        await c._drain_orphans("sid-a")
        for _ in range(40):
            if "velho" not in c._orphan_seen:
                break
            await asyncio.sleep(0.01)
        assert "velho" not in c._orphan_seen
    asyncio.run(go())


# ---------------------------------------------------------------------
# _done_is_commentary (muse M1): unidade pura.

def test_done_is_commentary_unitario():
    from muse.client import _done_is_commentary

    def ev(messages):
        return {"payload": {"transcript": {"messages": messages}}}

    # so a ultima mensagem conta (cumulativo)
    assert _done_is_commentary(ev([
        {"role": "user", "content": [{"type": "text", "text": "gere"}]},
        {"role": "assistant", "content": [
            {"type": "text", "text": "Vou gerar.", "recipient": "commentary"}]},
    ])) is True
    # content nao-texto nao vota
    assert _done_is_commentary(ev([
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t1"},
            {"type": "text", "text": "Vou gerar.", "recipient": "commentary"}]},
    ])) is True
    # ultima com texto de outro recipient -> False
    assert _done_is_commentary(ev([
        {"role": "assistant", "content": [
            {"type": "text", "text": "Vou gerar.", "recipient": "commentary"}]},
        {"role": "assistant", "content": [
            {"type": "text", "text": "Pronto."}]},
    ])) is False
    # so contents nao-texto -> False (nada votou)
    assert _done_is_commentary(ev([
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t"}]},
    ])) is False
    # malformed
    assert _done_is_commentary(ev(["nao-dict"])) is False
    assert _done_is_commentary({"payload": {"transcript":
                                        {"messages": "nao-lista"}}}) is False
    assert _done_is_commentary({"payload": {}}) is False


# ---------------------------------------------------------------------
# 4a rodada: muse M2 (teto one-shot), A2 (pre_text repetido), B1
# (_transcript_text / nome de evento), gemini B2.

def test_chat_running_repetido_nao_renova_teto_do_tail():
    # muse M2: running repete a cada ~7s na geracao — o upgrade do tail e
    # ONE-SHOT (tail_full); sem a flag, renovar sempre = teto infinito
    async def go():
        c = _fake_client_chat()
        c.MEDIA_TAIL_MAX_S = 0.5
        c.TAIL_QUIET_S = 30.0  # quiet alto: so o TETO pode fechar
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        t0 = time.monotonic()
        for _ in range(20):
            if task.done():
                break
            await w.queue.put(_chunk(7, _task_status("running")))
            await asyncio.sleep(0.1)
        await asyncio.wait_for(task, timeout=5)
        dt = time.monotonic() - t0
        # fechou pelo TETO (~0.5s), nao pelo quiet (30s) nem pelo loop
        # de running — upgrade nao renovou o deadline
        assert dt < 2.0
        assert "delta.message_done" not in [e.get("event") for e in got]
    asyncio.run(go())


def test_continue_turn_final_repetindo_pre_text_com_presentation_nao_reemite():
    # muse A2: final com tr_text == pre_text (repetiu o preambulo) NAO
    # pode virar synthetic — o preambulo era deliver da rodada ANTERIOR
    # e o markdown ja divergiu o reannouncer
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn(
                    "sid-a", [], pre_text="Vou gerar."):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        await w.queue.put(_chunk(7, _presentation_line()))
        # done final repetindo o pre_text (o novo e so o anexo)
        await w.queue.put(_chunk(7, _done_msg("completed", "Vou gerar.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert "delta.presentation" in names
        texts = [e["payload"].get("text") for e in got
                 if e.get("event") == "delta.text_append"]
        assert "Vou gerar." not in texts
        assert c.cancel_calls == []
    asyncio.run(go())


def test_transcript_text_shape_inesperado_devolve_vazio():
    # muse B1: o vizinho do _done_is_commentary nao pode derrubar o
    # generator (o finally cancelaria a geracao em curso)
    from muse.client import _transcript_text

    assert _transcript_text({"payload": {"transcript": ["x"]}}) == ""
    assert _transcript_text(
        {"payload": {"transcript": {"messages": {"a": 1}}}}) == ""
    assert _transcript_text(
        {"payload": {"transcript": {"messages": ["str"]}}}) == ""
    assert _transcript_text({"payload": {
        "transcript": {"messages": [
            {"role": "assistant",
             "content": [{"type": "text", "text": 7}]}]}}}) == ""
    assert _transcript_text({"payload": {
        "transcript": {"messages": [
            {"role": "assistant", "content": {"a": 1}}]}}}) == ""
    assert _transcript_text({"payload": {}}) == ""
    assert _transcript_text({"payload": {
        "transcript": {"messages": [
            {"role": "assistant",
             "content": [{"type": "text", "text": "ok"}]}]}}}) == "ok"


def test_chat_evento_com_nome_nao_string_nao_derruba():
    # muse B1: name.startswith("delta.") com event nao-string
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, json.dumps(
            {"type": "event", "event": 123, "payload": {"x": 1}})))
        await w.queue.put(_chunk(7, _done_msg("completed", "ok")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert "delta.message_done" in names
        assert 123 not in names
    asyncio.run(go())


def _done_msg_resources():
    return json.dumps({"type": "event", "event": "delta.message_done",
                       "payload": {"status": "completed",
                                   "resources": [{
                                       "kind": "image", "label": "x",
                                       "mime_type": "image/webp",
                                       "metadata": json.dumps({
                                           "variants": {"original":
                                                        "https://vm/x.webp"},
                                           "size_bytes": 10})}],
                                   "transcript": {"messages": [
                                       {"role": "assistant",
                                        "content": []}]}}})


def test_continue_turn_final_sem_texto_com_resources_fecha():
    # muse M4 (validacao fase 2): done final SEM texto novo e SEM
    # presentation mas COM resources[] (anexo so no done) — o fallback do
    # server precisa VER esse done; antes a continuacao engolia e esperava
    # o tail inteiro por nada
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", [],
                                            pre_text="texto anterior"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        # done final: transcript vazio, SEM presentation, COM resources
        await w.queue.put(_chunk(7, _done_msg_resources()))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("delta.message_done") == 1
        assert c.cancel_calls == []
    asyncio.run(go())


def test_continue_turn_done_interrupted_com_resources_nao_fecha():
    # muse M4 (r6): so done COMPLETED com resource de MEDIA fecha —
    # interrupted com resources ficava final prematuro
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", [],
                                            pre_text="texto anterior"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Vou gerar.", "commentary")))
        await asyncio.sleep(0.01)
        # done INTERRUPTED com resources: NAO e final
        await w.queue.put(_chunk(7, _done_msg_resources_interrupted()))
        await asyncio.sleep(0.05)
        assert not task.done(), "continuacao fechou no done interrupted"
        # done final de verdade (texto novo) fecha
        await w.queue.put(_chunk(
            7, _done_msg("completed", "Pronto, imagem gerada.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        # o done interrupted foi engolido (stub branch); so o final
        # verdadeiro fecha — 1 done yieldado
        assert names.count("delta.message_done") == 1
    asyncio.run(go())


def _done_msg_resources_interrupted():
    return json.dumps({"type": "event", "event": "delta.message_done",
                       "payload": {"status": "interrupted",
                                   "resources": [{
                                       "kind": "image", "label": "x",
                                       "mime_type": "image/webp",
                                       "metadata": json.dumps({
                                           "variants": {"original":
                                                        "https://vm/x.webp"},
                                           "size_bytes": 10})}],
                                   "transcript": {}}})


def test_request_full_cap_rejeita_frame_unico_com_end_body():
    # muse M3 (r7): cap era conferido DEPOIS do break de end_body —
    # frame unico maior que o cap vinha "completo"
    import types
    from muse.client import MuseClient

    c = MuseClient.__new__(MuseClient)
    c._waiters = []

    async def noop_restore():
        return None

    async def fake_send(method, path, body=b""):
        return 7

    c._connect_restored = noop_restore
    c._send = fake_send

    async def go():
        task = asyncio.create_task(
            c.request_full("GET", "/media/x", timeout=2, cap=5))
        while not c._waiters:
            await asyncio.sleep(0.01)
        w = c._waiters[0]
        await w.queue.put(types.SimpleNamespace(
            kind="response", status=200, body=b"x" * 10, end_body=True,
            stream_id=7, reset_reason=""))
        return await task

    st, data, complete = asyncio.run(go())
    assert st == 200
    assert len(data) == 10
    assert complete is False  # over cap: nunca "completo"
    assert c._waiters == []  # waiter desregistrado no finally


def test_request_full_end_body_normal_completa():
    import types
    from muse.client import MuseClient

    c = MuseClient.__new__(MuseClient)
    c._waiters = []

    async def noop_restore():
        return None

    async def fake_send(method, path, body=b""):
        return 7

    c._connect_restored = noop_restore
    c._send = fake_send

    async def go():
        task = asyncio.create_task(
            c.request_full("GET", "/media/x", timeout=2, cap=100))
        while not c._waiters:
            await asyncio.sleep(0.01)
        w = c._waiters[0]
        await w.queue.put(types.SimpleNamespace(
            kind="response", status=200, body=b"abc", end_body=True,
            stream_id=7, reset_reason=""))
        return await task

    st, data, complete = asyncio.run(go())
    assert (st, data, complete) == (200, b"abc", True)


# ---------------------------------------------------------------------
# P06 (mapeamento 21/12): espera no pool sob saturacao.

def _satura_recente(pool: ConnPool, n: int) -> None:
    """Satura n/max_conns slots com bloqueios RECENTES (turnos em
    andamento) — fail-fast NAO dispara (last_used < SATURATED_WAIT_S)."""
    pool._free_slots = []
    for i in range(n):
        e = PoolEntry(f"conv:c{i}", FakeClient("dummy"), f"node-{i}", i)
        e.in_flight = 1
        e.last_used = time.monotonic()
        pool.entries[e.key] = e


def test_espera_acorda_quando_blocker_libera_slot(pool):
    # "pool cheio + resposta tardia"/"desconexao em espera": waiter
    # preso no _slot_cond ACORDA quando um bloqueio libera (turno
    # terminou, desconexao fez _drop) — sem 429 prematuro.
    async def go():
        pool.SATURATED_WAIT_S = 5.0
        _satura_recente(pool, 2)
        assert len(pool._free_slots) == 0

        async def waiter():
            async with pool.acquire("conv:nova"):
                return "ok"

        t = asyncio.create_task(waiter())
        await asyncio.sleep(0.05)
        assert not t.done()  # ainda esperando (burst recente, sem fail-fast)
        # bloqueio libera: mesmo caminho de queda de conexao/erro de sessao
        await pool._drop(pool.entries["conv:c0"])
        assert await asyncio.wait_for(t, timeout=5) == "ok"
        # estado consistente: nova entry assumiu o slot liberado, sem
        # duplicidade e com a contagem certa
        assert "conv:nova" in pool.entries
        assert "conv:c0" not in pool.entries
        assert pool.entries["conv:nova"].slot == 0  # slot do c0 liberado
        assert pool._free_slots == []  # c1 e conv:nova ocupam os 2 slots
        st = pool.stats()
        assert st["entries"] == 2  # conv:nova + conv:c1
        # conv:c1 segue em turno (entry manual do teste); conv:nova foi
        # liberada pelo contextmanager
        assert pool.entries["conv:c1"].in_flight == 1
    asyncio.run(go())


def test_waiter_cancelado_nao_vaza_slot(pool):
    # Cancelamento do ESPERADOR (probe com wait_for, shutdown, cliente
    # foi embora): nenhum slot tomado, nenhum envelope criado, pool
    # continua utilizavel e consistente apos a liberacao de um bloqueio.
    async def go():
        pool.SATURATED_WAIT_S = 5.0
        _satura_recente(pool, 2)
        slots_antes = sorted(pool._free_slots)
        entries_antes = dict(pool.entries)

        async def waiter():
            async with pool.acquire("conv:nova"):
                return "ok"

        t = asyncio.create_task(waiter())
        await asyncio.sleep(0.05)
        assert not t.done()
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(t, timeout=5)
        # nada vazou: mesmos slots e entries de antes do cancelamento
        assert sorted(pool._free_slots) == slots_antes
        assert set(pool.entries) == set(entries_antes)
        # pool ainda funciona: libera um bloqueio e adquirie normalmente
        slot_liberado = pool.entries["conv:c0"].slot
        await pool._drop(pool.entries["conv:c0"])
        async with pool.acquire("conv:depois-do-cancel") as e:
            # slot liberado pelo _drop foi reatribuido a nova entry
            assert e.slot == slot_liberado
        assert pool.entries["conv:depois-do-cancel"].in_flight == 0
        # slot voltou p/ lista livre? NAO no release normal: o slot fica
        # com a entry (reuso por chave); so _drop/sweeper/devolucao de
        # falha o recoloca. Sem duplicidade e contagem fechada.
        assert pool._free_slots == []
        assert pool.entries["conv:depois-do-cancel"].slot == slot_liberado
        assert len(pool.entries) == 2  # conv:depois-do-cancel + conv:c1
    asyncio.run(go())
