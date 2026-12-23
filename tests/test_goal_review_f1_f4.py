"""GOAL-REVIEW F1-F4: sonda do anexo (36 revisoes + restore) no pytest.

Roda ``tests/goal_review/validar_f1_f4.py`` em SUBPROCESSO isolado
(interpreter corrente), com a RAIZ DO PROJETO como argumento absoluto
(contrato do testar.py), DIRETORIO TEMPORARIO proprio como cwd,
PYTHONPATH incluindo ``tests/goal_review`` (import de testar.py) e
PRAZO FINITO. O Node vem do PATH do chamador (validacoes locais
prependem o Node 24); nenhum servico real e usado. Codigo de saida
zero e os DOIS resumos sao obrigatorios: ``REVISOES 36 FALHAS 0`` e
``RESTORE OK vazio True retry 0``. Linhas ``FALHA`` da sonda entram
na mensagem de erro, sem alterar as expectativas dela.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

GOAL_REVIEW = Path(__file__).resolve().parent / "goal_review"
SONDA = GOAL_REVIEW / "validar_f1_f4.py"
RAIZ = GOAL_REVIEW.parents[1]
# 36 revisoes (gateway subprocess + juiz real) + restore; prazo finito
# e generoso para maquinas lentas de CI, como o wrapper da sonda 120.
PRAZO_S = 900


def test_sonda_f1_f4_36_revisoes_e_restore(tmp_path):
    """Meta da sonda: 36 revisoes/0 falhas, restore OK, exit 0."""
    assert SONDA.is_file(), f"sonda ausente: {SONDA}"
    assert RAIZ.is_dir(), f"raiz do projeto ausente: {RAIZ}"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # sys.path do subprocesso inclui tests/goal_review (testar.py) sem
    # depender do cwd; PATH herdado do chamador traz o Node.
    anterior = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(GOAL_REVIEW) + (
        os.pathsep + anterior if anterior else "")
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(SONDA), str(RAIZ)],
            cwd=str(tmp_path),  # diretorio temporario: isolamento de cwd
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=PRAZO_S, env=env)
    except subprocess.TimeoutExpired:
        pytest.fail(f"sonda excedeu o prazo finito de {PRAZO_S}s "
                    f"(interpreter={sys.executable})")
    saida = [linha.strip() for linha in (proc.stdout or "").splitlines()
             if linha.strip()]
    falhas = [linha for linha in saida if linha.startswith("FALHA")]
    detalhe = (f"sonda exit={proc.returncode} saida={saida!r}\n"
               + "\n".join(falhas[-20:])
               + "\nstderr:\n" + (proc.stderr or "")[-2000:])
    assert proc.returncode == 0, detalhe
    assert saida[-2:] == [
        "REVISOES 36 FALHAS 0",
        "RESTORE OK vazio True retry 0",
    ], detalhe
    assert not falhas, detalhe
