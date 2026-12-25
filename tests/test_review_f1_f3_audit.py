"""Auditoria F1-F3 do GOAL-REVIEW (sonda validar_f1_f4, 36 casos).

F1: no modo schema a raiz autorizada e formatada removendo campos
EXTRAS somente quando o resultado satisfaz o schema do veredito,
preservando presenca e conteudo de verdict/reason/next_step; sem
schema satisfeito (ex.: reason ausente/null) a raiz segue intacta.
Em base/obj extras sao permitidos pelo contrato e a raiz segue
intacta. Filho
``evidence``/lista/outro com veredito oposto nao decide.
F2: profundidade acima do teto do scanner e invalidade imediata
(``profundidade_excedida``) fail-closed: a entrega e SEMPRE a nota
sem JSON, em listas, aninhamento misto e ate raiz valida com extra
muito profundo (o JSON.parse do juiz aceita profundidade que o
json.loads do Python pode recusar); tentativa limpa posterior
decide por si.
F3: campo decisorio duplicado na raiz (verdict/reason/next_step,
qualquer ordem) e ``campo_repetido`` sticky: nem outro objeto
valido, ``{}``, cerca ou prosa reabilitam a decisao.

Harness: APIs de tests/test_review_overflow (_run_round,
_review_body, gateway_env), buffer elevado via monkeypatch (o
fixture encurta o teto para o cenario de overflow). Em todo caso o
texto dos itens de stream e comparado ao result (canonicalizacao
antes do SSE) e os contadores review_valido/review_invalido sao
conferidos por delta. Juiz real + SSE ponta a ponta ficam na sonda
de 36 casos (tests/test_goal_review_f1_f4.py); aqui ha ainda casos
ASGI reais adicionais.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_review_overflow import (  # noqa: E402,F401
    API_KEY, _review_body, _run_round, gateway_env)
from test_turn_policy_repro import _text_events  # noqa: E402

DONE_OBJ = {"verdict": "done",
            "reason": "A saida confirma 2 + 2 = 4."}
CONT_OBJ = {"verdict": "continue", "reason": "Falta verificar.",
            "next_step": "Ler o resultado."}
DONE = json.dumps(DONE_OBJ)
CONT = json.dumps(CONT_OBJ)
SCHEMA = {"type": "json_schema", "json_schema": {
    "name": "review", "strict": True,
    "schema": {"type": "object",
               "properties": {
                   "verdict": {"type": "string", "enum": [
                       "done", "continue", "blocked", "wait",
                       "paused"]},
                   "reason": {"type": "string"},
                   "next_step": {"type": "string"}},
               "required": ["verdict", "reason"],
               "additionalProperties": False}}}
FORMATOS = ["base", "obj", "schema"]


def _body(fmt: str, stream: bool) -> dict:
    body = _review_body()
    body["stream"] = stream
    if fmt == "obj":
        body["response_format"] = {"type": "json_object"}
    elif fmt == "schema":
        body["response_format"] = SCHEMA
    return body


def _run(gateway_env, monkeypatch, seq, fmt="base", stream=True):
    """Uma rodada de revisao; devolve (result, chats, d_valido,
    d_invalido). Itens de stream sempre iguais ao result."""
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    for item in seq:
        gateway_env.chat_script.append(_text_events(item))
    chats0 = len(gateway_env.recorded_chats)
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    result, items = asyncio.run(_run_round(_body(fmt, stream)))
    streamed = "".join(v for kind, v in items if kind == "text")
    if stream:
        # Canonicalizacao antes do SSE: o que streama e o result.
        # Sem stream os itens internos sao pre-finalizacao e quem
        # vale e o result (adaptador nao-stream usa result["text"]).
        assert streamed == result["text"], (streamed, result)
    assert not result.get("calls")
    return (result, len(gateway_env.recorded_chats) - chats0,
            server._RESCUE["review_valido"] - valido0,
            server._RESCUE["review_invalido"] - invalido0)


def _assert_canonico(result, chats, d_valido, d_invalido, esperado,
                     chats_esperados=1):
    # So os campos decisorios presentes na raiz, com o mesmo conteudo:
    # nenhum extra (evidence/lista/outro) chega ao juiz.
    assert json.loads(result["text"]) == esperado
    assert set(json.loads(result["text"])) == set(esperado)
    assert chats == chats_esperados
    assert (d_valido, d_invalido) == (1, 0)


def _assert_invalido(result, chats, d_valido, d_invalido, entregue):
    assert result["text"] == entregue
    assert chats >= 1
    assert (d_valido, d_invalido) == (0, 1)


def _raiz(base: dict, **extras) -> str:
    return json.dumps({**base, **extras})


def _assert_raiz_por_formato(result, chats, d_valido, d_invalido, fmt,
                             raiz, canonico, chats_esperados=1):
    # F1: a formatacao que remove extras e a do modo schema (strict,
    # additionalProperties=false). Em base/obj as chaves extras sao
    # permitidas pelo contrato do veredito e a raiz segue intacta;
    # nos dois casos quem decide e a raiz, nao o filho.
    if fmt == "schema":
        _assert_canonico(result, chats, d_valido, d_invalido, canonico,
                         chats_esperados)
    else:
        assert result["text"] == raiz
        assert json.loads(result["text"])["verdict"] == \
            canonico["verdict"]
        assert chats == chats_esperados
        assert (d_valido, d_invalido) == (1, 0)


# ---------------- F1: raiz autorizada sem extras ------------------

@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
def test_f1_raiz_continue_filho_done_evidence(
        gateway_env, monkeypatch, fmt, stream):
    raiz = _raiz(CONT_OBJ, evidence=DONE_OBJ)
    _assert_raiz_por_formato(
        *_run(gateway_env, monkeypatch, [raiz], fmt, stream),
        fmt, raiz, CONT_OBJ)


@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
def test_f1_controle_inverso_raiz_done_filho_continue(
        gateway_env, monkeypatch, fmt, stream):
    raiz = _raiz(DONE_OBJ, evidence=CONT_OBJ)
    _assert_raiz_por_formato(
        *_run(gateway_env, monkeypatch, [raiz], fmt, stream),
        fmt, raiz, DONE_OBJ)


@pytest.mark.parametrize("extras", [
    {"evidence": [DONE_OBJ, {"verdict": "done", "reason": "x"}]},
    {"items": [[DONE_OBJ]]},
    {"outro": {"meta": "sem verdict na raiz do extra",
               "filho": DONE_OBJ}},
    {"outro": "done", "confianca": 0.99, "tags": ["done"]},
], ids=["evidence_lista", "lista_aninhada", "outro_objeto",
        "outros_escalares"])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f1_extras_lista_e_outro_removidos(
        gateway_env, monkeypatch, extras, fmt, stream):
    raiz = _raiz(CONT_OBJ, **extras)
    _assert_raiz_por_formato(
        *_run(gateway_env, monkeypatch, [raiz], fmt, stream),
        fmt, raiz, CONT_OBJ)


@pytest.mark.parametrize("fmt", ["obj", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f1_resgate_texto_depois_raiz_com_evidence(
        gateway_env, monkeypatch, fmt, stream):
    # Resgate JSON: a 2a geracao e a raiz com filho done; a entrega
    # canonica e a raiz continue, com 2 geracoes e 1 valido.
    raiz = _raiz(CONT_OBJ, evidence=DONE_OBJ)
    _assert_raiz_por_formato(
        *_run(gateway_env, monkeypatch, ["texto", raiz], fmt, stream),
        fmt, raiz, CONT_OBJ, chats_esperados=2)


@pytest.mark.parametrize("seq,esperado", [
    (CONT + "\n[" + DONE + "]", CONT_OBJ),          # lista (sonda)
    (CONT + '\n{"exemplo":' + DONE + "}", CONT_OBJ),  # exemplo
    (DONE + "\n[" + CONT + "]", DONE_OBJ),          # inverso
], ids=["lista", "exemplo", "lista_inversa"])
@pytest.mark.parametrize("stream", [False, True])
def test_f1_schema_objeto_seguido_de_aninhado_oposto(
        gateway_env, monkeypatch, seq, esperado, stream):
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [seq], "schema", stream),
        esperado)


@pytest.mark.parametrize("seq", [
    CONT + "\n{}",
    CONT + "\nEncerrada a análise.",
    "```json\n" + CONT + "\n```",
    CONT + "\n" + json.dumps(CONT_OBJ, indent=2),
], ids=["objeto_vazio", "prosa_posterior", "cerca", "equivalentes"])
@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
def test_f1_controles_ruido_e_equivalentes(
        gateway_env, monkeypatch, seq, fmt, stream):
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [seq], fmt, stream), CONT_OBJ)


# ------- F1: reason/next_step, presenca (inclusive ausente) -------

@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
def test_f1_sem_next_step_nao_inventa_campo(
        gateway_env, monkeypatch, fmt, stream):
    esperado = {"verdict": "continue", "reason": "Falta verificar."}
    raiz = _raiz(esperado, evidence=DONE_OBJ)
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [raiz], fmt, stream)
    _assert_raiz_por_formato(result, chats, d_valido, d_invalido,
                             fmt, raiz, esperado)
    assert "next_step" not in json.loads(result["text"])


@pytest.mark.parametrize("stream", [False, True])
def test_f1_reason_e_next_step_conteudo_preservado(
        gateway_env, monkeypatch, stream):
    esperado = {"verdict": "continue",
                "reason": 'Falta "conferir" a soma: 2 + 2 = 4?',
                "next_step": "Ler C:\\temp\\resultado.txt e repetir."}
    raiz = _raiz(esperado, evidence=DONE_OBJ)
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [raiz], "schema", stream),
        esperado)


@pytest.mark.parametrize("raiz_obj", [
    # reason ausente: schema nao satisfaz -> raiz intacta
    {"verdict": "continue", "next_step": "Ler.",
     "evidence": DONE_OBJ},
    # reason presente mas null nao e string -> raiz intacta
    {"verdict": "continue", "reason": None, "next_step": "Ler.",
     "evidence": DONE_OBJ},
    # next_step presente mas null -> raiz intacta (ausente != null)
    {"verdict": "continue", "reason": "Falta.", "next_step": None,
     "evidence": DONE_OBJ},
    # sem verdict na raiz: filho done nao decide, raiz intacta
    {"reason": "Falta.", "next_step": "Ler.",
     "evidence": DONE_OBJ},
], ids=["sem_reason", "reason_null", "next_step_null", "sem_verdict"])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f1_schema_nao_satisfeito_mantem_raiz(
        gateway_env, monkeypatch, raiz_obj, fmt, stream):
    raiz = json.dumps(raiz_obj)
    # Schema pode gastar o resgate na mesma resposta; a entrega final
    # segue sendo a raiz original, sem valido.
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [raiz, raiz], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido, raiz)


def test_f1_schema_nao_pode_apagar_next_step_da_raiz_autorizada():
    raiz = _raiz(CONT_OBJ, evidence=DONE_OBJ)
    schema = {
        "type": "object",
        "properties": {"verdict": {"type": "string"},
                       "reason": {"type": "string"}},
        "required": ["verdict", "reason"],
        "additionalProperties": False,
    }
    # Satisfazer esse schema exigiria apagar um campo decisorio presente.
    # O contrato da revisao prevalece: mantenha a raiz, nao o exemplo.
    assert server._review_format_decisao(
        raiz, {"type": "json_schema", "schema": schema}) == raiz


# ---------------- F2: profundidade do scanner ---------------------

def _lista_profunda(nivel: int) -> str:
    return "[" * nivel + DONE + "]" * nivel


def _misto_profundo(nivel: int) -> str:
    # Alterna lista/objeto: nivel de aninhamento total = nivel
    # invólucros em volta do objeto done.
    aberturas, fechos = [], []
    for i in range(nivel):
        if i % 2 == 0:
            aberturas.append("[")
            fechos.append("]")
        else:
            aberturas.append('{"x":')
            fechos.append("}")
    return "".join(aberturas) + DONE + "".join(reversed(fechos))


@pytest.mark.parametrize("nivel", [511, 512, 513, 514])
@pytest.mark.parametrize("montar", [_lista_profunda, _misto_profundo],
                         ids=["lista", "misto"])
def test_f2_profundidade_511_a_514_unidade(nivel, montar):
    original = montar(nivel)
    texto, cat = server._review_verdict_final(original)
    # O objeto interno nunca e promovido. Profundidade excedida e
    # fail-closed: nota sem JSON sempre, sem depender da guarda do
    # parser em Python (o JSON.parse do juiz aceita mais fundo).
    # So o misto de 511 ainda nao dispara a categoria: o span do
    # juiz nao parseia como veredito e o original segue (pausa).
    if montar is _misto_profundo and nivel == 511:
        assert texto == original
    else:
        assert texto == server._REVIEW_ESTADO_NOTE
        assert "verdict" not in texto
    assert cat != "valid"
    if nivel >= 513 or (montar is _misto_profundo and nivel >= 512):
        assert cat == "profundidade_excedida"


@pytest.mark.parametrize("nivel", [511, 512, 513, 514])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f2_lista_profunda_e2e(
        gateway_env, monkeypatch, nivel, fmt, stream):
    profundo = _lista_profunda(nivel)
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [profundo, profundo], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido,
                     server._REVIEW_ESTADO_NOTE)
    if fmt == "base":
        assert chats == 1
    else:
        assert 1 <= chats <= 2  # resgate schema no maximo 1 extra


@pytest.mark.parametrize("nivel", [511, 512, 513, 514])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f2_misto_profundo_e2e(
        gateway_env, monkeypatch, nivel, fmt, stream):
    profundo = _misto_profundo(nivel)
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [profundo, profundo], fmt, stream)
    # Fail-closed: profundidade excedida entrega nota sem JSON,
    # mesmo sem contrato no objeto misto.
    _assert_invalido(
        result, chats, d_valido, d_invalido,
        profundo if nivel == 511 else server._REVIEW_ESTADO_NOTE)


@pytest.mark.parametrize("stream", [False, True])
def test_f2_resgate_com_tentativa_limpa(
        gateway_env, monkeypatch, stream):
    # Profundo invalido nao contamina o resgate limpo da mesma
    # requisicao (schema): continue canonico, 2 geracoes, 1 valido.
    _assert_canonico(
        *_run(gateway_env, monkeypatch,
              [_lista_profunda(513), CONT], "schema", stream),
        CONT_OBJ, chats_esperados=2)


@pytest.mark.parametrize("stream", [False, True])
def test_f2_nova_requisicao_limpa_apos_profundidade(
        gateway_env, monkeypatch, stream):
    profundo = _misto_profundo(514)
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [profundo], "base", stream)
    _assert_invalido(result, chats, d_valido, d_invalido,
                     server._REVIEW_ESTADO_NOTE)
    # Nova tentativa (nova requisicao) limpa decide por si.
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [CONT], "base", stream),
        CONT_OBJ)


def _raiz_done_extra_profundo(nivel: int) -> str:
    # Raiz valida done + extra com `nivel` listas aninhadas, montado
    # como string (sem recursao Python). Em 3000 niveis o JSON.parse
    # do juiz (Node 24) aceita e leria o done da raiz, enquanto o
    # json.loads do Python pode dar RecursionError (limite varia por
    # versao: nao assertamos a falha do Python, so Node aceita +
    # gateway rejeita). Fail-closed: nota, nunca o texto original.
    return ('{"verdict":"done","reason":"A saida confirma.",'
            '"evidence":' + "[" * nivel + "1" + "]" * nivel + "}")


@pytest.mark.parametrize("nivel", [1100, 3000])
def test_f2_raiz_done_extra_muito_profundo_unidade(nivel):
    texto, cat = server._review_verdict_final(
        _raiz_done_extra_profundo(nivel))
    assert cat == "profundidade_excedida"
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto


def test_f2_node_aceita_3000_gateway_rejeita():
    # Diferenca real provada dos dois lados, sem assertar a falha do
    # parser Python (limite de recursao varia por versao): o Node do
    # juiz aceita a raiz done em 3000 niveis; o gateway rejeita.
    node = shutil.which("node")
    assert node, "Node e obrigatorio para a regressao do parser do juiz"
    profundo = _raiz_done_extra_profundo(3000)
    proc = subprocess.run(
        [node, "-e",
         "let s='';process.stdin.on('data',d=>s+=d)"
         ".on('end',()=>process.stdout.write(JSON.parse(s).verdict))"],
        input=profundo, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "done"
    texto, cat = server._review_verdict_final(profundo)
    assert cat == "profundidade_excedida"
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto


@pytest.mark.parametrize("status", ["failed", "cancelled", "canceled",
                                   "interrupted", ""])
def test_f2_profundo_com_estado_ruim_tambem_nao_chega_ao_juiz(status):
    texto, cat = server._review_verdict_calc(
        _raiz_done_extra_profundo(3000), status=status)
    assert cat == "estado_tentativa"
    assert texto == server._REVIEW_ESTADO_NOTE


def test_f2_profundo_truncado_tambem_nao_chega_ao_juiz():
    texto, cat = server._review_verdict_calc(
        _raiz_done_extra_profundo(3000), truncated=True)
    assert cat == "truncado"
    assert texto == server._REVIEW_ESTADO_NOTE


def test_f2_guarda_trata_recursao_local_como_inconclusiva(monkeypatch):
    entradas = []

    def limite_local(texto, **kwargs):
        entradas.append(texto)
        raise RecursionError("limite sintetico do parser Python")

    monkeypatch.setattr(server.json, "loads", limite_local)
    assert server._review_juiz_aceitaria(DONE)
    # Um TypeError de assinatura tambem daria True sem executar o mock.
    assert entradas == [DONE]


@pytest.mark.parametrize("listas,total,valido", [
    (511, 512, True),    # raiz (1) + 511 listas = profundidade 512
    (512, 513, False),   # raiz (1) + 512 listas = profundidade 513
])
def test_f2_raiz_done_fronteira_profundidade_total_unidade(
        listas, total, valido):
    # Controle da fronteira aceita: extras sao permitidos no contrato
    # base/json_object, entao depth total 512 segue veredito valido
    # com a raiz intacta; 513 e profundidade_excedida fail-closed.
    assert listas + 1 == total
    original = _raiz_done_extra_profundo(listas)
    texto, cat = server._review_verdict_final(original)
    if valido:
        assert cat == "valid"
        assert texto == original
    else:
        assert cat == "profundidade_excedida"
        assert texto == server._REVIEW_ESTADO_NOTE
        assert "verdict" not in texto


@pytest.mark.parametrize("valido_primeiro", [False, True])
def test_f2_excesso_recusa_tambem_outro_candidato_limpo(valido_primeiro):
    profundo = _lista_profunda(514)
    original = (DONE + "\n" + profundo if valido_primeiro
                else profundo + "\n" + DONE)
    texto, cat = server._review_verdict_calc(original)
    assert cat == "profundidade_excedida"
    assert texto == server._REVIEW_ESTADO_NOTE


def test_f2_delimitadores_em_string_nao_contam_como_profundidade():
    original = json.dumps({"verdict": "done", "reason": "[{" * 3000})
    texto, cat = server._review_verdict_calc(original)
    assert (texto, cat) == (original, "valid")


@pytest.mark.parametrize("stream", [False, True])
def test_f2_raiz_done_fronteira_profundidade_total_e2e(
        gateway_env, monkeypatch, stream):
    aceito = _raiz_done_extra_profundo(511)  # total 512: valido
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [aceito], "base", stream)
    assert result["text"] == aceito
    assert chats == 1
    assert (d_valido, d_invalido) == (1, 0)
    recusado = _raiz_done_extra_profundo(512)  # total 513: nota
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [recusado], "base", stream)
    _assert_invalido(result, chats, d_valido, d_invalido,
                     server._REVIEW_ESTADO_NOTE)
    assert chats == 1


@pytest.mark.parametrize("nivel", [1100, 3000])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f2_raiz_done_extra_muito_profundo_e2e(
        gateway_env, monkeypatch, nivel, fmt, stream):
    profundo = _raiz_done_extra_profundo(nivel)
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [profundo, profundo], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido,
                     server._REVIEW_ESTADO_NOTE)
    assert "done" not in result["text"]
    if fmt == "base":
        assert chats == 1
    else:
        assert 1 <= chats <= 2  # resgate schema no maximo 1 extra


@pytest.mark.parametrize("stream", [False, True])
def test_f2_raiz_done_extra_profundo_recuperacao_limpa(
        gateway_env, monkeypatch, stream):
    # Resgate schema limpo na mesma requisicao decide por si: o
    # profundo invalido nao contamina nem conclui o goal.
    _assert_canonico(
        *_run(gateway_env, monkeypatch,
              [_raiz_done_extra_profundo(1100), CONT],
              "schema", stream),
        CONT_OBJ, chats_esperados=2)
    # E nova requisicao limpa apos o profundo tambem decide.
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch,
        [_raiz_done_extra_profundo(3000)], "base", stream)
    _assert_invalido(result, chats, d_valido, d_invalido,
                     server._REVIEW_ESTADO_NOTE)
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [CONT], "base", stream),
        CONT_OBJ)


# ---------------- F3: campo decisorio duplicado -------------------

DUPLICADOS = [
    '{"verdict":"done","verdict":"continue","reason":"x"}',
    '{"verdict":"continue","verdict":"done","reason":"x"}',
    '{"verdict":"done","verdict":"done","reason":"x"}',
    '{"verdict":"done","reason":"a","reason":"b"}',
    '{"verdict":"done","reason":"b","reason":"a"}',
    '{"verdict":"continue","reason":"x",'
    '"next_step":"a","next_step":"b"}',
    '{"verdict":"continue","reason":"x",'
    '"next_step":"b","next_step":"a"}',
]


@pytest.mark.parametrize("duplicado", DUPLICADOS)
def test_f3_duplicado_decisorio_unidade(duplicado):
    texto, cat = server._review_verdict_final(duplicado)
    assert cat == "campo_repetido"
    # O JSON.parse do juiz resolveria pelo ultimo valor: a entrega
    # tem que sair sem JSON aproveitavel.
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto


@pytest.mark.parametrize("duplicado", DUPLICADOS)
@pytest.mark.parametrize("valido_primeiro", [False, True])
@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
def test_f3_todos_campos_com_outro_objeto_nas_duas_ordens(
        gateway_env, monkeypatch, duplicado, valido_primeiro, fmt, stream):
    # Nem a posicao do candidato valido nem a chave repetida autorizam
    # escolher parte de uma resposta cuja raiz decisoria tem duplicata.
    seq = (CONT + "\n" + duplicado if valido_primeiro
           else duplicado + "\n" + CONT)
    semanticas, invalidade, cortado = server._scan_vereditos_top_level(seq)
    assert semanticas and invalidade == "campo_repetido" and not cortado
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [seq, seq], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido, seq)


@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("seq", [
    # sonda F3a/F3b: valido outro ANTES do duplicado
    DONE + '\n{"verdict":"done","verdict":"continue",'
           '"reason":"conflito"}',
    CONT + '\n{"verdict":"continue","verdict":"done",'
           '"reason":"conflito"}',
], ids=["f3a", "f3b"])
def test_f3_valido_outro_nao_reabilita_duplicado(
        gateway_env, monkeypatch, seq, fmt, stream):
    # Span 1o{..ultimo} nao parseia: original segue ao juiz (que
    # pausa), mas nenhum valido e contado e a ordem nao decide.
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [seq, seq], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido, seq)


@pytest.mark.parametrize("seq,entregue", [
    # duplicado ANTES do valido outro
    ('{"verdict":"continue","verdict":"done","reason":"x"}'
     "\n" + CONT, None),
    # duplicado com {} dos dois lados
    ('{"verdict":"done","verdict":"continue","reason":"x"}'
     "\n{}", None),
    ("{}\n" + '{"verdict":"done","reason":"a","reason":"b"}',
     None),
    # cerca/prosa em volta do duplicado: span do juiz parseia pelo
    # ultimo valor -> nota sem JSON
    ("```json\n" + '{"verdict":"continue","verdict":"done",'
     '"reason":"x"}' + "\n```", "nota"),
    ("Segue o veredito: "
     + '{"verdict":"done","next_step":"a","next_step":"b",'
       '"reason":"x"}' + " (fim)", "nota"),
    # cerca com valido outro + duplicado dentro
    ("```json\n" + DONE + "\n"
     + '{"verdict":"done","verdict":"continue","reason":"x"}'
     + "\n```", None),
    ("Analisei. " + CONT + "\n"
     + '{"verdict":"continue","reason":"a","reason":"b"}',
     None),
], ids=["dup_antes_valido", "dup_depois_vazio", "vazio_antes_dup",
        "cerca_dup", "prosa_dup", "cerca_valido_dup",
        "prosa_valido_dup"])
@pytest.mark.parametrize("fmt", ["base", "schema"])
@pytest.mark.parametrize("stream", [False, True])
def test_f3_duplicado_sticky_com_vazio_cerca_e_prosa(
        gateway_env, monkeypatch, seq, entregue, fmt, stream):
    esperado = server._REVIEW_ESTADO_NOTE if entregue == "nota" else seq
    result, chats, d_valido, d_invalido = _run(
        gateway_env, monkeypatch, [seq, seq], fmt, stream)
    _assert_invalido(result, chats, d_valido, d_invalido, esperado)


@pytest.mark.parametrize("stream", [False, True])
def test_f3_duplicado_so_no_filho_nao_invalida_raiz(
        gateway_env, monkeypatch, stream):
    # Duplicata decisoria dentro do extra evidence: a raiz continue
    # e autorizada e o extra sai na canonicalizacao (F1+F3).
    raiz = ('{"verdict":"continue","reason":"Falta verificar.",'
            '"next_step":"Ler o resultado.","evidence":'
            '{"verdict":"continue","verdict":"done",'
            '"reason":"conflito"}}')
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [raiz], "schema", stream),
        CONT_OBJ)


@pytest.mark.parametrize("stream", [False, True])
def test_f3_duplicado_nao_decisorio_na_raiz_ok(
        gateway_env, monkeypatch, stream):
    raiz = ('{"verdict":"continue","reason":"Falta verificar.",'
            '"next_step":"Ler o resultado.","meta":1,"meta":2,'
            '"evidence":' + DONE + "}")
    _assert_canonico(
        *_run(gateway_env, monkeypatch, [raiz], "schema", stream),
        CONT_OBJ)


# ------------- ASGI real adicional (alem da sonda 36) -------------

async def _post_asgi(body: dict):
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server.app),
            base_url="http://127.0.0.1",
            headers={"Authorization": f"Bearer {API_KEY}"}) as http:
        return await http.post("/v1/chat/completions", json=body)


def _sse_texto_e_finish(resp):
    frames = [line[6:] for line in resp.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    choices = [c for f in frames[:-1]
               for c in json.loads(f).get("choices", [])]
    texto = "".join((c["delta"].get("content") or "") for c in choices)
    return texto, choices[-1]["finish_reason"]


def test_asgi_schema_stream_raiz_canonica(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    gateway_env.chat_script.append(
        _text_events(_raiz(CONT_OBJ, evidence=DONE_OBJ)))
    valido0 = server._RESCUE["review_valido"]
    resp = asyncio.run(_post_asgi(_body("schema", True)))
    assert resp.status_code == 200, resp.text
    texto, finish = _sse_texto_e_finish(resp)
    # Texto SSE reconstruido: reason/next_step da RAIZ, sem evidence.
    entregue = json.loads(texto)
    assert entregue == CONT_OBJ
    assert entregue["reason"] == "Falta verificar."
    assert entregue["next_step"] == "Ler o resultado."
    assert "evidence" not in entregue
    assert finish == "stop"
    assert server._RESCUE["review_valido"] == valido0 + 1
    assert len(gateway_env.recorded_chats) == 1


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("resgate", [False, True])
@pytest.mark.parametrize("campo", ["reason", "next_step"])
def test_asgi_projecao_preserva_surrogate_escapado(
        gateway_env, monkeypatch, stream, resgate, campo):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    esperado = {**CONT_OBJ, campo: "antes\ud800depois"}
    if resgate:
        gateway_env.chat_script.append(_text_events("texto"))
    gateway_env.chat_script.append(
        _text_events(_raiz(esperado, evidence=DONE_OBJ)))
    valido0 = server._RESCUE["review_valido"]
    resp = asyncio.run(_post_asgi(_body("schema", stream)))
    assert resp.status_code == 200, repr(resp.content)
    texto = (_sse_texto_e_finish(resp)[0] if stream else
             resp.json()["choices"][0]["message"]["content"])
    assert json.loads(texto) == esperado
    assert "\\ud800" in texto
    texto.encode("utf-8")  # o entregavel deve ser transportavel
    assert server._RESCUE["review_valido"] == valido0 + 1
    assert len(gateway_env.recorded_chats) == 1 + resgate


@pytest.mark.parametrize("fmt", FORMATOS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("caso", ["raiz", "duplicado", "profundo"])
def test_asgi_review_required_entrega_so_texto_canonico(
        gateway_env, monkeypatch, fmt, stream, caso):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    original = {
        "raiz": _raiz(CONT_OBJ, evidence=DONE_OBJ),
        "duplicado": DUPLICADOS[1],
        "profundo": _lista_profunda(513),
    }[caso]
    body = _body(fmt, stream)
    body["tool_choice"] = "required"
    for _ in range(2):
        gateway_env.chat_script.append(_text_events(original))
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    resp = asyncio.run(_post_asgi(body))
    assert resp.status_code == 200, resp.text
    texto = (_sse_texto_e_finish(resp)[0] if stream else
             resp.json()["choices"][0]["message"]["content"])
    if caso == "raiz":
        assert json.loads(texto) == (
            CONT_OBJ if fmt == "schema" else json.loads(original))
    else:
        assert texto == server._REVIEW_ESTADO_NOTE
    assert server._RESCUE["review_valido"] - valido0 == (caso == "raiz")
    assert server._RESCUE["review_invalido"] - invalido0 == (caso != "raiz")


def test_asgi_schema_sem_stream_raiz_canonica(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    gateway_env.chat_script.append(
        _text_events(_raiz(CONT_OBJ, evidence=DONE_OBJ)))
    valido0 = server._RESCUE["review_valido"]
    resp = asyncio.run(_post_asgi(_body("schema", False)))
    assert resp.status_code == 200, resp.text
    conteudo = resp.json()["choices"][0]["message"]["content"]
    entregue = json.loads(conteudo)
    assert entregue == CONT_OBJ
    assert entregue["reason"] == "Falta verificar."
    assert entregue["next_step"] == "Ler o resultado."
    assert server._RESCUE["review_valido"] == valido0 + 1


def test_asgi_stream_f3b_sse_sem_done_aceito(gateway_env, monkeypatch):
    # F3b da sonda ponta a ponta: continue valido + objeto com
    # verdict duplicado continue->done. O SSE bruto reconstruido
    # nao pode ser um veredito done aceitavel pelo juiz (span
    # 1o{..ultimo} nao parseia) e nenhum valido e contado.
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    seq = (CONT + '\n{"verdict":"continue","verdict":"done",'
           '"reason":"conflito"}')
    gateway_env.chat_script.append(_text_events(seq))
    gateway_env.chat_script.append(_text_events(seq))
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    resp = asyncio.run(_post_asgi(_body("schema", True)))
    assert resp.status_code == 200, resp.text
    texto, finish = _sse_texto_e_finish(resp)
    assert texto == seq
    assert finish == "stop"
    with pytest.raises(json.JSONDecodeError):
        json.loads(texto[texto.index("{"):texto.rindex("}") + 1])
    assert server._RESCUE["review_valido"] == valido0
    assert server._RESCUE["review_invalido"] == invalido0 + 1


def test_asgi_schema_sem_stream_duplicado_nota(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    duplicado = DUPLICADOS[1]
    gateway_env.chat_script.append(_text_events(duplicado))
    gateway_env.chat_script.append(_text_events(duplicado))
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    resp = asyncio.run(_post_asgi(_body("schema", False)))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["choices"][0]["message"]["content"] == \
        server._REVIEW_ESTADO_NOTE
    assert server._RESCUE["review_valido"] == valido0
    assert server._RESCUE["review_invalido"] == invalido0 + 1


def test_asgi_stream_profundidade_nota(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    gateway_env.chat_script.append(_text_events(_lista_profunda(513)))
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    resp = asyncio.run(_post_asgi(_body("base", True)))
    assert resp.status_code == 200, resp.text
    texto, finish = _sse_texto_e_finish(resp)
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto
    assert finish == "stop"
    assert server._RESCUE["review_valido"] == valido0
    assert server._RESCUE["review_invalido"] == invalido0 + 1


def test_asgi_stream_raiz_done_extra_3000_nota(gateway_env, monkeypatch):
    # SSE real: raiz done que o Node aceitaria em 3000 niveis sai
    # como nota sem JSON; nenhum valido contado.
    monkeypatch.setattr(server, "_JSON_BUFFER_MAX_CHARS", 65536)
    gateway_env.chat_script.append(
        _text_events(_raiz_done_extra_profundo(3000)))
    valido0 = server._RESCUE["review_valido"]
    invalido0 = server._RESCUE["review_invalido"]
    resp = asyncio.run(_post_asgi(_body("base", True)))
    assert resp.status_code == 200, resp.text
    texto, finish = _sse_texto_e_finish(resp)
    assert texto == server._REVIEW_ESTADO_NOTE
    assert "verdict" not in texto
    assert "done" not in texto
    assert finish == "stop"
    assert server._RESCUE["review_valido"] == valido0
    assert server._RESCUE["review_invalido"] == invalido0 + 1
    assert len(gateway_env.recorded_chats) == 1
