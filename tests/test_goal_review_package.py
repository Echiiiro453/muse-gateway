"""Regressao GOAL-REVIEW: roda a bateria vendida do pacote muse-testes-goal.

A bateria (tests/goal_review/) reproduz o aviso "The goal reviewer gave
no usable verdict" do plugin goal do OpenCode v2.6.6 contra o server.py
real via ASGI, com o backend Muse simulado e o juiz (trechos TypeScript)
rodando em Node. 100 verificacoes (50 cenarios x stream on/off, exceto
os 2 de overflow que sao stream-only; +2 falsos positivos do detector
A6). Expectativas vendidas sao as do POS-FIX review_buffer v3: overflow
entrega nota sem JSON (A1), next_step:null invalido (A4), evidencia
retida por ledger em contexto longo/compactado (A5).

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


def coletar_relatorios(td: str, destino: Path) -> int:
    """Copia os relatorios da bateria de um temp dir para o destino.

    A7 (auditoria 21/12): o nome PADRAO da bateria e `execucoes.json`
    (so ganha sufixo random se ja existir) — coletar so o glob
    `execucoes-*.json` perdia o relatorio completo de uma falha real de
    CI. Incluir o nome padrao EXPLICITAMENTE alem das variantes.
    Retorna quantos arquivos foram copiados. Best-effort: falha de
    copia nao esconde o traceback original.
    """
    n = 0
    try:
        destino.mkdir(exist_ok=True)
        origem = Path(td)
        nomes = {p.name for p in origem.glob("execucoes-*.json")}
        padrao = origem / "execucoes.json"
        if padrao.is_file():
            nomes.add("execucoes.json")
        for nome in sorted(nomes):
            f = origem / nome
            (destino / nome).write_bytes(f.read_bytes())
            n += 1
    except OSError:
        pass  # best-effort: o traceback segue no assert
    return n


class TestGoalReviewPackage(unittest.TestCase):
    def test_bateria_goal_review_100_casos(self):
        # G10: a bateria preserva os 42 cenarios originais e acrescenta
        # os casos G01-G09 (orcamento, overflow, invoke no nudge,
        # tool_choice forcado, json_object, revisao->execucao) e os da
        # auditoria (A1 overflow com objeto completo, A5 evidencia
        # compactada, A6 falsos positivos) — 50 cenarios x stream
        # on/off - 2 overflow stream-only + 2 falsos positivos = 100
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
                coletar_relatorios(td, ROOT / "execucoes-falha-ci")
        self.assertEqual(
            r.returncode, 0,
            "stdout: " + r.stdout[-1500:] + "\nstderr: " + r.stderr[-1500:])
        self.assertIn("100 verificacoes confirmadas", r.stdout)
        self.assertIn("0 divergencias", r.stdout)


class TestColetaRelatoriosFalha(unittest.TestCase):
    """A7: o caminho de FALHA da coleta e exercitado de verdade —
    relatorio com o nome PADRAO e com variante sao copiados para o
    destino que o CI publica (upload-artifact)."""

    def test_coleta_inclui_nome_padrao_e_variantes(self):
        with tempfile.TemporaryDirectory(prefix="a7-coleta-") as td:
            origem = Path(td) / "run"
            origem.mkdir()
            (origem / "execucoes.json").write_text('{"casos": 1}',
                                                   encoding="utf-8")
            (origem / "execucoes-ab12cd34.json").write_text('{"casos": 2}',
                                                            encoding="utf-8")
            destino = Path(td) / "fora"
            n = coletar_relatorios(str(origem), destino)
            self.assertEqual(n, 2)
            self.assertTrue((destino / "execucoes.json").is_file())
            self.assertTrue(
                (destino / "execucoes-ab12cd34.json").is_file())
            self.assertEqual(
                (destino / "execucoes.json").read_text(encoding="utf-8"),
                '{"casos": 1}')

    def test_coleta_sem_relatorio_e_no_op_sem_excecao(self):
        with tempfile.TemporaryDirectory(prefix="a7-vazio-") as td:
            destino = Path(td) / "fora"
            self.assertEqual(coletar_relatorios(str(td), destino), 0)


if __name__ == "__main__":
    unittest.main()
