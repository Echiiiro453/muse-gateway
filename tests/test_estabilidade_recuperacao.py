"""Fatia C: lacunas de recuperacao nao cobertas pela suite anterior.

Foco: timeout sem marcador de truncagem, falha ao reconectar apos POST
ambiguo, invoke_result rejeitado sem done, continuacao truncada (sem
excecao) com gateway_task, outcome_unknown na perna inicial e tmp de
cache de midia apos falha de escrita. Tudo local, sem rede real e sem
processo em segundo plano: harnesses roteirizados de
test_recuperacao_estabilidade e efeitos somente em tmp_path.
"""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from muse.client import MuseError  # noqa: E402
from test_recuperacao_estabilidade import (  # noqa: E402
    SID, TransportHarness, _chunk, _continuation, _done_ev, _event_text,
    _names, _reset, _resp, _run, _text_ev, round_env)  # noqa: F401
from test_turn_policy_repro import (  # noqa: E402
    FINAL, _invoke_events, _tool_body)


def test_chat_idle_timeout_apos_parcial_marca_truncado_sem_reenvio():
    # Reset apos parcial ja emitia delta.stream_truncated; idle timeout
    # fechava so com o parcial, indistinguivel de conclusao limpa.
    h = TransportHarness([[_chunk(_text_ev("parcial "))]])

    async def go():
        events = [ev async for ev in h.client.chat(
            SID, "oi", timeout=5, idle_timeout=0.05)]
        await asyncio.sleep(0.02)  # _cancel_chat agendado no finally
        return events

    events = asyncio.run(go())
    assert _names(events) == ["delta.text_append",
                              "delta.stream_truncated"]
    assert _event_text(events) == "parcial "
    assert events[-1]["payload"]["reason"] == "idle_timeout"
    assert len(h.sends) == 1
    assert h.cancel_calls == [SID]


def test_chat_reset_pre_emissao_e_reconexao_falha_resultado_desconhecido(monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    # O primeiro POST pode ter sido aceito antes do reset. Se a
    # reconexao falha, o erro de reconexao nao pode apagar essa
    # ambiguidade: o chamador precisa de outcome_unknown para nao
    # repetir uma escrita as cegas, e nenhum segundo POST pode sair.
    h = TransportHarness([
        [_reset()],
        [_chunk(_text_ev("NAO DEVE SAIR"), _done_ev())],
    ])

    segredo = "token-ficticio-nao-vazar"
    url_privada = "https://vm-privada.invalid/nao-vazar"

    async def bad_connect(force_new_token=False):
        raise MuseError(f"auth caiu {segredo} {url_privada}", kind="auth")

    h.client.connect = bad_connect
    with pytest.raises(MuseError) as excinfo:
        asyncio.run(h.collect_chat())
    assert excinfo.value.kind == "outcome_unknown"
    assert segredo not in str(excinfo.value)
    assert url_privada not in str(excinfo.value)
    assert excinfo.value.__suppress_context__ is True
    assert len(h.sends) == 1
    assert h.disconnects == 1
    assert h.cancel_calls == []


def test_chat_retry_misto_status_e_reset_respeita_teto_unico(monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    # Politica: status explicito e reset pre-emissao dividem o mesmo
    # teto de 3 POSTs; esgotar com reset no historico e desconhecido,
    # esgotar so com rejeicoes explicitas segue chat_stream/status.
    h = TransportHarness([
        [_resp(503)],
        [_reset()],
        [_reset()],
        [_chunk(_text_ev("NAO DEVE SAIR"), _done_ev())],
    ])
    with pytest.raises(MuseError) as excinfo:
        asyncio.run(h.collect_chat())
    assert excinfo.value.kind == "outcome_unknown"
    assert len(h.sends) == 3

    h2 = TransportHarness([[_resp(503)], [_resp(503)], [_resp(503)],
                           [_chunk(_text_ev(FINAL), _done_ev())]])
    with pytest.raises(MuseError) as excinfo2:
        asyncio.run(h2.collect_chat())
    assert excinfo2.value.kind == "chat_stream"
    assert excinfo2.value.status == 503
    assert len(h2.sends) == 3


def test_continue_idle_timeout_apos_parcial_marca_truncado():
    h = TransportHarness([])

    async def go():
        got = []

        async def consume():
            async for ev in h.client.continue_turn(
                    SID, [("inv-rec-1", "resultado")], pre_text="",
                    timeout=5, idle_timeout=0.05):
                got.append(ev)

        task = asyncio.create_task(consume())
        waiter = await h.wait_waiter()
        waiter.queue.put_nowait(_chunk(_text_ev("parcial "))(0))
        await asyncio.wait_for(task, timeout=5)
        await asyncio.sleep(0.02)
        return got

    events = asyncio.run(go())
    assert _names(events) == ["delta.text_append",
                              "delta.stream_truncated"]
    assert events[-1]["payload"]["reason"] == "idle_timeout"
    assert h.invoke_posts == [("inv-rec-1", "resultado", None)]
    assert h.sends == []
    assert h.cancel_calls == [SID]


def test_continue_invoke_result_rejeitado_sem_done_marca_desconhecido():
    # Excecao no POST com done posterior ja era engolida (P04). O buraco
    # e status != 200 sem nenhum done: a continuacao esperava o idle e
    # fechava vazia, como se nada tivesse sido postado.
    h = TransportHarness([])
    posts = []

    async def rejected(inv_id, payload, error=None):
        posts.append(inv_id)
        return {"status": 503, "body": "err"}

    h.client.invoke_result = rejected

    async def go():
        events = [ev async for ev in h.client.continue_turn(
            SID, [("inv-rec-1", "resultado")], pre_text="",
            timeout=5, idle_timeout=0.05)]
        await asyncio.sleep(0.02)
        return events

    events = asyncio.run(go())
    assert _names(events) == ["delta.stream_truncated"]
    assert events[-1]["payload"]["reason"] == "invoke_result_unknown"
    assert posts == ["inv-rec-1"]  # exatamente uma tentativa, sem retry
    assert h.sends == []
    assert h.cancel_calls == [SID]


def test_gateway_task_continuacao_truncada_sem_excecao_nao_reexecuta(
        round_env):
    # A suite anterior cobria continuacao que LEVANTA. O cliente real,
    # porem, sinaliza queda na continuacao com stream_truncated e
    # retorno normal: confirmar a continuacao nesse caso liberava o
    # retry do mesmo tool_result para abrir turno novo e repetir a
    # ferramenta apos restart do ledger.
    content = "Aplique o efeito uma unica vez"
    task = {"id": "task-rec-truncada", "step": "edit-1",
            "pending_step": "Apply the requested edit"}
    identity = {"user": "executor-rec-truncada", "gateway_task": task}

    async def go():
        round_env.client.chat_script.append(_invoke_events())
        first, _ = await _run(_tool_body(content, **identity))
        assert [call["id"] for call in first["calls"]] == ["inv-policy-1"]
        round_env.client.continue_script.append([{
            "type": "event", "event": "delta.stream_truncated",
            "payload": {"reason": "connection_lost"}}])
        truncated, _ = await _run(_continuation(content, **identity))
        assert truncated["truncated"] is True
        assert not truncated.get("calls")
        chats = len(round_env.client.recorded_chats)
        continues = len(round_env.client.recorded_continues)
        server.state.pop("task_ledger", None)  # restart: verdade do disco
        round_env.client.chat_script.append(_invoke_events("inv-repetido"))
        second, _ = await _run(_continuation(content, **identity))
        return second, chats, continues

    second, chats, continues = asyncio.run(go())
    assert len(round_env.client.recorded_chats) == chats == 1
    assert len(round_env.client.recorded_continues) == continues == 1
    assert not second.get("calls")
    assert second["incomplete"]["action"] == "verify_state"
    assert second["incomplete"]["side_effect_unknown"] is True


def test_gateway_task_outcome_unknown_inicial_nao_reabre_turno(round_env):
    # Sem tool_result na perna inicial, outcome_unknown tambem precisa
    # persistir incerteza: o POST ambiguo pode ter disparado a
    # ferramenta no backend, e o retry identico nao pode reabrir turno.
    task = {"id": "task-rec-desconhecida", "step": "edit-1",
            "pending_step": "Apply the requested edit"}
    body = _tool_body("Work on the disposable file.",
                      user="executor-rec-desconhecida", gateway_task=task)
    round_env.client.chat_script.append(
        [("raise", MuseError("chat: resultado desconhecido",
                               kind="outcome_unknown"))])
    with pytest.raises(MuseError):
        asyncio.run(_run(body))
    server.state.pop("task_ledger", None)  # restart: verdade do disco
    round_env.client.chat_script.append(_invoke_events("write-duplicate"))
    second, _ = asyncio.run(_run(body))
    assert len(round_env.client.recorded_chats) == 1
    assert not second.get("calls")
    assert second["incomplete"]["action"] == "verify_state"
    assert second["incomplete"]["side_effect_unknown"] is True


def test_cache_midia_falha_no_replace_preserva_antigo_e_remove_tmp(
        tmp_path, monkeypatch):
    # _media_cache_write era o unico writer atomico sem cleanup: falha
    # de write/replace deixava .tmp orfao ate o boot e, em falhas
    # repetidas, acumulava lixo no cache.
    cache = tmp_path / "cache" / "abc.bin"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"antigo")

    def boom(self, target):
        raise OSError("replace bloqueado")

    monkeypatch.setattr(Path, "replace", boom)
    with pytest.raises(OSError):
        server._media_cache_write(cache, b"novo-conteudo")
    assert cache.read_bytes() == b"antigo"
    assert list(cache.parent.glob("*.tmp")) == []

    monkeypatch.undo()
    server._media_cache_write(cache, b"novo-conteudo")
    assert cache.read_bytes() == b"novo-conteudo"
    assert list(cache.parent.glob("*.tmp")) == []


def test_close_idle_last_used_invalido_nao_interrompe_limpeza(
        round_env, monkeypatch):
    # Sweeper: last_used invalido/NaN/inf em sessions e na entry nao
    # pode cair no except geral e preservar lixo/locks para sempre;
    # sessao ativa (in_flight/pending) segue protegida.
    monkeypatch.setenv("MUSE_IDLE_CLOSE", "900")
    pool = server.state["pool"]

    def entry(key, last_used, in_flight=0, pending=()):
        e = server.PoolEntry(key, round_env.client("dummy"), None, None)
        e.last_used = last_used
        e.in_flight = in_flight
        e.pending_invoke_ids.update(pending)
        pool.entries[key] = e
        return e

    ativa = entry("conv:ativa", "ontem", in_flight=1)
    pendente = entry("conv:pendente", float("inf"), pending={"inv-1"})
    lixo = entry("conv:lixo", float("nan"))
    fresca = entry("conv:fresca", server.time.monotonic())
    agora = server.time.time()
    server.state["sessions"] = {
        "ativa": {"sid": "s-ativa", "last_used": "ontem"},
        "pendente": {"sid": "s-pend", "last_used": None},
        "lixo": {"sid": "s-lixo", "last_used": float("nan")},
        "infinita": {"sid": "s-inf", "last_used": float("inf")},
        "morta": {"sid": "s-morta",
                  "last_used": agora - server.SESSION_RESUME_TTL_S - 1},
        "fresca": {"sid": "s-fresca", "last_used": agora},
    }

    async def go():
        vivo = asyncio.Lock()
        await vivo.acquire()
        server.state["conv_locks"] = {
            "orfao": asyncio.Lock(), "ativa": asyncio.Lock(),
            "vivo": vivo}
        pool._init_locks["conv:sumiu"] = asyncio.Lock()
        await pool._close_idle()
        vivo.release()

    asyncio.run(go())
    assert set(server.state["sessions"]) == {"ativa", "pendente", "fresca"}
    assert pool.entries["conv:ativa"] is ativa
    assert pool.entries["conv:pendente"] is pendente
    assert pool.entries["conv:fresca"] is fresca
    assert "conv:lixo" not in pool.entries
    assert lixo.client._closed is True
    assert set(server.state["conv_locks"]) == {"ativa", "vivo"}
    assert pool._init_locks == {}
