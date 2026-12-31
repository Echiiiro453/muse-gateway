"""Falha controlada e recuperacao: transporte, round, midia e journal.

Tudo local: MuseClient real com waiter roteirizado, cliente simulado no
motor de round, _media_fetch substituido e efeitos em tmp_path. Sem rede
real. Testes BUG_* afirmam o comportamento seguro desejado e devem falhar
ate a correcao em producao; nao sao xfail nem asserts forcados.
"""
import asyncio
import copy
import json
import sys
import types
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from muse.client import MuseClient, MuseError  # noqa: E402
from muse.transport import Response  # noqa: E402
from server import ConnPool  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    FINAL, _invoke_events, _text_events, _tool_body)

SID = "sid-a"
VM_URL = ("https://4efdd6e7-bd60-4795-94ac-d30778993b99.metaaivm.com"
          "/media/raw/workspace/imagine_media/recuperacao.webp")
REVIEWER = ("You are now the reviewer. Decida o veredito do objetivo "
            "com base nas evidencias do executor.")
VERDICT = '{"verdict":"continue","reason":"x"}'
BROKEN_VERDICT = '{"verdict":"continue","reason":"Ainda falta ver'


def _ev(name, payload=None):
    return {"type": "event", "event": name, "payload": payload or {}}


def _text_ev(text):
    return _ev("delta.text_append", {"session_id": SID, "text": text})


def _done_ev(status="completed", resources=None):
    payload = {"session_id": SID, "status": status}
    if resources is not None:
        payload["resources"] = resources
    return _ev("delta.message_done", payload)


def _invoke_ev(inv_id="inv-rec-1"):
    return _ev("client.invoke", {"invoke_id": inv_id,
                                 "command_id": "run_tests",
                                 "params_json": "{}"})


def _resp(status):
    return lambda sid: Response(kind="response", stream_id=sid,
                                status=status, body=b"err")


def _reset():
    return lambda sid: Response(kind="reset", stream_id=0,
                                reset_reason="disconnected")


def _chunk(*events):
    body = b"".join((json.dumps(ev) + "\n").encode() for ev in events)
    return lambda sid: Response(kind="body_chunk", stream_id=sid,
                                body=body)


def _raw_chunk(body):
    return lambda sid: Response(kind="body_chunk", stream_id=sid,
                                body=body)


class TransportHarness:
    """MuseClient real; so connect/send/cancel/invoke_result sao fakes."""

    def __init__(self, scripts, commit_file=None):
        self.scripts = deque(scripts)
        self.commit_file = commit_file
        self.sends = []
        self.connects = []
        self.disconnects = 0
        self.cancel_calls = []
        self.invoke_posts = []
        self.waiters = []
        client = MuseClient("dummy-cookies.txt")
        client._subscribed = {SID}
        client.dedicated = True
        client._gen = 1
        client.INVOKE_GRACE_S = 0.05
        self.client = client

        async def noop(*args, **kwargs):
            return None

        async def connect(force_new_token=False):
            self.connects.append(force_new_token)

        async def disconnect(gen=None):
            self.disconnects += 1
            return True

        async def send(method, path, body):
            self.sends.append((method, path, body))
            if self.commit_file is not None:
                with open(self.commit_file, "a", encoding="utf-8") as f:
                    f.write(path + "\n")
            sid = len(self.sends)
            frames = self.scripts.popleft() if self.scripts else []
            for make in frames:
                self.waiters[-1].queue.put_nowait(make(sid))
            return sid

        def register(pred):
            waiter = types.SimpleNamespace(queue=asyncio.Queue())
            self.waiters.append(waiter)
            return waiter

        async def cancel(session_id):
            self.cancel_calls.append(session_id)

        async def invoke_result(invoke_id, payload, error=None):
            self.invoke_posts.append((invoke_id, payload, error))
            if self.commit_file is not None:
                with open(self.commit_file, "a", encoding="utf-8") as f:
                    f.write("invoke-result:" + invoke_id + "\n")
            return {"status": 200, "body": "ok"}

        client._connect_restored = noop
        client.subscribe = noop
        client._after_reconnect = noop
        client.connect = connect
        client._disconnect = disconnect
        client._send = send
        client._register = register
        client._unregister = lambda waiter: None
        client._cancel_chat = cancel
        client.invoke_result = invoke_result

    async def collect_chat(self, **kwargs):
        return [ev async for ev in self.client.chat(SID, "oi", **kwargs)]

    async def wait_waiter(self):
        for _ in range(200):
            if self.waiters:
                return self.waiters[-1]
            await asyncio.sleep(0.005)
        raise AssertionError("waiter nao registrado")


def _names(events):
    return [ev.get("event") for ev in events]


def _event_text(events):
    return "".join((ev.get("payload") or {}).get("text", "")
                   for ev in events
                   if ev.get("event") == "delta.text_append")


def test_status_antes_do_primeiro_conteudo_retry_entrega_uma_vez():
    h = TransportHarness([
        [_resp(503)],
        [_resp(200), _chunk(_text_ev(FINAL), _done_ev())],
    ])
    events = asyncio.run(h.collect_chat())
    assert len(h.sends) == 2
    assert h.connects == [True]
    assert h.disconnects == 1
    assert _event_text(events) == FINAL
    assert _names(events).count("delta.message_done") == 1
    assert h.cancel_calls == []


def test_bug_commit_ambiguo_reset_pre_emissao_retry_limitado_e_desconhecido(
        tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "legacy")
    # Política de compatibilidade (test_pool_prewarm.py::
    # test_chat_reset_disconnected_sem_emissao_reenvia_turno): reset antes
    # de qualquer emissao REENVIA o turno. Risco residual, sem
    # idempotency-key: se o backend ja tinha aceito/commitado o POST
    # (arquivo) antes da queda, o reenvio pode duplicar geracao/ferramenta.
    # O contrato exigivel aqui e retry LIMITADO e, ao esgotar, marcacao
    # explicita de resultado desconhecido para o chamador nao repetir uma
    # escrita as cegas.
    commits = tmp_path / "commits.log"
    h = TransportHarness([
        [_reset()],
        [_chunk(_text_ev(FINAL), _done_ev())],
    ], commit_file=commits)
    events = asyncio.run(h.collect_chat())
    assert commits.read_text(encoding="utf-8").splitlines() == [
        "/chat/stream", "/chat/stream"]
    assert len(h.sends) == 2
    assert _event_text(events) == FINAL
    assert _names(events).count("delta.message_done") == 1
    assert h.cancel_calls == []

    # Esgotamento: teto de 3 POSTs no total (1 + 2 reenvios); um 4o script
    # disponivel nao pode ser consumido.
    commits2 = tmp_path / "commits-esgotado.log"
    h2 = TransportHarness([
        [_reset()],
        [_reset()],
        [_reset()],
        [_chunk(_text_ev("NAO DEVE SAIR"), _done_ev())],
    ], commit_file=commits2)
    with pytest.raises(MuseError) as excinfo:
        asyncio.run(h2.collect_chat())
    assert commits2.read_text(encoding="utf-8").splitlines() == [
        "/chat/stream"] * 3
    assert len(h2.sends) == 3
    assert h2.disconnects == 3
    assert h2.connects == [True, True, True]
    assert h2.cancel_calls == []
    exc = excinfo.value
    assert (getattr(exc, "side_effect_unknown", False) is True
            or getattr(exc, "kind", None) == "outcome_unknown"
            or "desconhecid" in str(exc).lower()), (
        "retry esgotado apos POST possivelmente commitado tem que marcar "
        "resultado desconhecido; veio kind=%r msg=%r" % (exc.kind, str(exc)))


def test_reset_depois_de_parcial_sse_trunca_sem_reenvio():
    h = TransportHarness([
        [_chunk(_text_ev("parcial ")), _reset()],
        [_chunk(_text_ev("NAO DEVE SAIR"), _done_ev())],
    ])
    events = asyncio.run(h.collect_chat())
    assert _names(events) == ["delta.text_append",
                              "delta.stream_truncated"]
    assert _event_text(events) == "parcial "
    assert len(h.sends) == 1
    assert h.cancel_calls == []


def test_reset_depois_de_invoke_nao_duplica_ferramenta():
    h = TransportHarness([
        [_chunk(_invoke_ev()), _reset()],
        [_chunk(_invoke_ev("inv-duplicado"))],
    ])
    events = asyncio.run(h.collect_chat())
    invokes = [ev for ev in events if ev.get("event") == "client.invoke"]
    assert [ev["payload"]["invoke_id"] for ev in invokes] == ["inv-rec-1"]
    assert len(h.sends) == 1
    assert h.cancel_calls == []


def test_ndjson_partido_duplicado_e_malformado_recupera():
    line = (json.dumps(_text_ev(FINAL)) + "\n").encode()
    cut = len(line) // 2
    done = (json.dumps(_done_ev()) + "\n").encode()
    h = TransportHarness([[
        _raw_chunk(line[:cut]),
        _raw_chunk(line[cut:] + line + b"{linha-quebrada\n" + done),
    ]])
    events = asyncio.run(h.collect_chat())
    assert _event_text(events) == FINAL
    assert _names(events).count("delta.text_append") == 1
    assert _names(events).count("delta.message_done") == 1
    assert len(h.sends) == 1


def test_continue_commit_reset_antes_do_conteudo_nao_reposta(tmp_path):
    commits = tmp_path / "invoke-commits.log"
    h = TransportHarness([], commit_file=commits)

    async def go():
        got = []

        async def consume():
            async for ev in h.client.continue_turn(
                    SID, [("inv-rec-1", "resultado")], pre_text=""):
                got.append(ev)

        task = asyncio.create_task(consume())
        waiter = await h.wait_waiter()
        for _ in range(200):
            if h.invoke_posts:
                break
            await asyncio.sleep(0.005)
        waiter.queue.put_nowait(_reset()(0))
        await asyncio.wait_for(task, timeout=5)
        await asyncio.sleep(0.02)
        return got

    events = asyncio.run(go())
    assert h.invoke_posts == [("inv-rec-1", "resultado", None)]
    assert commits.read_text(encoding="utf-8").splitlines() == [
        "invoke-result:inv-rec-1"]
    assert "delta.stream_truncated" in _names(events)
    assert h.sends == []


# ----------------------------------------------------------------------
# Motor de round com cliente simulado + journal em tmp_path
# ----------------------------------------------------------------------

class ScriptedClient:
    chat_script = deque()
    continue_script = deque()
    recorded_chats = []
    recorded_continues = []
    forgotten = []
    cancelled = []
    _sid_seq = 0

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self._vm_id = vm_id or "vm-recuperacao-test"
        self._closed = False
        self._gen = 1
        self._reg_lock = asyncio.Lock()
        self._reg_gen = None
        self._reg_commands = None
        self.ws = types.SimpleNamespace(
            state=types.SimpleNamespace(name="OPEN"))

    @classmethod
    def reset(cls):
        cls.chat_script.clear()
        cls.continue_script.clear()
        cls.recorded_chats.clear()
        cls.recorded_continues.clear()
        cls.forgotten.clear()
        cls.cancelled.clear()
        cls._sid_seq = 0

    async def connect(self, force_new_token=False):
        self._closed = False

    async def close(self):
        self._closed = True

    async def open_session(self):
        ScriptedClient._sid_seq += 1
        return "sid-rec-%d" % ScriptedClient._sid_seq

    def forget_session(self, session_id):
        ScriptedClient.forgotten.append(session_id)

    async def _register_device_commands_impl(self, wanted, node_id=None,
                                             display_name=None):
        return {"ok": True}

    async def _cancel_chat(self, session_id):
        ScriptedClient.cancelled.append(session_id)

    async def _replay(self, events):
        for ev in events:
            if isinstance(ev, tuple) and ev and ev[0] == "delay":
                await asyncio.sleep(ev[1])
            elif isinstance(ev, tuple) and ev and ev[0] == "raise":
                raise ev[1]
            else:
                yield ev

    async def chat(self, session_id, prompt, items=None):
        ScriptedClient.recorded_chats.append(
            {"session_id": session_id, "prompt": prompt, "items": items})
        events = (list(ScriptedClient.chat_script.popleft())
                  if ScriptedClient.chat_script else _text_events(FINAL))
        async for ev in self._replay(events):
            yield ev

    async def continue_turn(self, session_id, invoke_results,
                            pre_text=""):
        ScriptedClient.recorded_continues.append(
            {"session_id": session_id,
             "invoke_results": list(invoke_results),
             "pre_text": pre_text})
        events = (list(ScriptedClient.continue_script.popleft())
                  if ScriptedClient.continue_script
                  else _text_events(FINAL))
        async for ev in self._replay(events):
            yield ev


class FakeRequest:
    def __init__(self, gone=False):
        self.headers = {}
        self.gone = gone

    async def is_disconnected(self):
        return self.gone


@pytest.fixture()
def round_env(monkeypatch, tmp_path):
    ScriptedClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    monkeypatch.delenv("MUSE_TURNS_JOURNAL", raising=False)
    monkeypatch.setattr(server, "MuseClient", ScriptedClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: ["node-%d" % i for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE",
                        tmp_path / "sessions.json")
    monkeypatch.setattr(server, "TASK_STATE_FILE",
                        tmp_path / "tasks.json")
    monkeypatch.setattr(server, "_state_file",
                        lambda name: tmp_path / name)
    saved_state = dict(server.state)
    saved_rescue = dict(server._RESCUE)
    saved_policy = copy.deepcopy(server._TURN_POLICY)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": "k-recuperacao-test-1234567890",
        "port": 18081, "session": "auto",
        "cookies_file": "dummy-cookies.txt", "sessions": {},
        "pending_invokes": {}, "command_names": {},
        "conv_locks": {}, "pool": pool, "media_proxy": False,
        "media_map": {}, "media_persist": False,
    })
    env = types.SimpleNamespace(client=ScriptedClient, tmp=tmp_path,
                                journal=tmp_path / "turns_journal.jsonl")
    try:
        yield env
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved_state)
        server._RESCUE.clear()
        server._RESCUE.update(saved_rescue)
        server._TURN_POLICY.clear()
        server._TURN_POLICY.update(saved_policy)


async def _run(body, request=None, result=None):
    result = {} if result is None else result
    items = []
    async for item in server.run_chat_round(
            request or FakeRequest(), body, "openai", result):
        items.append(item)
    return result, items


def _journal(env):
    if not env.journal.exists():
        return []
    return [json.loads(line) for line in
            env.journal.read_text(encoding="utf-8").splitlines()]


def _streamed(items):
    return "".join(value for kind, value in items if kind == "text")


def _continuation(content, inv_id="inv-policy-1", **extra):
    body = _tool_body(content, **extra)
    body["messages"] = [
        {"role": "user", "content": content},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": inv_id, "type": "function",
            "function": {"name": "run_tests", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": inv_id,
         "content": "efeito aplicado e conferido"},
    ]
    return body


def test_falha_antes_do_primeiro_conteudo_sem_retry_journal_fecha(round_env):
    round_env.client.chat_script.append(
        [("raise", MuseError("backend 503", status=503,
                              kind="chat_stream"))])
    with pytest.raises(MuseError):
        asyncio.run(_run(_tool_body("Rode recuperacao antes")))
    assert len(round_env.client.recorded_chats) == 1
    events = _journal(round_env)
    assert [ev["ev"] for ev in events] == ["start", "end"]
    assert events[0]["id"] == events[1]["id"]
    assert events[1]["ok"] is False
    assert server._journal_orphans(round_env.journal) == []


def test_falha_depois_de_parcial_sem_recuperacao_duplicada(round_env):
    async def go():
        items = []
        result = {}
        agen = server.run_chat_round(
            FakeRequest(), _tool_body("Rode recuperacao depois"),
            "openai", result)
        with pytest.raises(MuseError):
            async for item in agen:
                items.append(item)
        return result, items

    round_env.client.chat_script.append([
        {"type": "event", "event": "delta.text_append",
         "payload": {"text": "parcial conferido "}},
        ("raise", MuseError("queda", status=503, kind="chat_stream")),
    ])
    _result, items = asyncio.run(go())
    assert _streamed(items).count("parcial conferido") == 1
    assert len(round_env.client.recorded_chats) == 1
    events = _journal(round_env)
    assert [ev["ev"] for ev in events] == ["start", "end"]
    assert events[1]["ok"] is False
    assert server._journal_orphans(round_env.journal) == []


def test_ferramenta_commit_sem_confirmacao_restart_nao_reexecuta(round_env):
    task = {"id": "task-rec", "step": "edit-1",
            "pending_step": "Apply the requested edit"}
    body = _tool_body("Work on the disposable file.",
                      user="executor-rec", gateway_task=task)
    round_env.client.chat_script.append(_invoke_events("write-1"))
    first, _ = asyncio.run(_run(body))
    assert [call["id"] for call in first["calls"]] == ["write-1"]
    # Restart do ledger em memoria: a verdade tem que vir de tasks.json.
    server.state.pop("task_ledger", None)
    round_env.client.chat_script.append(_invoke_events("write-duplicate"))
    second, _ = asyncio.run(_run(body))
    assert len(round_env.client.recorded_chats) == 1
    assert not second.get("calls")
    assert second["incomplete"]["action"] == "verify_state"
    assert second["incomplete"]["side_effect_unknown"] is True
    tasks_file = round_env.tmp / "tasks.json"
    assert tasks_file.exists()
    assert "edit-1" in tasks_file.read_text(encoding="utf-8")
    assert server._journal_orphans(round_env.journal) == []


def test_bug_retry_continuacao_com_gateway_task_nao_abre_turno_novo(round_env):
    # Mesmo gateway_task id/step explicito em todas as requisicoes (a
    # identidade que o requisito manda manter em restart/retry): o ledger
    # persistente tem que impedir a duplicacao. Sem envelope nao ha chave
    # persistente de idempotencia -- pending_invokes e so memoria do
    # processo --, entao o caso sem ID e limitacao documentada da API,
    # nao o contrato testado aqui.
    # BUG esperado ate correcao: pending_invokes e removido antes da
    # continuacao confirmar; se ela falha apos o invoke_result commitado
    # e o cliente HTTP repete o MESMO tool_result (mesma tarefa/step),
    # o gateway trata como turno novo (flatten) e pode pedir a
    # ferramenta de novo. Seguro: outcome desconhecido/verify_state,
    # sem novo chat e sem novo continue.
    content = "Aplique o efeito uma unica vez"
    task = {"id": "task-rec-continuacao", "step": "edit-1",
            "pending_step": "Apply the requested edit"}
    identity = {"user": "executor-rec-continuacao", "gateway_task": task}

    async def go():
        round_env.client.chat_script.append(_invoke_events())
        first, _ = await _run(_tool_body(content, **identity))
        assert [call["id"] for call in first["calls"]] == ["inv-policy-1"]
        round_env.client.continue_script.append(
            [("raise", MuseError("queda pos-commit", status=503,
                                  kind="chat_stream"))])
        with pytest.raises(MuseError):
            await _run(_continuation(content, **identity))
        chats = len(round_env.client.recorded_chats)
        continues = len(round_env.client.recorded_continues)
        # Restart do ledger em memoria: a verdade tem que vir de tasks.json
        # com o mesmo id/step, nao de estado volatil do processo.
        server.state.pop("task_ledger", None)
        round_env.client.chat_script.append(_invoke_events("inv-repetido"))
        second, _ = await _run(_continuation(content, **identity))
        return second, chats, continues

    second, chats, continues = asyncio.run(go())
    assert len(round_env.client.recorded_continues) == continues == 1
    assert len(round_env.client.recorded_chats) == chats == 1
    assert not second.get("calls")
    assert second["incomplete"]["action"] == "verify_state"
    assert second["incomplete"]["side_effect_unknown"] is True
    tasks_file = round_env.tmp / "tasks.json"
    assert "task-rec-continuacao" in tasks_file.read_text(encoding="utf-8")


def test_midia_ambigua_presentation_e_resources_uma_vez_sem_nudge(round_env):
    resource = {
        "kind": "image", "label": "media-x", "mime_type": "image/webp",
        "uri": "sandbox://workspace/x.webp",
        "metadata": json.dumps({
            "variants": {"original": VM_URL},
            "mime_type": "image/webp"})}
    round_env.client.chat_script.append([
        {"type": "event", "event": "media.commentary", "payload": {}},
        {"type": "event", "event": "delta.presentation",
         "payload": {"kind": "image", "data": {"images": [{
             "label": "img", "mime": "image/webp", "byte_len": 10,
             "variants": {"original": VM_URL}}]}}},
        {"type": "event", "event": "delta.message_done",
         "payload": {"status": "interrupted", "resources": [resource]}},
    ])
    result, items = asyncio.run(_run(_tool_body("Gere a imagem ambigua")))
    assert len(round_env.client.recorded_chats) == 1
    assert (result.get("text") or "").count(VM_URL) == 1
    assert _streamed(items).count(VM_URL) == 1
    assert not result.get("calls")


def _compaction_body():
    return {"model": "muse", "request_kind": "compaction",
            "stream": True,
            "messages": [{"role": "user",
                          "content": "Resuma a conversa inteira."}]}


def test_compactacao_truncada_marca_e_proxima_recupera(round_env):
    async def go():
        round_env.client.chat_script.append([
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "resumo parcial"}},
            {"type": "event", "event": "delta.stream_truncated",
             "payload": {"reason": "connection_lost"}},
            {"type": "event", "event": "delta.message_done",
             "payload": {"status": "interrupted"}},
        ])
        first = {}
        with pytest.raises(server.MuseError, match="interrupted"):
            await _run(_compaction_body(), result=first)
        round_env.client.chat_script.append(
            _text_events("resumo completo e conferido"))
        second, _ = await asyncio.wait_for(_run(_compaction_body()), 5)
        return first, second

    first, second = asyncio.run(go())
    assert first["text"] == "resumo parcial"
    assert first["truncated"] is True
    assert second["text"] == "resumo completo e conferido"
    assert second["truncated"] is False
    assert len(round_env.client.recorded_chats) == 2
    assert len(round_env.client.forgotten) == 2
    starts = [ev for ev in _journal(round_env) if ev["ev"] == "start"]
    assert [ev["ok"] for ev in _journal(round_env) if ev["ev"] == "end"] == [
        False, True]
    assert all(str(ev["session"]).startswith("compact:")
               for ev in starts)
    assert server._journal_orphans(round_env.journal) == []


def test_bug_compactacao_excecao_apos_parcial_marca_truncated(round_env):
    # BUG: excecao depois de texto parcial deixa result.truncated=False;
    # quem consome result/finish_reason pode tratar resumo cortado como
    # completo. A sessao descartavel e esquecida, mas a flag mente.
    async def go():
        result = {}
        round_env.client.chat_script.append([
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "resumo cortado"}},
            ("raise", MuseError("queda", status=503,
                                  kind="chat_stream")),
        ])
        with pytest.raises(MuseError):
            await _run(_compaction_body(), result=result)
        return result

    result = asyncio.run(go())
    assert result["text"] == "resumo cortado"
    assert len(round_env.client.forgotten) == 1
    assert result["truncated"] is True


def test_revisao_interrompida_recupera_so_veredito_final(round_env):
    round_env.client.chat_script.append(
        _text_events(BROKEN_VERDICT, status="interrupted"))
    round_env.client.chat_script.append(_text_events(VERDICT))
    result, items = asyncio.run(_run(_tool_body(REVIEWER, stream=True)))
    assert len(round_env.client.recorded_chats) == 2  # orcamento 1+1
    assert result["text"] == VERDICT
    assert _streamed(items) == VERDICT
    assert BROKEN_VERDICT not in _streamed(items)
    assert not result.get("calls")
    assert server._journal_orphans(round_env.journal) == []


def test_cancelamento_revisao_bufferizada_nao_vaza_e_recupera(round_env):
    async def go():
        round_env.client.chat_script.append([
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": BROKEN_VERDICT}},
            ("delay", 5.0),
            {"type": "event", "event": "delta.message_done",
             "payload": {"status": "completed"}},
        ])
        items = []
        result = {}

        async def consume():
            async for item in server.run_chat_round(
                    FakeRequest(), _tool_body(REVIEWER, stream=True),
                    "openai", result):
                items.append(item)

        task = asyncio.create_task(consume())
        for _ in range(200):
            if round_env.client.recorded_chats:
                break
            await asyncio.sleep(0.005)
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Buffer de revisao: fragmento nao pode ter vazado ao cliente.
        assert BROKEN_VERDICT not in _streamed(items)
        round_env.client.chat_script.append(_text_events(VERDICT))
        second, second_items = await asyncio.wait_for(
            _run(_tool_body(REVIEWER, stream=True)), 5)
        return second, second_items

    second, items = asyncio.run(go())
    assert second["text"] == VERDICT
    assert _streamed(items) == VERDICT
    assert len(round_env.client.recorded_chats) == 2
    ends = [ev for ev in _journal(round_env) if ev["ev"] == "end"]
    assert [ev["ok"] for ev in ends] == [False, True]
    assert server._journal_orphans(round_env.journal) == []


def test_cancelamento_apos_parcial_fecha_journal_e_libera(round_env):
    async def go():
        content = "Rode e cancele no meio"
        round_env.client.chat_script.append([
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": "parcial antes do cancel "}},
            ("delay", 5.0),
            {"type": "event", "event": "delta.message_done",
             "payload": {"status": "completed"}},
        ])
        items = []

        async def consume():
            async for item in server.run_chat_round(
                    FakeRequest(), _tool_body(content), "openai", {}):
                items.append(item)

        task = asyncio.create_task(consume())
        for _ in range(200):
            if "parcial" in _streamed(items):
                break
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert _streamed(items).count("parcial antes do cancel") == 1
        round_env.client.chat_script.append(_text_events(FINAL))
        second, _ = await asyncio.wait_for(_run(_tool_body(content)), 5)
        return second

    second = asyncio.run(go())
    assert FINAL in (second.get("text") or "")
    assert len(round_env.client.recorded_chats) == 2
    ends = [ev for ev in _journal(round_env) if ev["ev"] == "end"]
    assert [ev["ok"] for ev in ends] == [False, True]
    assert server._journal_orphans(round_env.journal) == []


# ----------------------------------------------------------------------
# Download de midia: parcial, cancelamento e recuperacao do cache
# ----------------------------------------------------------------------

@pytest.fixture()
def media_env(monkeypatch, tmp_path):
    monkeypatch.setitem(server.state, "media_map", {})
    monkeypatch.setitem(server.state, "media_persist", False)
    monkeypatch.setitem(server.state, "media_proxy", False)
    monkeypatch.setitem(server.state, "media_map_loaded_ok", True)
    monkeypatch.setattr(server, "_media_cache_dir",
                        lambda: tmp_path / "cache")
    server._MEDIA_SHA_TOKEN.clear()
    server._MEDIA_FETCH_LOCKS.clear()
    server._MEDIA_LOCK_REFS.clear()
    yield tmp_path
    server._MEDIA_SHA_TOKEN.clear()
    server._MEDIA_FETCH_LOCKS.clear()
    server._MEDIA_LOCK_REFS.clear()


def _media_info(expected=10):
    return {"url": VM_URL, "mime": "image/webp",
            "sha": server._media_sha(VM_URL), "bytes": expected}


def test_download_parcial_nao_cacheia_e_proxima_tentativa_recupera(
        media_env, monkeypatch):
    info = _media_info(10)
    cache = server._media_cache_path(info["sha"])
    replies = deque([(b"curto", False), (b"0123456789", True)])
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return replies.popleft()

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def go():
        first = await server._media_load(info)
        assert first == b""
        assert not cache.exists()
        second = await server._media_load(info)
        third = await server._media_load(info)  # hit: sem novo fetch
        return second, third

    second, third = asyncio.run(go())
    assert second == third == b"0123456789"
    assert cache.read_bytes() == b"0123456789"
    assert calls == [VM_URL, VM_URL]
    assert list(cache.parent.glob("*.tmp")) == []


def test_download_sem_end_body_mesmo_tamanho_exato_e_rejeitado_e_recupera(
        media_env, monkeypatch):
    # Contrato atual (seguro): complete=False significa sem end_body
    # confirmado. len == byte_len NAO prova integridade (prefixo de um
    # corpo maior ou corrupcao de mesmo tamanho passariam), entao o
    # corpo e rejeitado e nada e cacheado; a proxima tentativa completa
    # recupera e cacheia.
    info = _media_info(10)
    cache = server._media_cache_path(info["sha"])
    replies = deque([(b"0123456789", False), (b"0123456789", True)])
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return replies.popleft()

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def go():
        first = await server._media_load(info)
        assert first == b""
        assert not cache.exists()
        if cache.parent.exists():
            assert list(cache.parent.glob("*.tmp")) == []
        return await server._media_load(info)

    assert asyncio.run(go()) == b"0123456789"
    assert cache.read_bytes() == b"0123456789"
    assert calls == [VM_URL, VM_URL]
    assert list(cache.parent.glob("*.tmp")) == []


def test_cache_atomico_hit_sem_refetch_e_truncamento_externo_detectado(
        media_env, monkeypatch):
    # Contrato atual: so corpo completo (end_body) entra no cache, via
    # tmp unico + replace atomico (sem .tmp orfao), e o hit nao refaz
    # fetch. Com byte_len conhecido, truncamento externo posterior e
    # detectado pelo tamanho e refeito. LIMITACAO: corrupcao externa de
    # mesmo tamanho, ou qualquer cache forjado sem byte_len/checksum do
    # conteudo, e indetectavel sem hash verificavel nos metadados --
    # nao e assert exigivel deste contrato.
    info = _media_info(10)
    cache = server._media_cache_path(info["sha"])
    calls = []

    async def fake_fetch(url):
        calls.append(url)
        return b"0123456789", True

    monkeypatch.setattr(server, "_media_fetch", fake_fetch)

    async def go():
        first = await server._media_load(info)
        second = await server._media_load(info)  # hit: sem novo fetch
        assert first == second == b"0123456789"
        assert calls == [VM_URL]
        assert cache.read_bytes() == b"0123456789"
        assert list(cache.parent.glob("*.tmp")) == []
        # Corrupcao externa que muda o tamanho: byte_len denuncia.
        cache.write_bytes(b"parcial")
        third = await server._media_load(info)
        assert third == b"0123456789"
        assert calls == [VM_URL, VM_URL]
        assert cache.read_bytes() == b"0123456789"
        assert list(cache.parent.glob("*.tmp")) == []

    asyncio.run(go())


def test_cancelamento_download_libera_lock_e_recupera(
        media_env, monkeypatch):
    info = _media_info(10)
    cache = server._media_cache_path(info["sha"])
    started = []

    async def go():
        async def slow_fetch(url):
            started.append(url)
            await asyncio.sleep(5.0)
            return b"0123456789", True

        monkeypatch.setattr(server, "_media_fetch", slow_fetch)
        task = asyncio.create_task(server._media_load(info))
        for _ in range(200):
            if started:
                break
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not cache.exists()
        assert server._MEDIA_FETCH_LOCKS == {}
        assert server._MEDIA_LOCK_REFS == {}

        async def good_fetch(url):
            return b"0123456789", True

        monkeypatch.setattr(server, "_media_fetch", good_fetch)
        return await asyncio.wait_for(server._media_load(info), 5)

    assert asyncio.run(go()) == b"0123456789"
    assert cache.read_bytes() == b"0123456789"


def test_cancelamento_lider_download_espera_recupera(
        media_env, monkeypatch):
    info = _media_info(10)
    cache = server._media_cache_path(info["sha"])
    calls = []

    async def go():
        async def fetch(url):
            calls.append(url)
            if len(calls) == 1:
                await asyncio.sleep(5.0)
            return b"0123456789", True

        monkeypatch.setattr(server, "_media_fetch", fetch)
        leader = asyncio.create_task(server._media_load(info))
        for _ in range(200):
            if calls:
                break
            await asyncio.sleep(0.005)
        waiter = asyncio.create_task(server._media_load(info))
        await asyncio.sleep(0.02)
        leader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await leader
        return await asyncio.wait_for(waiter, 5)

    assert asyncio.run(go()) == b"0123456789"
    assert calls == [VM_URL, VM_URL]
    assert cache.read_bytes() == b"0123456789"
    assert server._MEDIA_FETCH_LOCKS == {}
    assert server._MEDIA_LOCK_REFS == {}


# ----------------------------------------------------------------------
# Journal: boot, rotacao e append depois de queda
# ----------------------------------------------------------------------

def test_journal_boot_orfao_rota_e_segundo_boot_nao_repete(tmp_path, capsys):
    path = tmp_path / "turns_journal.jsonl"
    server._journal_append(
        {"ev": "start", "id": "1", "ts": 1.0, "pck": "conv-x",
         "session": "s1"}, path=path)
    orphans = server._journal_check_boot(path)
    assert [orphan["id"] for orphan in orphans] == ["1"]
    assert "1 turno(s) interrompido(s)" in capsys.readouterr().out
    assert not path.exists()
    old = tmp_path / "turns_journal.jsonl.old"
    assert old.exists()
    assert server._journal_check_boot(path) == []
    assert old.exists()  # segundo boot nao apaga a evidencia


def test_bug_journal_append_apos_linha_cortada_perde_end(tmp_path):
    # BUG: queda no meio do append deixa linha sem newline. O proximo
    # _journal_append concatena o JSON novo na linha cortada; os dois
    # viram lixo e o end some, gerando orfao falso no boot seguinte.
    # Correcao: garantir newline antes de appendar se o arquivo nao
    # termina em newline (ou recuperar JSONs concatenados no parser).
    path = tmp_path / "turns_journal.jsonl"
    server._journal_append(
        {"ev": "start", "id": "1", "ts": 1.0, "pck": "a",
         "session": "s1"}, path=path)
    with open(path, "a", encoding="utf-8") as f:
        f.write('{"ev": "start", "id": "cortado", "ts":')
    server._journal_append(
        {"ev": "end", "id": "1", "ts": 2.0, "ok": True}, path=path)
    assert server._journal_orphans(path) == []


def test_bug_journal_start_duplicado_conta_orfao_duas_vezes(tmp_path):
    # BUG: mesmo id em dois starts (retry/replay do append) entra duas
    # vezes em order e _journal_orphans devolve o mesmo orfao duplicado,
    # inflando log/contagem de turnos interrompidos no boot.
    path = tmp_path / "turns_journal.jsonl"
    for ts in (1.0, 1.1):
        server._journal_append(
            {"ev": "start", "id": "dup", "ts": ts, "pck": "a",
             "session": "s1"}, path=path)
    orphans = server._journal_orphans(path)
    assert [orphan["id"] for orphan in orphans] == ["dup"]
