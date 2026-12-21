"""Unitario de _review_request e _review_verdict_final (GOAL-REVIEW).

Endurecimento 21/12: so roles user/system contam (eco do marcador numa
resposta do ASSISTANT nao bufferiza turno normal), protocolo anthropic
(/v1/messages) tambem detectado, e o veredito bufferizado sai com o
CONTRATO validado (verdict/reason/next_step; equivalentes normalizam,
contraditorios sao ambiguous) — prosa pura/fragmento quebrado seguem
intactos ao juiz.

G01/G10: a rejeicao de invoke bloqueado em revisao e entregue AO
BACKEND (ok=False + code=review_forbidden) — testada aqui como
integracao direta de _review_rejeita_invoke, nao so como ausencia de
tools na resposta.

G11: sem recarregar `server` nem alterar os.environ — o kill-switch e
fixado por teste via monkeypatch sobre a constante do modulo (com
restore automatico) e os contadores de _RESCUE sao restaurados ao
fim de cada teste, entao nada vaza para o resto da suite.
"""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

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
# API G02: retorna (texto_final, categoria) — a categoria em
# valid/invalid_json/missing_field/invalid_type/invalid_enum/ambiguous/
# overflow e a POLITICA multi-objeto: equivalentes normalizam,
# contraditorios sao ambiguous (texto original ao juiz).

def test_objeto_unico_passa_intacto():
    obj = '{"verdict":"continue","reason":"Falta verificar o teste."}'
    texto, cat = server._review_verdict_final(obj)
    assert texto == obj and cat == "valid"


def test_prose_e_cercas_viram_objeto():
    texto = '```json\n{"verdict":"done","reason":"ok"}\n```'
    final, cat = server._review_verdict_final(texto)
    assert final == '{"verdict":"done","reason":"ok"}' and cat == "valid"


def test_dois_objetos_equivalentes_viram_o_ultimo():
    texto = ('{"verdict":"continue","reason":"b"}\n'
             '{"verdict":"continue","reason":"b"}')
    final, cat = server._review_verdict_final(texto)
    assert final == '{"verdict":"continue","reason":"b"}' and cat == "valid"


def test_dois_objetos_contraditorios_sao_ambiguous():
    texto = ('{"verdict":"done","reason":"a"}\n'
             '{"verdict":"continue","reason":"b"}')
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "ambiguous"


def test_valido_seguido_de_invalido_entrega_o_valido():
    texto = ('{"verdict":"continue","reason":"b"}\n'
             '{"verdict":"done"}')
    final, cat = server._review_verdict_final(texto)
    assert final == '{"verdict":"continue","reason":"b"}' and cat == "valid"


def test_enum_invalido_classifica_invalid_enum():
    texto = '{"verdict":"yes","reason":"ok"}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "invalid_enum"


def test_reason_ausente_classifica_missing_field():
    final, cat = server._review_verdict_final('{"verdict":"done"}')
    assert final == '{"verdict":"done"}' and cat == "missing_field"


def test_reason_numero_classifica_invalid_type():
    texto = '{"verdict":"done","reason":42}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "invalid_type"


def test_next_step_numero_classifica_invalid_type():
    texto = '{"verdict":"done","reason":"ok","next_step":7}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "invalid_type"


def test_chaves_extras_sao_permitidas():
    # Schema.Struct de referencia nao e exhaustive
    texto = '{"verdict":"wait","reason":"r","outro":"campo"}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "valid"


def test_fragmento_quebrado_vira_original():
    frag = '{"verdict":"continue","reason":"Ainda falta ver'
    final, cat = server._review_verdict_final(frag)
    assert final == frag and cat == "invalid_json"


def test_prosa_pura_vira_original():
    prosa = "Nao consegui decidir sem a saida do teste."
    final, cat = server._review_verdict_final(prosa)
    assert final == prosa and cat == "invalid_json"


def test_overflow_nao_e_veredito_valido():
    # G06: prefixo truncado contendo {"verdict":"done",...} NAO conta
    # como valido — overflow e estado explicito
    antes_valido = server._RESCUE["review_valido"]
    antes_overflow = server._RESCUE["review_overflow"]
    texto = '{"verdict":"done","reason":"objetivo completo"}'
    final, cat = server._review_verdict_final(texto, overflow=True)
    assert final == texto and cat == "overflow"
    assert server._RESCUE["review_valido"] == antes_valido
    assert server._RESCUE["review_overflow"] == antes_overflow + 1


# ---------- G01/G10: rejeicao de invoke bloqueado ----------

class _ClientQueRegistra:
    def __init__(self, entregues):
        self.entregues = entregues

    async def invoke_result(self, invoke_id, payload, error=None):
        self.entregues.append((invoke_id, payload, error))


def test_rejeicao_invoke_review_forbidden_entregue_ao_backend():
    # G01/G10 regra 4: o backend RECEBE a recusa (ok=False + code
    # review_forbidden) em vez de aguardar resultado que nunca vem
    entregues = []
    entry = SimpleNamespace(client=_ClientQueRegistra(entregues))
    ev = {"payload": {"invoke_id": "inv-001", "command_id": "read_demo",
                      "params_json": "{}"}}
    asyncio.run(server._review_rejeita_invoke(entry, ev))
    assert len(entregues) == 1
    inv_id, payload, error = entregues[0]
    assert inv_id == "inv-001" and payload is None
    assert error["code"] == "review_forbidden"
    assert "nao executa ferramentas" in error["message"]
    assert server._RESCUE["review_invoke_bloqueado"] == 0  # quem conta e o chamador


def test_rejeicao_sem_invoke_id_ou_entry_e_no_op():
    entregues = []
    entry = SimpleNamespace(client=_ClientQueRegistra(entregues))
    asyncio.run(server._review_rejeita_invoke(
        entry, {"payload": {"command_id": "read_demo"}}))
    asyncio.run(server._review_rejeita_invoke(
        None, {"payload": {"invoke_id": "inv-002"}}))
    assert entregues == []


def test_rejeicao_falha_de_entrega_nao_derruba_turno(capsys):
    # o juiz avalia a avaliacao vazia e usa a propria tentativa 2 — a
    # falha de entrega da rejeicao NUNCA propaga excecao
    class ClientQueFalha:
        async def invoke_result(self, invoke_id, payload, error=None):
            raise RuntimeError("conexao fechada")

    entry = SimpleNamespace(client=ClientQueFalha())
    ev = {"payload": {"invoke_id": "inv-003", "command_id": "read_demo"}}
    asyncio.run(server._review_rejeita_invoke(entry, ev))
    assert "nao entregue" in capsys.readouterr().out


# ---------- G08/G10: guardas de shape do _review_request ----------

def test_messages_nao_lista_nao_derruba():
    # shape inesperado (messages string/None/int) => False, sem excecao
    for msgs in ("user", None, 42, {"role": "user"}):
        assert server._review_request(
            {"messages": msgs}, "openai") is False


def test_role_exotica_nao_detecta():
    # whitelist: so user/system sao autoridade do modo revisao
    for role in ("tool", "function", "developer", ""):
        body = {"messages": [{"role": role, "content": JUDGE}]}
        assert server._review_request(body, "openai") is False
