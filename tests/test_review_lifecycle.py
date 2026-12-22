"""Ciclo de vida do ledger de evidencias da revisao (R4, auditoria).

A evidencia e vinculada a INSTANCIA da sessao ({"sid", "itens"}):
expiracao por TTL descarta sessao E ledger, e evidencia de sessao
substituida/sumida nao e injetada no prompt de revisao de uma
execucao nova com a mesma conv_key (o contrato do TTL preve que o
mesmo prefixo pode representar execucao nova).
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

PROMPT = "corpo do prompt de revisao"
CONV = "conv-lifecycle"


@pytest.fixture(autouse=True)
def _estado_isolado():
    antes_ev = server.state.get("evidencias")
    antes_sess = server.state.get("sessions")
    server.state["evidencias"] = {}
    server.state["sessions"] = {}
    yield
    if antes_ev is None:
        server.state.pop("evidencias", None)
    else:
        server.state["evidencias"] = antes_ev
    if antes_sess is None:
        server.state.pop("sessions", None)
    else:
        server.state["sessions"] = antes_sess


def _sessao(sid, last_used=None):
    server.state["sessions"][CONV] = {
        "sid": sid, "created_at": 1.0,
        "last_used": time.time() if last_used is None else last_used}


def test_ttl_remove_sessao_e_evidencia_e_nova_execucao_comeca_limpa():
    _sessao("sid-A",
            last_used=time.time() - server.SESSION_RESUME_TTL_S - 60)
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_VELHA: PASS_OLD"}])
    assert server.state["evidencias"][CONV]["sid"] == "sid-A"
    # expiracao no inicio da rodada da NOVA execucao (mesma conv_key)
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert CONV not in server.state["sessions"]
    assert CONV not in server.state["evidencias"]
    # prompt de revisao nao contem mais a evidencia antiga
    assert server._acrescenta_evidencias_ao_prompt(PROMPT, CONV) == PROMPT
    # nova execucao com o mesmo prefixo: registra so a evidencia dela
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_NOVA: FAIL_NEW"}])
    _sessao("sid-B")  # sessao nova aberta na rodada
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_NOVA" in injetado
    assert "EVIDENCIA_VELHA" not in injetado


def test_ttl_sessao_fresca_preserva_sessao_e_evidencia():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "PROVA_SOMA_4: ok."}])
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert server.state["sessions"][CONV]["sid"] == "sid-A"
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "evidence ledger" in injetado and "PROVA_SOMA_4" in injetado


def test_ligacao_por_sid_na_injecao():
    server.state["evidencias"][CONV] = {
        "sid": "sid-A", "itens": ["PROVA_SOMA_4: ok."]}
    # mesma instancia: injeta
    _sessao("sid-A")
    assert "PROVA_SOMA_4" in server._acrescenta_evidencias_ao_prompt(
        PROMPT, CONV)
    # instancia substituida (restart/adocao sem TTL): NAO injeta
    _sessao("sid-B")
    assert server._acrescenta_evidencias_ao_prompt(PROMPT, CONV) == PROMPT
    # sessao sumida com ledger ligado: NAO injeta
    server.state["sessions"].pop(CONV)
    assert server._acrescenta_evidencias_ao_prompt(PROMPT, CONV) == PROMPT
    # ledger nao ligado (sid None): injeta com ou sem sessao
    server.state["evidencias"][CONV] = {
        "sid": None, "itens": ["PROVA_SOMA_4: ok."]}
    assert "PROVA_SOMA_4" in server._acrescenta_evidencias_ao_prompt(
        PROMPT, CONV)
    _sessao("sid-B")
    assert "PROVA_SOMA_4" in server._acrescenta_evidencias_ao_prompt(
        PROMPT, CONV)


def test_registro_liga_ao_sid_atual_e_substituicao_descarta_itens():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_A"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-A" and reg["itens"] == ["EVIDENCIA_A"]
    # sessao substituida sem TTL: evidencia de A nao injeta em B...
    _sessao("sid-B")
    assert server._acrescenta_evidencias_ao_prompt(PROMPT, CONV) == PROMPT
    # ...e registrar evidencia nova em B nao re-liga os itens de A
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_B"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-B" and reg["itens"] == ["EVIDENCIA_B"]
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_B" in injetado and "EVIDENCIA_A" not in injetado


def test_registro_sem_sessao_fica_nao_ligado_e_liga_depois():
    # tool results observados antes de haver entrada de sessao: sid None
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "PROVA_SOMA_4: ok."}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] is None
    # sessao aberta depois (mesma execucao): injeta e o proximo registro
    # liga o ledger a ela sem perder os itens
    _sessao("sid-A")
    assert "PROVA_SOMA_4" in server._acrescenta_evidencias_ao_prompt(
        PROMPT, CONV)
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "outra evidencia"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-A"
    assert reg["itens"] == ["PROVA_SOMA_4: ok.", "outra evidencia"]


def test_sessao_sumida_registro_novo_nao_ressuscita_itens_velhos():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_A"}])
    server.state["sessions"].pop(CONV)  # sumiu sem passar pelo TTL
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_NOVA"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] is None and reg["itens"] == ["EVIDENCIA_NOVA"]
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_NOVA" in injetado and "EVIDENCIA_A" not in injetado
