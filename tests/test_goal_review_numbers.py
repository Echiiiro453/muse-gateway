"""GOAL-REVIEW numeros: sonda de numeros (60 casos) no pytest.

Roda ``tests/goal_review/sonda_numeros.py`` em SUBPROCESSO isolado
(interpreter corrente -- o venv local tem as dependencias --, ``-B``
e ``-X int_max_str_digits=4300``), com a RAIZ DO PROJETO como
argumento absoluto (contrato do testar.py), DIRETORIO TEMPORARIO
proprio como cwd, PYTHONPATH absoluto com ``tests/goal_review``
(import de validar_f1_f4/testar) e a raiz, e PRAZO FINITO.

O juiz roda em Node 24 EXPLICITO: primeiro o Node 24 local em
``.venv/node24/node_modules/node/bin`` (o PATH global pode apontar
para outra versao), senao o ``node`` do PATH (CI instala Node 24);
a versao 24 e verificada e o diretorio absoluto do binario e
prependido ao PATH do subprocesso. Sem Node 24 a sonda FALHA --
skip so em desenvolvimento local, com ALLOW_GOAL_BATTERY_SKIP=1
explicito, como na bateria do pacote. Codigo de saida zero e resumo
exato ``NUMEROS 60 FALHAS 0`` sao obrigatorios. Linhas ``FALHA`` da
sonda entram na mensagem de erro, sem alterar as expectativas dela.

Teste adicional de equivalencia: para resposta direta (DONE) e
tentativa recusada com inteiro de 4301 digitos ou NaN seguida de outra
limpa -- recuperacao interna (obj/schema) e/ou novo pedido do juiz
(base; e, na variante juiz, todos os formatos) --, nos formatos
base/obj/schema, o texto reconstruido do SSE (h.request de
testar.py) tem de ser identico ao nao-stream, com o mesmo contador
review_valido, finish_reason, geracoes por pedido e acao do juiz, e expectativas
por formato. Tambem em subprocesso isolado, com a sonda embutida
escrita no diretorio temporario e feed por pedido do juiz (a
recusada nunca se repete no pedido seguinte).
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GOAL_REVIEW = Path(__file__).resolve().parent / "goal_review"
SONDA = GOAL_REVIEW / "sonda_numeros.py"
RAIZ = GOAL_REVIEW.parents[1]
# 60 casos (gateway + juiz real); prazo finito e generoso para
# maquinas lentas de CI, como os wrappers das sondas 120/F1-F4.
PRAZO_S = 900
PRAZO_EQUIV_S = 300


def _node24():
    """Node 24 explicito (local do venv, senao PATH), ou None.

    A versao de cada candidato e verificada: binario de outra versao
    maior (ex.: Node 26 no PATH global) nao serve.
    """
    bin_local = RAIZ / ".venv" / "node24" / "node_modules" / "node" / "bin"
    candidatos = [bin_local / "node.exe", bin_local / "node",
                  shutil.which("node")]
    vistos = set()
    for candidato in candidatos:
        if not candidato or str(candidato) in vistos:
            continue
        vistos.add(str(candidato))
        caminho = Path(candidato)
        if not caminho.is_file():
            continue
        try:
            out = subprocess.check_output(
                [str(caminho), "--version"], text=True, timeout=30)
        except Exception:
            continue
        m = re.match(r"v(\d+)\.", (out or "").strip())
        if m and int(m.group(1)) == 24:
            return str(caminho.resolve())
    return None


def _exigir_node24():
    node = _node24()
    if node is None:
        msg = ("Node 24 nao encontrado (.venv/node24 local nem PATH): "
               "a sonda de numeros e obrigatoria (CI instala Node "
               "24). Em desenvolvimento local, pule explicitamente "
               "com ALLOW_GOAL_BATTERY_SKIP=1.")
        if os.environ.get("ALLOW_GOAL_BATTERY_SKIP") == "1":
            pytest.skip(msg)
        pytest.fail(msg)
    return node


def _env(node):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # O runner (testar.py) resolve "node" pelo PATH: prepend do
    # diretorio absoluto do Node 24 validado, vencendo o PATH global.
    env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    # sys.path do subprocesso inclui tests/goal_review e a raiz por
    # caminhos absolutos, sem depender do cwd nem de PYTHONPATH herdado.
    env["PYTHONPATH"] = os.pathsep.join([str(GOAL_REVIEW), str(RAIZ)])
    return env


def _rodar(script, tmp_path, prazo_s):
    node = _exigir_node24()
    try:
        return subprocess.run(
            [sys.executable, "-B", "-X", "int_max_str_digits=4300",
             str(script), str(RAIZ)],
            cwd=str(tmp_path),  # diretorio temporario: isolamento de cwd
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=prazo_s, env=_env(node))
    except subprocess.TimeoutExpired:
        pytest.fail(f"sonda excedeu o prazo finito de {prazo_s}s "
                    f"(interpreter={sys.executable}, node={node})")


def _exigir_resumo(proc, esperado):
    saida = [linha.strip() for linha in (proc.stdout or "").splitlines()
             if linha.strip()]
    falhas = [linha for linha in saida if linha.startswith("FALHA")]
    resumo = saida[-1] if saida else "(sem saida)"
    detalhe = (f"sonda exit={proc.returncode} resumo={resumo!r}\n"
               + "\n".join(falhas[-50:])
               + "\nstderr:\n" + (proc.stderr or "")[-2000:])
    assert proc.returncode == 0, detalhe
    assert resumo == esperado, detalhe
    assert not falhas, detalhe


def test_sonda_numeros_60_casos_zero_falhas(tmp_path):
    """Meta da sonda: 60 casos, 0 falhas, codigo de saida 0."""
    assert SONDA.is_file(), f"sonda ausente: {SONDA}"
    assert RAIZ.is_dir(), f"raiz do projeto ausente: {RAIZ}"
    proc = _rodar(SONDA, tmp_path, PRAZO_S)
    _exigir_resumo(proc, "NUMEROS 60 FALHAS 0")


# Sonda de equivalencia SSE x nao-stream, escrita no tmp dir do teste
# e rodada no mesmo subprocesso isolado. Reusa o harness de testar.py
# (h.request ja reconstroi o texto do SSE e le o nao-stream) e o juiz
# real (h.Reviewer, Node 24 pelo PATH do subprocesso).
_SONDA_EQUIV = r'''
import asyncio
import contextlib
import io
import sys
from unittest.mock import patch
import validar_f1_f4 as v

h = v.h


async def executar(juiz, formato, stream, feeds):
    # feeds: respostas programadas POR PEDIDO do juiz. A tentativa
    # recusada (inteiro de 4301 digitos) nunca se repete no pedido
    # seguinte: o segundo pedido recebe sempre a resposta limpa.
    async with h.start() as (http, modelo):
        historico, _ = await h.main_steps(http, modelo, stream)
        p = juiz.step(begin=True, objective=h.OBJ, shell=False, user=None)
        antes = h.s._RESCUE["review_valido"]
        tentativas = 0
        textos = []
        https = []
        geracoes = []
        finishes = []
        while p["type"] == "generate":
            tentativas += 1
            assert tentativas <= len(feeds)
            corpo = h.make(
                historico + [dict(role="user", content=p["prompt"])], stream)
            if formato == "obj":
                corpo["response_format"] = {"type": "json_object"}
            elif formato == "schema":
                corpo["response_format"] = h.SCHEMA
            inicio = len(modelo.calls)
            modelo.feed(*feeds[tentativas - 1])
            r = await h.request(http, corpo)
            modelo.queue.clear()
            geracoes.append(len(modelo.calls) - inicio)
            https.append(r["http"])
            textos.append(r["text"])
            finishes.append(r["finish"])
            if r["http"] != 200 or r["tools"] or h.s.state["pending_invokes"]:
                juiz.step(abort=True)
                p = {"action": "http_error"}
                break
            p = juiz.step(text=r["text"])
        return {
            "acao": p["action"],
            "validos": h.s._RESCUE["review_valido"] - antes,
            "tentativas": tentativas,
            "geracoes": geracoes,
            "https": https,
            "textos": textos,
            "finishes": finishes,
        }


def resumir(resultado):
    return (resultado["acao"], resultado["validos"],
             resultado["tentativas"], resultado["geracoes"],
             resultado["https"], resultado["finishes"],
            [(len(t), t[:80]) for t in resultado["textos"]])


def esperado(nome, fmt):
    # Expectativas por formato: obj/schema tem resgate interno no
    # mesmo pedido (2 geracoes, 1 tentativa do juiz); base, sem
    # response_format, entrega a recusa e o juiz pede de novo
    # (1 geracao por pedido, 2 tentativas), recebendo a limpa.
    base = {"acao": "complete", "validos": 1}
    if nome == "direta":
        return {**base, "tentativas": 1, "geracoes": [1],
                "textos": [h.DONE]}
    if nome.endswith("recuperacao_interna") and fmt != "base":
        return {**base, "tentativas": 1, "geracoes": [2],
                "textos": [h.DONE]}
    geracoes = [1, 1] if fmt == "base" else [2, 1]
    return {**base, "tentativas": 2, "geracoes": geracoes,
            "textos": None}  # [recusado != DONE, DONE]


def conferir(nome, fmt, resultado):
    esp = esperado(nome, fmt)
    if resultado["https"] != [200] * resultado["tentativas"]:
        return False
    if len(resultado["finishes"]) != resultado["tentativas"]:
        return False
    for chave in ("acao", "validos", "tentativas", "geracoes"):
        if resultado[chave] != esp[chave]:
            return False
    if esp["textos"] is not None:
        return resultado["textos"] == esp["textos"]
    textos = resultado["textos"]
    return (len(textos) == 2 and textos[0] != h.DONE
            and textos[1] == h.DONE)


async def run():
    sys.addaudithook(h.no_network)
    assert sys.get_int_max_str_digits() == 4300
    longo = h.DONE[:-1] + ',"extra":' + "7" * 4301 + "}"
    nan = h.DONE[:-1] + ',"extra":NaN}'
    casos = [
        # Direta limpa de primeira.
        ("direta", [[h.DONE], [h.DONE]]),
        # Recusada -> limpa no resgate interno (obj/schema); em base
        # o DONE programado e descartado com o pedido e o segundo
        # pedido do juiz recebe outro DONE limpo.
        ("recuperacao_interna", [[longo, h.DONE], [h.DONE]]),
        # Recusada tambem no resgate interno -> limpa so no segundo
        # pedido do juiz, em todos os formatos.
        ("recuperacao_juiz", [[longo, longo], [h.DONE, h.DONE]]),
        ("nan_recuperacao_interna", [[nan, h.DONE], [h.DONE]]),
        ("nan_recuperacao_juiz", [[nan, nan], [h.DONE, h.DONE]]),
    ]
    total = erros = 0
    with patch.object(h.s, "MuseClient", h.FakeClient), h.Reviewer() as juiz:
        for nome, feeds in casos:
            for fmt in ("base", "obj", "schema"):
                resultados = {}
                for stream in (False, True):
                    with contextlib.redirect_stdout(io.StringIO()):
                        resultados[stream] = await executar(
                            juiz, fmt, stream, feeds)
                total += 1
                if resultados[False] != resultados[True]:
                    erros += 1
                    print("FALHA", nome, fmt, "sse!=nao-stream",
                          resumir(resultados[True]),
                          "vs", resumir(resultados[False]))
                elif not conferir(nome, fmt, resultados[False]):
                    erros += 1
                    print("FALHA", nome, fmt, resumir(resultados[False]),
                          "esperado", esperado(nome, fmt))
    print("EQUIV_SSE", total, "FALHAS", erros)
    return int(total != 15 or erros != 0)


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(run()))
    finally:
        h.TEMP.cleanup()
'''


def test_equivalencia_sse_e_nao_stream_direta_e_recuperacao(tmp_path):
    """SSE reconstruido == nao-stream (texto, review_valido, juiz)."""
    assert RAIZ.is_dir(), f"raiz do projeto ausente: {RAIZ}"
    sonda = tmp_path / "sonda_equiv_sse.py"
    sonda.write_text(_SONDA_EQUIV, encoding="utf-8")
    proc = _rodar(sonda, tmp_path, PRAZO_EQUIV_S)
    _exigir_resumo(proc, "EQUIV_SSE 15 FALHAS 0")
