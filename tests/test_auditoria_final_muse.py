"""Auditoria final: tarefas encadeadas sinteticas, ASGI em memoria.

Reusa as fixtures p0/route e os helpers do mesmo modo que
test_resiliencia_fase2.py (p0 de test_turn_policy_repro, route de
test_matriz_resiliencia). Nenhum provedor externo: o cliente e o
roteirizado da fixture e as tres APIs sao exercitadas em memoria.
"""
import asyncio
import json

import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0  # noqa: F401  (fixtures)
from test_matriz_resiliencia import route, body_for, deliver, fragments, after_tool  # noqa: F401


def invoke(ident, name, args):
    events = t._invoke_p0([(ident, name)])
    events[0]["payload"]["params_json"] = json.dumps(args)
    return events


async def step(route, body, expected_args=None):
    chunks = await t._post_p0(route[0], body)
    parts, calls, _, rid = t._public_p0(*route, chunks,
                                        expected_args=expected_args)
    return "".join(parts), calls, rid


@pytest.mark.parametrize("failure", [
    "Erro: linha 1 nao encontrada.",
    "Erro: permissao negada.",
])
def test_falha_argumento_corrigido_e_sucesso_encadeado(p0, route, failure):
    """Ler -> editar (falha) -> editar com argumento corrigido ->
    rodar testes -> relato final comprovado pelo recibo."""
    async def scenario():
        body = body_for(route, "Leia, corrija e rode os testes.")
        wrong = {"path": "x.py", "line": 1}
        fixed = {"path": "x.py", "line": 2}

        # 1) leitura
        p0.chat_script.append(invoke("read", "read_file", {"path": "x.py"}))
        text, calls, rid = await step(route, body, {"path": "x.py"})
        assert calls == [("read", "read_file")] and not text.strip()
        t._return_p0(route[0], body, text, calls, rid,
                     [("read", "Conteudo lido.")],
                     expected_args={"path": "x.py"})

        # 2) edicao com argumento errado falha
        p0.continue_script.append(invoke("edit1", "edit_file", wrong))
        text, calls, rid = await step(route, body, wrong)
        assert calls == [("edit1", "edit_file")] and not text.strip()
        t._return_p0(route[0], body, text, calls, rid,
                     [("edit1", failure)], expected_args=wrong)

        # 3) mesma ferramenta, argumento corrigido, sucesso
        p0.continue_script.append(invoke("edit2", "edit_file", fixed))
        text, calls, rid = await step(route, body, fixed)
        assert calls == [("edit2", "edit_file")] and not text.strip()
        t._return_p0(route[0], body, text, calls, rid,
                     [("edit2", "Edicao feita.")], expected_args=fixed)

        # 4) testes
        p0.continue_script.append(invoke("run", "run_tests", {}))
        text, calls, rid = await step(route, body)
        assert calls == [("run", "run_tests")] and not text.strip()
        t._return_p0(route[0], body, text, calls, rid,
                     [("run", "12 passed")])

        # 5) relato final compativel com o recibo
        p0.continue_script.append(t._text_events("12 testes passaram."))
        return await step(route, body)

    text, calls, _ = asyncio.run(scenario())
    assert text == "12 testes passaram."
    assert not calls
    assert not t.server.state["pending_invokes"]
    assert len(p0.recorded_chats) == 1
    assert len(p0.recorded_continues) == 4


PROMISES = ("Vou rodar os testes.", "Vou conferir.")


@pytest.mark.parametrize("outcome", ["tool", "honest"])
def test_duas_promessas_sucessivas_sem_orfa(p0, route, outcome):
    """Apos uma ferramenta, duas promessas sucessivas (fragmentadas)
    terminam em chamada de ferramenta ou em encerramento honesto;
    nenhuma promessa pode vazar como texto final orfao."""
    honest = "Nao consegui confirmar a execucao dos testes."

    async def scenario():
        events = fragments(PROMISES[0], 1) + t._DONE_ONLY
        body = await after_tool(p0, route, events)
        p0.chat_script.append(fragments(PROMISES[1], 1) + t._DONE_ONLY)
        if outcome == "tool":
            p0.chat_script.append(t._invoke_p0([("next", "run_tests")]))
        else:
            p0.chat_script.append(t._text_events(honest))
        return await deliver(route, body)

    text, calls, _ = asyncio.run(scenario())
    for promise in PROMISES:
        assert promise not in text
    assert len(p0.recorded_continues) == 1
    assert len(p0.recorded_chats) == 3
    if outcome == "tool":
        assert not text.strip()
        assert calls == [("next", "run_tests")]
        assert set(t.server.state["pending_invokes"]) == {"next"}
    else:
        assert not calls
        assert not t.server.state["pending_invokes"]
        assert text.strip() in (honest, t.server.TURN_INCOMPLETE_NOTE)
