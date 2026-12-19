"""open_session: drain do delta.message_done residual do throwaway.

Corrida (compactacao, 19/12/2026): open_session materializava a sessao
com turno "ok", cancelava e devolvia o sid sem absorver o
message_done interrupted vazio que o cancel emite. O primeiro
consumidor real (chat_events da compactacao, sem retry-vazio) via
esse done como fim de turno vazio -> HTTP 502 em ~1,5s (3/7 reais).
No fluxo normal a standby pre-aquecida + retry-vazio mascaravam.

Harness igual ao do test_commentary.py: MuseClient real com rede
fakeada; o "reader" e simulado fazendo broadcast do frame para todos
os waiters registrados (mesma semantica do _reader_loop), entao um
frame so alcanca quem ja estava registrado quando foi emitido.
"""
import asyncio
import json
import sys
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from muse.client import MuseClient, MuseError  # noqa: E402

CHAT_STREAM = 7
SUB_STREAM = 9


def _chunk(stream_id, *lines):
    return types.SimpleNamespace(
        kind="body_chunk", stream_id=stream_id, reset_reason=None,
        body=("\n".join(lines) + "\n").encode())


def _done_line(sid=None, status="interrupted", text=None):
    content = ([{"type": "text", "text": text}] if text else [])
    payload = {"status": status,
               "transcript": {"messages": [
                   {"role": "assistant", "content": content}]}}
    if sid is not None:
        payload["session_id"] = sid
    return json.dumps({"type": "event",
                       "event": "delta.message_done",
                       "payload": payload})


def _broadcast(c, resp):
    """Simula o _reader_loop: oferece o frame a todos os waiters."""
    for w in list(c._waiters):
        if w.matches(resp):
            w.offer(resp)

def _fake_client(*, on_cancel=None, on_subscribe=None,
                 drain_timeout=1.0, drain_quiet=0.05):
    """MuseClient com connect/stream/cancel/subscribe fakeados.

    on_cancel(c, sid) / on_subscribe(c, sid): hooks sync ou async
    chamados no POST /chat/cancel e no subscribe — e onde cada teste
    emite (ou nao) o done residual, no timing que quer simular.
    """
    c = MuseClient("dummy")
    c.OPEN_SESSION_DRAIN_TIMEOUT_S = drain_timeout
    c.OPEN_SESSION_DRAIN_QUIET_S = drain_quiet
    c.calls = []

    async def noop(*args, **kwargs):
        pass

    async def fake_send(method, path, body, timeout=30):
        c.calls.append(path)
        return CHAT_STREAM

    async def fake_await_response(stream_id, timeout=20, w=None):
        return types.SimpleNamespace(kind="response", status=200,
                                     body=b"", reset_reason=None,
                                     stream_id=stream_id)

    async def fake_request(method, path, body=b"", timeout=60.0,
                           _retry=True):
        c.calls.append(path)
        sid = json.loads(body)["session_id"]
        if on_cancel is not None:
            r = on_cancel(c, sid)
            if asyncio.iscoroutine(r):
                await r
        return 200, b""

    async def fake_subscribe(sid):
        c.calls.append("subscribe")
        c._subscribed.add(sid)
        c._stream_to_session[SUB_STREAM] = sid
        if on_subscribe is not None:
            r = on_subscribe(c, sid)
            if asyncio.iscoroutine(r):
                await r

    c.connect = noop
    c._disconnect = noop
    c._send = fake_send
    c._await_response = fake_await_response
    c.request = fake_request
    c.subscribe = fake_subscribe
    return c


def _assert_next_consumer_sees_nothing(c):
    """Waiter registrado depois do open_session (1o turno real):
    nenhum residual pode estar esperando por ele, e o waiter do
    drain nao pode ter ficado pendurado."""
    assert c._waiters == []
    consumer = c._register(lambda r: True)
    try:
        assert consumer.queue.empty()
    finally:
        c._unregister(consumer)

# (a) residual emitido logo apos o cancel (antes do subscribe) e
# absorvido e nao aparece para o proximo consumidor.
def test_residual_no_cancel_e_absorvido():
    async def go():
        def emit(c, sid):
            _broadcast(c, _chunk(CHAT_STREAM, _done_line(sid)))
        c = _fake_client(on_cancel=emit)
        sid = await asyncio.wait_for(c.open_session(), timeout=5)
        assert sid in c._subscribed
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())


# (a2) timing observado na compactacao: residual so chega depois do
# subscribe (subscription nova entrega o done do cancel).
def test_residual_no_subscribe_e_absorvido():
    async def go():
        def emit(c, sid):
            _broadcast(c, _chunk(SUB_STREAM, _done_line(sid)))
        c = _fake_client(on_subscribe=emit)
        await asyncio.wait_for(c.open_session(), timeout=5)
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())


# (a3) residual sem session_id no payload (shape interrupted+vazio,
# como nos fakes de chat) tambem e absorvido.
def test_residual_sem_session_id_e_absorvido():
    async def go():
        def emit(c, sid):
            _broadcast(c, _chunk(SUB_STREAM, _done_line()))
        c = _fake_client(on_subscribe=emit)
        await asyncio.wait_for(c.open_session(), timeout=5)
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())


# (a4) copia duplicada tardia (2 subscriptions) dentro da janela
# quieta tambem e absorvida, nao vaza pro consumidor seguinte.
def test_copia_duplicada_tardia_e_absorvida():
    async def go():
        def emit(c, sid):
            _broadcast(c, _chunk(CHAT_STREAM, _done_line(sid)))

            async def dup():
                await asyncio.sleep(0.03)
                _broadcast(c, _chunk(SUB_STREAM, _done_line(sid)))
            asyncio.ensure_future(dup())
        c = _fake_client(on_cancel=emit, drain_quiet=0.2)
        await asyncio.wait_for(c.open_session(), timeout=5)
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())


# done de OUTRA sessao nao encerra o drain cedo: o residual real,
# emitido um pouco depois, ainda e absorvido.
def test_done_de_outra_sessao_nao_encerra_drain():
    async def go():
        def emit(c, sid):
            _broadcast(c, _chunk(SUB_STREAM,
                                 _done_line("outra-sessao")))

            async def real():
                await asyncio.sleep(0.05)
                _broadcast(c, _chunk(SUB_STREAM, _done_line(sid)))
            asyncio.ensure_future(real())
        c = _fake_client(on_cancel=emit)
        await asyncio.wait_for(c.open_session(), timeout=5)
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())

# (b) sem done residual, open_session nao trava alem do timeout
# configurado (backend que nao emite o done).
def test_sem_residual_nao_trava_alem_do_timeout():
    async def go():
        c = _fake_client(drain_timeout=0.05, drain_quiet=0.01)
        t0 = time.monotonic()
        sid = await asyncio.wait_for(c.open_session(), timeout=5)
        elapsed = time.monotonic() - t0
        assert sid
        assert elapsed < 0.5, f"drain estourou o timeout: {elapsed:.2f}s"
        _assert_next_consumer_sees_nothing(c)
    asyncio.run(go())


# (c) cancelamento da task durante o drain nao deixa waiter pendurado.
def test_cancelamento_no_drain_limpa_waiter():
    async def go():
        c = _fake_client(drain_timeout=30.0)  # drain pendurado
        task = asyncio.ensure_future(c.open_session())
        deadline = time.monotonic() + 2
        while "subscribe" not in c.calls:
            assert time.monotonic() < deadline
            await asyncio.sleep(0.005)
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert c._waiters == []
    asyncio.run(go())


# (c2) excecao no cancel (3 tentativas) tambem limpa o waiter.
def test_excecao_no_cancel_limpa_waiter():
    async def go():
        def boom(c, sid):
            raise MuseError("cancel falhou", kind="cancel")
        c = _fake_client(on_cancel=boom)
        with pytest.raises(MuseError):
            await asyncio.wait_for(c.open_session(), timeout=5)
        assert c._waiters == []
    asyncio.run(go())
