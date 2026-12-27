"""Ensaio deterministico de sessao longa (P1): 90 turnos em 3 conversas.

Cenario (sem rede, relogio e eventos controlados):
- 3 conversas sinteticas distintas (C0, C1, C2), 30 turnos cada, intercaladas
  em rodizio -> 90 turnos.
- Acoes alternadas por conversa: invoke de ferramenta (I), retorno com
  evidencia (R), revisao do juiz (V), retomada/texto normal (T), compactacao
  isolada (C), cancelamento por desconexao do cliente (X), queda simulada
  de transporte (D) e um turno que apenas anuncia a proxima edicao (A).
- Relogio falso em `server.time` (15 s simulados por turno): 90 turnos =
  22,5 min simulados. Nao e extrapolacao para horas; a janela simulada
  (1350 s) fica abaixo do TTL de sessao (2700 s) e cada invoke pendente
  e resolvido em poucos turnos (menos de 110 s simulados).

Prova tudo PELO PROMPT recebido pelo cliente Muse simulado (flag
`PROVA_SOMA_4` nos itens do ledger injetados no prompt de revisao), alem
do estado do pool/ledger. Nenhuma chamada de rede.
"""
from __future__ import annotations

import asyncio
import json
import time as _real_time

import httpx
import pytest

import server
from server import ConnPool
from test_turn_policy_repro import (  # noqa: F401
    ScriptedMuseClient, _invoke_events, _text_events, gateway_env)

PROVA = "PROVA_SOMA_4"
STEP_S = 15.0
MAX_TEMPO_SIMULADO = 90 * STEP_S  # 1350 s = 22,5 min
REVIEW = ("You are now the reviewer. Avalie o progresso do objetivo e "
          "responda apenas com o objeto JSON de veredito.")
TOOLS = [{"type": "function", "function": {
    "name": "run_tests", "description": "Roda os testes",
    "parameters": {"type": "object", "properties": {}}}}]
TOKENS = {
    "I": "invoke", "R": "return", "V": "review", "T": "resume",
    "C": "compaction", "X": "cancel", "D": "drop", "A": "announce",
}

# 30 acoes locais por conversa (todas terminam com pending_invokes vazio).
CONV_ACTIONS = {
    "C0": list("IRVIRXTIRVIRICRVTIRVIRATIRVIRV"),
    "C1": list("IRVIRDTVTICRVIRTVIRTIRIRIRVIRT"),
    "C2": list("IRVIRIRTIRVICRTVIRTVIRTIRTVIRT"),
}
for _label, _seq in CONV_ACTIONS.items():
    assert len(_seq) == 30, (_label, len(_seq))
    assert _seq.count("I") == _seq.count("R"), (_label, _seq)

CONVS = [
    {"label": "C0", "user": "pessoa-sintetica-C0",
     "system": "SISTEMA_SINTETICO_C0",
     "first": "Pergunta sintetica C0: inicie a tarefa longa."},
    {"label": "C1", "user": "pessoa-sintetica-C1",
     "system": "SISTEMA_SINTETICO_C1",
     "first": "Pergunta sintetica C1: inicie a tarefa longa."},
    {"label": "C2", "user": "pessoa-sintetica-C2",
     "system": "SISTEMA_SINTETICO_C2",
     "first": "Pergunta sintetica C2: inicie a tarefa longa."},
]


class ControlledClock:
    """Substitui `server.time` apenas no namespace do servidor."""

    def __init__(self):
        self.wall = 1_700_000_000.0
        self.mono = 50_000.0

    def time(self):
        return self.wall

    def monotonic(self):
        return self.mono

    def strftime(self, fmt):
        return _real_time.strftime(fmt, _real_time.gmtime(self.wall))

    def fromtimestamp(self, ts, tz=None):
        return _real_time.fromtimestamp(ts, tz)

    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds


class LongSessionClient(ScriptedMuseClient):
    """Fake client do harness + cancelamento observavel + queda simulada."""

    created: list = []
    cancelled: list = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        LongSessionClient.created.append(self)

    @classmethod
    def reset_extra(cls):
        cls.created = []
        cls.cancelled = []

    async def _cancel_chat(self, session_id: str) -> None:
        LongSessionClient.cancelled.append(session_id)

    async def chat(self, session_id: str, prompt: str, items=None):
        ScriptedMuseClient.recorded_chats.append(
            {"session_id": session_id, "prompt": prompt, "items": items})
        events = (list(ScriptedMuseClient.chat_script.popleft())
                  if ScriptedMuseClient.chat_script
                  else _text_events("FINAL"))
        for ev in events:
            raise_msg = ev.get("__test_raise__")
            if raise_msg:
                raise server.MuseError(raise_msg)
            yield ev


class CancelRequest:
    headers: dict = {}

    def __init__(self):
        self.disconnected = False

    async def is_disconnected(self) -> bool:
        return self.disconnected


def _client():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {server.state['api_key']}"},
        trust_env=False)


async def _drain_bg():
    for _ in range(10):
        tasks = list(server._BG_TASKS)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        else:
            # O cancelamento por desconexao usa loop.create_task direto
            # (fora de _BG_TASKS); ceder o loop garante que ele rode.
            await asyncio.sleep(0)
            return


def _conv_for_prompt(prompt: str) -> dict:
    found = [c for c in CONVS if c["system"] in prompt]
    assert len(found) == 1, (
        f"prompt deveria conter exatamente 1 marcador de conversa: {found}")
    return found[0]


def _msgs(conv, *extra):
    return [{"role": "system", "content": conv["system"]},
            {"role": "user", "content": conv["first"]}, *extra]


def _body_new(conv, local, *, tools=True):
    body = {"model": "muse", "user": conv["user"], "messages": _msgs(
        conv, {"role": "user",
               "content": f"Turno L{local:02d} da tarefa {conv['label']}."})}
    if tools:
        body["tools"] = TOOLS
    return body


def _body_continue(conv, local, invoke_id, marker):
    return {
        "model": "muse", "user": conv["user"], "tools": TOOLS,
        "messages": _msgs(
            conv,
            {"role": "user",
             "content": f"Turno L{local - 1:02d} da tarefa {conv['label']}."},
            {"role": "assistant", "content": None, "tool_calls": [{
                "id": invoke_id, "type": "function",
                "function": {"name": "run_tests", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": invoke_id,
             "content": marker}),
    }


def _body_review(conv, local):
    return {"model": "muse", "user": conv["user"], "messages": _msgs(
        conv,
        {"role": "user",
         "content": f"Historico parcial do turno L{local:02d}."},
        {"role": "user", "content": REVIEW})}


def _body_compaction(conv, local):
    return {
        "model": "muse", "user": conv["user"],
        "request_kind": "compaction",
        "messages": _msgs(
            conv,
            {"role": "user",
             "content": (f"Resuma o historico da tarefa {conv['label']} "
                         f"ate o turno L{local - 1:02d}, sem executar "
                         "ferramentas.")}),
    }


def _marker(conv, local):
    return (f"{PROVA}_{conv['label']}_L{local:02d}: saida de run_tests "
            f"conferida para {conv['label']}")


def test_ensaio_90_turnos_tres_conversas_isoladas(gateway_env, monkeypatch):
    ScriptedMuseClient.reset()
    LongSessionClient.reset_extra()
    # O fixture entregou ScriptedMuseClient; trocamos por sua subclasse
    # (mesmas listas gravadas) para observar _cancel_chat e queda simulada.
    monkeypatch.setattr(server, "MuseClient", LongSessionClient)
    clock = ControlledClock()
    monkeypatch.setattr(server, "time", clock)
    rescue_before = dict(server._RESCUE)
    turn_policy_before = {
        "decisoes": dict(server._TURN_POLICY["decisoes"]),
        "observe_diverge": server._TURN_POLICY["observe_diverge"],
        "incompletos": server._TURN_POLICY["incompletos"],
    }

    state = {
        "main_sid": {},
        "keys": {},
        "evidence": {c["label"]: [] for c in CONVS},
        "invokes": {},       # inv_id -> {"conv": label, "local": int, "marker": str}
        "completed": [],     # inv_id -> delivered exactly once via continue_turn
        "seen_responses": [],  # invoke_ids emitted in HTTP responses
        "chat_counts": {c["label"]: 0 for c in CONVS},
        "continue_counts": {c["label"]: 0 for c in CONVS},
        "turns": 0,
        "events": [],        # (global_turn, label, local, action)
        "review_verdicts": [],
        "checkpoints": {},
    }
    pool = server.state["pool"]

    def _own_main_sid(conv, session_id, where):
        known = state["main_sid"].get(conv["label"])
        if known is None:
            state["main_sid"][conv["label"]] = session_id
        else:
            assert session_id == known, (
                f"{where}: sessao {session_id} != {known} da conversa "
                f"{conv['label']}")

    def _check_review_prompt(conv, prompt, local):
        label = conv["label"]
        own = state["evidence"][label]
        expected = own[-server._EVIDENCIA_MAX_ITENS:]
        retained = set(expected)
        for marker in expected:
            assert marker in prompt, (
                f"revisao {label} L{local:02d} perdeu evidencia propria "
                f"retida: {marker}")
        for marker in own:
            if marker not in retained:
                assert marker not in prompt, (
                    f"revisao {label} L{local:02d} recebeu evidencia "
                    f"propria ja expulsa do teto: {marker}")
        for other in CONVS:
            if other["label"] == label:
                continue
            for marker in state["evidence"][other["label"]]:
                assert marker not in prompt, (
                    f"MISTURA: revisao {label} L{local:02d} recebeu "
                    f"evidencia de {other['label']}: {marker}")
            assert f"{PROVA}_{other['label']}_" not in prompt, (
                f"MISTURA: prefixo de prova de {other['label']} no prompt "
                f"de {label}")
        assert (f"{PROVA}_" in prompt) == bool(expected)
        assert ("[evidence ledger unavailable]" in prompt) == (not expected)
        assert ("[evidence ledger] Tool results observed earlier" in prompt) \
            == bool(expected)

    async def scenario():
        async with _client() as http:
            global_turn = 0
            for local in range(1, 31):
                for conv in CONVS:
                    global_turn += 1
                    label = conv["label"]
                    action = CONV_ACTIONS[label][local - 1]
                    clock.advance(STEP_S)
                    state["turns"] += 1
                    state["events"].append((global_turn, label, local, action))
                    if global_turn > 90:
                        raise AssertionError("mais de 90 turnos no ensaio")
                    key = server.compute_conv_key(_body_new(conv, local),
                                                  "openai")
                    state["keys"][label] = key

                    if action == "I":
                        inv_id = f"inv-{label}-L{local:02d}"
                        assert inv_id not in state["invokes"]
                        ScriptedMuseClient.chat_script.append(
                            _invoke_events(inv_id))
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        r = await http.post("/v1/chat/completions",
                                            json=_body_new(conv, local))
                        assert r.status_code == 200, r.text
                        body = r.json()
                        calls = body["choices"][0]["message"].get(
                            "tool_calls") or []
                        assert [c["id"] for c in calls] == [inv_id]
                        state["seen_responses"].append(inv_id)
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        _own_main_sid(conv, chat["session_id"], f"I {label}")
                        state["chat_counts"][label] += 1
                        marker = _marker(conv, local)
                        state["invokes"][inv_id] = {
                            "conv": label, "local": local, "marker": marker}
                        pending = server.state["pending_invokes"]
                        assert inv_id in pending
                        assert pending[inv_id]["key"] == f"conv:{key}"
                        entry = pending[inv_id]["entry"]
                        assert inv_id in entry.pending_invoke_ids
                        assert entry.in_flight == 0

                    elif action == "R":
                        # Todo R resolve exatamente o invoke ainda pendente
                        # desta conversa (nunca o de outra).
                        pend = [(iid, rec) for iid, rec in
                                server.state.get("pending_invokes", {}).items()
                                if rec.get("key") == f"conv:{key}"]
                        assert len(pend) == 1, (label, local, pend)
                        inv_id, rec = pend[0]
                        info = state["invokes"][inv_id]
                        assert info["conv"] == label
                        assert info["local"] < local
                        assert inv_id not in state["completed"]
                        marker = info["marker"]
                        entry = rec["entry"]
                        ScriptedMuseClient.continue_script.append(
                            _text_events(
                                f"Resultado {label} L{local:02d} conferido."))
                        before_cont = len(ScriptedMuseClient.recorded_continues)
                        r = await http.post(
                            "/v1/chat/completions",
                            json=_body_continue(conv, local, inv_id, marker))
                        assert r.status_code == 200, r.text
                        assert r.json()["choices"][0]["message"]["content"] \
                            == f"Resultado {label} L{local:02d} conferido."
                        assert (len(ScriptedMuseClient.recorded_continues)
                                == before_cont + 1)
                        cont = ScriptedMuseClient.recorded_continues[-1]
                        assert cont["invoke_results"] == [(inv_id, marker)]
                        _own_main_sid(conv, cont["session_id"],
                                      f"R {label} L{local}")
                        state["continue_counts"][label] += 1
                        state["completed"].append(inv_id)
                        assert inv_id not in server.state["pending_invokes"]
                        assert inv_id not in entry.pending_invoke_ids
                        state["evidence"][label].append(marker)
                        reg = server.state["evidencias"][key]
                        assert reg["sid"] == state["main_sid"][label]
                        assert reg["itens"] == state["evidence"][label][
                            -server._EVIDENCIA_MAX_ITENS:]
                        for other in CONVS:
                            if other["label"] != label:
                                assert all(
                                    other["label"] not in item
                                    for item in reg["itens"])

                    elif action == "V":
                        verdict = json.dumps(
                            {"verdict": "continue",
                             "reason": f"Progresso {label} L{local:02d} "
                                       "conferido."},
                            ensure_ascii=False)
                        ScriptedMuseClient.chat_script.append(
                            _text_events(verdict))
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        r = await http.post("/v1/chat/completions",
                                            json=_body_review(conv, local))
                        assert r.status_code == 200, r.text
                        assert r.json()["choices"][0]["message"]["content"] \
                            == verdict
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        _own_main_sid(conv, chat["session_id"],
                                      f"V {label} L{local}")
                        state["chat_counts"][label] += 1
                        _check_review_prompt(conv, chat["prompt"], local)
                        state["review_verdicts"].append(
                            (label, local, len(state["evidence"][label])))
                        if label == "C0" and local == 30:
                            state["checkpoints"]["review_c0_l30_prompt"] = \
                                chat["prompt"]

                    elif action == "T":
                        text = (f"Retomada {label} L{local:02d}: "
                                "etapa conferida e registrada.")
                        ScriptedMuseClient.chat_script.append(
                            _text_events(text))
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        r = await http.post("/v1/chat/completions",
                                            json=_body_new(conv, local))
                        assert r.status_code == 200, r.text
                        assert r.json()["choices"][0]["message"]["content"] \
                            == text
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        _own_main_sid(conv, chat["session_id"],
                                      f"T {label} L{local}")
                        state["chat_counts"][label] += 1
                        assert not [iid for iid, rec in
                                    server.state["pending_invokes"].items()
                                    if rec.get("key") == f"conv:{key}"]

                    elif action == "C":
                        pending_before = {
                            iid: rec for iid, rec in
                            server.state.get("pending_invokes", {}).items()}
                        reg_before = list(
                            server.state["evidencias"][key]["itens"])
                        summary = (f"Resumo compactado {label} L{local:02d}: "
                                   "estado conferido; proximo passo pendente.")
                        ScriptedMuseClient.chat_script.append(
                            _text_events(summary))
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        body = _body_compaction(conv, local)
                        if label != "C0":
                            body["model"] = "muse-compaction"
                            if label == "C1":
                                body.pop("request_kind")
                        r = await http.post("/v1/chat/completions", json=body)
                        assert r.status_code == 200, r.text
                        assert r.json()["choices"][0]["message"]["content"] \
                            == summary
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        assert "[instrucao do gateway sobre o resumo]" in \
                            chat["prompt"]
                        assert ("Estruture o resumo com, nesta ordem" in
                                chat["prompt"]) == (label == "C0")
                        assert "PROXIMO PASSO NAO CONCLUIDO" in chat["prompt"]
                        state["chat_counts"][label] += 1
                        assert "[evidence ledger]" not in chat["prompt"]
                        assert chat["session_id"] != \
                            state["main_sid"][label], (
                                "compactacao nao pode reusar a sessao principal")
                        assert f"compact:{key}" in pool.entries
                        # Nao orfana invoke pendente nem toca o ledger.
                        assert server.state["pending_invokes"] == \
                            pending_before
                        for iid, rec in pending_before.items():
                            assert iid in rec["entry"].pending_invoke_ids
                        assert server.state["evidencias"][key]["itens"] == \
                            reg_before
                        state["checkpoints"][f"compaction_{label}_L{local}"] = {
                            "pending": sorted(
                                iid for iid, rec in pending_before.items()
                                if rec.get("key") == f"conv:{key}"),
                            "pending_all": sorted(pending_before),
                            "compact_session": chat["session_id"],
                            "main_session": state["main_sid"][label],
                        }

                    elif action == "X":
                        partial = f"PARCIAL_CANCELADO_{label}_L{local:02d}"
                        body_cancel = _body_new(conv, local)
                        ScriptedMuseClient.chat_script.append([
                            {"type": "event", "event": "delta.text_append",
                             "payload": {"text": partial}}])
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        cancels_before = len(LongSessionClient.cancelled)
                        req = CancelRequest()
                        result = {}
                        agen = server._run_chat_round_impl(
                            req, body_cancel, "openai", result)
                        first = await agen.__anext__()
                        assert first == ("text", partial)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        _own_main_sid(conv, chat["session_id"],
                                      f"X {label} L{local}")
                        # Cliente desconecta no meio: o gateway agenda o
                        # cancelamento da geracao e encerra o gerador.
                        req.disconnected = True
                        rest = [item async for item in agen]
                        assert all(kind != "text" for kind, _ in rest)
                        await _drain_bg()
                        assert len(LongSessionClient.cancelled) == \
                            cancels_before + 1
                        assert LongSessionClient.cancelled[-1] == \
                            state["main_sid"][label]
                        state["chat_counts"][label] += 1
                        state["checkpoints"][f"cancel_{label}_L{local}"] = {
                            "session": chat["session_id"],
                            "cancelled": list(LongSessionClient.cancelled),
                        }
                        assert not [iid for iid, rec in
                                    server.state["pending_invokes"].items()
                                    if rec.get("key") == f"conv:{key}"]
                        for e in pool.entries.values():
                            assert e.in_flight == 0
                            assert not e.pending_invoke_ids

                    elif action == "D":
                        body_drop = _body_new(conv, local)
                        error = f"queda simulada {label} L{local:02d}"
                        ScriptedMuseClient.chat_script.append(
                            [{"__test_raise__": error}])
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        r = await http.post("/v1/chat/completions",
                                            json=body_drop)
                        assert r.status_code == 502, r.text
                        payload = r.json()
                        assert payload["error"]["type"] == "api_error"
                        assert error in payload["error"]["message"]
                        assert (len(ScriptedMuseClient.recorded_chats)
                                == before_chats + 1)
                        chat = ScriptedMuseClient.recorded_chats[-1]
                        assert _conv_for_prompt(chat["prompt"]) is conv
                        _own_main_sid(conv, chat["session_id"],
                                      f"D {label} L{local}")
                        state["chat_counts"][label] += 1
                        state["checkpoints"][f"drop_{label}_L{local}"] = {
                            "status": r.status_code,
                            "error": payload["error"],
                        }
                        assert not [iid for iid, rec in
                                    server.state["pending_invokes"].items()
                                    if rec.get("key") == f"conv:{key}"]
                        for e in pool.entries.values():
                            assert e.in_flight == 0
                            assert not e.pending_invoke_ids
                        assert key in server.state["sessions"]
                        assert server.state["evidencias"][key]["itens"] == \
                            state["evidence"][label][
                                -server._EVIDENCIA_MAX_ITENS:]

                    elif action == "A":
                        announce = (f"Vou editar o arquivo config_{label}.py "
                                    "agora.")
                        before_chats = len(ScriptedMuseClient.recorded_chats)
                        for _ in range(3):
                            ScriptedMuseClient.chat_script.append(
                                _text_events(announce))
                        r = await http.post("/v1/chat/completions",
                                            json=_body_new(conv, local))
                        assert r.status_code == 200, r.text
                        resp = r.json()
                        content = resp["choices"][0]["message"]["content"]
                        assert announce in content
                        assert server.TURN_INCOMPLETE_NOTE in content
                        assert resp["gateway_turn"]["status"] == "incomplete"
                        assert resp["gateway_turn"]["reason"] == \
                            "pending_promise"
                        assert resp["choices"][0]["finish_reason"] == "stop"
                        new_chats = ScriptedMuseClient.recorded_chats[
                            before_chats:]
                        assert len(new_chats) == 3, (
                            "anuncio sem edicao deve gastar 1 geracao inicial "
                            "+ 2 tentativas de resgate")
                        assert _conv_for_prompt(new_chats[0]["prompt"]) is conv
                        for chat in new_chats:
                            _own_main_sid(conv, chat["session_id"],
                                          f"A {label} L{local}")
                        # A recuperacao usa o prompt de nudge puro (sem
                        # prefixo da conversa): identifica-se pela sessao e
                        # deve seguir sem marcador de outra conversa.
                        for chat in new_chats[1:]:
                            assert server.TURN_NUDGE in chat["prompt"]
                            assert "[evidence ledger" not in chat["prompt"]
                            for other in CONVS:
                                assert other["system"] not in chat["prompt"]
                        state["chat_counts"][label] += 3
                        state["checkpoints"][f"announce_{label}_L{local}"] = {
                            "chats": len(new_chats),
                            "content_tail": content[-len(
                                server.TURN_INCOMPLETE_NOTE):],
                            "gateway_turn": resp["gateway_turn"],
                        }
                        assert not [iid for iid, rec in
                                    server.state["pending_invokes"].items()
                                    if rec.get("key") == f"conv:{key}"]

                    else:
                        raise AssertionError(action)

                    # Controle de relogio: nunca passou do TTL de sessao e o
                    # TTL de invoke (fase 1=110s) nao expirou nenhum pending.
                    assert clock.wall - 1_700_000_000.0 <= \
                        MAX_TEMPO_SIMULADO
                    for e in pool.entries.values():
                        assert e.in_flight == 0, (
                            f"in_flight preso em {e.key} apos {label} L{local}")

        # ---- invariantes globais apos os 90 turnos ----
        assert state["turns"] == 90
        assert len(state["events"]) == 90
        assert ScriptedMuseClient.chat_script == __import__("collections").deque()
        assert ScriptedMuseClient.continue_script == \
            __import__("collections").deque()
        total_i = sum(seq.count("I") for seq in CONV_ACTIONS.values())
        total_r = sum(seq.count("R") for seq in CONV_ACTIONS.values())
        total_v = sum(seq.count("V") for seq in CONV_ACTIONS.values())
        total_c = sum(seq.count("C") for seq in CONV_ACTIONS.values())
        total_x = sum(seq.count("X") for seq in CONV_ACTIONS.values())
        total_d = sum(seq.count("D") for seq in CONV_ACTIONS.values())
        total_a = sum(seq.count("A") for seq in CONV_ACTIONS.values())
        total_t = sum(seq.count("T") for seq in CONV_ACTIONS.values())
        assert (total_i, total_r, total_v, total_t, total_c, total_x,
                total_d, total_a) == (27, 27, 16, 14, 3, 1, 1, 1)
        assert total_i + total_r + total_v + total_t + total_c + total_x \
            + total_d + total_a == 90
        assert len(ScriptedMuseClient.recorded_continues) == total_r
        assert len(ScriptedMuseClient.recorded_chats) == sum(
            state["chat_counts"].values())
        assert sum(state["chat_counts"].values()) == 65

        # zero comando duplicado: cada invoke_id sai em 1 resposta, e
        # devolvido em 1 continue_turn, sem repeticao.
        seen = state["seen_responses"]
        completed = state["completed"]
        assert len(seen) == len(set(seen)) == total_i
        assert len(completed) == len(set(completed)) == total_r
        assert set(completed) == set(seen) == set(state["invokes"])
        continued_ids = [iid for c in ScriptedMuseClient.recorded_continues
                         for iid, _text in c["invoke_results"]]
        assert len(continued_ids) == len(set(continued_ids)) == total_r
        assert set(continued_ids) == set(seen)
        for c in ScriptedMuseClient.recorded_continues:
            assert len(c["invoke_results"]) == 1
            iid, text = c["invoke_results"][0]
            info = state["invokes"][iid]
            assert text == info["marker"]
            _own_main_sid(next(x for x in CONVS
                               if x["label"] == info["conv"]),
                          c["session_id"], f"continue {iid}")

        # 3 conversas: chaves, sessoes e ledgers proprios, sem mistura.
        assert len(set(state["keys"].values())) == 3
        assert set(server.state["sessions"]) == set(state["keys"].values())
        assert set(server.state["evidencias"]) == set(state["keys"].values())
        sids = list(state["main_sid"].values())
        assert len(sids) == 3 and len(set(sids)) == 3
        for conv in CONVS:
            label = conv["label"]
            key = state["keys"][label]
            sess = server.state["sessions"][key]
            assert sess["sid"] == state["main_sid"][label]
            reg = server.state["evidencias"][key]
            assert reg["sid"] == sess["sid"]
            assert reg["inst"] == sess["inst"]
            own = state["evidence"][label]
            assert len(own) == CONV_ACTIONS[label].count("R")
            assert reg["itens"] == own[-server._EVIDENCIA_MAX_ITENS:]
            assert reg["omitidos_total"] == max(
                0, len(own) - server._EVIDENCIA_MAX_ITENS)
            for other in CONVS:
                if other["label"] != label:
                    assert all(other["label"] not in item
                               for item in reg["itens"])
            # todas as revisoes desta conversa foram vistas e contadas
            revs = [(lbl, loc) for lbl, loc, _n in state["review_verdicts"]
                    if lbl == label]
            assert len(revs) == CONV_ACTIONS[label].count("V")

        # Checagens pontuais dos casos especiais (prompt/estado observados).
        assert "cancel_C0_L6" in state["checkpoints"]
        assert state["checkpoints"]["cancel_C0_L6"]["cancelled"] == [
            state["main_sid"]["C0"]]
        assert "drop_C1_L6" in state["checkpoints"]
        assert state["checkpoints"]["drop_C1_L6"]["status"] == 502
        assert "queda simulada C1 L06" in \
            state["checkpoints"]["drop_C1_L6"]["error"]["message"]
        ann = state["checkpoints"]["announce_C0_L23"]
        assert ann["chats"] == 3
        assert ann["gateway_turn"]["reason"] == "pending_promise"
        comp = state["checkpoints"]["compaction_C0_L14"]
        assert comp["pending"] == ["inv-C0-L13"]
        assert comp["compact_session"] != comp["main_session"]
        comp_b = state["checkpoints"]["compaction_C1_L11"]
        assert comp_b["pending"] == ["inv-C1-L10"]
        comp_c = state["checkpoints"]["compaction_C2_L13"]
        assert comp_c["pending"] == ["inv-C2-L12"]
        prompt_final_c0 = state["checkpoints"]["review_c0_l30_prompt"]
        assert f"{PROVA}_C0_L01" not in prompt_final_c0
        assert f"{PROVA}_C0_L28" in prompt_final_c0
        assert "[evidence ledger] Tool results observed earlier" in \
            prompt_final_c0

        # Nenhum recurso preso antes do encerramento.
        assert server.state["pending_invokes"] == {}
        assert server._BG_TASKS == set()
        for e in pool.entries.values():
            assert e.in_flight == 0
            assert not e.pending_invoke_ids
        assert all(not lk.locked()
                   for lk in server.state["conv_locks"].values())

        # Encerramento: pool fechado, clientes fechados, locks orfaos limpos.
        created_before = list(LongSessionClient.created)
        assert created_before, "o ensaio deveria ter criado conexoes"
        await pool.close_all()
        await pool._close_idle()
        assert pool.entries == {}
        assert len(pool._free_slots) == len(pool.nodes) == pool.max_conns
        assert all(c._closed for c in created_before)
        assert server.state["pending_invokes"] == {}
        assert server.state["conv_locks"] == {}
        assert not any(lk.locked()
                       for lk in server.state["conv_locks"].values())
        assert server._BG_TASKS == set()

        # Turno seguinte apos o encerramento: pool novo, mesma conversa C0,
        # mesma sessao persistida, ledger intacto e resposta normal.
        new_pool = ConnPool("dummy-cookies.txt", max_conns=4)
        server.state["pool"] = new_pool
        try:
            ScriptedMuseClient.chat_script.append(
                _text_events("Turno pos-encerramento funcionou."))
            async with _client() as http_post:
                r = await http_post.post(
                    "/v1/chat/completions",
                    json=_body_new(CONVS[2], 31))
            assert r.status_code == 200, r.text
            assert r.json()["choices"][0]["message"]["content"] == \
                "Turno pos-encerramento funcionou."
            chat = ScriptedMuseClient.recorded_chats[-1]
            assert _conv_for_prompt(chat["prompt"]) is CONVS[2]
            assert chat["session_id"] == state["main_sid"]["C2"]
        finally:
            await new_pool.close_all()
            await new_pool._close_idle()
            assert new_pool.entries == {}
            assert all(c._closed for c in LongSessionClient.created)
        assert server.state["pending_invokes"] == {}
        assert ScriptedMuseClient.chat_script == __import__("collections").deque()

    try:
        asyncio.run(scenario())
    finally:
        server._RESCUE.clear()
        server._RESCUE.update(rescue_before)
        server._TURN_POLICY.clear()
        server._TURN_POLICY.update(turn_policy_before)
