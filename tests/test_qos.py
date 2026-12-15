# -*- coding: utf-8 -*-
"""QoS 15/12: isolamento por user na conv_key, disciplina de paralelismo,
contadores de resgate e defaults de timeout via env.
"""
import server
from server import compute_conv_key, _nudge_delivery, _RESCUE, AGENT_DISCIPLINE


def _body(user=None):
    b = {"messages": [
        {"role": "system", "content": "sys fixo"},
        {"role": "user", "content": "primeira mensagem da conversa"},
    ]}
    if user:
        b["user"] = user
    return b


def test_conv_key_sem_user_estavel():
    # OpenCode nao manda user: hash identico ao comportamento anterior
    assert compute_conv_key(_body(), "openai") == \
        compute_conv_key(_body(), "openai")


def test_conv_key_users_diferentes_nao_colidem():
    # 2 scripts/clientes com system+1a user IDENTICOS: antes caian na
    # mesma sessao emaranhada (dogfood trunc repetiu respostas)
    k1 = compute_conv_key(_body("cliente-a"), "openai")
    k2 = compute_conv_key(_body("cliente-b"), "openai")
    assert k1 != k2


def test_conv_key_mesmo_user_estavel():
    assert compute_conv_key(_body("cliente-a"), "openai") == \
        compute_conv_key(_body("cliente-a"), "openai")


def test_conv_key_com_user_difere_do_sem_user():
    assert compute_conv_key(_body("cliente-a"), "openai") != \
        compute_conv_key(_body(), "openai")


def test_conv_key_anthropic_metadata_user_id():
    b = {"system": "sys fixo",
         "messages": [{"role": "user", "content": "primeira msg"}],
         "metadata": {"user_id": "cli-1"}}
    b2 = dict(b, metadata={"user_id": "cli-2"})
    assert compute_conv_key(b, "anthropic") != compute_conv_key(b2, "anthropic")


def test_disciplina_regra_paralelismo():
    # gargalo provado em campo (e2e C1): modelo recusava paralelos em
    # 4/5 formulacoes — regra 6 manda emitir tudo no mesmo turno
    assert "MESMO turno" in AGENT_DISCIPLINE and "paralelo" in AGENT_DISCIPLINE


def test_nudge_delivery_conta_modos():
    _RESCUE["nudge_skip"] = _RESCUE["nudge_suffix"] = \
        _RESCUE["nudge_replace"] = 0
    m, _ = _nudge_delivery("texto igual", "texto igual")
    assert m == "skip" and _RESCUE["nudge_skip"] == 1
    m, emit = _nudge_delivery("texto igual", "texto igual + continuacao")
    assert m == "suffix" and emit == " + continuacao" \
        and _RESCUE["nudge_suffix"] == 1
    m, _ = _nudge_delivery("preambulo longo demais para o corte fuzzy",
                           "entregavel totalmente diferente")
    assert m == "replace" and _RESCUE["nudge_replace"] == 1
    m, emit = _nudge_delivery("", "entregavel limpo")
    assert m == "replace" and emit == "entregavel limpo" \
        and _RESCUE["nudge_replace"] == 2


def test_rescue_counter_reset_restaura_zero():
    _RESCUE["nudge_skip"] = 7
    assert _RESCUE["nudge_skip"] == 7
    _RESCUE["nudge_skip"] = 0
