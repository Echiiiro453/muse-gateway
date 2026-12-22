"""GOAL-REVIEW 22/12: sonda de integridade (120 combinacoes) no pytest.

Roda ``tests/goal_review/sonda_integridade.py`` em SUBPROCESSO isolado
(interpreter corrente — o do venv, que tem as dependencias), com a RAIZ
DO PROJETO como argumento absoluto (contrato do testar.py), DIRETORIO
TEMPORARIO proprio como cwd (a sonda nao pode depender do cwd do pytest)
e PRAZO FINITO. Codigo de saida e resumo completo sao obrigatorios:
``CASOS 120 FALHAS 0`` e exit 0. Linhas ``FALHA`` da sonda entram na
mensagem de erro (resumo completo), sem alterar as expectativas dela.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

GOAL_REVIEW = Path(__file__).resolve().parent / "goal_review"
SONDA = GOAL_REVIEW / "sonda_integridade.py"
RAIZ = GOAL_REVIEW.parents[1]
# 120 casos x (gateway subprocess + juiz real); execucao observada ~2 min
# no venv local. Prazo finito e generoso para maquinas lentas de CI.
PRAZO_S = 900


def test_sonda_integridade_120_casos_zero_falhas(tmp_path):
    """Meta da sonda: 120 casos, 0 falhas, codigo de saida 0."""
    assert SONDA.is_file(), f"sonda ausente: {SONDA}"
    assert RAIZ.is_dir(), f"raiz do projeto ausente: {RAIZ}"
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(SONDA), str(RAIZ)],
            cwd=str(tmp_path),  # diretorio temporario: isolamento de cwd
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=PRAZO_S,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        pytest.fail(f"sonda excedeu o prazo finito de {PRAZO_S}s "
                    f"(interpreter={sys.executable})")
    saida = [linha for linha in (proc.stdout or "").splitlines()
             if linha.strip()]
    falhas = [linha for linha in saida if linha.startswith("FALHA")]
    resumo = saida[-1] if saida else "(sem saida)"
    detalhe = (f"sonda exit={proc.returncode} resumo={resumo!r}\n"
               + "\n".join(falhas[-20:])
               + "\nstderr:\n" + (proc.stderr or "")[-2000:])
    assert proc.returncode == 0, detalhe
    assert resumo == "CASOS 120 FALHAS 0", detalhe
