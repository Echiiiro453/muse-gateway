"""Regressão de diagnósticos concluídos. Usa o provedor simulado do projeto."""
import asyncio

import pytest

from test_turn_policy_repro import (
    gateway_env, p0, _request_p0, _post_p0, _public_p0, _text_events,
)


@pytest.mark.parametrize("api", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("answer", [
    pytest.param("Verificando o código, encontrei uma vírgula fora de lugar.", id="encontrei"),
    pytest.param("Verificando o código, achei uma vírgula fora de lugar.", id="achei"),
    pytest.param("Verificando o código, descobri uma vírgula fora de lugar.", id="descobri"),
    pytest.param("Lendo o log, identifiquei um erro de permissão.", id="identifiquei"),
])
def test_diagnostico_sem_acao_pendente(p0, api, stream, answer):
    body = _request_p0(api, stream, "Qual a causa da falha?", ["run_tests"])
    # O provedor dá apenas um diagnóstico, mesmo se chamado de novo.
    p0.chat_script.extend(_text_events(answer) for _ in range(3))
    result = asyncio.run(_post_p0(api, body))
    parts, calls, *_ = _public_p0(api, stream, result)
    assert ("".join(parts), len(p0.recorded_chats), calls) == (answer, 1, [])
