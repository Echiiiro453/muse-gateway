"""Preservação de evidência independente e de exemplos partidos em SSE."""
import asyncio

import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import route, deliver, after_tool, fragments


async def answer(p0, route, report, receipt, width):
    body = await after_tool(p0, route, fragments(report, width) + t._DONE_ONLY,
                            "read_file", receipt)
    text, calls, _ = await deliver(route, body)
    assert not calls and not t.server.state["pending_invokes"]
    return text


@pytest.mark.parametrize("width", [1, 17, 8192])
@pytest.mark.parametrize("lead", ["", "O módulo usa UTF-8. " * 34])
@pytest.mark.parametrize("diagnostic,retain", [
    ("O parser falha na linha 7.", True),
    ("O módulo usa um índice inválido.", True),
    ("A configuração aponta para dados.csv.", True),
    ("O parser falha na linha 70.", False),
    ("O teste de integração falhou no assert.", False),
    ("Suíte verde.", False),
])
def test_diagnostico_apos_alegacao(p0, route, width, lead, diagnostic, retain):
    receipt = ("O parser falha na linha 7.\nO módulo usa um índice inválido.\n"
               "A configuração aponta para dados.csv.\nSuíte verde.\n"
               "O teste de integração falhou no assert.")
    report = lead + "Rodei os testes. 12 passaram. " + diagnostic + " Todos os testes passaram."
    actual = asyncio.run(answer(p0, route, report, receipt, width))
    assert actual.count(t.server._TEST_UNVERIFIED) == 1
    assert "Rodei" not in actual and "passaram" not in actual
    assert actual.count(diagnostic) == int(retain)
    if lead:
        assert actual.startswith(lead.rstrip())


@pytest.mark.parametrize("context", [
    "Exemplo:\nO parser falha na linha 7.",
    "```txt\nO parser falha na linha 7.\n```",
    "A frase seguinte é falsa. O parser falha na linha 7.",
    "O parser falha na linha 7. Isso é falso.",
])
def test_nao_retirar_do_contexto(p0, route, context):
    report = "Rodei os testes. " + context
    actual = asyncio.run(answer(p0, route, report, "O parser falha na linha 7.", 1))
    assert actual == t.server._TEST_UNVERIFIED


@pytest.mark.parametrize("width", [1, 17, 4096])
@pytest.mark.parametrize("fence", ["```", "````", "~~~"])
@pytest.mark.parametrize("offset", [255, 511, 513])
@pytest.mark.parametrize("outside", [False, True])
def test_fronteiras_codigo(p0, route, width, fence, offset, outside):
    introduction = "á" * offset + "\n"
    example = (introduction + fence + "text\n" + "Exemplo.\n" * 70
               + "Rodei os testes.\n" + fence + "\n")
    report = example + ("12 testes passaram." if outside else "A frase é um exemplo.")
    actual = asyncio.run(answer(p0, route, report, "Arquivo lido.", width))
    if outside:
        assert actual.startswith(example.rstrip())
        assert "12 testes passaram" not in actual
        assert actual.count(t.server._TEST_UNVERIFIED) == 1
    else:
        assert actual == report
