"""P04: quedas por fase na camada de transporte (muse/client.py).

Fases do plano: queda antes do primeiro evento (retry seguro com
reenvio UNICO), depois do texto (parcial + marcador, sem reenvio),
apos invoke na continuacao (fecha normal — efeito entregue 1x) e
durante envio de resultado (engolido com log, sem duplicar POST).

Reaproveita os helpers de rede mockada de test_pool_prewarm (mesmo
padrao: frames direto na queue do waiter, reconnect/cancel espiados).
"""

import asyncio
import json
import time
import types

import websockets

from test_pool_prewarm import (_await_waiter, _chunk, _done_msg,
                               _fake_client_chat, _invoke_line, _spy_waiter)


def test_chat_send_connection_closed_antes_de_evento_reenvia_turno():
    # P04 fase 1 (client.py ~2852): _send INICIAL levanta
    # ConnectionClosed — nada foi emitido nesta tentativa (emitted so
    # vira True apos yield): reconnect + reenvio e SEGURO, e o turno
    # conclui normalmente na 2a tentativa, sem marcador de truncagem.
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        calls = {"n": 0}

        async def flaky_send(method, path, body, timeout=30):
            calls["n"] += 1
            if calls["n"] == 1:
                raise websockets.ConnectionClosed(1006, None)
            c.send_calls.append(path)
            return 7

        c._send = flaky_send
        got = []

        async def consume():
            async for ev in c.chat("sid-a", "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        deadline = time.monotonic() + 2.0
        while calls["n"] < 2:  # espera a 2a tentativa registrar waiter
            assert time.monotonic() < deadline, "nao reconectou/reenviou"
            await asyncio.sleep(0.005)
        w = holder["w"]
        await w.queue.put(_chunk(7, _done_msg("completed", "ok")))
        await asyncio.wait_for(task, timeout=5)
        # reenvio UNICO: 2 tentativas de _send, 1 POST efetivo
        assert calls["n"] == 2
        assert c.send_calls.count("/chat/stream") == 1
        names = [e.get("event") for e in got]
        assert "delta.message_done" in names
        assert "delta.stream_truncated" not in names
        assert c.cancel_calls == []
    asyncio.run(go())


def test_continue_turn_queda_sem_retomada_emite_truncado_e_nao_reenvia():
    # P04 fase 2/3 na CONTINUACAO: reset disconnected fora de grace/tail
    # = sem retomada possivel e SEM reenvio de invoke_results (re-postar
    # duplicaria efeito). Antes do P04 o SSE fechava como stop normal
    # (falso "done") — agora fecha com delta.stream_truncated.
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        sent = []

        async def fake_invoke(inv_id, payload):
            sent.append(inv_id)

        c.invoke_result = fake_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", [("i1", "resultado")]):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await asyncio.sleep(0.01)  # posting dos resultados em background
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names[-1] == "delta.stream_truncated"
        assert "delta.text_append" not in names  # nada foi emitido antes
        # efeito unico: invoke_result postado EXATAMENTE 1x, sem reenvio
        assert sent == ["i1"]
        # continuacao nao re-dispara o turno (nao existe POST de turno)
        assert c.send_calls.count("/chat/stream") == 0
    asyncio.run(go())


def test_continue_turn_queda_apos_texto_emite_texto_e_truncado():
    # P04: mesma fase do RETRY-01 do chat(), agora na continuacao —
    # parcial entregue + marcador, sem reenvio (sem texto duplicado).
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
        await w.queue.put(_chunk(7, json.dumps(
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "parcial "}})))
        await asyncio.sleep(0.01)
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        assert [e.get("event") for e in got] == [
            "delta.text_append", "delta.stream_truncated"]
        assert got[0]["payload"]["text"] == "parcial "
        assert sent == []  # nada a postar; nada duplicado
    asyncio.run(go())


def test_continue_turn_reset_na_grace_pos_invoke_fecha_normal():
    # P04 fase 3 (apos invoke): invoke JA ENTREGUE ao consumidor e a
    # queda chega dentro da grace — fecha com outcome "invoke" (o
    # chamador vai responder com outra continuacao), sem marcador de
    # truncagem (nao ha texto parcial perdido) e sem _cancel_chat.
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        # enfileira 1 orphan FRESH (capturado agora) = invoke entregue
        c._orphan_capture(7, _chunk(7, _invoke_line("i9", "read")).body)
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", []):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await asyncio.sleep(0.02)  # orphan entregue dentro da grace
        await w.queue.put(types.SimpleNamespace(
            kind="reset", stream_id=0, reset_reason="disconnected"))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        # efeito entregue exatamente uma vez
        assert names.count("client.invoke") == 1
        # invoke entregue = fechamento normal (o próximo passo do
        # executor responde via outra continuacao); sem falso done de
        # TEXTO (nao havia texto) e sem marcador de truncagem
        assert "delta.stream_truncated" not in names
        assert c.cancel_calls == []
    asyncio.run(go())


def test_continue_turn_queda_durante_envio_do_resultado_engole_uma_vez():
    # P04 fase 4 (durante envio de resultado): invoke_result falha na
    # camada HTTP — a excecao e engolida COM LOG (client.py ~3312) e o
    # turno segue; NAO existe loop de reenvio (exatamente 1 tentativa
    # por item — reenvio duplicaria o efeito no executor).
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        tentativas = []

        async def falha_invoke(inv_id, payload):
            tentativas.append(inv_id)
            raise RuntimeError("conexao caiu durante o POST do resultado")

        c.invoke_result = falha_invoke
        got = []

        async def consume():
            async for ev in c.continue_turn("sid-a", [("i1", "res")]):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await asyncio.sleep(0.02)  # posting (que falha) roda em bg
        await w.queue.put(_chunk(7, _done_msg("completed", "Pronto.")))
        await asyncio.wait_for(task, timeout=5)
        # exatamente UMA tentativa por item (sem retry de reenvio)
        assert tentativas == ["i1"]
        # o turno segue ate o done real do backend
        assert "delta.message_done" in [e.get("event") for e in got]
    asyncio.run(go())
