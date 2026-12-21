"""Parse de MUSE_REVIEW_BUFFER (GOAL-REVIEW kill-switch).

Checado em campo 21/12: "0 " com espaco sobrando deixava o buffer
ligado (sem .strip()) e "disabled" tambem nao desligava. O kill-switch
e a rede de seguranca do review_buffer - precisa funcionar com qualquer
escrita razoavel do operador.
"""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class TestReviewBufferFlag(unittest.TestCase):
    def _server_com(self, valor):
        os.environ["MUSE_STATE_DIR"] = tempfile.mkdtemp(prefix="review-flag-")
        os.environ["MUSE_KEEPALIVE_S"] = "0"
        os.environ["MUSE_WATCHDOG_S"] = "0"
        if valor is None:
            os.environ.pop("MUSE_REVIEW_BUFFER", None)
        else:
            os.environ["MUSE_REVIEW_BUFFER"] = valor
        import server
        importlib.reload(server)
        return server.REVIEW_BUFFER_ENABLED

    def test_valores_que_desligam(self):
        for valor in ("0", " 0 ", "0\t", "false", "no", "off", "disabled"):
            self.assertFalse(
                self._server_com(valor),
                f"MUSE_REVIEW_BUFFER={valor!r} deveria desligar")

    def test_valores_que_ligam(self):
        for valor in (None, "1", "true", "yes", "on", "enabled"):
            self.assertTrue(
                self._server_com(valor),
                f"MUSE_REVIEW_BUFFER={valor!r} deveria ligar")


if __name__ == "__main__":
    unittest.main()
