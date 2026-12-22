"""GOAL-REVIEW 22/12 (A/B/C): decisao vinculada a tentativa e nivel superior.

A — o veredito pertence a tentativa que produziu o texto: status
terminal failed/cancelled/canceled/interrupted, status AUSENTE (fim de
fluxo sem delta.message_done) e truncamento de transporte NUNCA viram
veredito. Recuperacao autorizada limpa decide por si.

B — decisao SO de nivel superior (o parser de referencia le do 1o {
ao ultimo }): objeto dentro de array/campo nao e veredito; campos
decisorios duplicados na raiz invalidam; semanticas conflitantes nao
sao decididas por ordem.

C — orcamento unico: inicio, retry vazio, nudge e resgate JSON
compartilham _REVIEW_GEN_BUDGET; apos invoke rejeitado em revisao,
nenhuma geracao nova.
"""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server
from test_review_overflow import _run_round, gateway_env  # noqa: F401
from test_turn_policy_repro import _invoke_events, _text_events

DONE = '{"verdict":"done","reason":"A saida confirma 2 + 2 = 4."}'
CONT = ('{"verdict":"continue","reason":"Falta verificar.",'
        '"next_step":"Ler o resultado."}')
ERR = "Encontrei um problema ao responder. Tente novamente."


# ---------- A: estado terminal da tentativa ----------

@pytest.mark.parametrize("status", ["failed", "cancelled", "canceled",
                                    "interrupted", ""])
def test_status_nao_completo_nao_conclui(status):
    texto, cat = server._review_verdict_final(
        DONE, status=status, turn_id="t1")
    assert cat == "estado_tentativa"
    # o parser de referencia leria o objeto completo do texto bruto:
    # a entrega sai como NOTA sem JSON (nada aproveitavel ao juiz)
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto


def test_truncado_nao_conclui():
    texto, cat = server._review_verdict_final(
        DONE, truncated=True, turn_id="t2")
    assert cat == "truncado" and texto == server._REVIEW_ESTADO_NOTE


def test_failed_sem_json_aproveitavel_segue_original():
    # contrato review_failed_status: o texto original chega ao juiz
    # (sem objeto aproveitavel, nao ha nota a fabricar)
    texto, cat = server._review_verdict_final(ERR, status="failed")
    assert cat == "estado_tentativa" and texto == ERR


def test_recuperacao_limpa_decide_por_si():
    # falha anterior nao contamina resposta nova completa e valida
    texto, cat = server._review_verdict_final(ERR, status="failed")
    assert cat == "estado_tentativa"
    texto, cat = server._review_verdict_final(CONT, status="completed")
    assert cat == "valid" and texto == CONT


def test_sem_message_done_nao_conclui_e2e(gateway_env, monkeypatch):
    # status AUSENTE (fim de fluxo sem delta.message_done) nao e prova
    # de sucesso: o objeto completo do texto NUNCA chega ao juiz
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(DONE)[:1])
    result, items = asyncio.run(_run_round(_review_body_stream()))
    assert result["text"] == server._REVIEW_ESTADO_NOTE
    assert server._RESCUE["review_valido"] == antes_valido


def _review_body_stream():
    from test_review_overflow import _review_body
    return _review_body()


def _review_body_json():
    body = _review_body_stream()
    body["response_format"] = {"type": "json_object"}
    return body


def test_review_failed_status_nao_conclui_e2e(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(DONE, status="failed"))
    result, _items = asyncio.run(_run_round(_review_body_stream()))
    assert result["text"] == server._REVIEW_ESTADO_NOTE
    assert server._RESCUE["review_valido"] == antes_valido


# ---------- B: decisao so de nivel superior ----------

def test_vetor_array_nao_e_veredito():
    # o parser de referencia ler o objeto DENTRO do array (1o { ate
    # ultimo }): o gateway recusa e a entrega vira nota sem JSON
    texto, cat = server._review_verdict_final("[" + DONE + "]")
    assert cat == "invalid_json" and texto == server._REVIEW_ESTADO_NOTE


def test_aninhado_em_campo_nao_e_veredito():
    # objeto aninhado sem contrato na raiz: o juiz nao decodifica o
    # externo (sem verdict) — o original segue e ele pausa
    aninhado = '{"evidence":' + DONE + '}'
    texto, cat = server._review_verdict_final(aninhado)
    assert cat == "missing_field" and texto == aninhado


def test_campo_repetido_invalida_decisao():
    # JSON.parse de referencia resolve duplicado pelo ULTIMO valor
    # (done): escolher continue fabricaria decisao que o juiz nao ve
    repetido = '{"verdict":"continue","verdict":"done","reason":"x"}'
    texto, cat = server._review_verdict_final(repetido)
    assert cat == "campo_repetido" and texto == server._REVIEW_ESTADO_NOTE


def test_conflito_nao_decide_por_ordem():
    # CONT antes de DONE: ambiguous; sem JSON aproveitavel (span do
    # 1o { ao ultimo } nao parseia) -> original segue ao juiz
    texto, cat = server._review_verdict_final(CONT + "\n" + DONE)
    assert cat == "ambiguous" and texto == CONT + "\n" + DONE
    # DONE antes de CONT: mesma decisao — ordem nao escolhe
    texto, cat = server._review_verdict_final(DONE + "\n" + CONT)
    assert cat == "ambiguous" and texto == DONE + "\n" + CONT


def test_equivalentes_consolidam_ultima_ocorrencia():
    texto, cat = server._review_verdict_final(DONE + "\n" + DONE)
    assert cat == "valid" and texto == DONE


def test_prose_pura_segue_original():
    texto, cat = server._review_verdict_final("Analisei o teste.")
    assert cat == "invalid_json" and texto == "Analisei o teste."


def test_scan_ignora_objeto_aninhado_e_aceita_raiz():
    sem, inv, cortado = server._scan_vereditos_top_level(
        '{"a":{"verdict":"done","reason":"x"}}')
    assert sem == {} and not cortado
    com, inv, cortado = server._scan_vereditos_top_level(
        '{"verdict":"done","reason":"x"}')
    assert len(com) == 1 and inv == "" and not cortado


def test_corte_cauda_acima_do_teto_e_fail_closed():
    # texto acima de _JSON_EXTRACT_MAX_CHARS: a cauda descartada pode
    # conter decisao — o prefixo sozinho nao comprova decisao unica
    longo = DONE + "x" * (server._JSON_EXTRACT_MAX_CHARS + 64)
    texto, cat = server._review_verdict_final(longo)
    assert cat == "corte_cauda" and texto == server._REVIEW_ESTADO_NOTE


# ---------- C: orcamento unico e invoke bloqueado ----------

def test_resgate_respeita_orcamento_e2e(gateway_env, monkeypatch):
    # inicial vazio -> nudge "texto" consome a recuperacao unica; o
    # resgate JSON NAO pode abrir a 3a geracao
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(""))
    gateway_env.chat_script.append(_text_events("texto"))
    gateway_env.chat_script.append(_text_events(DONE))  # so comeria o bug
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 2
    assert result["text"] == "texto"
    assert server._RESCUE["review_valido"] == antes_valido


def test_invoke_rejeitado_bloqueia_resgate_e2e(gateway_env, monkeypatch):
    # invoke no pedido de revisao e rejeitado ao backend: nenhuma
    # geracao nova (nem resgate JSON) pode acontecer depois
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_invoke_events())
    gateway_env.chat_script.append(_text_events(DONE))  # so comeria o bug
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 1
    assert result["text"] == ""
    assert not result.get("calls")
    assert server._RESCUE["review_valido"] == antes_valido


def test_resgate_limpo_apos_estado_ruim_e2e(gateway_env, monkeypatch):
    # retomada: tentativa interrompida + recuperacao completa e valida
    # -> a resposta nova decide por si (falha anterior nao contamina)
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(
        '{"verdict":"continue","reason":"Ainda falta ver', "interrupted"))
    gateway_env.chat_script.append(_text_events(CONT))
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 2
    assert result["text"] == CONT
    assert server._RESCUE["review_valido"] == antes_valido + 1


def test_resgate_com_estado_ruim_nao_entrega_veredito_e2e(
        gateway_env, monkeypatch):
    # resgate que termina failed NUNCA entrega o objeto que produziu
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events("texto"))
    gateway_env.chat_script.append(_text_events(DONE, status="failed"))
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 2
    assert result["text"] == "texto"  # decisao do base, sem veredito
    assert server._RESCUE["review_valido"] == antes_valido


def test_orcamento_igual_para_nudge_e_resgate(gateway_env, monkeypatch):
    # interrupted -> nudge (2/2 orcamento); resgate JSON suprimido
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(
        '{"verdict":"continue","reason":"Ainda falta ver', "interrupted"))
    gateway_env.chat_script.append(_text_events(
        '{"verdict":"continue","reason":"Ainda falta ver', "interrupted"))
    gateway_env.chat_script.append(_text_events(CONT))  # so comeria o bug
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 2
    assert server._RESCUE["review_valido"] == antes_valido


# ---------- 2a revisao (achado 1): extração generica nao esconde veredito ----------

def test_valido_seguido_de_vazio_json_object_e2e(gateway_env, monkeypatch):
    # obj validos + "{}" no fim: a extracao generica escolhe o
    # FECHAMENTO mais tardio e devolveria "{}"; a camada de revisao
    # entrega o span validado e o juiz conclui (delta 1)
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(_text_events(DONE + "\n{}"))
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert len(gateway_env.recorded_chats) == 1
    assert result["text"] == DONE
    assert server._RESCUE["review_valido"] == antes_valido + 1


def test_valido_seguido_de_objeto_sem_contrato_e2e(gateway_env, monkeypatch):
    # {"verdict":...} + {"meta":"extra"} (objeto raiz sem contrato):
    # o span extraido nao satisfaz o contrato do veredito — decisao
    # validada pela camada de revisao que segue ao juiz
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 4096)
    antes_valido = server._RESCUE["review_valido"]
    gateway_env.chat_script.append(
        _text_events(DONE + '\n{"meta":"extra"}'))
    result, _items = asyncio.run(_run_round(_review_body_json()))
    assert result["text"] == DONE
    assert server._RESCUE["review_valido"] == antes_valido + 1


def test_next_step_duplicado_sozinho_invalida():
    # duplicata de campo decisório restrita a next_step tambem
    # invalida a decisão (o parser de referencia resolveria pelo ultimo)
    texto, cat = server._review_verdict_final(
        '{"verdict":"done","reason":"x","next_step":"a","next_step":"b"}')
    assert cat == "campo_repetido" and "verdict" not in texto


def test_guarda_recusa_span_sem_contrato():
    # base do guard do achado 1: span extraido sem verdict e recusado,
    # span com contrato valido e aceito
    assert server._review_valida_objeto({}) == "missing_field"
    assert server._review_valida_objeto(
        {"verdict": "done", "reason": "x"}) is None
