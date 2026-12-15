# -*- coding: utf-8 -*-
"""Supressao de re-anuncio na continuacao (dogfood trunc, B1).

O modelo repete na continuacao a mesma abertura streamada no turno do
invoke (pre_text) — o cliente via o preambulo 2x. O _reannouncer consome
o texto enquanto casa literalmente com pre_text; divergiu, restaura.
"""
from server import _reannouncer

PRE = "Vou buscar o conteúdo atual do calc.py e o histórico dele para montar a análise completa."


def test_reanuncio_exato_multichunk_todo_suprimido():
    r = _reannouncer(PRE)
    # o mesmo texto em 3 chunks: nada deve chegar ao cliente
    assert r(PRE[:30]) == ""
    assert r(PRE[30:70]) == ""
    assert r(PRE[70:]) == ""
    # corpo novo depois: passa normal
    assert r("\n\nRelatório completo.") == "\n\nRelatório completo."


def test_reanuncio_com_corpo_no_mesmo_chunk():
    r = _reannouncer(PRE)
    resto = r(PRE + "\n\n## Análise\nO arquivo tem 4 funções.")
    assert resto == "\n\n## Análise\nO arquivo tem 4 funções."


def test_texto_diferente_desde_o_inicio_nao_suprime():
    r = _reannouncer(PRE)
    assert r("Começando de outra forma: ") == "Começando de outra forma: "


def test_divergencia_no_meio_do_chunk_restaura():
    r = _reannouncer(PRE)
    # primeiros 30 chars casam, depois diverge
    vis = PRE[:30] + "DIVERGIU AQUI"
    assert r(vis) == vis  # restaura tudo, char a char


def test_sem_pre_text_passthrough():
    r = _reannouncer("")
    assert r("qualquer coisa") == "qualquer coisa"


def test_pre_text_maior_que_400_limitado():
    pre = "A" * 500
    r = _reannouncer(pre)  # so os primeiros 400 sao considerados
    assert r("A" * 400) == ""
    assert r("A" * 50) == "A" * 50  # divergiu: passou direto


def test_reanuncio_e_depois_nada_mais_e_consumido():
    r = _reannouncer(PRE)
    assert r(PRE) == ""
    # apos divergir (completou o prefixo), NADA mais e suprimido
    assert r(PRE) == PRE  # repetiu de novo: emite (e fala do corpo)
