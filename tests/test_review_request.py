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


def test_openai_multimodal_primeira_linha():
    # A6: blocks multimodais — a 1a linha nao-vazia do texto manda
    body = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "outro assunto"},
        {"type": "text", "text": JUDGE}]}]}
    assert server._review_request(body, "openai") is False


def test_openai_system_role():
    # A6: o pedido REAL do juiz e a ULTIMA mensagem user/system. Judge
    # no system SEGUIDO de fala user comum NAO e revisao (posicao
    # estrita — eco antigo de system nao bufferiza execucao nova)
    body = {"messages": [
        {"role": "system", "content": JUDGE},
        {"role": "user", "content": "estado"}]}
    assert server._review_request(body, "openai") is False
    # judge como ultima mensagem do request (sem user depois) e revisao
    body2 = {"messages": [
        {"role": "user", "content": "estado"},
        {"role": "system", "content": JUDGE}]}
    assert server._review_request(body2, "openai") is True


def test_openai_citacao_literal_nao_detecta():
    # A6 (auditoria): user CITA o marcador no meio de uma pergunta
    # comum — nao e revisao (o modo revisao bloqueia ferramentas; um
    # falso positivo bloqueia o agente)
    body = {"messages": [
        {"role": "user", "content": "estado do objetivo"},
        {"role": "user",
         "content": 'Explique a frase "You are now the reviewer" '
                    "da documentacao."}]}
    assert server._review_request(body, "openai") is False


def test_openai_eco_historico_nao_detecta():
    # A6 (auditoria): pedido de revisao ANTIGO no historico + execucao
    # normal depois — a ultima mensagem manda
    body = {"messages": [
        {"role": "system", "content": "Confira o teste."},
        {"role": "user", "content": "estado do objetivo"},
        {"role": "user", "content": JUDGE},
        {"role": "assistant", "content": '{"verdict":"continue",'
                                         '"reason":"falta"}'},
        {"role": "user", "content": "Agora rode o teste normal."}]}
    assert server._review_request(body, "openai") is False


def test_openai_marcador_no_meio_da_linha_nao_detecta():
    # marcador dentro de frase (nao abre linha) — nao e revisao
    body = {"messages": [
        {"role": "user", "content": "Antes de tudo, lembre: "
                                    "You are now the reviewer, mas "
                                    "nao aplique agora."}]}
    assert server._review_request(body, "openai") is False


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


def test_next_step_null_classifica_invalid_type():
    # A4 (auditoria): campo PRESENTE com null e rejeitado pelo decoder
    # de referencia (Schema.optionalKey so aceita undefined/str) — o
    # gateway tem que rejeitar o MESMO valor; antes aceitava e o
    # veredito "valido" morria no juiz como paused
    texto = '{"verdict":"done","reason":"ok","next_step":null}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "invalid_type"


def test_next_step_ausente_e_valido():
    # A4: ausente != null — ausente continua valido
    texto = '{"verdict":"done","reason":"ok"}'
    final, cat = server._review_verdict_final(texto)
    assert final == texto and cat == "valid"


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
    # como valido — overflow e estado explicito. A1: a entrega agora e
    # a NOTA sem JSON (o teste da entrega integral esta em
    # test_overflow_entrega_nota_sem_json_e_nunca_o_prefixo)
    antes_valido = server._RESCUE["review_valido"]
    antes_overflow = server._RESCUE["review_overflow"]
    texto = '{"verdict":"done","reason":"objetivo completo"}'
    final, cat = server._review_verdict_final(texto, overflow=True)
    assert final == server._REVIEW_OVERFLOW_NOTE and cat == "overflow"
    assert server._RESCUE["review_valido"] == antes_valido
    assert server._RESCUE["review_overflow"] == antes_overflow + 1


def test_overflow_entrega_nota_sem_json_e_nunca_o_prefixo():
    # A1 (auditoria): prefixo truncado COM objeto completo antes do
    # corte — o parser do consumidor real (1o { ate ultimo }) aceitaria
    # o objeto e concluiria o goal. A entrega e a nota fixa SEM par de
    # chaves: parseVerdict do revisor nao encontra JSON e pausa
    texto = ('{"verdict":"done","reason":"objetivo completo"}\n\n'
             '   {"verdict":"continue","reason":"corr')
    final, cat = server._review_verdict_final(texto, overflow=True)
    assert cat == "overflow"
    assert final == server._REVIEW_OVERFLOW_NOTE
    assert "{" not in final and "}" not in final
    # o objeto completo que estava no prefixo NAO vazou
    assert "done" not in final


def test_overflow_nota_e_idempotente():
    # segunda passada sobre a nota (chamadores revalidam o result)
    final, cat = server._review_verdict_final(
        server._REVIEW_OVERFLOW_NOTE, overflow=True)
    assert final == server._REVIEW_OVERFLOW_NOTE and cat == "overflow"


# ---------- A5: ledger de evidencias da conversa ----------

def test_ledger_registra_dedup_e_capa():
    # ledger em estrutura PROPRIA (state["evidencias"]), fora do mapa de
    # sessoes: criar entrada de sessao por conv_key de continuacao
    # crescia o estado por rodada (reprovado pelo P14). Estado limitado:
    # teto por conversa E LRU de conversas.
    antes = server.state.get("evidencias")
    server.state["evidencias"] = {}
    try:
        r1 = {"id": "c1", "text": "PROVA_SOMA_4: teste 2 + 2 = 4 passou."}
        server._registrar_evidencias("conv-1", [r1])
        # reemissao do MESMO result (cliente reenvia historico) nao duplica
        server._registrar_evidencias("conv-1", [dict(r1)])
        server._registrar_evidencias("conv-1",
                                     [{"id": "c2",
                                       "text": "outro resultado"}])
        # R4: registro proprio {"sid", "itens"} — sem sessao ainda,
        # sid None (nao ligado)
        reg = server.state["evidencias"]["conv-1"]
        assert reg["sid"] is None
        leds = reg["itens"]
        assert len(leds) == 2 and leds[0].startswith("PROVA_SOMA_4")
        # mapa de sessoes NAO e tocado pelo ledger
        assert "conv-1" not in (server.state.get("sessions") or {})
        # item gigante truncado no teto por item, COM marcador (R3):
        # omitido real e item armazenado dentro do teto
        server._registrar_evidencias("conv-1",
                                     [{"id": "c3", "text": "x" * 5000}])
        item = server.state["evidencias"]["conv-1"]["itens"][2]
        assert len(item) <= server._EVIDENCIA_ITEM_MAX_CHARS
        assert "evidencia truncada pelo gateway" in item
        omitidos = int(item.split("gateway: ")[1].split(" ")[0])
        assert omitidos == 5000 - item.index("\n[evidencia truncada")
        # lista capada: evict do mais antigo
        for i in range(server._EVIDENCIA_MAX_ITENS + 2):
            server._registrar_evidencias(
                "conv-1", [{"id": f"c{i}", "text": f"res-{i}"}])
        leds = server.state["evidencias"]["conv-1"]["itens"]
        assert len(leds) == server._EVIDENCIA_MAX_ITENS
        assert leds[-1] == f"res-{i}"
        # LRU de conversas: teto duro de conversas retidas (P14)
        for i in range(server._EVIDENCIA_MAX_CONVERSAS + 3):
            server._registrar_evidencias(
                f"conv-lru-{i}", [{"id": "x", "text": f"ev-{i}"}])
        evs = server.state["evidencias"]
        assert len(evs) == server._EVIDENCIA_MAX_CONVERSAS
        # mais antigas evictadas, mais recentes retidas
        assert "conv-lru-0" not in evs
        assert f"conv-lru-{server._EVIDENCIA_MAX_CONVERSAS + 2}" in evs
    finally:
        if antes is None:
            server.state.pop("evidencias", None)
        else:
            server.state["evidencias"] = antes


def test_ledger_injeta_no_prompt_e_cama_vazio():
    prompt = "corpo do prompt de revisao"
    antes = server.state.get("evidencias")
    server.state["evidencias"] = {
        "conv-1": {"sid": None, "itens": ["PROVA_SOMA_4: ok."]},
        "conv-2": {"sid": None, "itens": ["", "   "]}}
    try:
        injetado = server._acrescenta_evidencias_ao_prompt(prompt, "conv-1")
        assert injetado.startswith(prompt)
        assert "PROVA_SOMA_4" in injetado
        assert "evidence ledger" in injetado
        # R3: o bloco declara retencao limitada/truncamento — fragmento
        # nao se passa de prova completa
        assert "Retention is limited" in injetado
        assert "most recent" in injetado
        assert "truncated" in injetado
        # ledger so de strings vazias: prompt intacto
        assert server._acrescenta_evidencias_ao_prompt(
            prompt, "conv-2") == prompt
        # sem ledger (sessao nova/sem tool results): prompt intacto
        assert server._acrescenta_evidencias_ao_prompt(
            prompt, "conv-inexistente") == prompt
    finally:
        if antes is None:
            server.state.pop("evidencias", None)
        else:
            server.state["evidencias"] = antes


def test_ledger_colisao_de_prefixo_retem_ambos_em_ordem():
    # R3: mesmos 100+ primeiros caracteres, conclusoes OPOSTAS — o dedup
    # antigo por prefixo descartava o FAIL mais novo e preservava o PASS
    # que ele contradiz. Identidade e o conteudo completo (sha256).
    antes = server.state.get("evidencias")
    server.state["evidencias"] = {}
    try:
        prefixo = "RESULTADO DA SUITE (saida completa do executor): " + \
            "x" * 80
        assert len(prefixo) > 100
        server._registrar_evidencias(
            "conv-r3", [{"id": "c1", "text": prefixo + "RESULT: PASS_OLD"}])
        server._registrar_evidencias(
            "conv-r3", [{"id": "c2", "text": prefixo + "RESULT: FAIL_NEW"}])
        itens = server.state["evidencias"]["conv-r3"]["itens"]
        assert len(itens) == 2
        assert itens[0].endswith("RESULT: PASS_OLD")
        assert itens[1].endswith("RESULT: FAIL_NEW")  # mais novo por ultimo
        injetado = server._acrescenta_evidencias_ao_prompt("p", "conv-r3")
        assert "PASS_OLD" in injetado and "FAIL_NEW" in injetado
        assert injetado.index("PASS_OLD") < injetado.index("FAIL_NEW")
    finally:
        if antes is None:
            server.state.pop("evidencias", None)
        else:
            server.state["evidencias"] = antes


def test_ledger_reemissao_identica_nao_duplica():
    # R3: reemissao IDENTICA do mesmo result continua 1 item (dedup por
    # hash do conteudo completo), inclusive item truncado reemitido.
    antes = server.state.get("evidencias")
    server.state["evidencias"] = {}
    try:
        r = {"id": "c1", "text": "PROVA_SOMA_4: teste 2 + 2 = 4 passou."}
        server._registrar_evidencias("conv-r3", [r])
        server._registrar_evidencias("conv-r3", [dict(r), dict(r)])
        gigante = {"id": "c2", "text": "y" * 5000}
        server._registrar_evidencias("conv-r3", [gigante])
        server._registrar_evidencias("conv-r3", [dict(gigante)])
        itens = server.state["evidencias"]["conv-r3"]["itens"]
        assert len(itens) == 2
        assert itens[0].startswith("PROVA_SOMA_4")
        assert "evidencia truncada pelo gateway" in itens[1]
    finally:
        if antes is None:
            server.state.pop("evidencias", None)
        else:
            server.state["evidencias"] = antes


def test_ledger_truncados_que_diferem_alem_do_corte_sao_distintos():
    # R3: dois originais iguais ate alem do corte, diferindo so no fim,
    # NAO colapsam — o marcador carrega o sha256 do texto integral.
    antes = server.state.get("evidencias")
    server.state["evidencias"] = {}
    try:
        base = "z" * 5000
        server._registrar_evidencias(
            "conv-r3", [{"id": "c1", "text": base + "PASS_OLD"}])
        server._registrar_evidencias(
            "conv-r3", [{"id": "c2", "text": base + "FAIL_NEW"}])
        itens = server.state["evidencias"]["conv-r3"]["itens"]
        assert len(itens) == 2 and itens[0] != itens[1]
        assert all("evidencia truncada pelo gateway" in t for t in itens)
    finally:
        if antes is None:
            server.state.pop("evidencias", None)
        else:
            server.state["evidencias"] = antes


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
