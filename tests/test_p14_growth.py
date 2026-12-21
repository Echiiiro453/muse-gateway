"""P14 — crescimento de estado apos rodadas/cancelamentos (deterministico).

Aceite do plano (P14): "Sem crescimento continuo inexplicado apos
rodadas/cancelamentos". Roda 120 rodadas COMPLETAS (metade encerrando
em invoke resolvido por continuacao) + 30 cancelamentos no meio do
stream, e afirma que NENHUM acumulador do gateway cresceu com o numero
de rodadas: pending_invokes vazio, tasks de background concluidas,
pool limitado pelos slots, 1 conversa = 1 entrada nos mapas, locks de
conversa 1:1, decisoes do turn_policy limitadas pelo vocabulario.

Isolamento: mesma conversa (conv_key estavel) — crescimento por NOVA
conversa e documentado (sessao por conversa), nao e vazamento.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    FINAL, _FakeRequest, _continuation_body, _invoke_events, _run_round,
    _text_events, _tool_body, gateway_env, ScriptedMuseClient,  # noqa: F401
)

USER = "p14-growth-user"
FIRST = "Carga P14: rode as tarefas em lote."


class _ScriptedLento(ScriptedMuseClient):
    """Mesmo cliente scriptado, mas cada evento cede o event loop —
    o cancelamento do teste cai NO MEIO do stream (entre eventos), em
    vez de antes do 1o evento (generator sem await processa tudo numa
    fatia so de scheduling)."""

    async def chat(self, session_id: str, prompt: str, items=None):
        ScriptedMuseClient.recorded_chats.append(
            {"session_id": session_id, "prompt": prompt, "items": items})
        events = (list(ScriptedMuseClient.chat_script.popleft())
                  if ScriptedMuseClient.chat_script
                  else _text_events(FINAL))
        for ev in events:
            await asyncio.sleep(0)  # ponto de cancelamento real
            yield ev


def _body(variacao: str) -> dict:
    # mesmo user + mesmo primeiro user message = mesma conv_key; a
    # variacao vai no SYSTEM para nao mudar a chave
    body = _tool_body(FIRST, user=USER)
    body["messages"][0]["content"] = FIRST
    body["model"] = "muse"
    # system fixo por conversa: mesmo hash; conteudo extra so muda a
    # resposta do script, nao a chave
    body.setdefault("messages", [])
    body["variacao_teste"] = variacao  # campo ignorado (P08: ignora)
    return body


def test_estado_limitado_apos_rodadas_e_cancelamentos(gateway_env):
    async def cenario():
        pool: server.ConnPool = server.state["pool"]
        # --- 60 rodadas de texto completo ---
        for i in range(60):
            gateway_env.chat_script.append(_text_events(f"ok {i} " + FINAL))
            resultado, _ = await _run_round(_body(f"t{i}"))
            assert not resultado.get("incomplete")
        # --- 60 rodadas com invoke resolvido por continuacao ---
        for i in range(60):
            gateway_env.chat_script.append(_invoke_events())
            resultado, _ = await _run_round(_body(f"i{i}"))
            assert resultado.get("calls")
            gateway_env.continue_script.append(
                _text_events(f"resultado {i} " + FINAL))
            resultado2, _ = await _run_round(_continuation_body(
                f"resultado do invoke {i}"))
            assert not resultado2.get("incomplete")
        # --- 30 cancelamentos NO MEIO do stream: o generator cede o
        # loop a cada evento, e o cancel chega apos o 1o chunk ---
        monkey_cancel = pytest.MonkeyPatch()
        monkey_cancel.setattr(server, "MuseClient", _ScriptedLento)
        try:
            for i in range(30):
                longos = [{"type": "event", "event": "delta.text_append",
                           "payload": {"text": "chunk "}}] * 200
                gateway_env.chat_script.append(longos)
                tarefa = asyncio.create_task(_run_round(_body(f"c{i}")))
                await asyncio.sleep(0.002)  # stream ja emitindo eventos
                tarefa.cancel()
                try:
                    await tarefa
                except asyncio.CancelledError:
                    pass
        finally:
            monkey_cancel.undo()
        # deixa tasks de background (recuperacao, cancelamentos) acabarem
        for _ in range(30):
            await asyncio.sleep(0)

        # --- P14: nenhum acumulador cresceu com as rodadas ---
        assert server.state["pending_invokes"] == {}, \
            f"pendencias sobrando: {list(server.state['pending_invokes'])}"
        assert len(server._BG_TASKS) == 0, \
            "tasks de background vazaram apos rodadas/cancelamentos"
        st = pool.stats()
        assert st["entries"] <= pool.max_conns, st  # slots, nao rodadas
        assert st["in_flight"] == 0, st
        assert st["pending_invokes"] == 0, st
        # 1 conversa = 1 sessao no mapa + 1 lock
        assert len(server.state["sessions"]) == 1
        assert len(server.state["conv_locks"]) == 1
        # A5: ledger de evidencias existe e e LIMITADO (LRU de conversas)
        # — crescimento por rodada no mapa de sessoes reprovado aqui
        assert len(server.state.get("evidencias", {})) <= \
            server._EVIDENCIA_MAX_CONVERSAS
        # turn_policy: vocabulario de acoes limita o mapa de decisoes
        assert len(server._TURN_POLICY["decisoes"]) <= 16

    asyncio.run(cenario())
