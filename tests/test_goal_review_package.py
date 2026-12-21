"""Regressao GOAL-REVIEW: roda a bateria vendida do pacote muse-testes-goal.

A bateria (tests/goal_review/) reproduz o aviso "The goal reviewer gave
no usable verdict" do plugin goal do OpenCode v2.6.6 contra o server.py
real via ASGI, com o backend Muse simulado e o juiz (trechos TypeScript)
rodando em Node. 95 verificacoes (48 cenarios x stream on/off, exceto
o de overflow que e stream-only).
Expectativas vendidas sao as do POS-FIX review_buffer: partial_changed
com stream continua de primeira e o revisor recebe sempre o objeto
unico recuperado (pre-fix: pausava apos 2 avaliacoes com o fragmento
interrompido concatenado).

Requer Node >= 23.6 (type stripping nativo dos trechos .mts; referencia
validada: Node 24, instalado explicitamente no CI). G11: sem Node
compativel a bateria FALHA — skip so em desenvolvimento local, com
ALLOW_GOAL_BATTERY_SKIP=1 explicito no ambiente.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOAL = HERE / "goal_review"
ROOT = HERE.parent


def _node_compativel():
    # Type stripping de .mts sem flag so e padrao a partir do Node 23.6
    # (23.0-23.5 exigiria --experimental-strip-types: falharia em vez de
    # pular). Referencia validada: Node 24.
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.check_output([node, "--version"], text=True)
    except Exception:
        return None
    m = re.match(r"v(\d+)\.(\d+)", (out or "").strip())
    if not m:
        return None
    maior, menor = int(m.group(1)), int(m.group(2))
    return node if (maior > 23 or (maior == 23 and menor >= 6)) else None


NODE = _node_compativel()


class TestGoalReviewPackage(unittest.TestCase):
    def test_bateria_goal_review_95_casos(self):
        # G10: a bateria preserva os 42 cenarios originais e acrescenta
        # os casos G01-G09 (orcamento, overflow, invoke no nudge,
        # tool_choice forcado, json_object, revisao->execucao) — 48
        # cenarios x stream on/off = 95 verificacoes
        if NODE is None:
            msg = ("Node >= 23.6 nao encontrado no PATH: a bateria "
                   "goal_review e obrigatoria (CI instala Node 24). "
                   "Em desenvolvimento local, pule explicitamente com "
                   "ALLOW_GOAL_BATTERY_SKIP=1.")
            if os.environ.get("ALLOW_GOAL_BATTERY_SKIP") == "1":
                raise unittest.SkipTest(msg)
            self.fail(msg)
        # o runner (testar.py) resolve "node" pelo PATH: garantir que
        # ele use o mesmo binario cuja versao foi validada acima
        env = dict(os.environ)
        env["PATH"] = str(Path(NODE).parent) + os.pathsep + env.get("PATH", "")
        with tempfile.TemporaryDirectory(prefix="goal-review-") as td:
            r = subprocess.run(
                [sys.executable, str(GOAL / "testar.py"), str(ROOT)],
                cwd=td, env=env, capture_output=True, text=True,
                timeout=1200)
            if r.returncode != 0:
                # G11 (relatorios sanitizados no CI): divergencias NAO
                # morrem com o temp dir — copiadas pra execucoes-falha-ci/
                # na raiz do repo; o CI (upload-artifact if: failure())
                # publica. Conteudo e SINTETICO (FakeClient: strings
                # DONE/CONT/nome de cenario) — sem dado real de conversa.
                destino = ROOT / "execucoes-falha-ci"
                try:
                    destino.mkdir(exist_ok=True)
                    for f in Path(td).glob("execucoes-*.json"):
                        (destino / f.name).write_bytes(f.read_bytes())
                except OSError:
                    pass  # best-effort: o traceback segue no assert
        self.assertEqual(
            r.returncode, 0,
            "stdout: " + r.stdout[-1500:] + "\nstderr: " + r.stderr[-1500:])
        self.assertIn("95 verificacoes confirmadas", r.stdout)
        self.assertIn("0 divergencias", r.stdout)


if __name__ == "__main__":
    unittest.main()
