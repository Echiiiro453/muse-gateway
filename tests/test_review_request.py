"""Unitario de _review_request e _review_verdict_final (GOAL-REVIEW).

Endurecimento 21/12: so roles user/system contam (eco do marcador numa
resposta do ASSISTANT nao bufferiza turno normal), protocolo anthropic
(/v1/messages) tambem detectado, e o veredito bufferizado sai como
objeto unico quando o texto contem um (prioridade 1 do pacote) — prosa
pura/fragmento quebrado seguem intactos ao juiz.

G11: sem recarregar `server` nem alterar os.environ — o kill-switch e
fixado por teste via monkeypatch sobre a constante do modulo (com
restore automatico) e os contadores de _RESCUE sao restaurados ao
fim de cada teste, entao nada vaza para o resto da suite.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

JUDGE = "You are now the reviewer. Decida o veredito do objetivo."


@pytest.fixture(autouse=True)
def _review_ligado_e_contadores_limpos(monkeypatch):
    # _review_request depende da constante lida na importacao; fixar via
    # monkeypatch torna o teste independente do ambiente/ordem da suite.
    monkeypatch.setattr(server, "REVIEW_BUFFER_ENABLED", True)
    antes = dict(server._RESCUE)
    yield
    server._RESCUE.clear()
    server._RESCUE.update(antes)


# ---------- _review_request: openai ----------

def test_openai_user_ultima():
    body = {"messages": [
        {"role": "user", "content": "estado do objetivo"},
        {"role": "user", "content": JUDGE}]}
    assert server._review_request(body, "openai") is True


def test_openai_multimodal():
    body = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": JUDGE}]}]}
    assert server._review_request(body, "openai") is True


def test_openai_system_role():
    body = {"messages": [
        {"role": "system", "content": JUDGE},
        {"role": "user", "content": "estado"}]}
    assert server._review_request(body, "openai") is True


def test_openai_echo_assistant_nao_detecta():
    # objetivo que CITA o prompt do juiz numa resposta do assistante:
    # turno normal do agente nao pode ser bufferizado (falso positivo)
    body = {"messages": [
        {"role": "user", "content": "explique o judge do goal"},
        {"role": "assistant", "content": "o judge diz: " + JUDGE}]}
    assert server._review_request(body, "openai") is False


def test_openai_fora_da_janela_de_4():
    body = {"messages": [{"role": "user", "content": JUDGE}] + [
        {"role": "user", "content": f"mensagem {i}"}
        for i in range(4)]}
    assert server._review_request(body, "openai") is False


def test_openai_sem_marker():
    body = {"messages": [{"role": "user", "content": "revisa isso"}]}
    assert server._review_request(body, "openai") is False


# ---------- _review_request: anthropic e guardas ----------

def test_anthropic_system_e_mensagens():
    assert server._review_request(
        {"system": JUDGE, "messages": []}, "anthropic") is True
    assert server._review_request(
        {"system": "outro", "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": JUDGE}]}]},
        "anthropic") is True


def test_anthropic_echo_assistant_nao_detecta():
    assert server._review_request(
        {"system": None, "messages": [
            {"role": "assistant", "content": JUDGE}]},
        "anthropic") is False


def test_guardas_de_entrada():
    assert server._review_request("nao-dict", "openai") is False
    assert server._review_request(
        {"messages": [{"role": "user", "content": JUDGE}]},
        "grpc") is False


def test_kill_switch_desligado_nao_detecta(monkeypatch):
    monkeypatch.setattr(server, "REVIEW_BUFFER_ENABLED", False)
    body = {"messages": [{"role": "user", "content": JUDGE}]}
    assert server._review_request(body, "openai") is False


# ---------- _review_verdict_final ----------

def test_objeto_unico_passa_intacto():
    obj = '{"verdict":"continue","reason":"Falta verificar o teste."}'
    assert server._review_verdict_final(obj) == obj


def test_prose_e_cercas_viram_objeto():
    texto = '```json\n{"verdict":"done","reason":"ok"}\n```'
    assert server._review_verdict_final(texto) == (
        '{"verdict":"done","reason":"ok"}')


def test_dois_objetos_vira_o_ultimo():
    texto = ('{"verdict":"done","reason":"a"}\n'
             '{"verdict":"continue","reason":"b"}')
    assert server._review_verdict_final(texto) == (
        '{"verdict":"continue","reason":"b"}')


def test_fragmento_quebrado_vira_original():
    frag = '{"verdict":"continue","reason":"Ainda falta ver'
    assert server._review_verdict_final(frag) == frag


def test_prosa_pura_vira_original():
    prosa = "Nao consegui decidir sem a saida do teste."
    assert server._review_verdict_final(prosa) == prosa
