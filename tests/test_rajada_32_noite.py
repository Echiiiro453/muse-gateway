"""Sonda N10: rajada de 32 consumidores sinteticos com pool de 6.

Prova local reproduzivel para a observacao "32 conexoes": com
capacidade 6, 32 pedidos simultaneos produzem pico de backend 6
(demais ficam em fila) e 32 respostas; todos na MESMA conversa
produzem pico 1 (serializacao por dono de sessao). Nao mede conexoes
fisicas remotas nem capacidade de conta — mede o gateway.
"""
import asyncio
import re
import server
from test_sessao_longa_ensaio import CONVS, _client, _body_new, _drain_bg
from test_turn_policy_repro import gateway_env, _text_events, ScriptedMuseClient


async def _onda(convs, consumidores, portao, monkeypatch):
    donos, ativos = {}, set()
    stats = {"pico": 0}
    largada = asyncio.Barrier(consumidores)
    # review noite (B#5): mapeamento explicito system->label — o teste
    # nao depende do formato interno do prompt nem do global CONVS
    sys_map = {c["system"]: c["label"] for c in convs}

    class Cliente(ScriptedMuseClient):
        async def chat(self, session_id, prompt, items=None):
            nome = _conv_label(prompt, sys_map)
            assert donos.setdefault(session_id, nome) == nome
            assert session_id not in ativos
            ativos.add(session_id)
            stats["pico"] = max(stats["pico"], len(ativos))
            try:
                # portao so para os 6 turnos da primeira onda (um por
                # conversa) — barreira maior que 1 por conversa pode
                # travar o slot do dono e enfileirar o proprio irmao
                m = re.search(r"Turno L(\d+)", prompt)
                if portao is not None and m and int(m.group(1)) < 6:
                    await asyncio.wait_for(portao.wait(), 15)
                elif portao is None:
                    # review noite (B#6): sem portao, força troca de
                    # contexto com o slot ocupado — serialização
                    # natural não pode mascarar vazamento de paralelo
                    await asyncio.sleep(0)
                for evento in _text_events("Resultado da conversa "
                                           + nome + "."):
                    yield evento
            finally:
                ativos.remove(session_id)

    monkeypatch.setattr(server, "MuseClient", Cliente)
    async with _client() as http:
        async def enviar(conv, i):
            await largada.wait()
            resposta = await http.post("/v1/chat/completions",
                                       json=_body_new(conv, i, tools=False))
            assert resposta.status_code == 200, resposta.status_code
            r = resposta.json()
            assert r["choices"][0]["message"]["content"].strip() == \
                "Resultado da conversa " + conv["label"] + "."
            u = r["usage"]
            assert u["total_tokens"] == \
                u["prompt_tokens"] + u["completion_tokens"]
            return r["id"]

        # cada consumidor recebe uma conversa fixa por indice
        alvos = [convs[i % len(convs)] for i in range(consumidores)]
        ids = await asyncio.gather(*(enviar(c, i)
                                     for i, c in enumerate(alvos)))
        await _drain_bg()
    assert len(ids) == consumidores
    assert not ativos
    assert not server.state["pending_invokes"]
    return stats["pico"], len(donos), ids


def _conv_label(prompt, sys_map):
    found = [label for sys, label in sys_map.items() if sys in prompt]
    assert len(found) == 1
    return found[0]


def test_rajada_32_seis_convs(gateway_env, monkeypatch):
    import test_sessao_longa_ensaio as ensaio
    convs = [{k: v.replace("C0", f"C{i}") for k, v in CONVS[0].items()}
             for i in range(6)]
    monkeypatch.setattr(ensaio, "CONVS", convs)
    monkeypatch.setitem(server.state, "pool",
                        server.ConnPool("dummy-cookies.txt", max_conns=6))
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "0")
    pico, sessoes, ids = asyncio.run(_onda(convs, 32, asyncio.Barrier(6),
                                           monkeypatch))
    print("RAJADA32 pico", pico, "sessoes", sessoes, "respostas", len(ids))
    assert pico == 6, "pico de backend deve ser a capacidade (6)"
    assert sessoes == 6
    assert len(set(ids)) == 32


def test_rajada_32_mesma_conversa_serializa(gateway_env, monkeypatch):
    import test_sessao_longa_ensaio as ensaio
    convs = list(CONVS)  # 1 conversa real em uso
    monkeypatch.setattr(ensaio, "CONVS", convs)
    monkeypatch.setitem(server.state, "pool",
                        server.ConnPool("dummy-cookies.txt", max_conns=6))
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "0")
    pico, sessoes, ids = asyncio.run(_onda(convs[:1], 32, None,
                                           monkeypatch))
    print("RAJADA32-MESMA pico", pico, "sessoes", sessoes,
          "respostas", len(ids))
    assert pico == 1, "mesma conversa nao pode executar em paralelo"
    assert sessoes == 1
    assert len(set(ids)) == 32
