"""Regressao: reann + _json_finalize na continuacao de revisao.

Quando o re-anuncio suprime o prefixo repetido, ``streamed`` e a base
pos-reann enviada ao finalize. Depois que o finalize roda, porem, a
entrega canonica em stream tem que usar ``full`` (o resultado do
finalize/resgate), nao voltar para ``streamed``. Voltar para a base
bruta perdia um resgate valido e desfazia a canonicalizacao de uma
raiz com extras sob schema estrito.
"""
import asyncio
import json
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_review_overflow import (  # noqa: E402,F401
    _continuation_review_body, _run_round, _streamed_text, gateway_env)
from test_turn_policy_repro import (  # noqa: E402
    _invoke_events, _text_events, _tool_body)

PREFIX = "Vou verificar o resultado dos testes. "
CONT = ('{"verdict":"continue","reason":"Falta verificar.",'
        '"next_step":"Ler o resultado."}')
DONE = '{"verdict":"done","reason":"Tudo passou."}'
# Forma produzida pela projecao da raiz (json.dumps, sem extras).
CONT_CANONICO = json.dumps(json.loads(CONT), ensure_ascii=False)

SCHEMA_ESTRITO = {
    "type": "json_schema",
    "json_schema": {
        "name": "verdict",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "enum": ["done", "continue", "blocked", "paused",
                             "wait"],
                },
                "reason": {"type": "string"},
                "next_step": {"type": "string"},
            },
            "required": ["verdict", "reason"],
            "additionalProperties": False,
        },
    },
}


def _body_continuacao_schema() -> dict:
    body = _continuation_review_body()
    body["response_format"] = SCHEMA_ESTRITO
    return body


async def _prime_invoke_com_prefixo() -> None:
    # O texto antes do invoke vira o pre_text; na continuacao o modelo
    # repete esse prefixo e o reannouncer o suprime (reann_suprimiu).
    from test_turn_policy_repro import ScriptedMuseClient
    ScriptedMuseClient.chat_script.append(
        _text_events(PREFIX)[:1] + _invoke_events())
    result, _items = await _run_round(_tool_body("Rode os testes"))
    assert result.get("calls"), "setup round should emit the invoke"


@pytest.mark.parametrize("required", [False, True])
def test_continuacao_reann_resgate_valido_nao_e_descartado(
        gateway_env, monkeypatch, required):
    # Base pos-reann invalida e LONGA (>400 chars): nao dispara nudge
    # (que consumiria o orcamento de recuperacao), entao quem recupera
    # e o resgate do _json_finalize, com CONT limpo.
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    base_invalida = "Analisei a saida e ainda nao consigo concluir. " * 12
    assert len(base_invalida) > 400
    antes_valido = server._RESCUE["review_valido"]
    antes_vazio = server._RESCUE.get("review_vazio_pos_reann", 0)

    async def go():
        await _prime_invoke_com_prefixo()
        gateway_env.continue_script.append(
            _text_events(PREFIX + base_invalida))
        gateway_env.chat_script.append(_text_events(CONT))  # resgate
        body = _body_continuacao_schema()
        if required:
            body["tool_choice"] = "required"
        return await _run_round(body)

    result, items = asyncio.run(go())
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 2  # setup + resgate
    # O delta unico e o result carregam o veredito do RESGATE, nao a
    # base bruta pos-reann que o finalize ja tinha recusado.
    assert _streamed_text(items) == CONT
    assert result["text"] == CONT
    assert not result.get("json_unsatisfied")
    assert server._RESCUE["review_valido"] == antes_valido + 1
    assert server._RESCUE.get("review_vazio_pos_reann", 0) == antes_vazio


@pytest.mark.parametrize("required", [False, True])
def test_continuacao_reann_raiz_com_extras_entrega_canonico(
        gateway_env, monkeypatch, required):
    # Raiz continue com evidence contendo filho done: o schema estrito
    # rejeita o extra, o helper projeta a raiz autorizada sem extras.
    # (_json_ok generico enxerga o filho que satisfaz o schema e nao
    # dispara nudge; a decisao continua sendo a da raiz.)
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    raiz_com_extras = (
        '{"verdict":"continue","reason":"Falta verificar.",'
        '"next_step":"Ler o resultado.","evidence":' + DONE + '}')
    antes_valido = server._RESCUE["review_valido"]
    antes_vazio = server._RESCUE.get("review_vazio_pos_reann", 0)

    async def go():
        await _prime_invoke_com_prefixo()
        gateway_env.continue_script.append(
            _text_events(PREFIX + raiz_com_extras))
        body = _body_continuacao_schema()
        if required:
            body["tool_choice"] = "required"
        return await _run_round(body)

    result, items = asyncio.run(go())
    assert len(gateway_env.recorded_continues) == 1
    assert len(gateway_env.recorded_chats) == 1  # so o setup, sem resgate
    # Delta e result: raiz continue canonicalizada, sem evidence e sem
    # o filho done — nao a base bruta pos-reann.
    assert _streamed_text(items) == CONT_CANONICO
    assert result["text"] == CONT_CANONICO
    assert "evidence" not in result["text"]
    assert json.loads(result["text"])["verdict"] == "continue"
    assert server._RESCUE["review_valido"] == antes_valido + 1
    assert server._RESCUE.get("review_vazio_pos_reann", 0) == antes_vazio
