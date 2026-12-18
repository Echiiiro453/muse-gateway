"""PREAMBLE-01: regressoes do drop de commentary (MUSE_DROP_COMMENTARY).

O "preambulo" = narracao do harness ("Vou verificar...", fala antes de
tool/media) que chegava como delta.text_append normal. O gate
(_CommentaryGate) segura os chunks iniciais ate uma borda decidir:
invoke/commentary done descartam; done real/presentation/task completed
flusham; safety flush por tempo evita perder texto real.

Unitarios na classe + integracao via chat() (harness igual ao do
test_pool_prewarm.py).
"""
import asyncio
import json
import sys
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from muse.client import MuseClient, _CommentaryGate  # noqa: E402
from muse.turn_policy import Attempt, decide, detect_promise  # noqa: E402

# env default do gate: ON, hold 2.5s. Cada teste que cria gate assume
# isso; testes de tempo encurtam o hold via MUSE_COMMENTARY_HOLD_S.
SID = "sid-a"


def gate(monkeypatch, hold="2.5", enabled="1") -> _CommentaryGate:
    monkeypatch.setenv("MUSE_DROP_COMMENTARY", enabled)
    monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", hold)
    return _CommentaryGate(SID)


def offer(g: _CommentaryGate, text: str):
    return g.offer({"type": "event", "event": "delta.text_append",
                    "payload": {"session_id": SID, "text": text}}, text)


def texts(events) -> str:
    return "".join(e["payload"]["text"] for e in events)


# ---------- unitarios do gate ----------


def test_gate_off_passa_direto(monkeypatch):
    g = gate(monkeypatch, enabled="0")
    ev = {"type": "event", "event": "delta.text_append",
          "payload": {"session_id": SID, "text": "oi"}}
    assert offer(g, "oi") == [ev]  # live, zero mudanca
    assert not g.pending()


def test_gate_segura_e_commentary_done_descarta(monkeypatch):
    g = gate(monkeypatch)
    assert offer(g, "Vou verificar ") == []
    assert offer(g, "o arquivo.") == []
    assert g.pending()
    # commentary done: narracao confirmada — some
    g.commentary_done("Vou verificar o arquivo.")
    assert not g.pending()
    assert g.end_flush(got_text=False) == []


def test_gate_done_real_flusha(monkeypatch):
    g = gate(monkeypatch)
    offer(g, "resposta ")
    offer(g, "real.")
    out = g.final_done()
    assert texts(out) == "resposta real."
    assert not g.pending()
    # gate desarmado: chunks seguintes saem live
    ev = {"type": "event", "event": "delta.text_append",
          "payload": {"session_id": SID, "text": "mais"}}
    assert offer(g, "mais") == [ev]


def test_invoke_edge_descarta_buf_e_stash(monkeypatch):
    g = gate(monkeypatch)
    offer(g, "Vou rodar a ferramenta.")
    g.invoke_edge()
    assert not g.pending()
    assert g.end_flush(got_text=False) == []


def test_stash_preserva_texto_real_de_rodada_mista(monkeypatch):
    # texto antes do 1o running pode ser RESPOSTA REAL (rodada mista:
    # respondeu e vai gerar media). commentary done com transcript
    # DIFERENTE nao pode apagar o stash.
    g = gate(monkeypatch)
    offer(g, "A resposta e 42.")
    g.task_edge("running")  # primeira borda: stash
    offer(g, "Vou gerar a imagem.")
    g.commentary_done("Vou gerar a imagem.")  # narracao confirmada
    # stash divergente preservado; buffer narracao morto
    out = g.end_flush(got_text=False)
    assert texts(out) == "A resposta e 42."


def test_stash_casando_com_transcript_e_apagado(monkeypatch):
    # narracao antes do running + commentary done com o MESMO texto:
    # stash era narracao — apaga (nao vaza preambulo no fim)
    g = gate(monkeypatch)
    offer(g, "Vou gerar a imagem.")
    g.task_edge("running")  # stash
    g.commentary_done("Vou gerar a imagem.")  # casa: apaga stash
    assert g.end_flush(got_text=False) == []


def test_flush_buffer_vazio_nao_desarma(monkeypatch):
    # GPT-2: flush com buffer vazio (task completed sem texto) nao pode
    # desarmar o gate — commentary depois dele segue segurado.
    g = gate(monkeypatch)
    assert g.task_edge("completed") == []  # flush de buffer vazio
    assert offer(g, "narracao.") == []  # ainda segurado
    g.commentary_done("narracao.")
    assert g.end_flush(got_text=False) == []


def test_safety_flush_no_prazo(monkeypatch):
    g = gate(monkeypatch, hold="0.05")
    offer(g, "texto real sem borda")
    time.sleep(0.15)
    out = g.safety_flush()
    assert texts(out) == "texto real sem borda"
    assert g.already_emitted("texto real sem borda")


def test_cap_wait_encurta_wait(monkeypatch):
    g = gate(monkeypatch, hold="1.0")
    assert g.cap_wait(5.0) == 5.0  # buffer vazio: nao encurta
    offer(g, "x")
    w = g.cap_wait(5.0)
    assert 0 < w <= 1.0


def test_delayed_invoke_does_not_leak_promise(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("muse.client.time.monotonic", lambda: clock[0])
    g = gate(monkeypatch, hold="0.05")
    assert offer(g, "Vou testar") == []
    clock[0] += 1
    assert g.safety_flush() == []
    assert g.cap_wait(5) == 5  # No expired-deadline busy loop.
    assert offer(g, " agora.") == []
    g.invoke_edge()
    assert g.end_flush(got_text=False) == []
    assert not g.emitted_txt


def test_held_promise_final_done_preserves_literal_reply(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("muse.client.time.monotonic", lambda: clock[0])
    g = gate(monkeypatch, hold="0.05")
    offer(g, "Vou verificar os dados.")
    clock[0] += 1
    assert g.safety_flush() == []
    assert texts(g.final_done()) == "Vou verificar os dados."


def test_tool_gerund_announcements_wait_for_invoke(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("muse.client.time.monotonic", lambda: clock[0])
    for text in (
        "Chamando a ferramenta registrada para ler a ficha.",
        "Chamando ler_ficha_teste para ref=ABC e seguindo a cadeia.",
        "Escrevendo agora o arquivo completo.",
        "Executando os testes.",
        "Acessando a ficha de teste pelo dispositivo pareado para seguir "
        "a referencia ate a segunda ficha.",
        "Consultando o arquivo solicitado.",
    ):
        g = gate(monkeypatch, hold="0.05")
        offer(g, text)
        clock[0] += 1
        assert g.safety_flush() == [], text
        g.invoke_edge()
        assert g.end_flush(got_text=False) == []


def test_gerund_explanatory_sentence_does_not_trigger_recover():
    text = "Executando o comando acima, o servico reinicia."
    assert detect_promise(text) is False
    attempt = Attempt(text=text, status="completed", tools_available=True)
    assert decide(attempt, attempts_used=0) == ("deliver", "valid_delivery")


def test_useful_result_after_held_promise_can_flush(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("muse.client.time.monotonic", lambda: clock[0])
    g = gate(monkeypatch, hold="0.05")
    offer(g, "Vou testar.")
    clock[0] += 1
    assert texts(offer(g, "\n12 testes passaram.")) == (
        "Vou testar.\n12 testes passaram.")


def test_already_emitted_dedupe(monkeypatch):
    g = gate(monkeypatch, hold="0.01")
    offer(g, "ja saiu")
    time.sleep(0.08)
    g.safety_flush()
    assert g.already_emitted("ja saiu") is True
    assert g.already_emitted("") is True  # vazio = nada novo
    assert g.already_emitted("texto novo do transcript") is False


def test_intermediate_done_repeticao_preambulo(monkeypatch):
    # done intermediario que repete o pre_text do invoke: nao entrega
    # de novo e re-arma o gate
    g = gate(monkeypatch)
    offer(g, "Vou continuar.")
    out = g.intermediate_done("Vou continuar.", "Vou continuar.")
    assert out == []
    assert offer(g, "sequencia.") == []  # re-armado, segue segurado


# ---------- integracao via chat() ----------


def _fake_client_chat():
    c = MuseClient("dummy")
    c._subscribed = {SID}
    c.dedicated = True
    c._gen = 1
    c.INVOKE_GRACE_S = 0.05
    c.send_calls = []
    c.cancel_calls = []

    async def noop(*args, **kwargs):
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
    c._disconnect = noop
    c.connect = noop
    c._after_reconnect = noop
    c._cancel_chat = fake_cancel
    return c


def _spy_waiter(c):
    holder = {}
    orig = c._register

    def spy(pred):
        w = orig(pred)
        holder["w"] = w
        return w

    c._register = spy
    return holder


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
    raise AssertionError("chat() nao registrou waiter")


def _task_status(status):
    return json.dumps({"type": "event", "event": "task.status",
                       "payload": {"status": status}})


def _text_line(text):
    return json.dumps({"type": "event", "event": "delta.text_append",
                       "payload": {"text": text}})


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
                                   "display_text": "Gato",
                                   "data": {"images": [{
                                       "label": "Gato",
                                       "url": "http://x/y.png"}]}}})


def test_chat_narracao_descartada_e_final_entregue(monkeypatch):
    async def go():
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat(SID, "gere"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _task_status("running")))
        await w.queue.put(_chunk(7, _text_line("Vou gerar a imagem."),
                                 _done_msg("completed", "Vou gerar a "
                                           "imagem.", "commentary")))
        await asyncio.sleep(0.02)
        # geracao de media + final real
        await w.queue.put(_chunk(7, _presentation_line()))
        await w.queue.put(_chunk(7, _task_status("completed")))
        await w.queue.put(_chunk(7, _done_msg("completed", "Pronto.")))
        await asyncio.wait_for(task, timeout=5)
        names = [e.get("event") for e in got]
        assert names.count("media.commentary") == 1
        txts = "".join(e["payload"].get("text", "") for e in got
                       if e.get("event") == "delta.text_append")
        assert "Pronto." in txts and "Vou gerar" not in txts
        assert c.cancel_calls == []
    asyncio.run(go())


def test_chat_safety_flush_salva_texto_sem_borda(monkeypatch):
    # narracao segurada sem NENHUMA borda dentro do hold: sai igual
    # (melhor tarde que perdido)
    async def go():
        monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.1")
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat(SID, "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("texto sem borda nenhuma")))
        await asyncio.sleep(0.15)  # > hold 0.1: safety flush
        await w.queue.put(_chunk(7, _done_msg(
            "completed", "texto sem borda nenhuma")))
        await asyncio.wait_for(task, timeout=5)
        txts = "".join(e["payload"].get("text", "") for e in got
                       if e.get("event") == "delta.text_append")
        assert "texto sem borda nenhuma" in txts
    asyncio.run(go())


def test_chat_delayed_invoke_after_hold_drops_promise(monkeypatch):
    async def go():
        monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
        monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat(SID, "teste"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("Vou testar agora.")))
        await asyncio.sleep(0.15)
        leaked = [e for e in got if e.get("event") == "delta.text_append"]
        await w.queue.put(_chunk(7, json.dumps({
            "type": "event", "event": "client.invoke",
            "payload": {"invoke_id": "delayed-1", "command_id": "run_tests",
                        "params_json": "{}"}})))
        await asyncio.wait_for(task, timeout=5)
        assert leaked == []
        assert not [e for e in got if e.get("event") == "delta.text_append"]
        assert len([e for e in got if e.get("event") == "client.invoke"]) == 1
    asyncio.run(go())


def _prepare_continue_client():
    c = _fake_client_chat()
    c._session_chat_stream[SID] = 7
    c._orphan_queue = {}

    async def fake_invoke_result(inv_id, payload):
        return {"status": 200}

    c.invoke_result = fake_invoke_result
    return c


def test_continue_turn_delayed_invoke_after_hold_drops_promise(monkeypatch):
    async def go():
        monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
        monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
        c = _prepare_continue_client()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn(SID, [("inv-0", {"ok": True})]):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("Chamando ler_ficha_teste...")))
        await asyncio.sleep(0.15)
        leaked = [e for e in got if e.get("event") == "delta.text_append"]
        await w.queue.put(_chunk(7, json.dumps({
            "type": "event", "event": "client.invoke",
            "payload": {"invoke_id": "delayed-2", "command_id": "read_file",
                        "params_json": "{}"}})))
        await asyncio.wait_for(task, timeout=5)
        assert leaked == []
        assert not [e for e in got if e.get("event") == "delta.text_append"]
        assert len([e for e in got if e.get("event") == "client.invoke"]) == 1
    asyncio.run(go())


def test_continue_turn_held_promise_flushed_on_final_done(monkeypatch):
    async def go():
        monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
        monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
        c = _prepare_continue_client()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.continue_turn(SID, [("inv-0", {"ok": True})]):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("Vou verificar os dados.")))
        await asyncio.sleep(0.15)
        leaked = [e for e in got if e.get("event") == "delta.text_append"]
        await w.queue.put(_chunk(7, _done_msg(
            "completed", "Vou verificar os dados.")))
        await asyncio.wait_for(task, timeout=5)
        assert leaked == []
        txts = "".join(e["payload"].get("text", "") for e in got
                       if e.get("event") == "delta.text_append")
        assert txts == "Vou verificar os dados."
    asyncio.run(go())


def test_chat_held_promise_flushed_on_idle_timeout(monkeypatch):
    async def go():
        monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
        monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "0.05")
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat(SID, "teste", idle_timeout=0.15):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("Vou testar agora.")))
        await asyncio.wait_for(task, timeout=5)
        txts = "".join(e["payload"].get("text", "") for e in got
                       if e.get("event") == "delta.text_append")
        assert txts == "Vou testar agora."
    asyncio.run(go())


def test_chat_gate_zero_comportamento_antigo(monkeypatch):
    async def go():
        monkeypatch.setenv("MUSE_DROP_COMMENTARY", "0")
        c = _fake_client_chat()
        holder = _spy_waiter(c)
        got = []

        async def consume():
            async for ev in c.chat(SID, "oi"):
                got.append(ev)

        task = asyncio.create_task(consume())
        w = await _await_waiter(holder)
        await w.queue.put(_chunk(7, _text_line("narracao live.")))
        await w.queue.put(_chunk(7, _done_msg("completed",
                                              "narracao live.")))
        await asyncio.wait_for(task, timeout=5)
        # live: chunk sai imediatamente (comportamento pre-gate)
        txts = "".join(e["payload"].get("text", "") for e in got
                       if e.get("event") == "delta.text_append")
        assert "narracao live." in txts
    asyncio.run(go())
